# -*- coding: utf-8 -*-
"""Domain-specific learned rerankers (v0.6 short/5-min vs 64.95-min long course).

Why: the combined model overfits v0.6 page features and collapses on the long course.
This experiment trains/evaluates separate models per domain, and reports both honestly.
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
from eval.ceqa import retrieval, systems  # noqa: E402

OUT = ROOT / "eval" / "results" / "ltr_domain_v1"


def read_jsonl(path: Path) -> list[dict]:
    return [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines() if x.strip()]


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    v06 = read_jsonl(ROOT / "data" / "ceqa" / "ceqa_v0_6.jsonl")
    long_rows = read_jsonl(ROOT / "data" / "ceqa" / "long" / "ceqa_long.jsonl")
    res_v06 = systems.AssetResolver(ROOT)
    res_long = systems.AssetResolver(
        ROOT,
        transcripts_dirs=[ROOT / "data" / "ceqa" / "long" / "transcripts"],
        scenes_path=ROOT / "data" / "ceqa" / "long_full" / "scenes_full_union.json",
    )
    idx: dict[str, Any] = {}
    for r in v06:
        if r["clip"] not in idx:
            idx[r["clip"]] = retrieval.HybridIndex(res_v06.resolve_clip(r["clip"]),
                                                   embedder=retrieval.EmbeddingClient(), top_k=50, neighbor=0)
    idx["long_course"] = retrieval.HybridIndex(res_long.resolve_clip("long_course"),
                                               embedder=retrieval.EmbeddingClient(), top_k=50, neighbor=0)

    def prep(rows: list[dict], max_asr: int) -> list[dict]:
        out = []
        for r in rows:
            gold = r.get("evidence") or []
            if not r.get("answerable", True) or not gold:
                continue
            pool = lr.candidate_pool(idx[r["clip"]], r["question"], max_asr=max_asr)
            out.append({
                "id": r["id"], "clip": r["clip"], "task_type": r.get("task_type"),
                "question": r["question"], "gold": gold, "pool": pool,
                "X": np.asarray([c.features for c in pool], dtype=float),
                "y": np.asarray([1 if lr._match(c.ev, gold) else 0 for c in pool], dtype=float),
                "baseline": idx[r["clip"]].search(r["question"], top_k=8),
            })
        return out

    v06_dev = prep([r for r in v06 if r.get("split") == "dev"], 200)
    v06_test = prep([r for r in v06 if r.get("split") == "test"], 200)
    long_dev = prep([r for r in long_rows if r.get("split") == "dev"], 350)
    long_test = prep([r for r in long_rows if r.get("split") == "test"], 350)

    def train(rows: list[dict], name: str) -> lr.PairwiseRanker:
        X = np.vstack([q["X"] for q in rows])
        y = np.concatenate([q["y"] for q in rows])
        groups = []
        for g, q in enumerate(rows):
            groups.extend([g] * len(q["y"]))
        m = lr.PairwiseRanker(lr=0.02, epochs=300, l2=0.05, neg_per_pos=8, seed=42, freeze_base=True)
        m.fit(X, y, groups)
        m.save(OUT / f"model_{name}.json")
        return m

    model_v06 = train(v06_dev, "v06")
    model_long = train(long_dev, "long")

    def eval_set(rows: list[dict], model: lr.PairwiseRanker) -> dict:
        recs = []
        for q in rows:
            pred_ltr = lr.select_topk(q["pool"], model.score(q["X"]), k=8)
            pred_pool = lr.select_topk(q["pool"], np.asarray([c.fused for c in q["pool"]]), k=8)
            recs.append({"id": q["id"], "task_type": q["task_type"],
                         "baseline": lr.retrieval_metrics(q["baseline"], q["gold"]),
                         "pool_fixed": lr.retrieval_metrics(pred_pool, q["gold"]),
                         "ltr": lr.retrieval_metrics(pred_ltr, q["gold"])})
        return {"n": len(recs),
                "pool_recall": round(sum(1 for q in rows if q["y"].sum() > 0) / max(1, len(rows)), 4),
                "baseline": lr.aggregate([r["baseline"] for r in recs]),
                "pool_fixed": lr.aggregate([r["pool_fixed"] for r in recs]),
                "ltr": lr.aggregate([r["ltr"] for r in recs]),
                "records": recs}

    sets = [("v06_test", eval_set(v06_test, model_v06)),
            ("long_test", eval_set(long_test, model_long))]
    payload = {"train": {"v06_dev": len(v06_dev), "long_dev": len(long_dev)},
               "test": {name: {k: v for k, v in s.items() if k != "records"} for name, s in sets}}
    (OUT / "metrics.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    (OUT / "records.json").write_text(json.dumps({name: s["records"] for name, s in sets}, ensure_ascii=False, indent=2), encoding="utf-8")
    lines = ["# Domain-specific learned reranker", "",
             f"- v0.6 dev {len(v06_dev)} / test {len(v06_test)}; long dev {len(long_dev)} / test {len(long_test)}",
             "- separate models per domain; trained on dev only; test untouched", ""]
    for name, s in sets:
        lines += [f"## {name} (n={s['n']}, pool recall={s['pool_recall']:.3f})", "",
                  "| system | Hit@8 | ECR | tIoU@0.3 | PageAcc@1 | MRR |",
                  "|---|---:|---:|---:|---:|---:|"]
        for key, label in [("baseline", "fixed search top-8"), ("pool_fixed", "pool + fused top-8"), ("ltr", "learned reranker")]:
            m = s[key]
            lines.append(f"| {label} | {m['hit8']:.3f} | {m['ecr']:.3f} | {m['tiou_hit']:.3f} | {m['pageacc']:.3f} | {m['mrr']:.3f} |")
        lines.append("")
    lines += ["## Weights (v0.6)", "", "| feature | weight |", "|---|---:|"]
    for n, w in zip(lr.FEATURE_NAMES, model_v06.w):
        lines.append(f"| {n} | {w:+.4f} |")
    lines += ["", "## Weights (long)", "", "| feature | weight |", "|---|---:|"]
    for n, w in zip(lr.FEATURE_NAMES, model_long.w):
        lines.append(f"| {n} | {w:+.4f} |")
    (OUT / "summary.md").write_text("\n".join(lines), encoding="utf-8")
    print("\n".join(lines[:24]))
    print("saved", OUT)


if __name__ == "__main__":
    main()
