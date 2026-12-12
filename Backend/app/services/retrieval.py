"""Local RAG retrieval layer for KrishakBandhu using sentence-transformers + ChromaDB."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import chromadb
from sentence_transformers import SentenceTransformer

BACKEND_DIR = Path(__file__).resolve().parents[2]
REPO_ROOT = BACKEND_DIR.parent
SCHEMES_DIR = REPO_ROOT / "data" / "schemes"
CHROMA_DIR = BACKEND_DIR / "chroma_db"
COLLECTION_NAME = "schemes"

# Local multilingual embedding model (supports Odia + English cross-lingual search).
EMBED_MODEL_NAME = "intfloat/multilingual-e5-small"

# Minimum cosine similarity score (1 - cosine_distance) to return a hit.
DEFAULT_MIN_SCORE = 0.75

_model: SentenceTransformer | None = None


def _get_model() -> SentenceTransformer:
    global _model
    if _model is None:
        _model = SentenceTransformer(EMBED_MODEL_NAME)
    return _model


def _parse_frontmatter_and_body(raw: str) -> tuple[dict[str, str], str]:
    """Extract simple YAML frontmatter key/value pairs and the remaining markdown body."""
    match = re.match(r"^---\s*\n(.*?)\n---\s*\n(.*)$", raw, flags=re.DOTALL)
    if not match:
        return {}, raw
    fm_text, body = match.groups()
    meta: dict[str, str] = {}
    for line in fm_text.splitlines():
        if ":" in line:
            key, val = line.split(":", 1)
            meta[key.strip()] = val.strip()
    return meta, body


def _filter_verified_lines(section_body: str) -> tuple[str, int]:
    """Keep only verified lines; return (clean_text, skipped_unverified_count)."""
    kept: list[str] = []
    skipped = 0
    for line in section_body.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        # Skip verification notes and placeholder lines
        if stripped.startswith("> **Verification note:**") or stripped == "NOT FOUND ON SOURCE":
            continue
        # Gate: skip any line/bullet starting with UNVERIFIED:
        normalized = stripped.lstrip("-* ").strip()
        if normalized.upper().startswith("UNVERIFIED:"):
            skipped += 1
            continue
        kept.append(stripped)
    return "\n".join(kept), skipped


def build_index() -> dict[str, Any]:
    """Chunk verified sections from data/schemes/*.md and store embeddings in backend/chroma_db/."""
    CHROMA_DIR.mkdir(parents=True, exist_ok=True)
    client = chromadb.PersistentClient(path=str(CHROMA_DIR))

    # Recreate collection so re-indexing is clean and idempotent.
    try:
        client.delete_collection(COLLECTION_NAME)
    except Exception:
        pass
    collection = client.create_collection(
        name=COLLECTION_NAME,
        metadata={"hnsw:space": "cosine"},
    )

    chunks: list[dict[str, Any]] = []
    summary: dict[str, dict[str, int]] = {}

    for md_path in sorted(SCHEMES_DIR.glob("*.md")):
        raw = md_path.read_text(encoding="utf-8")
        meta, body = _parse_frontmatter_and_body(raw)
        scheme_name = meta.get("scheme", md_path.stem)
        scheme_stats = {"indexed": 0, "skipped_unverified": 0}

        # Split by '## ' headings (ignore preamble before first '## ').
        parts = re.split(r"^##\s+", body, flags=re.MULTILINE)
        for part in parts[1:]:
            lines = part.splitlines()
            section_title = lines[0].strip()
            section_body = "\n".join(lines[1:])

            # Skip Odia summary and Sources metadata sections.
            if section_title.lower() in {"odia summary", "sources"}:
                continue

            clean_text, skipped_count = _filter_verified_lines(section_body)
            scheme_stats["skipped_unverified"] += skipped_count

            if not clean_text:
                continue

            chunk_text = f"{scheme_name} - {section_title}\n{clean_text}"
            chunks.append(
                {
                    "id": f"{md_path.stem}__{section_title.lower().replace(' ', '_')}",
                    "text": chunk_text,
                    "metadata": {
                        "scheme": scheme_name,
                        "section": section_title,
                        "source_url": meta.get("source_url", ""),
                        "last_verified": meta.get("last_verified", ""),
                        "verification_status": meta.get("verification_status", ""),
                    },
                }
            )
            scheme_stats["indexed"] += 1

        summary[scheme_name] = scheme_stats

    if chunks:
        model = _get_model()
        passages = [f"passage: {c['text']}" for c in chunks]
        embeddings = model.encode(passages, normalize_embeddings=True).tolist()
        collection.add(
            ids=[c["id"] for c in chunks],
            documents=[c["text"] for c in chunks],
            metadatas=[c["metadata"] for c in chunks],
            embeddings=embeddings,
        )

    return {
        "per_scheme": summary,
        "total_indexed": len(chunks),
    }


def search(
    query: str, k: int = 3, min_score: float = DEFAULT_MIN_SCORE
) -> list[dict[str, Any]]:
    """Search indexed scheme chunks and return up to k hits above min_score."""
    if not query.strip():
        return []

    client = chromadb.PersistentClient(path=str(CHROMA_DIR))
    collection = client.get_collection(COLLECTION_NAME)
    if collection.count() == 0:
        return []

    model = _get_model()
    query_emb = model.encode([f"query: {query}"], normalize_embeddings=True).tolist()

    results = collection.query(
        query_embeddings=query_emb,
        n_results=min(k, collection.count()),
        include=["documents", "metadatas", "distances"],
    )

    hits: list[dict[str, Any]] = []
    docs = results["documents"][0]
    metas = results["metadatas"][0]
    dists = results["distances"][0]

    for doc, meta, dist in zip(docs, metas, dists):
        score = round(1.0 - float(dist), 4)
        if score < min_score:
            continue
        hits.append(
            {
                "text": doc,
                "scheme": meta["scheme"],
                "section": meta["section"],
                "source_url": meta["source_url"],
                "last_verified": meta["last_verified"],
                "verification_status": meta["verification_status"],
                "score": score,
            }
        )

    return hits
