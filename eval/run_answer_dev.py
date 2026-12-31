"""离线重算答案抽取（answer_v2）并做前后对比。

不重跑检索：直接读已有 results.jsonl 里的 pred_evidence（含 text/page_text/score），
只替换 pred_answer，再用 metrics.py 的同一判分逻辑重新打分。

用法：
  $env:PYTHONPATH="backend;."
  backend\\.venv\\Scripts\\python.exe eval\\run_answer_dev.py
  backend\\.venv\\Scripts\\python.exe eval\\run_answer_dev.py --results eval/results/final_long/results.jsonl --out eval/results/answer_v2_long
"""

from __future__ import annotations

import argparse
import itertools
import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / "backend"))

from eval.ceqa import answer_v2, metrics, stats  # noqa: E402

CLIP_TRANSCRIPTS = {
    "v06": REPO / "data/ceqa/transcripts",
    "long": REPO / "data/ceqa/long/transcripts",
}


def load_jsonl(path: Path) -> list[dict]:
    return [json.loads(l) for l in path.read_text(encoding="utf-8").splitlines() if l.strip()]


# ---------------------------------------------------------------------------
# 判分口径：repo（仓库原口径） vs capped（补长度约束）
# 具体定义统一放在 eval/ceqa/judge_fair.py，这里只做别名，避免两处实现漂移。
# ---------------------------------------------------------------------------
from eval.ceqa.judge_fair import answer_match_capped, task_correct_capped  # noqa: E402



def load_segments(path: Path) -> list[dict]:
    raw = json.loads(path.read_text(encoding="utf-8-sig"))
    if isinstance(raw, dict):
        for k in ("segments", "cues", "data"):
            if isinstance(raw.get(k), list):
                raw = raw[k]
                break
    out = []
    for s in raw if isinstance(raw, list) else []:
        if not isinstance(s, dict):
            continue
        text = s.get("text") or s.get("content") or ""
        if text:
            out.append({"text": str(text)})
    return out


def load_scenes(path: Path) -> list[dict]:
    raw = json.loads(path.read_text(encoding="utf-8-sig"))
    if isinstance(raw, dict):
        raw = raw.get("slides") or []
    out = []
    for s in raw if isinstance(raw, list) else []:
        if isinstance(s, dict):
            blob = " ".join(
                [str(s.get("title") or ""), str(s.get("summary") or "")]
                + [str(b) for b in (s.get("bullets") or [])]
                + [str(s.get("ocr_text") or "")]
            )
            if blob.strip():
                out.append({"text": blob})
    return out


def build_idf(kind: str):
    docs: list[str] = []
    tr_dir = CLIP_TRANSCRIPTS[kind]
    if tr_dir.exists():
        for p in sorted(tr_dir.glob("*.json")):
            docs.extend(s["text"] for s in load_segments(p))
    scenes = REPO / ("data/ceqa/scenes.json" if kind == "v06" else "data/ceqa/long_full/scenes_full_union.json")
    if scenes.exists():
        docs.extend(s["text"] for s in load_scenes(scenes))
    return answer_v2.IdfCorpus(docs), len(docs)


def rerun(rows: list[dict], idf, cfg: dict) -> list[dict]:
    out = []
    for r in rows:
        ev = r.get("pred_evidence") or []
        res = answer_v2.extract_answer(
            r.get("question") or "",
            r.get("task_type") or "",
            ev,
            idf,
            cfg=cfg,
        )
        nr = dict(r)
        nr["pred_answer_baseline"] = r.get("pred_answer")
        nr["pred_answer"] = res["answer"]
        nr["answer_v2_meta"] = {
            "kind": res["kind"],
            "source_idx": res["source_idx"],
            "score": round(float(res["score"]), 4),
            "n_candidates": res["n_candidates"],
        }
        # 用仓库同一判分逻辑重算
        am = metrics.answer_match(res["answer"], r.get("gold_answer"), f1_threshold=0.6)
        tiou = metrics.best_tiou(ev, r.get("gold_evidence")) >= 0.3
        nr["answer_match"] = bool(am)
        nr["char_f1"] = metrics.char_f1(res["answer"], r.get("gold_answer"))
        nr["correct"] = metrics.task_correct(
            answerable=bool(r.get("answerable", True)),
            task_type=r.get("task_type") or "",
            answer_match_value=bool(am),
            tiou_hit_value=bool(tiou),
            abstained=bool(r.get("abstained")),
        )
        out.append(nr)
    return out


