# -*- coding: utf-8 -*-
"""Train and evaluate the CEQA learned evidence reranker.

Run from repo root:
    $env:PYTHONPATH="backend;."
    backend\.venv\Scripts\python.exe eval\run_ltr.py

Outputs:
    eval/results/ltr_v1/model.json
    eval/results/ltr_v1/metrics.json
    eval/results/ltr_v1/summary.md
"""
from __future__ import annotations

import json
import random
import sys
from pathlib import Path
from typing import Any

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT))

from eval.ceqa import learned_reranker as lr  # noqa: E402
from eval.ceqa import retrieval, systems  # noqa: E402

DATA = ROOT / "data" / "ceqa" / "ceqa_v0_6.jsonl"
OUT = ROOT / "eval" / "results" / "ltr_v1"


def load_rows() -> list[dict]:
    rows = []
    with DATA.open("r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                rows.append(json.loads(line))
    return rows


def bootstrap_ci(values: list[float], *, n: int = 1000, seed: int = 42) -> tuple[float, float]:
    if not values:
        return (0.0, 0.0)
    rng = random.Random(seed)
    means = []
    for _ in range(n):
        sample = [values[rng.randrange(len(values))] for _ in range(len(values))]
        means.append(sum(sample) / len(sample))
    means.sort()
    return (means[int(0.025 * n)], means[int(0.975 * n) - 1])


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    rows = load_rows()
    resolver = systems.AssetResolver(ROOT)
    indexes: dict[str, Any] = {}
    for r in rows:
        clip = r["clip"]
        if clip not in indexes:
            assets = resolver.resolve_clip(clip)
            indexes[clip] = retrieval.HybridIndex(
                assets, embedder=retrieval.EmbeddingClient(), top_k=50, neighbor=0
            )

    # Candidate pools and features for every answerable question.
    prepared: dict[str, list[dict]] = {"dev": [], "test": []}
    pool_recall: dict[str, list[float]] = {"dev": [], "test": []}
    for r in rows:
        if not r.get("answerable", True):
            continue
        gold = r.get("evidence") or []
        if not gold:
            continue
        split = r.get("split", "test")
        if split not in prepared:
            continue
        index = indexes[r["clip"]]
        pool = lr.candidate_pool(index, r["question"])
        X = np.asarray([c.features for c in pool], dtype=float)
        y = np.asarray([1 if lr._match(c.ev, gold) else 0 for c in pool], dtype=float)
        pool_recall[split].append(1.0 if y.sum() > 0 else 0.0)
        prepared[split].append({
            "id": r.get("id"),
            "clip": r["clip"],
            "task_type": r.get("task_type"),
            "question": r["question"],
            "gold": gold,
            "pool": pool,
            "X": X,
            "y": y,
            "baseline": index.search(r["question"], top_k=8),
        })

    # Train on dev only; test is untouched.
    X_train = np.vstack([q["X"] for q in prepared["dev"]])
    y_train = np.concatenate([q["y"] for q in prepared["dev"]])
    groups = []
    for g, q in enumerate(prepared["dev"]):
        groups.extend([g] * len(q["y"]))
    ranker = lr.PairwiseRanker(lr=0.05, epochs=350, l2=1e-3, neg_per_pos=6, seed=42)
    ranker.fit(X_train, y_train, groups)
    ranker.save(OUT / "model.json")

    def evaluate(split: str) -> dict:
        records = []
        for q in prepared[split]:
            # learned rerank
            scores = ranker.score(q["X"])
            pred_ltr = lr.select_topk(q["pool"], scores, k=8)
            # fixed baseline from existing search
            pred_base = q["baseline"]
            # pool-only fixed baseline (same recall ceiling)
            pred_pool = lr.select_topk(q["pool"], np.asarray([c.fused for c in q["pool"]], dtype=float), k=8)
            records.append({
                "id": q["id"],
                "clip": q["clip"],
                "task_type": q["task_type"],
                "question": q["question"],
                "pool_size": len(q["pool"]),
                "pool_has_gold": int(q["y"].sum() > 0),
                "baseline": lr.retrieval_metrics(pred_base, q["gold"]),
                "pool_fixed": lr.retrieval_metrics(pred_pool, q["gold"]),
                "ltr": lr.retrieval_metrics(pred_ltr, q["gold"]),
            })
        return {
            "n": len(records),
            "pool_recall": round(sum(pool_recall[split]) / max(1, len(pool_recall[split])), 4),
            "baseline": lr.aggregate([r["baseline"] for r in records]),
            "pool_fixed": lr.aggregate([r["pool_fixed"] for r in records]),
            "ltr": lr.aggregate([r["ltr"] for r in records]),
            "records": records,
        }

    dev = evaluate("dev")
    test = evaluate("test")
    metrics = {
        "data": str(DATA),
        "split_protocol": "official dev/test by clip; train on dev, test once",
        "features": lr.FEATURE_NAMES,
        "feature_weights": {name: round(float(w), 5) for name, w in zip(lr.FEATURE_NAMES, ranker.w)},
        "dev": {k: v for k, v in dev.items() if k != "records"},
        "test": {k: v for k, v in test.items() if k != "records"},
    }
    (OUT / "metrics.json").write_text(json.dumps(metrics, ensure_ascii=False, indent=2), encoding="utf-8")
    (OUT / "records.json").write_text(json.dumps({"dev": dev["records"], "test": test["records"]}, ensure_ascii=False, indent=2), encoding="utf-8")

    # summary.md
    lines = [
        "# CEQA learned reranker v1",
        "",
        f"- data: `{DATA.name}`; n={len(rows)}; train=dev ({dev['n']} answerable), test={test['n']}",
        "- candidate pool: top ASR + adjacent ASR + all OCR pages; rerank top-8",
        "- model: pairwise logistic ranker (numpy), trained on dev only; test untouched",
        f"- pool recall: dev={dev['pool_recall']:.3f}, test={test['pool_recall']:.3f}",
        "",
        "## Test metrics (primary)",
        "",
        "| system | Hit@8 | ECR | tIoU@0.3 | PageAcc@1 | MRR |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    for name, label in [("baseline", "fixed search top-8"), ("pool_fixed", "candidate pool + fused top-8"), ("ltr", "learned reranker")]:
        m = test[name]
        lines.append(
            f"| {label} | {m['hit8']:.3f} | {m['ecr']:.3f} | {m['tiou_hit']:.3f} | {m['pageacc']:.3f} | {m['mrr']:.3f} |"
        )
    lines += [
        "",
        "## Dev metrics",
        "",
        "| system | Hit@8 | ECR | tIoU@0.3 | PageAcc@1 | MRR |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    for name, label in [("baseline", "fixed search top-8"), ("pool_fixed", "candidate pool + fused top-8"), ("ltr", "learned reranker")]:
        m = dev[name]
        lines.append(
            f"| {label} | {m['hit8']:.3f} | {m['ecr']:.3f} | {m['tiou_hit']:.3f} | {m['pageacc']:.3f} | {m['mrr']:.3f} |"
        )
    lines += [
        "",
        "## Learned weights",
        "",
        "| feature | weight |",
        "|---|---:|",
    ]
    for name, w in zip(lr.FEATURE_NAMES, ranker.w):
        lines.append(f"| {name} | {w:+.4f} |")
    lines += [
        "",
        "## Notes",
        "",
        "- This is a small-data linear ranker, not a deep model or RL.",
        "- `pool_fixed` is the recall-ceiling control: same candidates as LTR, sorted by fused score.",
        "- If LTR does not beat baseline, do not claim improvement; use the negative result to guide retrieval work.",
        "- No embedding API is required; embeddings are absent, so this evaluates lexical/temporal/page features only.",
        "",
    ]
    (OUT / "summary.md").write_text("\n".join(lines), encoding="utf-8")
    print("\n".join(lines[:28]))
    print("saved", OUT)


if __name__ == "__main__":
    main()
