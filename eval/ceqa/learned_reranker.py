# -*- coding: utf-8 -*-
"""Learned evidence reranker for CEQA (no external ML deps; numpy only).

This is a *real* learned component meant to replace the hand-set AEFW weights:
- candidate pool: lexical/CMTEI-like node scores + adjacent ASR segments + all OCR pages
- features: lexical, temporal, cross-modal, page/time intent, text overlap
- labels: candidate overlaps gold evidence (tIoU>=0.3 or same page)
- model: pairwise logistic ranker (RankNet-style) with L2, trained on dev, tested on test.

It is deliberately lightweight: 83 dev questions are enough for a small linear ranker,
not for a deep model or RL. Results are reported honestly, including if it does not beat
the fixed baseline.
"""
from __future__ import annotations

import json
import math
import random
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Sequence

import numpy as np

from . import metrics

FEATURE_NAMES = [
    "fused",
    "lex",
    "cos",
    "is_asr",
    "is_page",
    "lex_x_page",
    "lex_x_asr",
    "fused_rank",
    "lex_rank",
    "t_start_rel",
    "t_end_rel",
    "span_rel",
    "from_end",
    "text_len_log",
    "q_len",
    "q_bigram_cov",
    "q_token_cov",
    "time_intent",
    "page_intent",
    "modal_intent",
    "time_x_center",
    "page_x_page",
    "temp_score",
    "time_gap",
    "page_proximity",
    "expanded",
]

_TIME_RE = re.compile(r"(第几秒|第几秒到第几秒|多少秒|什么时候|哪一段|时间段|时间点|多久|秒)")
_PAGE_RE = re.compile(r"(第几页|哪一页|哪页|幻灯片|PPT|ppt|课件|页面|第.{0,3}页)")
_MODAL_RE = re.compile(r"(画面|语音|字幕|讲解|板书|视频|音频)")


def _bigrams(text: str) -> set[str]:
    s = re.sub(r"[^\u4e00-\u9fffA-Za-z0-9]", "", metrics.normalized_text(text))
    if len(s) < 2:
        return {s} if s else set()
    return {s[i:i + 2] for i in range(len(s) - 1)}


def _token_set(text: str) -> set[str]:
    s = metrics.normalized_text(text)
    return set(re.findall(r"[a-zA-Z0-9_]+|[\u4e00-\u9fff]", s))


def _split_question(q: str) -> tuple[int, int, int]:
    return (int(bool(_TIME_RE.search(q))), int(bool(_PAGE_RE.search(q))), int(bool(_MODAL_RE.search(q))))


def _match(ev: dict, gold: Sequence[dict], *, tiou: float = 0.3) -> bool:
    for g in gold:
        try:
            if metrics.interval_iou(ev, g) >= tiou:
                return True
        except Exception:
            pass
        ep = ev.get("page")
        gp = g.get("page")
        if ep is not None and gp is not None and int(ep) == int(gp):
            return True
    return False


@dataclass
class Candidate:
    ev: dict
    fused: float
    lex: float
    cos: float
    rank_fused: int
    rank_lex: int
    expanded: bool
    features: list[float] = field(default_factory=list)
    label: int = 0
    base_score: float = 0.0