def _judges(r: dict) -> dict:
    """同一条记录在两种口径下的判定结果。"""
    gold = r.get("gold_answer")
    before = r.get("pred_answer_baseline")
    after = r.get("pred_answer")
    tiou = metrics.best_tiou(r.get("pred_evidence"), r.get("gold_evidence")) >= 0.3
    ans = bool(r.get("answerable", True))
    tt = r.get("task_type") or ""
    ab = bool(r.get("abstained"))

    am_repo_b = metrics.answer_match(before, gold)
    am_repo_a = metrics.answer_match(after, gold)
    am_cap_b = answer_match_capped(before, gold)
    am_cap_a = answer_match_capped(after, gold)
    return {
        "repo_ans_before": am_repo_b,
        "repo_ans_after": am_repo_a,
        "cap_ans_before": am_cap_b,
        "cap_ans_after": am_cap_a,
        "repo_task_before": metrics.task_correct(
            answerable=ans, task_type=tt, answer_match_value=am_repo_b,
            tiou_hit_value=tiou, abstained=ab),
        "repo_task_after": metrics.task_correct(
            answerable=ans, task_type=tt, answer_match_value=am_repo_a,
            tiou_hit_value=tiou, abstained=ab),
        "cap_task_before": task_correct_capped(
            answerable=ans, task_type=tt, answer_match_value=am_cap_b,
            tiou_hit_value=tiou, abstained=ab),
        "cap_task_after": task_correct_capped(
            answerable=ans, task_type=tt, answer_match_value=am_cap_a,
            tiou_hit_value=tiou, abstained=ab),
        "cap_task_notq_before": task_correct_capped(
            answerable=ans, task_type=tt, answer_match_value=am_cap_b,
            tiou_hit_value=tiou, abstained=ab, tq_allow_tiou=False),
        "cap_task_notq_after": task_correct_capped(
            answerable=ans, task_type=tt, answer_match_value=am_cap_a,
            tiou_hit_value=tiou, abstained=ab, tq_allow_tiou=False),
    }


JUDGE_KEYS = [
    "repo_ans", "cap_ans", "repo_task", "cap_task", "cap_task_notq",
]


