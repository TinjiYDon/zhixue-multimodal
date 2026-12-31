# -*- coding: utf-8 -*-
"""Lecture-routed hierarchical retrieval for the concatenated long course.

Pipeline: lecture routing -> segment/page retrieval inside the routed lecture -> PRF -> page fusion.
This avoids the full-course top-k competing across 5 lectures (607 ASR segments, 181 pages).

The router is deliberately simple and deterministic: it scores each lecture by the best
lexical/fused ASR nodes inside that lecture. No API and no training.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Iterable, Sequence

from . import prf


@dataclass(frozen=True)
class LectureSpan:
    name: str
    start: float
    end: float


def spans_from_metadata(lectures: Sequence[dict]) -> list[LectureSpan]:
    out = []
    for item in lectures:
        offset = float(item.get("offset") or 0.0)
        duration = float(item.get("duration") or 0.0)
        out.append(LectureSpan(str(item.get("lecture") or item.get("source_clip") or "lecture"), offset, offset + duration))
    return out


def _span_of(center: float, spans: Sequence[LectureSpan]) -> LectureSpan | None:
    for sp in spans:
        if sp.start <= center <= sp.end:
            return sp
    return None


def lecture_scores(index: Any, question: str, spans: Sequence[LectureSpan], *, top_per_lecture: int = 3) -> dict[str, float]:
    """Aggregate the top lexical/fused ASR nodes per lecture."""
    scored = index._score_all(question)
    buckets: dict[str, list[float]] = {sp.name: [] for sp in spans}
    for fused, _cos, lex, node in scored:
        if node.modality != "asr":
            continue
        center = (float(node.t_start) + float(node.t_end)) / 2.0
        sp = _span_of(center, spans)
        if sp is None:
            continue
        buckets[sp.name].append(max(float(fused), float(lex)))
    out = {}
    for name, vals in buckets.items():
        vals.sort(reverse=True)
        out[name] = sum(vals[:top_per_lecture]) / max(1, len(vals[:top_per_lecture]))
    return out


def route(index: Any, question: str, spans: Sequence[LectureSpan], *, top_n: int = 1) -> list[LectureSpan]:
    scores = lecture_scores(index, question, spans)
    ranked = sorted(scores.items(), key=lambda kv: (-kv[1], kv[0]))
    # If the router is not confident, fall back to full course (return []).
    if not ranked or ranked[0][1] <= 0.01:
        return []
    chosen = set(name for name, _ in ranked[: max(1, int(top_n))])
    return [sp for sp in spans if sp.name in chosen]


def hierarchical_search(
    index: Any,
    question: str,
    spans: Sequence[LectureSpan],
    *,
    top_k: int = 8,
    alpha: float = 0.8,
    top_n: int = 1,
    fuse_page: bool = True,
) -> tuple[list[dict], dict]:
    chosen = route(index, question, spans, top_n=top_n)
    meta = {"route": [sp.name for sp in chosen], "top_n": top_n, "fallback": False}
    if not chosen:
        meta["fallback"] = True
        return prf.prf_search(index, question, top_k=top_k, alpha=alpha, fuse_page=fuse_page), meta
    ranges = [(sp.start, sp.end) for sp in chosen]
    out = prf.prf_search(index, question, top_k=top_k, alpha=alpha, fuse_page=fuse_page, time_ranges=ranges)
    if not out:
        meta["fallback"] = True
        return prf.prf_search(index, question, top_k=top_k, alpha=alpha, fuse_page=fuse_page), meta
    return out, meta


def route_accuracy(index: Any, rows: Iterable[dict], spans: Sequence[LectureSpan], *, top_n: int = 1) -> dict:
    hits = 0
    total = 0
    details = []
    for r in rows:
        gold = r.get("source_lecture")
        if not gold:
            continue
        chosen = route(index, r["question"], spans, top_n=top_n)
        names = [s.name for s in chosen]
        ok = gold in names
        hits += int(ok)
        total += 1
        details.append({"id": r.get("id"), "gold": gold, "route": names, "ok": ok})
    return {"n": total, "acc": round(hits / total, 4) if total else None, "details": details}