def candidate_pool(index: Any, question: str, *, max_asr: int = 120, neighbor: int = 3) -> list[Candidate]:
    """Build a candidate pool from all indexed nodes.

    We deliberately keep all OCR pages (small) and top ASR segments by lexical/fused
    score, plus adjacent ASR segments around the top candidates. This is the recall
    ceiling the reranker can operate on.
    """
    q_time, q_page, q_modal = _split_question(question)
    scored = index._score_all(question)  # list[(fused, cos, lex, _Node)]
    all_rows = list(scored)
    asr_rows = [r for r in all_rows if r[3].modality == "asr" and r[3].seg_index is not None]
    page_rows = [r for r in all_rows if r[3].modality == "ocr" and r[3].page is not None]
    selected: list[tuple[float, float, float, Any, bool]] = []
    seen: set[str] = set()

    # ranks are within the original score list; keep them for features
    rank_fused = {id(r[3]): i for i, r in enumerate(all_rows)}
    rank_lex = {id(r[3]): i for i, r in enumerate(sorted(all_rows, key=lambda x: x[2], reverse=True))}

    for row in asr_rows[:max_asr]:
        fused, cos, lex, node = row
        if node.node_id in seen:
            continue
        seen.add(node.node_id)
        selected.append((fused, cos, lex, node, False))

    # neighbor expansion around top ASR only; this is a recall-oriented step
    by_seg = {int(r[3].seg_index): r for r in asr_rows}
    for row in asr_rows[:20]:
        seg = int(row[3].seg_index)
        for delta in range(-neighbor, neighbor + 1):
            if delta == 0:
                continue
            other = by_seg.get(seg + delta)
            if other is None or other[3].node_id in seen:
                continue
            seen.add(other[3].node_id)
            selected.append((other[0], other[1], other[2], other[3], True))

    # all OCR pages (there are only ~29); reranker learns when to use pages
    for row in page_rows:
        fused, cos, lex, node = row
        if node.node_id in seen:
            continue
        seen.add(node.node_id)
        selected.append((fused, cos, lex, node, False))

    duration = max((float(getattr(n, "t_end", 0.0) or 0.0) for n in index.nodes), default=0.0)
    # lexical seed: highest-lexical ASR node; temp/page proximity features are relative to it.
    asr_nonempty = [r for r in asr_rows if r[2] > 0]
    seed_center = 0.0
    if asr_nonempty:
        seed_row = max(asr_nonempty, key=lambda r: (r[2], r[0]))
        seed_center = (float(seed_row[3].t_start) + float(seed_row[3].t_end)) / 2.0
    q_grams = _bigrams(question)
    q_tokens = _token_set(question)
    out: list[Candidate] = []
    for fused, cos, lex, node, expanded in selected:
        ev = index._node_evidence(node, fused, cos, lex)
        text = str(ev.get("text") or "")
        c_grams = _bigrams(text)
        c_tokens = _token_set(text)
        q_bcov = len(q_grams & c_grams) / max(1, len(q_grams))
        q_tcov = len(q_tokens & c_tokens) / max(1, len(q_tokens))
        t0 = float(ev.get("t_start") or 0.0)
        t1 = float(ev.get("t_end") or t0)
        dur = max(1e-6, duration)
        span = max(0.0, t1 - t0)
        rank_f = rank_fused.get(id(node), len(all_rows))
        rank_l = rank_lex.get(id(node), len(all_rows))
        n = max(1, len(all_rows))
        feats = [
            float(fused),
            float(lex),
            float(cos),
            1.0 if node.modality == "asr" else 0.0,
            1.0 if node.modality == "ocr" else 0.0,
            float(lex) * (1.0 if node.modality == "ocr" else 0.0),
            float(lex) * (1.0 if node.modality == "asr" else 0.0),
            1.0 - rank_f / n,
            1.0 - rank_l / n,
            t0 / dur,
            t1 / dur,
            span / dur,
            1.0 - t1 / dur,
            math.log1p(len(text)) / 8.0,
            math.log1p(len(question)) / 6.0,
            q_bcov,
            q_tcov,
            float(q_time),
            float(q_page),
            float(q_modal),
            float(q_time) * (1.0 - abs(t0 / dur - 0.5)),
            float(q_page) * (1.0 if node.modality == "ocr" else 0.0),
            math.exp(-((((t0 + t1) / 2.0) - seed_center) ** 2) / (2 * 30.0 ** 2)),
            min(1.0, abs(((t0 + t1) / 2.0) - seed_center) / 300.0),
            (max(0.0, min(t1, seed_center + 15.0) - max(t0, seed_center - 15.0)) / max(1.0, t1 - t0)
             if node.modality == "ocr" else 0.0),
            1.0 if expanded else 0.0,
        ]
        out.append(Candidate(
            ev=ev,
            fused=float(fused),
            lex=float(lex),
            cos=float(cos),
            rank_fused=rank_f,
            rank_lex=rank_l,
            expanded=expanded,
            features=feats,
        ))
    out.sort(key=lambda c: (-c.fused, c.rank_fused))
    return out


