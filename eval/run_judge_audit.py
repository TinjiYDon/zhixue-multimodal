"""判分口径对照：同一批题、两个系统、两套判分，输出直接可引用的表。

用途：
1. 证明"旧口径会奖励长答案倾倒"；
2. 给出 `b5_prf_ans`（抽取式短答案）相对 `b5_prf` 的净增益；
3. 把 TQ 的 tIoU 兜底拆出来，暴露"时间题正确率其实是检索指标"。

用法：
  $env:PYTHONPATH="backend;."
  backend\\.venv\\Scripts\\python.exe eval\\run_judge_audit.py `
    --results eval\\results\\ans_e2e_v06\\results.jsonl --base b5_prf --new b5_prf_ans `
    --out eval\\results\\judge_audit_v06
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / "backend"))

from eval.ceqa import judge_fair, metrics, stats  # noqa: E402


def load(path: Path) -> list[dict]:
    return [json.loads(l) for l in path.read_text(encoding="utf-8").splitlines() if l.strip()]


def pct(x: float) -> str:
    return f"{100 * x:.1f}%"


MODES = [
    ("repo_ans", "旧口径 · 仅答案匹配", "repo", True, False),
    ("cap_ans", "修正口径 · 仅答案匹配", "capped", True, False),
    ("repo_task", "旧口径 · task_correct", "repo", False, True),
    ("cap_task", "修正口径 · task_correct", "capped", False, True),
    ("cap_task_notq", "修正口径 · task_correct（TQ 不用 tIoU 兜底）", "capped", False, False),
]


def verdict(rec: dict, judge: str, ans_only: bool, tq_allow_tiou: bool) -> bool:
    if ans_only:
        return judge_fair.judge_answer(rec.get("pred_answer"), rec.get("gold_answer"), mode=judge)
    return judge_fair.judge_task(rec, mode=judge, tq_allow_tiou=tq_allow_tiou)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--results", required=True)
    ap.add_argument("--base", default="b5_prf")
    ap.add_argument("--new", default="b5_prf_ans")
    ap.add_argument("--split", default="test")
    ap.add_argument("--out", default=str(REPO / "eval/results/judge_audit"))
    args = ap.parse_args(argv)

    rows = load(Path(args.results))
    base = {r["item_id"]: r for r in rows if r.get("system") == args.base and r.get("split") == args.split}
    new = {r["item_id"]: r for r in rows if r.get("system") == args.new and r.get("split") == args.split}
    ids = sorted(set(base) & set(new))
    if not ids:
        print(f"[error] no overlapping items for {args.base} vs {args.new}")
        return 2

    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    lines = [f"# 判分口径对照（{args.base} vs {args.new}，split={args.split}，n={len(ids)}）", ""]
    lines.append("> 同一批题、同一份检索证据，只换答案生成与判分口径。")
    lines.append("> `修正口径` 见 `eval/ceqa/judge_fair.py`：禁止靠堆长度获得\"包含\"型命中。")
    lines.append("")
    lines.append("| 口径 | " + args.base + " | " + args.new + " | Δ | 95%CI | 变对/变错 | McNemar p |")
    lines.append("|---|---:|---:|---:|---|---:|---:|")

    table: dict[str, dict] = {}
    for key, label, judge, ans_only, tq in MODES:
        a_old = [float(verdict(base[i], judge, ans_only, tq)) for i in ids]
        a_new = [float(verdict(new[i], judge, ans_only, tq)) for i in ids]
        d = stats.paired_bootstrap_diff(a_new, a_old, n_resamples=2000, seed=42)
        gained = sum(1 for x, y in zip(a_new, a_old) if x > y)
        lost = sum(1 for x, y in zip(a_new, a_old) if x < y)
        p = stats.mcnemar_exact(gained, lost)
        table[key] = {
            "label": label,
            "base": sum(a_old) / len(ids),
            "new": sum(a_new) / len(ids),
            "delta": d["value"],
            "ci_low": d["ci_low"],
            "ci_high": d["ci_high"],
            "gained": gained,
            "lost": lost,
            "mcnemar_p": p,
        }
        lines.append(
            f"| {label} | {pct(table[key]['base'])} | {pct(table[key]['new'])} | {table[key]['delta']:+.3f} "
            f"| [{table[key]['ci_low']:+.3f}, {table[key]['ci_high']:+.3f}] | {gained}/{lost} "
            f"| {'NA' if p is None else f'{p:.4g}'} |"
        )

    # 答案长度与字符 F1
    lb = [len(base[i].get("pred_answer") or "") for i in ids]
    ln = [len(new[i].get("pred_answer") or "") for i in ids]
    f1b = sum(metrics.char_f1(base[i].get("pred_answer"), base[i].get("gold_answer")) for i in ids) / len(ids)
    f1n = sum(metrics.char_f1(new[i].get("pred_answer"), new[i].get("gold_answer")) for i in ids) / len(ids)
    lines.append("")
    lines.append(
        f"答案长度中位数：{sorted(lb)[len(lb) // 2]} → {sorted(ln)[len(ln) // 2]} 字符；"
        f"charF1 均值：{f1b:.3f} → {f1n:.3f}"
    )

    # 逐题型（修正口径 · 仅答案匹配）
    lines.append("")
    lines.append("## 逐题型（修正口径 · 仅答案匹配）")
    lines.append("")
    lines.append("| 题型 | n | " + args.base + " | " + args.new + " |")
    lines.append("|---|---:|---:|---:|")
    by_type: dict[str, list[float]] = {}
    for i in ids:
        t = base[i].get("task_type") or "?"
        by_type.setdefault(t, []).append(0.0)
    for t in sorted(by_type):
        sub = [i for i in ids if (base[i].get("task_type") or "?") == t]
        ob = sum(float(judge_fair.judge_answer(base[i].get("pred_answer"), base[i].get("gold_answer"), mode="capped")) for i in sub) / len(sub)
        nw = sum(float(judge_fair.judge_answer(new[i].get("pred_answer"), new[i].get("gold_answer"), mode="capped")) for i in sub) / len(sub)
        lines.append(f"| {t} | {len(sub)} | {pct(ob)} | {pct(nw)} |")

    (out_dir / "summary.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    payload = {
        "base": args.base,
        "new": args.new,
        "split": args.split,
        "n_items": len(ids),
        "table": table,
        "answer_len_median": {"base": sorted(lb)[len(lb) // 2], "new": sorted(ln)[len(ln) // 2]},
        "char_f1": {"base": f1b, "new": f1n},
    }
    (out_dir / "metrics.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8"
    )
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
