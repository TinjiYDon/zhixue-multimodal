# -*- coding: utf-8 -*-
"""由审计结果生成 CEQA v0.7（短集 + 长集）与防泄漏切分。

产物（**不修改任何原始文件**）：
    data/ceqa/ceqa_v0_7.jsonl            240 题（v0_6 全部题目 + 审计元数据）
    data/ceqa/long/ceqa_long_v0_7.jsonl  120 题（gold page 保持原始粗页号，+ 页候选/等价映射引用）
    data/ceqa/splits_v0_7.json           split 快照 + 按讲/按内容 group 的防泄漏切分方案

版本语义（重要，别误读）：
- v0_7 **没有改动任何 gold 答案与 gold 时间窗**。审计（`eval/results/audit_v1/audit_report.md`）
  未发现可自动判定的页号错误（页-时间不一致 0 题），因此没有可修的东西；
  唯一“可自动判定”的可疑项（1 题证据窗偏紧、1 题音频与幻灯片数值冲突）**留给人决定**，
  只在 `audit_flags` 里标出，不擅自改 gold。
- v0_7 真正新增的是：逐题审计状态、页号空间声明、页候选（供 any-hit 口径）、
  以及**页号口径基准**（`long_full/scenes_canonical.json`，粗页优先去重 122 节点）。

用法（仓库根目录）::

    $env:PYTHONPATH="backend;."
    backend/.venv/Scripts/python.exe data/ceqa/build_v0_7.py
"""

from __future__ import annotations

import json
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from eval.ceqa.audit_dataset import AuditContext, audit_item  # noqa: E402

CST = timezone(timedelta(hours=8))
SHORT_IN = HERE / "ceqa_v0_6.jsonl"
LONG_IN = HERE / "long" / "ceqa_long.jsonl"
SHORT_OUT = HERE / "ceqa_v0_7.jsonl"
LONG_OUT = HERE / "long" / "ceqa_long_v0_7.jsonl"
SPLITS_OUT = HERE / "splits_v0_7.json"
CANONICAL = HERE / "long_full" / "scenes_canonical.json"
EQUIV = HERE / "long_full" / "page_equivalence.json"

# 按内容 group 的防泄漏切分（依据 = 审计测得的 clip 内容 2-gram 重合，见 splits 文件里的 evidence）
GROUPS = {
    "G1_search_problem_and_dfs": {
        "clips": ["mooc_short", "mooc_clip", "fudan_p1", "fudan_p6"],
        "why": "mooc 两段是复旦 p1 内容的剪切版（mooc_clip 与 fudan_p1 的内容 2-gram 重合 "
               "达到较小片段的 92.8%），p1/p6 同属“搜索问题四要素 + 无信息搜索”这一块",
    },
    "G2_cost_and_heuristics": {
        "clips": ["fudan_p7", "fudan_p8", "fudan_p10"],
        "why": "p7（代价敏感/UCS）、p8（启发式）、p10（A*）是同一叙事线的后段，"
               "与 G1 的算法讲解内容重合较低（Jaccard 0.15—0.28）",
    },
}
GROUP_SPLIT = {
    "G1_search_problem_and_dfs": "dev",
    "G2_cost_and_heuristics": "test",
}

# 逐条判读结论 -> 最终审计状态（判读文件由 Agent 逐条阅读 gold 窗口转写/页 OCR 后写出）
MANUAL_VERDICTS = REPO_ROOT / "eval/results/audit_v1/manual_verdicts.json"
BUCKET_STATUS = {
    "paraphrase": "verified_ok",   # 词面不同、语义成立
    "summary": "verified_ok",      # 多跳归纳合成句
    "visual": "verified_ok",       # 需看画面，文本不可核（但语义成立）
    "derived": "verified_ok",      # 需从证据数/推算
    "truncated_window": "needs_human",   # 证据窗偏紧：留给人决定是否扩窗
    "evidence_conflict": "needs_human",  # 音频与幻灯片数值冲突：留给人听音
    "genuine_error": "error",
}


