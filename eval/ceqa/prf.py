# -*- coding: utf-8 -*-
"""Pseudo-relevance feedback (PRF) retrieval for CEQA.

Why this exists
---------------
Long-course questions are often paraphrases of the transcript, so pure lexical/char-ngram
retrieval misses the gold segment.  We already have cached node embeddings from
``text-embedding-v3`` under ``eval/cache/emb/``.  We do **not** need an API key to use
them: take the top lexical ASR segments as a pseudo-query, average their vectors, and
re-score all nodes by ``alpha * lexical + (1-alpha) * cosine``.

This is a real, reproducible retrieval change (no paid API at eval time).  It is not a
new model; it is query expansion / PRF on top of the existing index.  If the cache is
missing or vectors are absent, it falls back to the original lexical search.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Sequence

import numpy as np

from . import metrics, retrieval
from .retrieval import _text_hash


def load_cached_vectors(index: Any, *, model: str = "text-embedding-v3",
                        cache_dir: str | Path | None = None) -> dict[str, np.ndarray]:
    """Load cached node vectors for this clip. Returns {} when unavailable."""
    cache_root = Path(cache_dir or Path(__file__).resolve().parent / ".." / ".." / "eval" / "cache" / "emb").resolve()
    path = cache_root / f"{index.clip}.json"
    if not path.exists():
        return {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}
    if payload.get("model") != model or not isinstance(payload.get("entries"), dict):
        return {}
    out: dict[str, np.ndarray] = {}
    for node in index.nodes:
        raw = payload["entries"].get(_text_hash(model, node.text))
        if not raw:
            continue
        arr = np.asarray(raw, dtype=float)
        norm = float(np.linalg.norm(arr))
        if norm > 1e-9:
            out[node.node_id] = arr / norm
    return out


def prf_search(
    index: Any,
    question: str,
    *,
    top_k: int = 8,
    alpha: float = 0.8,
    seed_k: int = 3,
    model: str = "text-embedding-v3",
    cache_dir: str | Path | None = None,
    fuse_page: bool = False,
    page_window: float = 15.0,
    time_ranges: Sequence[tuple[float, float]] | None = None,
) -> list[dict]:
    """PRF reranking: lexical seed -> averaged vector -> cosine re-score.

    ``alpha=1.0`` is the original lexical baseline; ``alpha=0.8`` uses 20% semantic
    similarity.  Pages are retained as candidates but the current long-course top-1
    remains ASR; use page fusion separately for PageAcc.
    """
    vecs = load_cached_vectors(index, model=model, cache_dir=cache_dir)
    if not vecs:
        return index.search(question, top_k=top_k)
    scored = index._score_all(question)  # [(fused, cos, lex, node)]
    if time_ranges:
        def _in_range(node: Any) -> bool:
            center = (float(node.t_start) + float(node.t_end)) / 2.0
            return any(float(a) <= center <= float(b) for a, b in time_ranges)
        scored = [r for r in scored if _in_range(r[3])]
        if not scored:
            return index.search(question, top_k=top_k)
    asr_seed = [r for r in scored if r[3].modality == "asr" and r[3].node_id in vecs]
    asr_seed.sort(key=lambda r: (-r[2], -r[0]))
    seeds = asr_seed[: max(1, int(seed_k))]
    if not seeds:
        return index.search(question, top_k=top_k)
    qvec = np.mean([vecs[s[3].node_id] for s in seeds], axis=0)
    qvec = qvec / (np.linalg.norm(qvec) + 1e-9)

    ranked: list[tuple[float, Any]] = []
    for fused, cos, lex, node in scored:
        v = vecs.get(node.node_id)
        sem = float(qvec @ v) if v is not None else 0.0
        score = float(alpha) * float(lex) + (1.0 - float(alpha)) * sem
        ranked.append((score, node))
    ranked.sort(key=lambda x: -x[0])

    out: list[dict] = []
    seen: set[str] = set()
    for score, node in ranked:
        if node.node_id in seen:
            continue
        seen.add(node.node_id)
        ev = index._node_evidence(node, score, 0.0, float(score))
        out.append(ev)
        if len(out) >= top_k:
            break

    if fuse_page:
        _attach_pages(index, out, scored, page_window=page_window)
    return out


def _attach_pages(index: Any, evidence: list[dict], scored: list[tuple[float, float, float, Any]],
                  *, page_window: float = 15.0, page_weight: float = 0.3) -> None:
    """Attach one overlapping OCR page to each ASR evidence (page-fusion step)."""
    pages = [(row[0], row[2], row[3]) for row in scored
             if row[3].modality == "ocr" and getattr(row[3], "page", None) is not None]
    used: set[int] = set()
    for ev in evidence:
        if ev.get("page") is not None:
            used.add(int(ev["page"]))
            continue
        t0 = float(ev.get("t_start") or 0.0)
        t1 = float(ev.get("t_end") or t0)
        best = None
        best_score = float("-inf")
        for p_fused, p_lex, p_node in pages:
            if int(p_node.page) in used:
                continue
            overlap = min(t1 + page_window, float(p_node.t_end)) - max(t0 - page_window, float(p_node.t_start))
            if overlap <= 0:
                continue
            span = max(1.0, float(p_node.t_end) - float(p_node.t_start))
            prox = min(1.0, overlap / span)
            score = float(p_fused) + page_weight * prox
            if score > best_score:
                best_score = score
                best = p_node
        if best is not None:
            ev["page"] = int(best.page)
            ev["page_text"] = best.text
            ev["page_proximity"] = round(best_score, 4)
            ev["text"] = f"{ev.get('text') or ''} ｜ 第{best.page}页：{best.text}"
            used.add(int(best.page))


def compare(index: Any, question: str, gold: Sequence[dict], *, top_k: int = 8,
            alphas: Sequence[float] = (1.0, 0.9, 0.8, 0.7, 0.6, 0.4)) -> dict:
    """Utility for one-question exploration; not used by the main runner."""
    rows = {}
    for a in alphas:
        pred = prf_search(index, question, top_k=top_k, alpha=a)
        rows[str(a)] = {
            "hit8": 1.0 if any(metrics.interval_iou(p, g) >= 0.3 or
                               (p.get("page") is not None and p.get("page") == g.get("page"))
                               for p in pred for g in gold) else 0.0,
            "ecr": metrics.ecr(pred, gold),
            "tiou": metrics.best_tiou(pred, gold),
            "pageacc": metrics.page_acc_at1(pred, gold),
        }
    return rows
