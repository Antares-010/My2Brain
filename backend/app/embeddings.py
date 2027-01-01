from __future__ import annotations

import hashlib
import math
import re
import struct
from typing import Sequence

import httpx

from .utils import strip_vietnamese_accents

FALLBACK_DIM = 384


def _normalize(vec: list[float]) -> list[float]:
    norm = math.sqrt(sum(v * v for v in vec))
    if norm <= 1e-12:
        return vec
    return [v / norm for v in vec]


def fallback_embed(text: str, dim: int = FALLBACK_DIM) -> list[float]:
    """Local deterministic multilingual/Vietnamese hashed n-gram embedding (zero external dependency)."""
    vec = [0.0] * dim
    if not text:
        return vec
    lower = text.lower()
    unaccented = strip_vietnamese_accents(lower)
    tokens = re.findall(r"[a-z0-9_]+", unaccented)
    # Word unigrams + bigrams + character 3-grams for strong Vietnamese fuzzy matching
    features: list[tuple[str, float]] = []
    for tok in tokens:
        features.append((f"w:{tok}", 2.0))
        if len(tok) >= 4:
            for i in range(len(tok) - 2):
                features.append((f"c:{tok[i:i+3]}", 0.5))
    for i in range(len(tokens) - 1):
        features.append((f"b:{tokens[i]}_{tokens[i+1]}", 1.5))

    for feat, weight in features:
        digest = hashlib.blake2b(feat.encode("utf-8"), digest_size=8).digest()
        h = int.from_bytes(digest, "little")
        idx = h % dim
        sign = 1.0 if ((h >> 16) & 1) == 0 else -1.0
        vec[idx] += sign * weight
    return _normalize(vec)


def pack_vector(vec: Sequence[float]) -> bytes:
    return struct.pack(f"<{len(vec)}f", *vec)


def unpack_vector(blob: bytes | None) -> list[float]:
    if not blob:
        return []
    count = len(blob) // 4
    return list(struct.unpack(f"<{count}f", blob))


def cosine_similarity(a: Sequence[float], b: Sequence[float]) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    if na <= 1e-12 or nb <= 1e-12:
        return 0.0
    return dot / (na * nb)


class LocalEmbedder:
    """Ưu tiên Ollama local embedding nếu khả dụng, tự động fallback về local hashed embedding."""

    def __init__(self) -> None:
        self._ollama_ok: bool | None = None

    def embed(self, text: str, ollama_base_url: str = "", embed_model: str = "") -> tuple[list[float], str]:
        cleaned = (text or "").strip()
        if not cleaned:
            return [0.0] * FALLBACK_DIM, "local-hash"

        if ollama_base_url and embed_model and self._ollama_ok is not False:
            try:
                resp = httpx.post(
                    f"{ollama_base_url.rstrip('/')}/api/embeddings",
                    json={"model": embed_model, "prompt": cleaned[:4000]},
                    timeout=3.0,
                )
                if resp.status_code == 200:
                    emb = resp.json().get("embedding")
                    if isinstance(emb, list) and len(emb) > 16:
                        self._ollama_ok = True
                        return _normalize([float(x) for x in emb]), f"ollama:{embed_model}"
            except Exception:
                self._ollama_ok = False

        return fallback_embed(cleaned), "local-hash-384"

    def reset_probe(self) -> None:
        self._ollama_ok = None


embedder = LocalEmbedder()
