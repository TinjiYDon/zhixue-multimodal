#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""CEQA 评测 CLI。

用法示例（仓库根目录 R 下）：
    python eval/run_ceqa.py --dataset eval/tests/fixture_mini.jsonl --systems b1,b2,b3,b4,b5 --out eval/results/mini
    python eval/run_ceqa.py --dataset data/ceqa/ceqa_pilot60.jsonl --systems b1,b2,b3,b4,b5 --out eval/results/pilot --seed 42

产出：
    <out>/results.jsonl   逐题结果（gold / 预测 / 证据 / 拒答 / 置信度 / 延迟 / 单题指标）
    <out>/summary.md      自动生成的汇总（系统×指标、分任务、分片段、配对检验、SKIP、限制）
    <out>/run_meta.json   运行配置、数据 SHA256、SKIP 原因、clip 素材来源

--recompute 仅读取已有 results.jsonl + run_meta.json 重算 summary。
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from typing import Any, Sequence

# 不向 backend/ 写 .pyc（任务要求不修改 backend 下任何文件；只 import）
sys.dont_write_bytecode = True

# --- 路径：先保证能 import eval 包与 backend app（不修改仓库配置）-----------
REPO_ROOT = Path(__file__).resolve().parents[1]
for _p in (str(REPO_ROOT), str(REPO_ROOT / "backend")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

# Windows 控制台 UTF-8 兜底
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[attr-defined]
    except Exception:
        pass

from eval.ceqa import dataset, metrics, providers, report, systems  # noqa: E402
from eval.ceqa.systems import SkipSystem  # noqa: E402

SYSTEM_KEYS = ["b1", "b2", "b3", "b4", "b5"]


# ---------------------------------------------------------------------------
# 工具
# ---------------------------------------------------------------------------
def _now_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def _git_info(repo_root: Path) -> dict:
    info: dict[str, Any] = {"commit": None, "dirty": None}
    try:
        commit = subprocess.run(
            ["git", "-C", str(repo_root), "rev-parse", "HEAD"],
            capture_output=True,
            text=True,
            timeout=10,
        )
        if commit.returncode == 0:
            info["commit"] = commit.stdout.strip()
        status = subprocess.run(
            ["git", "-C", str(repo_root), "status", "--porcelain"],
            capture_output=True,
            text=True,
            timeout=10,
        )
        if status.returncode == 0:
            info["dirty"] = len([ln for ln in status.stdout.splitlines() if ln.strip()])
    except Exception:
        pass
    return info


def _env_snapshot() -> dict:
    """只记录与评测行为相关的 env（不记录 API Key 明文）。"""
    keys = [
        "ZHIXUE_EVAL_BASE_URL",
        "ZHIXUE_EVAL_MODEL",
        "ZHIXUE_EVAL_JUDGE",
        "ZHIXUE_EVAL_PRICE_PER_1K_CNY",
        "ZHIXUE_EVAL_TIMEOUT",
        "ZHIXUE_RETRIEVAL",
        "ZHIXUE_ANSWER_MODE",
        "ZHIXUE_AEFW_ONLINE",
        "ZHIXUE_TAU_SUFFICIENCY",
        "ZHIXUE_TAU_CONFIDENCE",
        "ZHIXUE_TEMPERATURE",
        "ZHIXUE_CALIBRATION_PATH",
        "PYTHONPATH",
    ]
    snap: dict[str, Any] = {}
    for key in keys:
        val = os.environ.get(key)
        if key == "ZHIXUE_EVAL_BASE_URL" and val:
            snap[key] = "<set>"
        else:
            snap[key] = val
    snap["ZHIXUE_EVAL_API_KEY"] = "<set>" if os.environ.get("ZHIXUE_EVAL_API_KEY") else None
    return snap


def _split_paths(value: str | None) -> list[str]:
    if not value:
        return []
    sep = ";" if ";" in value else ","
    return [part.strip() for part in value.split(sep) if part.strip()]


def _b5_variant_summary(results: Sequence[dict], key: str) -> dict:
    """汇总某个 B5 变体的 ECG 参数、充分性/置信度分布与拒答原因。"""
    recs = [r for r in results if r.get("system") == key and not r.get("error")]
    if not recs:
        return {"ran": False}
    metas = [r.get("meta") or {} for r in recs]
    taus = [m.get("tau_sufficiency") for m in metas if m.get("tau_sufficiency") is not None]
    suffs = [float(m["sufficiency"]) for m in metas if m.get("sufficiency") is not None]
    confs = [float(m["confidence"]) for m in metas if m.get("confidence") is not None]
    reasons: dict[str, int] = {}
    for m in metas:
        reason = m.get("reason")
        if reason:
            reasons[str(reason)] = reasons.get(str(reason), 0) + 1
    return {
        "ran": True,
        "backend_answer_mode": (metas[0].get("backend_answer_mode") if metas else None),
        "probe": (metas[0].get("ecg_probe") if metas else None),
        "tau_sufficiency": (sorted(set(taus))[0] if taus else None),
        "tau_confidence": (metas[0].get("tau_confidence") if metas else None),
        "sufficiency": ({"min": min(suffs), "median": sorted(suffs)[len(suffs) // 2], "max": max(suffs)} if suffs else None),
        "confidence": ({"min": min(confs), "median": sorted(confs)[len(confs) // 2], "max": max(confs)} if confs else None),
        "abstain_reasons": reasons,
    }


def _score_record(record: dict, judge: Any) -> dict:
    """规则/LLM 判分 + 全部单题指标，原地补全 record 并返回。"""
    if record.get("error"):
        record.update(
            {
                "answer_match": None,
                "char_f1": None,
                "best_tiou": None,
                "tiou_hit03": None,
                "page_acc1": None,
                "ecr": None,
                "citp": None,
                "correct": None,
            }
        )
        return record
    am = judge.match(record.get("pred_answer"), record.get("gold_answer"))
    record.update(metrics.score_item(record, answer_match_value=am))
    return record


def _cost_for(tokens: dict, price_per_1k: float) -> dict:
    return metrics.cost_placeholder(
        int(tokens.get("prompt", 0)),
        int(tokens.get("completion", 0)),
        price_per_1k_cny=price_per_1k,
    )


# ---------------------------------------------------------------------------
# 运行
# ---------------------------------------------------------------------------
def run(args: argparse.Namespace) -> int:
    out_dir = Path(args.out)
    if not out_dir.is_absolute():
        out_dir = (Path.cwd() / out_dir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    # 1) 数据
    items_all, warnings = dataset.load_items(args.dataset)
    items = dataset.filter_items(
        items_all,
        split=args.split,
        clips=_split_paths(args.clips),
        task_types=_split_paths(args.task_types),
        limit=args.limit,
    )
    if not items:
        print("[fatal] 过滤后没有可评测题目", file=sys.stderr)
        return 1
    data_path = Path(args.dataset)
    if not data_path.is_absolute():
        data_path = (Path.cwd() / data_path).resolve()
    dist = dataset.distribution(items)
    print(f"[data] {data_path} -> {len(items)} 题 | distribution={dist}", flush=True)
    for warning in warnings[:10]:
        print(f"[data][warn] {warning}", flush=True)
    if len(warnings) > 10:
        print(f"[data][warn] ... 共 {len(warnings)} 条警告", flush=True)

    # 2) 素材审计
    resolver = systems.AssetResolver(
        REPO_ROOT,
        transcripts_dirs=_split_paths(args.transcripts_dirs),
        scenes_path=args.scenes,
    )
    clips = dataset.clip_list(items)
    assets_by_clip = resolver.audit(clips)
    for clip in clips:
        meta = assets_by_clip[clip].meta()
        print(
            f"[clip] {clip}: segments={meta['n_segments']} scenes={meta['n_scenes']} "
            f"transcript={meta['transcript_source']} scenes_src={meta['scenes_source']}",
            flush=True,
        )
        for warning in meta.get("warnings", []):
            print(f"[clip][warn] {warning}", flush=True)

    # 3) provider / judge / systems
    llm_provider = providers.OpenAICompatibleProvider()
    if args.judge in ("llm", "auto") and not llm_provider.available():
        print("[judge] provider 不可用，judge 退回规则判分", flush=True)
    judge = providers.build_judge(
        llm_provider,
        mode=args.judge,
        f1_threshold=args.judge_f1_threshold,
    )
    judge_desc = (
        f"归一化包含 或 char-F1 ≥ {args.judge_f1_threshold}"
        if isinstance(judge, providers.RuleJudge)
        else "LLM 判分"
    )
    try:
        built = systems.build_systems(
            _split_paths(args.systems) or SYSTEM_KEYS,
            llm_provider=llm_provider,
            max_context_chars=args.max_context_chars,
        )
    except ValueError as exc:
        print(f"[fatal] {exc}", file=sys.stderr)
        return 1

    run_id = f"{datetime.now().strftime('%Y%m%d-%H%M%S')}-seed{args.seed}"
    skips: dict[str, dict] = {}
    ready: dict[str, Any] = {}
    for key, system in built.items():
        try:
            system.ensure_ready(clips=clips, assets_by_clip=assets_by_clip)
            ready[key] = system
        except SkipSystem as exc:
            skips[key] = {
                "name": getattr(system, "name", key),
                "reason": str(exc.reason),
                "status": "skipped",
            }
            print(f"[skip] {key} ({getattr(system, 'name', key)}): {exc.reason}", flush=True)
        except Exception as exc:  # 防御：任何初始化异常都不应中断其它系统
            skips[key] = {
                "name": getattr(system, "name", key),
                "reason": f"初始化异常 {type(exc).__name__}: {exc}",
                "status": "skipped",
            }
            print(f"[skip] {key}: 初始化异常 {type(exc).__name__}: {exc}", flush=True)

    if not ready:
        print("[fatal] 所有系统均不可运行（见 SKIP 原因）", file=sys.stderr)

    # 4) 逐系统逐题运行
    price_per_1k = float(os.environ.get("ZHIXUE_EVAL_PRICE_PER_1K_CNY", "0") or 0.0)
    results: list[dict] = []
    for key, system in ready.items():
        print(f"[run] {key} ({system.name}) on {len(items)} items ...", flush=True)
        for idx, item in enumerate(items, start=1):
            assets = resolver.resolve(item)
            try:
                out = system.run(item, assets)
            except SkipSystem as exc:
                out = {
                    "answer": "",
                    "evidence": [],
                    "abstained": False,
                    "confidence": None,
                    "confidence_source": "skipped",
                    "latency_ms": 0.0,
                    "tokens": {"prompt": 0, "completion": 0},
                    "meta": {},
                    "error": f"SkipItem: {exc.reason}",
                }
            except Exception as exc:  # 理论上 system 内部已兜底
                out = {
                    "answer": "",
                    "evidence": [],
                    "abstained": False,
                    "confidence": None,
                    "confidence_source": "error",
                    "latency_ms": 0.0,
                    "tokens": {"prompt": 0, "completion": 0},
                    "meta": {},
                    "error": f"{type(exc).__name__}: {exc}",
                }
            tokens = _cost_for(out.get("tokens") or {}, price_per_1k)
            record = {
                "run_id": run_id,
                "system": key,
                "system_name": system.name,
                "item_id": item.id,
                "clip": item.clip,
                "task_type": item.task_type,
                "split": item.split,
                "difficulty": item.raw.get("difficulty"),
                "answerable": item.answerable,
                "verified": item.raw.get("verified"),
                "course_title": item.raw.get("course_title"),
                "question": item.question,
                "gold_answer": item.answer,
                "gold_evidence": systems._jsonable(item.evidence),
                "pred_answer": out.get("answer") or "",
                "pred_evidence": systems._jsonable(out.get("evidence") or []),
                "abstained": bool(out.get("abstained")),
                "confidence": out.get("confidence"),
                "confidence_source": out.get("confidence_source"),
                "latency_ms": out.get("latency_ms"),
                "tokens": tokens,
                "meta": systems._jsonable(out.get("meta") or {}),
                "error": out.get("error"),
            }
            _score_record(record, judge)
            results.append(record)
            status = "ERR" if record.get("error") else ("ABS" if record.get("abstained") else ("OK" if record.get("correct") else "WRONG"))
            print(
                f"  [{idx:>3}/{len(items)}] {item.id} {item.task_type:<3} {status:<5} "
                f"{float(record.get('latency_ms') or 0):7.2f}ms",
                flush=True,
            )

    # 5) 落盘
    results_path = out_dir / "results.jsonl"
    with results_path.open("w", encoding="utf-8", newline="\n") as f:
        for record in results:
            f.write(json.dumps(record, ensure_ascii=False, default=str) + "\n")

    b5_variants = [k for k in ready if k in ("b5", "b5_legacy")]
    run_meta = {
        "created_at": _now_iso(),
        "run_id": run_id,
        "seed": args.seed,
        "dataset": {
            "path": str(data_path),
            "sha256": dataset.file_sha256(data_path),
            "n_items": len(items),
            "distribution": dist,
            "filter": {
                "split": args.split,
                "clips": _split_paths(args.clips),
                "task_types": _split_paths(args.task_types),
                "limit": args.limit,
            },
            "n_validation_warnings": len(warnings),
            "validation_warnings": warnings[:200],
        },
        "judge": judge.name,
        "judge_desc": judge_desc,
        "systems_requested": list(built.keys()),
        "systems_run": list(ready.keys()),
        "skips": skips,
        "clips": {clip: assets_by_clip[clip].meta() for clip in clips},
        "config": {
            "judge_f1_threshold": args.judge_f1_threshold,
            "max_context_chars": args.max_context_chars,
            "b4_top_k": 8,
            "b4_cite_top_k": 3,
            "b5_variants": b5_variants,
            "aefw_online": bool(args.aefw_online),
            "scenes_path": str(args.scenes),
            "transcripts_dirs": [str(d) for d in resolver.transcripts_dirs],
        },
        "runtime": {
            "python": platform.python_version(),
            "platform": f"{platform.system()} {platform.release()}",
            "executable": sys.executable,
        },
        "git": _git_info(REPO_ROOT),
        "env": _env_snapshot(),
        "answer_mode": {
            "b5_ecg_supported": bool(getattr(ready.get("b5"), "supports_ecg", False)),
            "probe": getattr(ready.get("b5"), "ecg_probe", "B5 未运行"),
            "variants": {
                key: _b5_variant_summary(results, key)
                for key in ("b5", "b5_legacy")
                if key in ready
            },
        },
        "stat": {
            "bootstrap_resamples": 1000,
            "alpha": 0.05,
            "mcnemar": "exact two-sided binomial",
            "multiple_comparison": "Holm-Bonferroni",
        },
        "results_file": str(results_path),
        "n_records": len(results),
    }
    meta_path = out_dir / "run_meta.json"
    with meta_path.open("w", encoding="utf-8", newline="\n") as f:
        json.dump(systems._jsonable(run_meta), f, ensure_ascii=False, indent=2)

    summary = report.build_summary(results, run_meta)
    summary_path = out_dir / "summary.md"
    with summary_path.open("w", encoding="utf-8", newline="\n") as f:
        f.write(summary)

    print("")
    print(f"[done] results: {results_path}")
    print(f"[done] summary: {summary_path}")
    print(f"[done] meta:    {meta_path}")
    # 控制台摘要（主结论看 test split；完整数字看 summary.md）
    grouped = report.group_by_system(results, list(ready.keys()))
    split_order = ["test", "dev"]
    for split in split_order:
        for key, records in grouped.items():
            subset = [r for r in records if r.get("split") == split]
            if not subset:
                continue
            m = report.system_metrics(subset, seed=args.seed)
            print(
                f"[key:{split}] {key}: n={m['n_scored']} err={m['n_errors']} "
                f"AnsAcc={m['ans_acc'] if m['ans_acc'] is not None else 'NA'} "
                f"ECR={m['ecr'] if m['ecr'] is not None else 'NA'} "
                f"tIoU@0.3={m['tiou_hit'] if m['tiou_hit'] is not None else 'NA'} "
                f"误拒={m['false_abstain_rate'] if m['false_abstain_rate'] is not None else 'NA'} "
                f"AbstF1={m['abst_f1'] if m['abst_f1'] is not None else 'NA'} "
                f"P95={m['latency']['p95_ms']}"
            )
    if skips:
        print(f"[key] SKIP: {', '.join(skips.keys())}")
    return 0


def recompute(args: argparse.Namespace) -> int:
    out_dir = Path(args.out)
    if not out_dir.is_absolute():
        out_dir = (Path.cwd() / out_dir).resolve()
    results_path = out_dir / "results.jsonl"
    meta_path = out_dir / "run_meta.json"
    if not results_path.exists():
        print(f"[fatal] 缺少 {results_path}", file=sys.stderr)
        return 1
    results: list[dict] = []
    with results_path.open("r", encoding="utf-8") as f:
        for line in f:
            text = line.strip()
            if text:
                results.append(json.loads(text))
    run_meta: dict[str, Any] = {}
    if meta_path.exists():
        with meta_path.open("r", encoding="utf-8") as f:
            run_meta = json.load(f)
    else:
        print("[warn] 缺少 run_meta.json，按 results.jsonl 重建最小元数据", file=sys.stderr)
        grouped = report.group_by_system(results)
        run_meta = {
            "created_at": _now_iso(),
            "seed": args.seed,
            "dataset": {
                "path": "—（recompute）",
                "sha256": "—",
                "n_items": len({r.get("item_id") for r in results}),
                "distribution": {},
            },
            "judge": "rule:v1(norm_match|char_f1>=0.6)",
            "judge_desc": "归一化包含 或 char-F1 ≥ 0.6",
            "systems_run": list(grouped.keys()),
            "skips": {},
            "clips": {},
        }
    run_meta["seed"] = int(run_meta.get("seed") or args.seed)
    summary = report.build_summary(results, run_meta)
    summary_path = out_dir / "summary.md"
    with summary_path.open("w", encoding="utf-8", newline="\n") as f:
        f.write(summary)
    print(f"[recompute] {len(results)} 条记录 -> {summary_path}")
    return 0


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="CEQA 评测 CLI（zhixue-multimodal）")
    parser.add_argument("--dataset", default=None, help="CEQA JSONL 路径（--recompute 时可省略）")
    parser.add_argument("--systems", default="b1,b2,b3,b4,b5", help="逗号分隔：b1,b2,b3,b4,b5")
    parser.add_argument("--out", default=str(REPO_ROOT / "eval" / "results" / "pilot"), help="输出目录")
    parser.add_argument("--limit", type=int, default=None, help="只跑前 N 题（按 id 排序后）")
    parser.add_argument("--seed", type=int, default=42, help="bootstrap 随机种子")
    parser.add_argument("--split", default="all", choices=["all", "dev", "test"])
    parser.add_argument("--clips", default=None, help="逗号分隔的 clip 过滤")
    parser.add_argument("--task-types", default=None, help="逗号分隔的 task_type 过滤，如 FQ,TQ,UQ")
    parser.add_argument("--transcripts-dirs", default=None, help="转写 JSON 目录（; 或 , 分隔）")
    parser.add_argument("--scenes", default=str(REPO_ROOT / "data" / "ceqa" / "scenes.json"), help="scenes.json 路径")
    parser.add_argument("--judge", default="rule", choices=["rule", "llm", "auto"], help="判分方式（默认 rule）")
    parser.add_argument("--judge-f1-threshold", type=float, default=0.6)
    parser.add_argument("--max-context-chars", type=int, default=6000, help="B1—B3 上下文截断字符数")
    parser.add_argument("--b5-tau-sufficiency", type=float, default=None, help="覆盖 ECG τ1（仅 B5；透传 ZHIXUE_TAU_SUFFICIENCY）")
    parser.add_argument("--b5-tau-confidence", type=float, default=None, help="覆盖 ECG τ2（仅 B5；透传 ZHIXUE_TAU_CONFIDENCE）")
    parser.add_argument("--b5-calibration", default=None, help="backend Calibrator JSON 路径（ZHIXUE_CALIBRATION_PATH）")
    parser.add_argument("--recompute", action="store_true", help="只从已有 results.jsonl 重算 summary")
    parser.add_argument("--aefw-online", action="store_true", help="开启 B5 的 AEFW 在线权重更新（默认关闭以保证多系统对比与可复现性）")
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    # 评测默认关闭 AEFW 在线权重更新：避免前一个系统的提问顺序改变后一个系统的检索权重。
    os.environ["ZHIXUE_AEFW_ONLINE"] = "1" if args.aefw_online else "0"
    # B5 ECG 阈值 / 校准文件（仅影响支持 answer_mode=ecg 的后端）
    if args.b5_calibration:
        calib = Path(args.b5_calibration)
        if not calib.is_absolute():
            calib = (Path.cwd() / calib).resolve()
        os.environ["ZHIXUE_CALIBRATION_PATH"] = str(calib)
    if args.b5_tau_sufficiency is not None:
        os.environ["ZHIXUE_TAU_SUFFICIENCY"] = str(args.b5_tau_sufficiency)
    if args.b5_tau_confidence is not None:
        os.environ["ZHIXUE_TAU_CONFIDENCE"] = str(args.b5_tau_confidence)
    if args.recompute:
        return recompute(args)
    if not args.dataset:
        print("[fatal] 非 --recompute 模式必须提供 --dataset", file=sys.stderr)
        return 1
    return run(args)


if __name__ == "__main__":
    raise SystemExit(main())
