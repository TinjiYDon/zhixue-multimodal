#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""在 **dev split** 上为 B5（ECG）拟合拒答阈值 τ1/τ2（网格搜索）。

协议：
- 只用 dev 题（--split dev，默认），**不得用 test 调参**；
- 对每个 (τ1, τ2) 候选真实调用 backend 的 ECG 模式重跑 dev 题（改 env 后重新推理），
  用与正式评测一致的规则判分计算目标函数；
- 输出 backend `abstention.Calibrator` 可加载的 JSON（tau_sufficiency/tau_confidence/
  temperature + 拟合记录），供下一次 test 评测通过 `ZHIXUE_CALIBRATION_PATH` 使用。

用法（仓库根目录 R 下）：
    python eval/ceqa/calibrate.py --dataset data/ceqa/ceqa_pilot60.jsonl \
        --out eval/results/calib/b5_tau.json
    # 然后用拟合结果在 test 上评测：
    #   $env:ZHIXUE_CALIBRATION_PATH = "eval/results/calib/b5_tau.json"
    #   python eval/run_ceqa.py --dataset ... --systems b4,b5,b5_legacy --out eval/results/pilot_taudfit

目标函数（默认 utility）：同题“正确性”均值，口径与 McNemar 配对单元一致——
可答题按任务口径判对（TQ 含 tIoU@0.3），UQ 题以“是否拒答”判对；平局依次比较
AbstF1 更高、可答误拒率更低、τ1 更小（更少拒答）。
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime
from pathlib import Path
from typing import Any, Sequence

sys.dont_write_bytecode = True  # 不向 backend/ 写 .pyc

