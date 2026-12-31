# -*- coding: utf-8 -*-
"""Learned page selector: replace the fixed ±15s page-fusion rule.

For each question we have a top ASR evidence (time) and all OCR pages.  We train a
small logistic model on dev (page matches gold or not), then choose one page for the
top evidence at test time.  This is deliberately tiny: page selection is a low-data
binary problem, so a deep model would overfit.

Outputs used by `eval/run_page_selector.py`.
"""
from __future__ import annotations

import json
import math
import random
import re
from pathlib import Path
from typing import Any, Sequence

import numpy as np

from . import metrics

FEATURES = [
    "page_lex", "page_rank", "time_overlap", "time_gap", "span_ratio",
    "page_intent", "time_intent", "page_text_len", "is_adjacent",
]


def _qintent(q: str) -> tuple[int, int]:
    return (int(bool(re.search(r"(第几页|哪一页|哪页|幻灯片|PPT|ppt|课件|页面)", q))),
            int(bool(re.search(r"(第几秒|什么时候|哪一段|时间段|时间点|多久|秒)", q))))


def candidates(index: Any, question: str, top_ev: dict) -> list[dict]:
    t0 = float(top_ev.get("t_start") or 0.0)
    t1 = float(top_ev.get("t_end") or t0)
    q_page, q_time = _qintent(question)
    scored = index._score_all(question)
    pages = [(float(f), float(lex), node) for f, _c, lex, node in scored
             if node.modality == "ocr" and getattr(node, "page", None) is not None]
    pages.sort(key=lambda x: -x[0])
    rank = {node.node_id: i for i, (_, _, node) in enumerate(pages)}
    out = []
    for fused, lex, node in pages:
        p0, p1 = float(node.t_start), float(node.t_end)
        overlap = max(0.0, min(t1, p1) - max(t0, p0))
        gap = 0.0 if overlap > 0 else min(abs(t0 - p1), abs(p0 - t1))
        span = max(1.0, p1 - p0)
        text = str(node.text or "")
        out.append({
            "page": int(node.page),
            "node": node,
            "features": [
                float(lex), 1.0 - rank[node.node_id] / max(1, len(pages)),
                overlap / max(1.0, t1 - t0), min(1.0, gap / 60.0), overlap / span,
                float(q_page), float(q_time), math.log1p(len(text)) / 8.0,
                1.0 if overlap > 0 else 0.0,
            ],
            "ev": {"node_id": node.node_id, "modality": "ocr", "t_start": p0, "t_end": p1,
                   "page": int(node.page), "text": text, "score": float(fused)},
        })
    return out


class PageRanker:
    def __init__(self, *, lr: float = 0.05, epochs: int = 400, l2: float = 0.01, seed: int = 42):
        self.lr, self.epochs, self.l2, self.seed = lr, epochs, l2, seed
        self.mean = self.std = self.w = None

    def fit(self, X: np.ndarray, y: np.ndarray) -> "PageRanker":
        self.mean = X.mean(axis=0)
        self.std = X.std(axis=0); self.std[self.std < 1e-9] = 1.0
        Xs = (X - self.mean) / self.std
        self.w = np.zeros(Xs.shape[1])
        rng = random.Random(self.seed)
        for _ in range(self.epochs):
            idx = list(range(len(Xs))); rng.shuffle(idx)
            for i in idx:
                z = float(Xs[i] @ self.w)
                p = 1.0 / (1.0 + math.exp(-max(-30.0, min(30.0, z))))
                grad = (p - y[i]) * Xs[i] + self.l2 * self.w
                self.w -= self.lr * grad
        return self

    def score(self, X: np.ndarray) -> np.ndarray:
        Xs = (X - self.mean) / self.std
        return Xs @ self.w

    def save(self, path: str | Path) -> None:
        Path(path).write_text(json.dumps({"features": FEATURES, "mean": self.mean.tolist(),
                                          "std": self.std.tolist(), "weights": self.w.tolist()},
                                         ensure_ascii=False, indent=2), encoding="utf-8")

    @classmethod
    def load(cls, path: str | Path) -> "PageRanker":
        payload = json.loads(Path(path).read_text(encoding="utf-8"))
        obj = cls()
        obj.mean = np.asarray(payload["mean"], dtype=float)
        obj.std = np.asarray(payload["std"], dtype=float)
        obj.w = np.asarray(payload["weights"], dtype=float)
        return obj


def choose(cands: Sequence[dict], scores: np.ndarray) -> dict:
    return cands[int(np.argmax(scores))]


def evaluate(rows: Sequence[dict], index: Any, model: PageRanker | None = None) -> dict:
    """Rows must have question/evidence; top ASR evidence is produced by PRF no-fuse."""
    from . import prf
    vals = []
    for r in rows:
        gold = r.get("evidence") or []
        if not gold:
            continue
        base = prf.prf_search(index, r["question"], top_k=8, alpha=0.8, fuse_page=False)
        top = base[0] if base else {"t_start": 0, "t_end": 0}
        cands = candidates(index, r["question"], top)
        if not cands:
            vals.append(0.0); continue
        if model is None:
            chosen = max(cands, key=lambda c: c["features"][0] + 0.3 * c["features"][2])
        else:
            chosen = choose(cands, model.score(np.asarray([c["features"] for c in cands])))
        vals.append(1.0 if any(chosen["page"] == int(g.get("page")) for g in gold if g.get("page") is not None) else 0.0)
    return {"n": len(vals), "pageacc": round(sum(vals) / max(1, len(vals)), 4)}