class PairwiseRanker:
    """Small linear pairwise ranker (RankNet-style) in numpy."""

    def __init__(self, *, lr: float = 0.05, epochs: int = 300, l2: float = 1e-3,
                 neg_per_pos: int = 6, seed: int = 42, freeze_base: bool = False) -> None:
        self.lr = float(lr)
        self.epochs = int(epochs)
        self.l2 = float(l2)
        self.neg_per_pos = int(neg_per_pos)
        self.seed = int(seed)
        self.freeze_base = bool(freeze_base)
        self.mean: np.ndarray | None = None
        self.std: np.ndarray | None = None
        self.w: np.ndarray | None = None
        self.feature_names = list(FEATURE_NAMES)

    def _standardize(self, X: np.ndarray, fit: bool = False) -> np.ndarray:
        if fit:
            self.mean = X.mean(axis=0)
            self.std = X.std(axis=0)
            self.std[self.std < 1e-9] = 1.0
        assert self.mean is not None and self.std is not None
        return (X - self.mean) / self.std

    def fit(self, X: np.ndarray, y: np.ndarray, groups: Sequence[int]) -> "PairwiseRanker":
        rng = random.Random(self.seed)
        Xs = self._standardize(np.asarray(X, dtype=float), fit=True)
        self.w = np.zeros(Xs.shape[1], dtype=float)
        if self.freeze_base:
            self.w[0] = 1.0  # base fused score is the prior; learn residual corrections
        # group indices
        bucket: dict[int, list[int]] = {}
        for i, g in enumerate(groups):
            bucket.setdefault(int(g), []).append(i)
        for epoch in range(self.epochs):
            order = list(bucket.keys())
            rng.shuffle(order)
            for g in order:
                idxs = bucket[g]
                pos = [i for i in idxs if y[i] > 0.5]
                neg = [i for i in idxs if y[i] <= 0.5]
                if not pos or not neg:
                    continue
                # hard negatives: highest current score / base score
                neg_sorted = sorted(neg, key=lambda i: -float(Xs[i] @ self.w))
                for p in pos:
                    hard = neg_sorted[: self.neg_per_pos]
                    rand = rng.sample(neg, min(len(neg), max(1, self.neg_per_pos // 2)))
                    for n in list(dict.fromkeys(hard + rand)):
                        diff = Xs[p] - Xs[n]
                        margin = float(diff @ self.w)
                        # d/dw log(1+exp(-margin)) = -sigmoid(-margin)*diff
                        sig = 1.0 / (1.0 + math.exp(min(60.0, max(-60.0, margin))))
                        grad = -sig * diff + self.l2 * self.w
                        if self.freeze_base:
                            grad[0] = 0.0
                        self.w -= self.lr * grad
        return self

    def score(self, X: np.ndarray) -> np.ndarray:
        Xs = self._standardize(np.asarray(X, dtype=float), fit=False)
        assert self.w is not None
        return Xs @ self.w

    def save(self, path: str | Path) -> None:
        assert self.mean is not None and self.std is not None and self.w is not None
        payload = {
            "feature_names": self.feature_names,
            "mean": [float(x) for x in self.mean],
            "std": [float(x) for x in self.std],
            "weights": [float(x) for x in self.w],
            "lr": self.lr,
            "epochs": self.epochs,
            "l2": self.l2,
            "neg_per_pos": self.neg_per_pos,
            "seed": self.seed,
            "freeze_base": self.freeze_base,
        }
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        Path(path).write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    @classmethod
    def load(cls, path: str | Path) -> "PairwiseRanker":
        payload = json.loads(Path(path).read_text(encoding="utf-8"))
        obj = cls(lr=payload.get("lr", 0.05), epochs=payload.get("epochs", 300),
                  l2=payload.get("l2", 1e-3), neg_per_pos=payload.get("neg_per_pos", 6),
                  seed=payload.get("seed", 42), freeze_base=payload.get("freeze_base", False))
        obj.feature_names = payload["feature_names"]
        obj.mean = np.asarray(payload["mean"], dtype=float)
        obj.std = np.asarray(payload["std"], dtype=float)
        obj.w = np.asarray(payload["weights"], dtype=float)
        return obj


def select_topk(pool: Sequence[Candidate], scores: np.ndarray, k: int = 8) -> list[dict]:
    order = np.argsort(-np.asarray(scores))
    out: list[dict] = []
    seen: set[str] = set()
    for i in order:
        cand = pool[int(i)]
        key = cand.ev.get("node_id") or f"{cand.ev.get('t_start')}-{cand.ev.get('page')}"
        if key in seen:
            continue
        seen.add(key)
        out.append(cand.ev)
        if len(out) >= k:
            break
    return out


def retrieval_metrics(pred: Sequence[dict], gold: Sequence[dict]) -> dict:
    if not gold:
        return {}
    return {
        "hit8": 1.0 if any(_match(p, gold) for p in pred) else 0.0,
        "ecr": metrics.ecr(pred, gold),
        "tiou": metrics.best_tiou(pred, gold),
        "tiou_hit": 1.0 if metrics.tiou_hit(pred, gold) else 0.0,
        "pageacc": 1.0 if metrics.page_acc_at1(pred, gold) else 0.0,
        "mrr": next((1.0 / (i + 1) for i, p in enumerate(pred) if _match(p, gold)), 0.0),
    }


def aggregate(rows: Sequence[dict]) -> dict:
    keys = ["hit8", "ecr", "tiou", "tiou_hit", "pageacc", "mrr"]
    out = {"n": len(rows)}
    for k in keys:
        vals = [float(r[k]) for r in rows if r.get(k) is not None]
        out[k] = round(sum(vals) / len(vals), 4) if vals else None
    return out