def now_iso() -> str:
    return datetime.now(CST).isoformat(timespec="seconds")


def read_jsonl(path: Path) -> list[dict]:
    return [json.loads(l) for l in path.read_text(encoding="utf-8-sig").splitlines() if l.strip()]


def write_jsonl(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="\n") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")


def write_json(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


def _windows(evidence: list[dict]) -> list[tuple[float, float]]:
    out = []
    for ev in evidence or []:
        try:
            t0, t1 = float(ev["t_start"]), float(ev["t_end"])
        except (KeyError, TypeError, ValueError):
            continue
        out.append((min(t0, t1), max(t0, t1)))
    return out


def _overlap(rec: dict, t0: float, t1: float) -> float:
    return max(0.0, min(float(rec["t_end"]), t1) - max(float(rec["t_start"]), t0))


def candidates(records: list[dict], evidence: list[dict]) -> list[dict]:
    """覆盖 gold 时间窗的页，按重叠时长降序（供 PageAcc@any 口径）。"""
    wins = _windows(evidence)
    if not wins:
        return []
    t0, t1 = min(w[0] for w in wins), max(w[1] for w in wins)
    out = []
    for r in records:
        ov = sum(_overlap(r, a, b) for a, b in wins)
        if ov > 0:
            out.append({"page": int(r["page"]), "overlap_sec": round(ov, 2)})
    out.sort(key=lambda x: (-x["overlap_sec"], x["page"]))
    return out


def add_time_base(row: dict, dataset: str) -> None:
    """标注 TQ 答案的时间基准，并把「讲内秒」换算到 evidence 所用的合并时间轴。

    长集的 TQ 答案写的是**该讲内**的秒数（与 source_t_start 一致），而 evidence 用的是
    5 讲拼接后的合并时间轴 —— 22 道题两者差一个偏移量。这里**不改 gold answer**（那是人工标注，
    也是真实的口语口径），只加派生字段供下游显示/评测使用。
    """
    ev = row.get("evidence") or []
    row["time_base"] = {
        "evidence": "merged_long_course" if dataset == "ceqa_long" else "clip_local",
        "answer": "lecture_local" if dataset == "ceqa_long" else "clip_local",
    }
    if str(row.get("task_type")) != "TQ" or not ev:
        return
    nums = re.findall(r"\d+(?:\.\d+)?", str(row.get("answer") or ""))
    src_t = row.get("source_t_start")
    if not nums or src_t is None:
        return
    try:
        offset = float(ev[0]["t_start"]) - float(src_t[0] if isinstance(src_t, list) else src_t)
    except (TypeError, ValueError, IndexError):
        return
    vals = sorted(float(x) for x in nums[:2])
    row["answer_time_in_merged_sec"] = {"t_start": round(vals[0] + offset, 2), "t_end": round((vals[-1] if len(vals) > 1 else vals[0]) + offset, 2)}
    row["answer_time_offset_sec"] = round(offset, 2)
    row["answer_time_base_note"] = (
        "answer 里的秒数是该讲内时间；evidence 用 5 讲合并时间轴。"
        "answer_time_in_merged_sec 是按 (evidence.t_start − source_t_start) 推导的等价合并时间，非人工改写。"
    )


def main() -> int:
    ctx = AuditContext()
    canon = json.loads(CANONICAL.read_text(encoding="utf-8")) if CANONICAL.exists() else []
    equiv = json.loads(EQUIV.read_text(encoding="utf-8")) if EQUIV.exists() else {}
    canon_pages = {int(r["page"]) for r in canon}
    coarse_pages = {int(p) for p in equiv.get("spaces", {}).get("coarse", {}).get("pages", [])}
    coarse_to_fine = {int(k): v for k, v in (equiv.get("coarse_to_fine") or {}).items()}
    verdicts: dict[tuple[str, str], dict] = {}
    if MANUAL_VERDICTS.exists():
        mv = json.loads(MANUAL_VERDICTS.read_text(encoding="utf-8"))
        verdicts = {(it["dataset"], it["id"]): it for it in mv.get("items") or []}
    checker = "agent:data-auditor"

    def finalize(row: dict, a, dataset: str) -> None:
        """把机器审计状态 + 逐条判读结论合成最终状态。"""
        row["audit_status_auto"] = a.status
        v = verdicts.get((dataset, row["id"]))
        if v:
            row["audit_adjudication"] = {
                "bucket": v["bucket"],
                "reason": v["reason"],
                "checker": checker,
            }
            row["audit_status"] = BUCKET_STATUS.get(v["bucket"], "warn")
        else:
            row["audit_status"] = a.status if a.status != "error" else "needs_human"
        if row["audit_status"] == "ok" and a.flags:
            row["audit_status"] = "warn"
        row["audit_flags"] = a.flags

    # ---------------- 短集 v0_7
    short_items = read_jsonl(SHORT_IN)
    short_out = []
    for it in short_items:
        a = audit_item(it, "ceqa_v0_6", ctx)
        pages = [r for r in ctx.short_scenes if str(r.get("clip")) == str(it.get("clip"))]
        cand = candidates(pages, it.get("evidence") or [])
        row = dict(it)
        row["page_space"] = "short(1-29)"
        row["page_candidates"] = cand
        row["page_derivation"] = "inherited_from_v0_6"
        row["dataset_version"] = "v0_7"
        finalize(row, a, "ceqa_v0_6")
        add_time_base(row, "ceqa_v0_6")
        short_out.append(row)

    # ---------------- 长集 v0_7（gold page 保持粗页号）
    long_items = read_jsonl(LONG_IN)
    long_out = []
    for it in long_items:
        a = audit_item(it, "ceqa_long", ctx, long_space="coarse")
        cand = candidates(canon, it.get("evidence") or [])
        gold = [ev.get("page") for ev in (it.get("evidence") or []) if ev.get("page") is not None]
        row = dict(it)
        row["page_space"] = "coarse(7-29)"
        row["page_canonical"] = gold[0] if gold else None
        row["page_in_canonical_index"] = all(int(p) in canon_pages for p in gold) if gold else None
        row["page_candidates"] = cand
        if gold and int(gold[0]) in coarse_to_fine:
            row["page_equivalent_fine"] = coarse_to_fine[int(gold[0])]
        row["page_derivation"] = "inherited_from_v0_6_coarse_space"
        row["index_scenes"] = "data/ceqa/long_full/scenes_canonical.json"
        row["page_equivalence_ref"] = "data/ceqa/long_full/page_equivalence.json"
        row["dataset_version"] = "v0_7"
        finalize(row, a, "ceqa_long")
        add_time_base(row, "ceqa_long")
        long_out.append(row)

    write_jsonl(SHORT_OUT, short_out)
    write_jsonl(LONG_OUT, long_out)

    # ---------------- splits
    official_by_clip: dict[str, list[str]] = {}
    for it in short_items:
        official_by_clip.setdefault(str(it["clip"]), [])
        s = str(it["split"])
        if s not in official_by_clip[it["clip"]]:
            official_by_clip[str(it["clip"])].sort()
            official_by_clip[str(it["clip"])].append(s)
            official_by_clip[str(it["clip"])].sort()
    official_counts = {}
    for it in short_items:
        official_counts[str(it["split"])] = official_counts.get(str(it["split"]), 0) + 1

    clip_of_group = {c: g for g, meta in GROUPS.items() for c in meta["clips"]}
    group_assignment = {c: GROUP_SPLIT[clip_of_group[c]] for c in clip_of_group}
    moved = [
        {"id": it["id"], "clip": it["clip"], "official": it["split"], "group_split": group_assignment[it["clip"]]}
        for it in short_items
        if group_assignment.get(it["clip"]) and group_assignment[it["clip"]] != it["split"]
    ]
    group_counts = {}
    for it in short_items:
        d = group_assignment.get(it["clip"], "unassigned")
        group_counts[d] = group_counts.get(d, 0) + 1

    # 内容重合证据（来自审计，缺失时留空）
    overlap_evidence = []
    try:
        audit = json.loads((REPO_ROOT / "eval/results/audit_v1/audit.json").read_text(encoding="utf-8"))
        overlap_evidence = audit["leakage"]["clip_content_overlap"][:8]
        near_dup = {
            "short": audit["leakage"]["near_dup_short"]["n_pairs"],
            "long": audit["leakage"]["near_dup_long"]["n_pairs"],
        }
    except FileNotFoundError:
        near_dup = {}

    splits = {
        "schema_version": "1.0",
        "generated_at": now_iso(),
        "generator": "data/ceqa/build_v0_7.py",
        "n_items": {"short": len(short_out), "long": len(long_out)},
        "official_split": {
            "rule": "按片段划分，与 v0_6 完全一致（未改动）：dev = mooc_short + fudan_p1 + fudan_p6；"
                    "test = mooc_clip + fudan_p7 + fudan_p8 + fudan_p10",
            "by_clip": official_by_clip,
            "counts": official_counts,
            "status": "保留用于历史数字可比；**已知有事实级泄漏**，见 leakage_findings",
        },
        "group_split": {
            "rule": "按内容 group 划分（防泄漏方案）：同一 group 内所有片段只出现在一个 split；"
                    "group_split 与 official_split 不同，**两者不能混用**",
            "group_assignment": GROUP_SPLIT,
            "groups": GROUPS,
            "clip_assignment": group_assignment,
            "counts": group_counts,
            "n_items_moved_vs_official": len(moved),
            "moved_items": moved,
            "caveat": "本数据集只有一门课（复旦《人工智能导论》），group 切分只能消除“片段的剪切/重复”，"
                      "无法消除课程级先验；跨课程泛化仍未验证。",
        },
        "leakage_findings": {
            "clip_cross_split_official": [],  # 官方口径按片段切，无 clip 跨 split
            "fact_level_overlap_measured": overlap_evidence,
            "worst_pair": overlap_evidence[0] if overlap_evidence else None,
            "short_long_same_items": "长集 120 题 = 短集中 5 个 fudan 片段的 120 题重新计时（同一批题，不能合并统计）",
            "near_duplicate_pairs": near_dup,
        },
        "weak_label_policy": {
            "file": "data/ceqa/expanded/ceqa_expanded_v2.jsonl",
            "allowed_splits": ["train"],
            "never_evaluate": True,
            "note": "弱标注（weak_label=true, annotator=auto_weak）只可用于训练/检索索引；禁止出现于任何评测 test。",
        },
        "long_course": {
            "file": "data/ceqa/long/ceqa_long_v0_7.jsonl",
            "split": "沿用 v0_6 的 dev/test（dev 53 / test 67），与短集 fudan 子集是同一条 split",
            "page_index": "data/ceqa/long_full/scenes_canonical.json",
        },
    }
    write_json(SPLITS_OUT, splits)

    # ---------------- 控制台摘要
    print(f"[v0_7] short: {len(short_out)} 题 -> {SHORT_OUT}")
    print(f"[v0_7] long : {len(long_out)} 题 -> {LONG_OUT}")
    print(f"[v0_7] splits -> {SPLITS_OUT}")
    hard = lambda rows: sum(1 for r in rows if r["audit_status"] in ("error", "needs_human"))  # noqa: E731
    print(f"[v0_7] audit_status error/needs_human: short={hard(short_out)} long={hard(long_out)}")
    from collections import Counter
    print(f"[v0_7] audit_status short={dict(Counter(r['audit_status'] for r in short_out))} "
          f"long={dict(Counter(r['audit_status'] for r in long_out))}")
    print(f"[v0_7] 长题 gold page 全在 canonical 索引内: "
          f"{sum(1 for r in long_out if r['page_in_canonical_index'])}/{sum(1 for r in long_out if r['page_in_canonical_index'] is not None)}")
    print(f"[v0_7] group_split counts={group_counts} moved={len(moved)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
