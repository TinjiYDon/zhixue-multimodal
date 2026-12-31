# -*- coding: utf-8 -*-
"""Evaluate PRF retrieval (cached embeddings) with/without page fusion.

Run:
    $env:PYTHONPATH="backend;."
    backend/.venv/Scripts/python.exe eval\run_prf.py

Baseline: alpha=1.0 is lexical-only. PRF: alpha=0.8 blends 20% cached-vector cosine
(pseudo-relevance feedback). Page fusion attaches one overlapping OCR page to each
ASR evidence; it improves ECR/PageAcc but does not change tIoU.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT))

from eval.ceqa import metrics, prf, retrieval, systems  # noqa: E402

OUT = ROOT / "eval" / "results" / "prf_v1"


def read_jsonl(path: Path) -> list[dict]:
    return [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines() if x.strip()]


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    v06 = read_jsonl(ROOT / "data" / "ceqa" / "ceqa_v0_6.jsonl")
    long_rows = read_jsonl(ROOT / "data" / "ceqa" / "long" / "ceqa_long.jsonl")
    resolvers = {
        "v06": systems.AssetResolver(ROOT),
        "long": systems.AssetResolver(
            ROOT,
            transcripts_dirs=[ROOT / "data" / "ceqa" / "long" / "transcripts"],
            scenes_path=ROOT / "data" / "ceqa" / "long_full" / "scenes_full_union.json",
        ),
    }
    indexes = {}
    for r in v06:
        if r["clip"] not in indexes:
            indexes[r["clip"]] = retrieval.HybridIndex(
                resolvers["v06"].resolve_clip(r["clip"]), embedder=retrieval.EmbeddingClient(), top_k=50, neighbor=0)
    indexes["long_course"] = retrieval.HybridIndex(
        resolvers["long"].resolve_clip("long_course"), embedder=retrieval.EmbeddingClient(), top_k=50, neighbor=0)

    def evaluate(rows: list[dict], split: str, alpha: float, fuse_page: bool) -> dict:
        vals = {"hit8": [], "ecr": [], "tiou": [], "pageacc": []}
        for r in rows:
            if r.get("split") != split or not r.get("answerable", True) or not r.get("evidence"):
                continue
            pred = prf.prf_search(indexes[r["clip"]], r["question"], top_k=8, alpha=alpha, fuse_page=fuse_page)
            gold = r["evidence"]
            vals["hit8"].append(1.0 if any(
                metrics.interval_iou(p, g) >= 0.3 or (p.get("page") is not None and p.get("page") == g.get("page"))
                for p in pred for g in gold) else 0.0)
            vals["ecr"].append(metrics.ecr(pred, gold) or 0.0)
            vals["tiou"].append(metrics.best_tiou(pred, gold))
            vals["pageacc"].append(1.0 if metrics.page_acc_at1(pred, gold) else 0.0)
        return {k: round(sum(v) / len(v), 4) if v else None for k, v in vals.items()} | {"n": len(vals["hit8"])}

    results = {}
    for name, rows in [("v06", v06), ("long", long_rows)]:
        for split in ["dev", "test"]:
            for alpha in [1.0, 0.8]:
                for fuse in [False, True]:
                    key = f"{name}_{split}_a{alpha}_fuse{int(fuse)}"
                    results[key] = evaluate(rows, split, alpha, fuse)

    payload = {"method": "pseudo-relevance feedback on cached text-embedding-v3 node vectors",
               "alpha": "score = alpha*lex + (1-alpha)*cos(seed_vector, node_vector)",
               "page_fusion": "attach overlapping OCR page to ASR evidence when fuse_page=True",
               "results": results,
               "cache_vectors": {clip: len(prf.load_cached_vectors(idx)) for clip, idx in indexes.items()}}
    (OUT / "metrics.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    lines = ["# PRF retrieval + page fusion (cached embeddings, no API at eval time)", "",
             "Formula: `score = alpha*lex + (1-alpha)*cos(seed_vector, node_vector)`; seed = average of top-3 lexical ASR nodes.", ""]
    for name, label in [("v06", "CEQA v0.6"), ("long", "64.95-min long course")]:
        lines += [f"## {label}", "",
                  "| split | alpha | fuse page | n | Hit@8 | ECR | tIoU | PageAcc@1 |",
                  "|---|---:|---|---:|---:|---:|---:|---:|"]
        for split in ["dev", "test"]:
            for alpha in [1.0, 0.8]:
                for fuse in [False, True]:
                    m = results[f"{name}_{split}_a{alpha}_fuse{int(fuse)}"]
                    lines.append(f"| {split} | {alpha:.1f} | {fuse} | {m['n']} | {m['hit8']:.3f} | {m['ecr']:.3f} | {m['tiou']:.3f} | {m['pageacc']:.3f} |")
        lines.append("")
    lines += ["## Caveat", "",
              "- Cached vectors are from `text-embedding-v3`; this is PRF query expansion, not a new model.",
              "- If cache is absent, falls back to lexical search.",
              "- Long course PageAcc@1 is only 9.1% (union page IDs); page fusion is not enough there.",
              "- Read this as a retrieval diagnostic, not a state-of-the-art claim.",
              ""]
    (OUT / "summary.md").write_text("\n".join(lines), encoding="utf-8")
    print("\n".join(lines))
    print("saved", OUT)


if __name__ == "__main__":
    main()
