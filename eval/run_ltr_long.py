# -*- coding: utf-8 -*-
"""Train the learned reranker on all dev (v0.6 + long) and evaluate both test sets.

This is a stronger experiment than run_ltr.py because it includes the 64.95-minute
long course, where the fixed baseline is actually weak (ECR 0.54, PageAcc@1 0).

Run:
    $env:PYTHONPATH="backend;."
    backend\.venv\Scripts\python.exe eval\run_ltr_long.py
"""
from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT))

from eval.ceqa import learned_reranker as lr  # noqa: E402
from eval.ceqa import metrics, retrieval, systems  # noqa: E402

OUT = ROOT / "eval" / "results" / "ltr_long_v1"


def read_jsonl(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    v06 = read_jsonl(ROOT / "data" / "ceqa" / "ceqa_v0_6.jsonl")
    long_rows = read_jsonl(ROOT / "data" / "ceqa" / "long" / "ceqa_long.jsonl")

    resolver_v06 = systems.AssetResolver(ROOT)
    resolver_long = systems.AssetResolver(
        ROOT,
        transcripts_dirs=[ROOT / "data" / "ceqa" / "long" / "transcripts"],
        scenes_path=ROOT / "data" / "ceqa" / "long_full" / "scenes_full_union.json",
    )
    indexes: dict[str, Any] = {}
    for r in v06:
        if r["clip"] not in indexes:
            assets = resolver_v06.resolve_clip(r["clip"])
            indexes[r["clip"]] = retrieval.HybridIndex(assets, embedder=retrieval.EmbeddingClient(), top_k=50, neighbor=0)
    assets_long = resolver_long.resolve_clip("long_course")
    indexes["long_course"] = retrieval.HybridIndex(assets_long, embedder=retrieval.EmbeddingClient(), top_k=50, neighbor=0)

    def prepare(rows: list[dict], max_asr: int) -> list[dict]:
        out = []
        for r in rows:
            gold = r.get("evidence") or []
            if not r.get("answerable", True) or not gold:
                continue
            idx = indexes[r["clip"]]
            pool = lr.candidate_pool(idx, r["question"], max_asr=max_asr)
            X = np.asarray([c.features for c in pool], dtype=float)
            y = np.asarray([1 if lr._match(c.ev, gold) else 0 for c in pool], dtype=float)
            baseline = idx.search(r["question"], top_k=8)
            out.append({"id": r["id"], "clip": r["clip"], "task_type": r.get("task_type"),
                        "question": r["question"], "gold": gold, "pool": pool, "X": X, "y": y,
                        "baseline": baseline})
        return out

    v06_dev = prepare([r for r in v06 if r.get("split") == "dev"], 200)
    v06_test = prepare([r for r in v06 if r.get("split") == "test"], 200)
    long_dev = prepare([r for r in long_rows if r.get("split") == "dev"], 350)
    long_test = prepare([r for r in long_rows if r.get("split") == "test"], 350)
    train = v06_dev + long_dev
    print("answerable", "v06dev", len(v06_dev), "v06test", len(v06_test), "longdev", len(long_dev), "longtest", len(long_test))

    X_train = np.vstack([q["X"] for q in train])
    y_train = np.concatenate([q["y"] for q in train])
    groups = []
    for g, q in enumerate(train):
        groups.extend([g] * len(q["y"]))
    ranker = lr.PairwiseRanker(lr=0.03, epochs=500, l2=2e-3, neg_per_pos=8, seed=42)
    ranker.fit(X_train, y_train, groups)
    ranker.save(OUT / "model.json")

    def eval_set(name: str, rows: list[dict]) -> dict:
        records = []
        for q in rows:
            scores = ranker.score(q["X"])
            pred_ltr = lr.select_topk(q["pool"], scores, k=8)
            pred_base = q["baseline"]
            pred_pool = lr.select_topk(q["pool"], np.asarray([c.fused for c in q["pool"]], dtype=float), k=8)
            records.append({
                "id": q["id"], "clip": q["clip"], "task_type": q["task_type"], "question": q["question"],
                "pool_size": len(q["pool"]), "pool_has_gold": int(q["y"].sum() > 0),
                "baseline": lr.retrieval_metrics(pred_base, q["gold"]),
                "pool_fixed": lr.retrieval_metrics(pred_pool, q["gold"]),
                "ltr": lr.retrieval_metrics(pred_ltr, q["gold"]),
            })
        return {"name": name, "n": len(records),
                "pool_recall": round(sum(1 for q in rows if q["y"].sum() > 0) / max(1, len(rows)), 4),
                "baseline": lr.aggregate([r["baseline"] for r in records]),
                "pool_fixed": lr.aggregate([r["pool_fixed"] for r in records]),
                "ltr": lr.aggregate([r["ltr"] for r in records]),
                "records": records}

    sets = [eval_set("v06_test", v06_test), eval_set("long_test", long_test)]
    payload = {
        "data": "ceqa_v0_6 + long/ceqa_long",
        "train": {"v06_dev": len(v06_dev), "long_dev": len(long_dev)},
        "test": {s["name"]: {k: v for k, v in s.items() if k != "records"} for s in sets},
        "feature_weights": {n: round(float(w), 5) for n, w in zip(lr.FEATURE_NAMES, ranker.w)},
    }
    (OUT / "metrics.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    (OUT / "records.json").write_text(json.dumps({s["name"]: s["records"] for s in sets}, ensure_ascii=False, indent=2), encoding="utf-8")

    lines = ["# Learned reranker · v0.6 + long course", "",
             f"- train: v0.6 dev {len(v06_dev)} + long dev {len(long_dev)} answerable",
             f"- test: v0.6 {len(v06_test)} / long {len(long_test)} answerable",
             "- model: pairwise logistic ranker (numpy); no embeddings/API; trained on dev only", ""]
    for s in sets:
        lines += [f"## {s['name']} (n={s['n']}, candidate-pool recall={s['pool_recall']:.3f})", "",
                  "| system | Hit@8 | ECR | tIoU@0.3 | PageAcc@1 | MRR |",
                  "|---|---:|---:|---:|---:|---:|"]
        for key, label in [("baseline", "fixed search top-8"), ("pool_fixed", "pool + fused top-8"), ("ltr", "learned reranker")]:
            m = s[key]
            lines.append(f"| {label} | {m['hit8']:.3f} | {m['ecr']:.3f} | {m['tiou_hit']:.3f} | {m['pageacc']:.3f} | {m['mrr']:.3f} |")
        lines.append("")
    lines += ["## Feature weights", "", "| feature | weight |", "|---|---:|"]
    for n, w in zip(lr.FEATURE_NAMES, ranker.w):
        lines.append(f"| {n} | {w:+.4f} |")
    lines += ["", "## Notes", "",
              "- `PageAcc@1` is structurally 0 for a top-1 ASR evidence; LTR can choose a page only if features support it.",
              "- A positive/negative result here should be reported as-is; this is a small-data linear ranker, not a deep model.",
              ""]
    (OUT / "summary.md").write_text("\n".join(lines), encoding="utf-8")
    print("\n".join(lines[:34]))

    # Also report long-only per-task for diagnosis.
    diag = {}
    for task in ["FQ", "TQ", "CMQ", "MQ"]:
        recs = [r for r in sets[1]["records"] if r["task_type"] == task]
        if recs:
            diag[task] = {"n": len(recs), "baseline": lr.aggregate([r["baseline"] for r in recs]),
                          "ltr": lr.aggregate([r["ltr"] for r in recs])}
    (OUT / "long_by_task.json").write_text(json.dumps(diag, ensure_ascii=False, indent=2), encoding="utf-8")
    print("saved", OUT)


if __name__ == "__main__":
    main()