def summarize(rows: list[dict], split: str) -> dict:
    sub = [r for r in rows if r["split"] == split]
    if not sub:
        return {}
    n = len(sub)
    agg: dict[str, dict] = {}
    per_type: dict[str, dict] = {}
    for r in sub:
        j = _judges(r)
        t = r.get("task_type") or "?"
        pt = per_type.setdefault(t, {"n": 0})
        pt["n"] += 1
        for k in JUDGE_KEYS:
            b = int(bool(j[f"{k}_before"]))
            a = int(bool(j[f"{k}_after"]))
            slot = agg.setdefault(k, {"before": 0, "after": 0})
            slot["before"] += b
            slot["after"] += a
            ps = pt.setdefault(k, {"before": 0, "after": 0})
            ps["before"] += b
            ps["after"] += a
    f1_before = sum(metrics.char_f1(r.get("pred_answer_baseline"), r.get("gold_answer")) for r in sub) / n
    f1_after = sum(float(r.get("char_f1") or 0.0) for r in sub) / n
    len_before = sorted(len(r.get("pred_answer_baseline") or "") for r in sub)
    len_after = sorted(len(r.get("pred_answer") or "") for r in sub)
    out = {
        "split": split,
        "n": n,
        "char_f1_before": f1_before,
        "char_f1_after": f1_after,
        "pred_len_median_before": len_before[len(len_before) // 2],
        "pred_len_median_after": len_after[len(len_after) // 2],
        "per_type": per_type,
        "paired": {},
        "_sub": sub,
    }
    for k in JUDGE_KEYS:
        out[f"{k}_before"] = agg[k]["before"] / n
        out[f"{k}_after"] = agg[k]["after"] / n
        a = [float(_judges(r)[f"{k}_after"]) for r in sub]
        b = [float(_judges(r)[f"{k}_before"]) for r in sub]
        d = stats.paired_bootstrap_diff(a, b, n_resamples=2000, seed=42)
        gained = sum(1 for x, y in zip(a, b) if x > y)
        lost = sum(1 for x, y in zip(a, b) if x < y)
        out["paired"][k] = {
            "delta": d["value"],
            "ci_low": d["ci_low"],
            "ci_high": d["ci_high"],
            "n_pairs": d.get("n_pairs"),
            "mcnemar_p": stats.mcnemar_exact(gained, lost),
            "gained": gained,
            "lost": lost,
        }
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--results", default=str(REPO / "eval/results/final_v06/results.jsonl"))
    ap.add_argument("--out", default=str(REPO / "eval/results/answer_v2"))
    ap.add_argument("--system", default="b5_prf")
    ap.add_argument("--kind", default="v06", choices=["v06", "long"])
    ap.add_argument("--tune", action="store_true", help="在 dev 上做小网格搜索")
    args = ap.parse_args(argv)

    rows_all = load_jsonl(Path(args.results))
    rows = [r for r in rows_all if r.get("system") == args.system]
    if not rows:
        print(f"[error] 没有找到 system={args.system} 的记录")
        return 2
    idf, n_docs = build_idf(args.kind)
    print(f"[info] system={args.system} rows={len(rows)} idf_docs={n_docs}")

    best_cfg = {}
    if args.tune:
        grid = {
            "top_n": [3, 4, 6],
            "target_len": [8, 10, 14],
            "w_len": [0.25, 0.45, 0.8],
            "w_prior": [0.15, 0.35],
        }
        dev = [r for r in rows if r["split"] == "dev"]
        best = (-1.0, None)
        keys = list(grid)
        for combo in itertools.product(*(grid[k] for k in keys)):
            cfg = dict(zip(keys, combo))
            cur = rerun(dev, idf, cfg)
            acc = sum(1 for r in cur if r.get("answer_match")) / max(1, len(cur))
            if acc > best[0]:
                best = (acc, cfg)
        best_cfg = best[1] or {}
        print(f"[tune] dev best strict-acc={best[0]:.4f} cfg={best_cfg}")

    scored = rerun(rows, idf, best_cfg)
    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "records.jsonl").write_text(
        "\n".join(json.dumps(r, ensure_ascii=False) for r in scored) + "\n", encoding="utf-8"
    )

    report = {"system": args.system, "kind": args.kind, "cfg": best_cfg, "splits": {}}
    for split in ("dev", "test"):
        s = summarize(scored, split)
        if not s:
            continue
        s.pop("_sub", None)
        report["splits"][split] = s

    (out_dir / "metrics.json").write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")

    labels = {
        "repo_ans": "仓库口径 · 仅答案匹配",
        "cap_ans": "修正口径 · 仅答案匹配（带长度约束）",
        "repo_task": "仓库口径 · task_correct",
        "cap_task": "修正口径 · task_correct",
        "cap_task_notq": "修正口径 · task_correct（TQ 不算 tIoU 兜底）",
    }
    lines = [f"# answer_v2 离线重算（system={args.system}, kind={args.kind}）", ""]
    lines.append(f"cfg = `{json.dumps(best_cfg, ensure_ascii=False)}`；IDF 语料文档数 = {n_docs}")
    lines.append("")
    lines.append("> 说明：`仓库口径` 直接用 `eval/ceqa/metrics.py` 的 `answer_match` / `task_correct`；")
    lines.append("> `修正口径` 额外要求\"包含\"型命中不能靠堆长度获得（预测长度 ≤ max(2×gold, gold+8)）。")
    lines.append("> 两套都报，因为改动判分本身就是一个结论，不能只挑对自己有利的一套。")
    lines.append("")
    for split, s in report["splits"].items():
        lines.append(f"## {split}（n={s['n']}）")
        lines.append("")
        lines.append(
            f"预测答案长度中位数：{s['pred_len_median_before']} → {s['pred_len_median_after']} 字符；"
            f"charF1 均值：{s['char_f1_before']:.3f} → {s['char_f1_after']:.3f}"
        )
        lines.append("")
        lines.append("| 判分口径 | 改动前 | 改动后 | Δ | 95%CI | 变对/变错 | McNemar p |")
        lines.append("|---|---:|---:|---:|---|---:|---:|")
        for k in JUDGE_KEYS:
            p = s["paired"][k]
            lines.append(
                f"| {labels[k]} | {s[f'{k}_before']:.3f} | {s[f'{k}_after']:.3f} "
                f"| {p['delta']:+.3f} | [{p['ci_low']:+.3f}, {p['ci_high']:+.3f}] "
                f"| {p['gained']}/{p['lost']} | {p['mcnemar_p']:.4g} |"
            )
        lines.append("")
        lines.append("逐题型（修正口径·仅答案匹配，前 → 后）：")
        lines.append("")
        lines.append("| 题型 | n | 前 | 后 |")
        lines.append("|---|---:|---:|---:|")
        for t, d in sorted(s["per_type"].items()):
            lines.append(f"| {t} | {d['n']} | {d['cap_ans']['before']} | {d['cap_ans']['after']} |")
        lines.append("")
    (out_dir / "summary.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
