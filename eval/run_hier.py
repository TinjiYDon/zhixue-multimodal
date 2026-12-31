# -*- coding: utf-8 -*-
"""Evaluate lecture-routed hierarchical retrieval on the 64.95-min long course."""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT))

from eval.ceqa import hierarchical, metrics, prf, retrieval, systems  # noqa: E402

OUT = ROOT / "eval" / "results" / "hier_v1"


def read_jsonl(path: Path) -> list[dict]:
    return [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines() if x.strip()]


def eval_pred(pred: list[dict], gold: list[dict]) -> dict:
    return {
        "hit8": 1.0 if any(metrics.interval_iou(p, g) >= 0.3 or
                           (p.get("page") is not None and p.get("page") == g.get("page"))
                           for p in pred for g in gold) else 0.0,
        "ecr": metrics.ecr(pred, gold) or 0.0,
        "tiou": metrics.best_tiou(pred, gold),
        "pageacc": 1.0 if metrics.page_acc_at1(pred, gold) else 0.0,
    }


def agg(rows: list[dict]) -> dict:
    keys = ["hit8", "ecr", "tiou", "pageacc"]
    return {k: round(sum(float(r[k]) for r in rows) / len(rows), 4) for k in keys}


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    rows = read_jsonl(ROOT / "data" / "ceqa" / "long" / "ceqa_long.jsonl")
    meta = json.loads((ROOT / "data" / "ceqa" / "long" / "transcripts" / "long_course.json").read_text(encoding="utf-8"))
    spans = hierarchical.spans_from_metadata(meta["lectures"])
    resolver = systems.AssetResolver(
        ROOT,
        transcripts_dirs=[ROOT / "data" / "ceqa" / "long" / "transcripts"],
        scenes_path=ROOT / "data" / "ceqa" / "long_full" / "scenes_full_union.json",
    )
    index = retrieval.HybridIndex(resolver.resolve_clip("long_course"),
                                  embedder=retrieval.EmbeddingClient(), top_k=50, neighbor=0)
    test = [r for r in rows if r.get("split") == "test" and r.get("answerable") and r.get("evidence")]
    dev = [r for r in rows if r.get("split") == "dev" and r.get("answerable") and r.get("evidence")]

    def evaluate(data: list[dict], top_n: int | None):
        out = []
        t0 = time.perf_counter()
        for r in data:
            if top_n is None:
                pred = prf.prf_search(index, r["question"], top_k=8, alpha=0.8, fuse_page=True)
                route = None
            else:
                pred, meta2 = hierarchical.hierarchical_search(index, r["question"], spans, top_k=8, alpha=0.8, top_n=top_n)
                route = meta2
            m = eval_pred(pred, r["evidence"])
            m["id"] = r["id"]
            m["route"] = route
            out.append(m)
        latency = (time.perf_counter() - t0) / max(1, len(data)) * 1000
        return agg(out), out, latency

    result = {}
    for split, data in [("dev", dev), ("test", test)]:
        for label, top_n in [("full", None), ("route_top1", 1), ("route_top2", 2)]:
            m, recs, latency = evaluate(data, top_n)
            result[f"{split}_{label}"] = {"metrics": m, "latency_ms": round(latency, 2), "records": recs}
    route1 = hierarchical.route_accuracy(index, test, spans, top_n=1)
    route2 = hierarchical.route_accuracy(index, test, spans, top_n=2)

    payload = {
        "data": "data/ceqa/long/ceqa_long.jsonl",
        "spans": [sp.__dict__ for sp in spans],
        "route_accuracy_test": {"top1": route1["acc"], "top2": route2["acc"], "n": route1["n"]},
        "results": {k: {kk: vv for kk, vv in v.items() if kk != "records"} for k, v in result.items()},
    }
    (OUT / "metrics.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    (OUT / "records.json").write_text(json.dumps({k: v["records"] for k, v in result.items()}, ensure_ascii=False, indent=2), encoding="utf-8")
    lines = ["# Lecture-routed hierarchical retrieval (long course)", "",
             f"- route accuracy (test): top1={route1['acc']:.3f}, top2={route2['acc']:.3f}, n={route1['n']}",
             "- baseline: full-course PRF + page fusion; routed: lecture top-n -> PRF + page fusion", ""]
    for split in ["dev", "test"]:
        lines += [f"## {split}", "", "| method | Hit@8 | ECR | tIoU@0.3 | PageAcc@1 | latency ms/query |",
                  "|---|---:|---:|---:|---:|---:|"]
        for label in ["full", "route_top1", "route_top2"]:
            m = result[f"{split}_{label}"]
            mm = m["metrics"]
            lines.append(f"| {label} | {mm['hit8']:.3f} | {mm['ecr']:.3f} | {mm['tiou']:.3f} | {mm['pageacc']:.3f} | {m['latency_ms']:.1f} |")
        lines.append("")
    lines += ["## Notes", "",
              "- Routing is lexical/fused, no API and no training.",
              "- Page IDs use `scenes_full_union.json` (old 7–29 + full 100–257).",
              "- Full-course PRF is a strong baseline; routed retrieval must beat it, not just look better than B4.",
              ""]
    (OUT / "summary.md").write_text("\n".join(lines), encoding="utf-8")
    print("\n".join(lines))
    print("saved", OUT)


if __name__ == "__main__":
    main()
