# -*- coding: utf-8 -*-
"""Paired bootstrap for PRF + page-fusion vs lexical baseline.

Run:
    $env:PYTHONPATH="backend;."
    backend/.venv/Scripts/python.exe eval\analyze_prf_ci.py
"""
from __future__ import annotations

import json
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT))

from eval.ceqa import metrics, prf, retrieval, systems  # noqa: E402

OUT = ROOT / "eval" / "results" / "prf_ci"


def read_jsonl(path: Path) -> list[dict]:
    return [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines() if x.strip()]


def score(pred: list[dict], gold: list[dict]) -> dict:
    return {
        "hit8": 1.0 if any(
            metrics.interval_iou(p, g) >= 0.3 or (p.get("page") is not None and p.get("page") == g.get("page"))
            for p in pred for g in gold) else 0.0,
        "ecr": metrics.ecr(pred, gold) or 0.0,
        "tiou": metrics.best_tiou(pred, gold),
        "pageacc": 1.0 if metrics.page_acc_at1(pred, gold) else 0.0,
    }


def boot_delta(base: list[float], new: list[float], n: int = 2000, seed: int = 42):
    rng = random.Random(seed)
    deltas = []
    for _ in range(n):
        idx = [rng.randrange(len(base)) for _ in range(len(base))]
        deltas.append(sum(new[i] - base[i] for i in idx) / len(idx))
    deltas.sort()
    return (sum(new) / len(new) - sum(base) / len(base),
            deltas[int(0.025 * n)], deltas[int(0.975 * n) - 1])


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    v06 = read_jsonl(ROOT / "data" / "ceqa" / "ceqa_v0_6.jsonl")
    long_rows = read_jsonl(ROOT / "data" / "ceqa" / "long" / "ceqa_long.jsonl")
    resolvers = {
        "v06": systems.AssetResolver(ROOT),
        "long": systems.AssetResolver(ROOT,
            transcripts_dirs=[ROOT / "data" / "ceqa" / "long" / "transcripts"],
            scenes_path=ROOT / "data" / "ceqa" / "long_full" / "scenes_full_union.json"),
    }
    indexes = {}
    for r in v06:
        if r["clip"] not in indexes:
            indexes[r["clip"]] = retrieval.HybridIndex(resolvers["v06"].resolve_clip(r["clip"]),
                embedder=retrieval.EmbeddingClient(), top_k=50, neighbor=0)
    indexes["long_course"] = retrieval.HybridIndex(resolvers["long"].resolve_clip("long_course"),
        embedder=retrieval.EmbeddingClient(), top_k=50, neighbor=0)

    report = {}
    for name, rows in [("v06", v06), ("long", long_rows)]:
        test = [r for r in rows if r.get("split") == "test" and r.get("answerable") and r.get("evidence")]
        base_rows, new_rows = {}, {}
        for r in test:
            idx = indexes[r["clip"]]
            b = score(prf.prf_search(idx, r["question"], top_k=8, alpha=1.0, fuse_page=False), r["evidence"])
            n = score(prf.prf_search(idx, r["question"], top_k=8, alpha=0.8, fuse_page=True), r["evidence"])
            for k in b:
                base_rows.setdefault(k, []).append(b[k])
                new_rows.setdefault(k, []).append(n[k])
        report[name] = {"n": len(test), "metrics": {}}
        for k in ["hit8", "ecr", "tiou", "pageacc"]:
            delta, lo, hi = boot_delta(base_rows[k], new_rows[k])
            report[name]["metrics"][k] = {"baseline": round(sum(base_rows[k]) / len(base_rows[k]), 4),
                                           "prf_fuse": round(sum(new_rows[k]) / len(new_rows[k]), 4),
                                           "delta": round(delta, 4), "ci95": [round(lo, 4), round(hi, 4)]}
    (OUT / "paired_bootstrap.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    lines = ["# PRF + page fusion vs lexical baseline (paired bootstrap, 2000 resamples)", ""]
    for name, body in report.items():
        lines += [f"## {name} test (n={body['n']})", "",
                  "| metric | baseline | PRF+page fusion | delta | 95% CI |",
                  "|---|---:|---:|---:|---:|"]
        for k, m in body["metrics"].items():
            lines.append(f"| {k} | {m['baseline']:.3f} | {m['prf_fuse']:.3f} | {m['delta']:+.3f} | [{m['ci95'][0]:+.3f}, {m['ci95'][1]:+.3f}] |")
        lines.append("")
    lines += ["Caveat: v0.6 test n=131, long test n=55; CIs are wide; do not overinterpret.",
              "Page fusion attaches an OCR page to ASR evidence; it is not a learned component.",
              ""]
    (OUT / "summary.md").write_text("\n".join(lines), encoding="utf-8")
    print("\n".join(lines))
    print("saved", OUT)


if __name__ == "__main__":
    main()