REPO_ROOT = Path(__file__).resolve().parents[2]
for _p in (str(REPO_ROOT), str(REPO_ROOT / "backend")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[attr-defined]
    except Exception:
        pass

from eval.ceqa import dataset, metrics, report, systems  # noqa: E402
from eval.ceqa.providers import RuleJudge  # noqa: E402


def _grid(lo: float, hi: float, step: float) -> list[float]:
    out: list[float] = []
    value = lo
    while value <= hi + 1e-9:
        out.append(round(value, 4))
        value += step
    return out


def _evaluate(dataset_path: Path, split: str, tau1: float, tau2: float, judge: RuleJudge) -> dict:
    items, _warnings = dataset.load_items(dataset_path, split=split)
    if not items:
        raise SystemExit(f"数据集中没有 split={split} 的题目: {dataset_path}")
    resolver = systems.AssetResolver(REPO_ROOT)
    assets_by_clip = resolver.audit(dataset.clip_list(items))
    system = systems.B5ECCA()
    system.ensure_ready(clips=list(assets_by_clip), assets_by_clip=assets_by_clip)

    os.environ["ZHIXUE_TAU_SUFFICIENCY"] = f"{tau1}"
    os.environ["ZHIXUE_TAU_CONFIDENCE"] = f"{tau2}"
    os.environ["ZHIXUE_ANSWER_MODE"] = "ecg"
    os.environ["ZHIXUE_AEFW_ONLINE"] = "0"

    records: list[dict] = []
    for item in items:
        assets = resolver.resolve(item)
        out = system.run(item, assets)
        record = {
            "item_id": item.id,
            "task_type": item.task_type,
            "answerable": item.answerable,
            "gold_answer": item.answer,
            "gold_evidence": item.evidence,
            "pred_answer": out.get("answer") or "",
            "pred_evidence": out.get("evidence") or [],
            "abstained": bool(out.get("abstained")),
            "error": out.get("error"),
        }
        am = judge.match(record["pred_answer"], record["gold_answer"])
        record.update(metrics.score_item(record, answer_match_value=am))
        records.append(record)

    scored = [r for r in records if not r.get("error")]
    abst = metrics.abstention_metrics(scored)
    utility = sum(1.0 if r.get("correct") else 0.0 for r in scored) / len(scored) if scored else 0.0
    answerable = [r for r in scored if r.get("answerable")]
    ans_acc = sum(1.0 if r.get("correct") else 0.0 for r in answerable) / len(answerable) if answerable else 0.0
    return {
        "tau_sufficiency": tau1,
        "tau_confidence": tau2,
        "n": len(scored),
        "utility": utility,
        "ans_acc": ans_acc,
        "uq_abstain_rate": abst.get("uq_abstain_rate"),
        "false_abstain_rate": abst.get("false_abstain_rate"),
        "abst_f1": abst.get("abst_f1"),
        "errors": len(records) - len(scored),
    }


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="在 dev split 上为 B5 ECG 拟合 τ1/τ2")
    parser.add_argument("--dataset", required=True, help="CEQA JSONL（必须含 dev 题）")
    parser.add_argument("--out", default=str(REPO_ROOT / "eval" / "results" / "calib" / "b5_tau.json"))
    parser.add_argument("--split", default="dev", choices=["dev"])
    parser.add_argument("--tau1-min", type=float, default=0.05)
    parser.add_argument("--tau1-max", type=float, default=0.60)
    parser.add_argument("--tau1-step", type=float, default=0.05)
    parser.add_argument("--tau2-min", type=float, default=0.05)
    parser.add_argument("--tau2-max", type=float, default=0.60)
    parser.add_argument("--tau2-step", type=float, default=0.05)
    args = parser.parse_args(argv)

    dataset_path = Path(args.dataset)
    if not dataset_path.is_absolute():
        dataset_path = (Path.cwd() / dataset_path).resolve()
    if not dataset_path.exists():
        print(f"[fatal] 数据集不存在: {dataset_path}", file=sys.stderr)
        return 1

    taus1 = _grid(args.tau1_min, args.tau1_max, args.tau1_step)
    taus2 = _grid(args.tau2_min, args.tau2_max, args.tau2_step)
    judge = RuleJudge()
    print(f"[fit] dev-only 网格搜索 τ1={taus1[0]}..{taus1[-1]} ({len(taus1)}) × τ2={taus2[0]}..{taus2[-1]} ({len(taus2)})")
    print(f"[fit] dataset={dataset_path}")

    grid: list[dict] = []
    for i, tau1 in enumerate(taus1):
        for tau2 in taus2:
            grid.append(_evaluate(dataset_path, args.split, tau1, tau2, judge))
        print(f"  τ1={tau1:.2f} done ({i + 1}/{len(taus1)})", flush=True)

    def _key(row: dict):
        return (
            row["utility"],
            row["abst_f1"] if row["abst_f1"] is not None else -1.0,
            -(row["false_abstain_rate"] if row["false_abstain_rate"] is not None else 1.0),
            -row["tau_sufficiency"],
        )

    grid.sort(key=_key, reverse=True)
    best = grid[0]
    print("\n[fit] top-5（按 utility 排序）：")
    for row in grid[:5]:
        print(
            f"  τ1={row['tau_sufficiency']:.2f} τ2={row['tau_confidence']:.2f} "
            f"utility={row['utility']:.3f} AnsAcc={row['ans_acc']:.3f} "
            f"UQ拒答={row['uq_abstain_rate']} 误拒={row['false_abstain_rate']} AbstF1={row['abst_f1']}"
        )

    out_path = Path(args.out)
    if not out_path.is_absolute():
        out_path = (Path.cwd() / out_path).resolve()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    payload: dict[str, Any] = {
        "tau_sufficiency": best["tau_sufficiency"],
        "tau_confidence": best["tau_confidence"],
        "temperature": 1.0,
        "fitted_on": "dev",
        "split": args.split,
        "dataset": str(dataset_path),
        "objective": "utility",
        "best": best,
        "grid_size": len(grid),
        "grid": grid,
        "created_at": datetime.now().astimezone().isoformat(timespec="seconds"),
    }
    with out_path.open("w", encoding="utf-8", newline="\n") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
    print(f"\n[fit] best τ1={best['tau_sufficiency']:.2f} τ2={best['tau_confidence']:.2f} -> {out_path}")
    print("[fit] 用法：设置 ZHIXUE_CALIBRATION_PATH 指向该 JSON，再在 test 上评测（不要用 test 调参）。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
