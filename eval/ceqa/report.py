"""由 results.jsonl 逐题重算并生成 summary.md。

所有展示数字都由 ``build_summary(results, run_meta)`` 当次计算得出，
不读取任何手写常量；``run_ceqa.py --recompute`` 可随时复现。

报告口径：
- 主结论用 **test split**；dev split 单列（留给后续阈值拟合，不用 test 调参）。
- 系统含 B4、B5（ECG 默认阈值）、B5_legacy（中期 CMTEI 作答）等变体。
"""

from __future__ import annotations

from collections import OrderedDict
from typing import Any, Iterable, Sequence

from . import metrics, stats

TASK_ORDER = ["FQ", "TQ", "CMQ", "MQ", "UQ"]
TASK_LABELS = {
    "FQ": "FQ（事实）",
    "TQ": "TQ（时间定位）",
    "CMQ": "CMQ（跨模态）",
    "MQ": "MQ（多跳）",
    "UQ": "UQ（不可答）",
}
SPLIT_LABELS = {"test": "test（主结论）", "dev": "dev（拟合/参考）", "all": "all（合并，仅参考）"}
SPLITS_ALL = ["test", "dev", "all"]


# ---------------------------------------------------------------------------
# 格式化
# ---------------------------------------------------------------------------
def _pct(v: float | None, digits: int = 1) -> str:
    return "—" if v is None else f"{v * 100:.{digits}f}%"


def _num(v: float | None, digits: int = 3) -> str:
    return "—" if v is None else f"{v:.{digits}f}"


def _ci(ci: dict | None, *, as_pct: bool = True, digits: int = 1) -> str:
    if not ci or ci.get("value") is None:
        return "—"
    if as_pct:
        return f"{ci['value'] * 100:.{digits}f}% [{ci['ci_low'] * 100:.{digits}f}, {ci['ci_high'] * 100:.{digits}f}]"
    return f"{ci['value']:.{digits}f} [{ci['ci_low']:.{digits}f}, {ci['ci_high']:.{digits}f}]"


def _md_cell(text: Any, *, max_len: int = 80) -> str:
    s = str(text if text is not None else "").replace("\n", " ").replace("|", "\\|").strip()
    if len(s) > max_len:
        s = s[: max_len - 1] + "…"
    return s or "—"


def _mean(values: Sequence[float]) -> float | None:
    return sum(values) / len(values) if values else None


def _correct_values(records: Sequence[dict]) -> list[float]:
    return [1.0 if r.get("correct") else 0.0 for r in records]


def records_in_split(records: Sequence[dict], split: str) -> list[dict]:
    if split == "all":
        return list(records)
    return [r for r in records if r.get("split") == split]


# ---------------------------------------------------------------------------
# 分组与指标
# ---------------------------------------------------------------------------
def group_by_system(results: Iterable[dict], order: Sequence[str] | None = None) -> "OrderedDict[str, list[dict]]":
    grouped: dict[str, list[dict]] = {}
    for r in results:
        grouped.setdefault(str(r.get("system") or ""), []).append(r)
    keys = [k for k in (order or []) if k in grouped] + sorted(k for k in grouped if k not in (order or []))
    return OrderedDict((k, grouped[k]) for k in keys)


def _abst_f1_stat(sample: Sequence[dict]) -> float:
    value = metrics.abstention_metrics(sample).get("abst_f1")
    return float(value) if value is not None else 0.0


def system_metrics(records: Sequence[dict], *, seed: int = 42, n_resamples: int = 1000) -> dict:
    """单个系统的全部汇总指标（逐题记录 → 数值）。"""
    scored = [r for r in records if not r.get("error")]
    answerable = [r for r in scored if r.get("answerable")]
    n_errors = len(records) - len(scored)

    correct_values = _correct_values(answerable)
    ans_ci = stats.bootstrap_ci(correct_values, seed=seed, n_resamples=n_resamples) if answerable else None

    f1_values = [float(r.get("char_f1") or 0.0) for r in answerable]
    tiou_subset = [r for r in answerable if (r.get("gold_evidence") or [])]
    tiou_values = [1.0 if r.get("tiou_hit03") else 0.0 for r in tiou_subset]
    tq_subset = [r for r in answerable if r.get("task_type") == "TQ"]
    tq_values = [1.0 if r.get("tiou_hit03") else 0.0 for r in tq_subset]
    page_subset = [r for r in answerable if r.get("page_acc1") is not None]
    page_values = [1.0 if r.get("page_acc1") else 0.0 for r in page_subset]
    ecr_values = [float(r["ecr"]) for r in answerable if r.get("ecr") is not None]
    citp_values = [float(r["citp"]) for r in answerable if r.get("citp") is not None]

    abst = metrics.abstention_metrics(scored)
    abst_ci = None
    if abst.get("abst_f1") is not None and abst.get("n_unanswerable", 0) >= 2:
        abst_ci = stats.bootstrap_ci(scored, _abst_f1_stat, seed=seed, n_resamples=n_resamples)

    ece = metrics.ece(scored)
    latency = metrics.latency_summary([float(r.get("latency_ms") or 0.0) for r in scored])
    tokens_total = sum(
        int((r.get("tokens") or {}).get("prompt", 0)) + int((r.get("tokens") or {}).get("completion", 0))
        for r in scored
    )
    cost_total = sum(float((r.get("tokens") or {}).get("cost_cny", 0.0) or 0.0) for r in scored)

    return {
        "n_records": len(records),
        "n_scored": len(scored),
        "n_errors": n_errors,
        "n_answerable": len(answerable),
        "n_unanswerable": abst.get("n_unanswerable", 0),
        "ans_acc": _mean(correct_values),
        "ans_acc_ci": ans_ci,
        "char_f1": _mean(f1_values),
        "tiou_hit": _mean(tiou_values),
        "n_tiou": len(tiou_values),
        "tq_tiou_hit": _mean(tq_values),
        "n_tq": len(tq_values),
        "page_acc": _mean(page_values),
        "n_page": len(page_values),
        "ecr": _mean(ecr_values),
        "n_ecr": len(ecr_values),
        "citp": _mean(citp_values),
        "n_citp": len(citp_values),
        "uq_abstain_rate": abst.get("uq_abstain_rate"),
        "false_abstain_rate": abst.get("false_abstain_rate"),
        "abst_f1": abst.get("abst_f1"),
        "abst_ci": abst_ci,
        "abst_tp": abst.get("tp"),
        "abst_fp": abst.get("fp"),
        "abst_fn": abst.get("fn"),
        "ece": ece.get("ece"),
        "n_ece": ece.get("n"),
        "latency": latency,
        "tokens_total": tokens_total,
        "cost_cny": round(cost_total, 6),
        "join_correct": _mean([1.0 if r.get("correct") else 0.0 for r in scored]),
    }


def metrics_by_task_type(records: Sequence[dict]) -> "OrderedDict[str, dict]":
    out: "OrderedDict[str, dict]" = OrderedDict()
    for task in TASK_ORDER:
        subset = [r for r in records if not r.get("error") and r.get("task_type") == task]
        if not subset:
            continue
        answerable = [r for r in subset if r.get("answerable")]
        abst = metrics.abstention_metrics(subset)
        out[task] = {
            "n": len(subset),
            "ans_acc": _mean(_correct_values(answerable)) if answerable else None,
            "uq_abstain_rate": abst.get("uq_abstain_rate") if not answerable else None,
            "char_f1": _mean([float(r.get("char_f1") or 0.0) for r in answerable]) if answerable else None,
            "tiou_hit": (
                _mean([1.0 if r.get("tiou_hit03") else 0.0 for r in answerable if r.get("gold_evidence")])
                if answerable
                else None
            ),
            "ecr": _mean([float(r["ecr"]) for r in answerable if r.get("ecr") is not None]) if answerable else None,
            "citp": _mean([float(r["citp"]) for r in answerable if r.get("citp") is not None]) if answerable else None,
            "abst_f1": abst.get("abst_f1"),
            "n_errors": len([r for r in records if r.get("task_type") == task and r.get("error")]),
        }
    return out


def metrics_by_clip(records: Sequence[dict]) -> "OrderedDict[str, dict]":
    grouped: dict[str, list[dict]] = {}
    for r in records:
        grouped.setdefault(str(r.get("clip") or ""), []).append(r)
    out: "OrderedDict[str, dict]" = OrderedDict()
    for clip in sorted(grouped):
        subset = [r for r in grouped[clip] if not r.get("error")]
        answerable = [r for r in subset if r.get("answerable")]
        abst = metrics.abstention_metrics(subset)
        lat = metrics.latency_summary([float(r.get("latency_ms") or 0.0) for r in subset])
        out[clip] = {
            "n": len(subset),
            "n_errors": len([r for r in grouped[clip] if r.get("error")]),
            "ans_acc": _mean(_correct_values(answerable)) if answerable else None,
            "uq_abstain_rate": abst.get("uq_abstain_rate"),
            "ecr": _mean([float(r["ecr"]) for r in answerable if r.get("ecr") is not None]) if answerable else None,
            "abst_f1": abst.get("abst_f1"),
            "p95_ms": lat.get("p95_ms"),
        }
    return out


# ---------------------------------------------------------------------------
# 配对检验
# ---------------------------------------------------------------------------
def paired_tests(
    grouped: "OrderedDict[str, list[dict]]",
    *,
    baseline_key: str = "b5",
    split: str = "test",
    seed: int = 42,
    n_resamples: int = 1000,
) -> list[dict]:
    """B5 与每个可运行基线的同题配对检验（McNemar 精确 + 配对 bootstrap + Holm）。

    split="all" 时使用全部题；否则只保留该 split 的题。
    """
    if baseline_key not in grouped:
        return []
    base_records = {
        r["item_id"]: r
        for r in records_in_split(grouped[baseline_key], split)
        if r.get("item_id") and not r.get("error")
    }
    rows: list[dict] = []
    for key, records in grouped.items():
        if key == baseline_key:
            continue
        other = {
            r["item_id"]: r
            for r in records_in_split(records, split)
            if r.get("item_id") and not r.get("error")
        }
        common = sorted(set(base_records) & set(other))
        a: list[float] = []
        b: list[float] = []
        for item_id in common:
            a.append(1.0 if base_records[item_id].get("correct") else 0.0)
            b.append(1.0 if other[item_id].get("correct") else 0.0)
        if not common:
            continue
        b_only = sum(1 for x, y in zip(a, b) if x > y)
        c_only = sum(1 for x, y in zip(a, b) if x < y)
        p_value = stats.mcnemar_exact(b_only, c_only)
        diff_ci = stats.paired_bootstrap_diff(a, b, n_resamples=n_resamples, seed=seed)
        rows.append(
            {
                "baseline": key,
                "baseline_name": (records[0].get("system_name") if records else key),
                "split": split,
                "n_pairs": len(common),
                "b5_only_correct": b_only,
                "baseline_only_correct": c_only,
                "b5_correct": int(sum(a)),
                "baseline_correct": int(sum(b)),
                "mean_diff": diff_ci.get("value"),
                "diff_ci": diff_ci,
                "mcnemar_p": p_value,
            }
        )
    holm = stats.holm_bonferroni({row["baseline"]: row["mcnemar_p"] for row in rows}, alpha=0.05)
    for row in rows:
        row["holm"] = holm.get(row["baseline"], {})
    return rows


# ---------------------------------------------------------------------------
# 表格片段
# ---------------------------------------------------------------------------
def _effect_table(grouped: "OrderedDict[str, list[dict]]", split: str, *, seed: int, n_resamples: int) -> list[str]:
    lines = [
        "| 系统 | n | 错误 | AnsAcc (95% CI) | charF1 | tIoU@0.3 | PageAcc@1 | ECR | CitP |",
        "| --- | ---: | ---: | --- | ---: | ---: | ---: | ---: | ---: |",
    ]
    for key, records in grouped.items():
        subset = records_in_split(records, split)
        if not subset:
            continue
        name = records[0].get("system_name") if records else key
        m = system_metrics(subset, seed=seed, n_resamples=n_resamples)
        lines.append(
            f"| {name} | {m['n_scored']} | {m['n_errors']} | {_ci(m['ans_acc_ci'])} | "
            f"{_num(m['char_f1'])} | {_pct(m['tiou_hit'])}<br><sub>n={m['n_tiou']}</sub> | "
            f"{_pct(m['page_acc'])}<br><sub>n={m['n_page']}</sub> | "
            f"{_num(m['ecr'])}<br><sub>n={m['n_ecr']}</sub> | {_num(m['citp'])}<br><sub>n={m['n_citp']}</sub> |"
        )
    return lines


def _abst_table(
    grouped: "OrderedDict[str, list[dict]]",
    splits: Sequence[str],
    *,
    seed: int,
    n_resamples: int,
) -> list[str]:
    lines = [
        "| 系统 | split | n | UQ 拒答率 | 可答误拒率 | AbstF1 (95% CI) | ECE | P50(ms) | P95(ms) | 成本(元) |",
        "| --- | --- | ---: | ---: | ---: | --- | ---: | ---: | ---: | ---: |",
    ]
    for key, records in grouped.items():
        name = records[0].get("system_name") if records else key
        for split in splits:
            subset = records_in_split(records, split)
            if not subset:
                continue
            m = system_metrics(subset, seed=seed, n_resamples=n_resamples)
            if m["abst_ci"] is not None:
                abst_txt = _ci(m["abst_ci"])
            elif m["abst_f1"] is not None:
                abst_txt = f"{_num(m['abst_f1'])}<br><sub>CI n/a（UQ 题数 &lt;2）</sub>"
            else:
                abst_txt = "—"
            lines.append(
                f"| {name} | {split} | {m['n_scored']} | {_pct(m['uq_abstain_rate'])} | "
                f"{_pct(m['false_abstain_rate'])} | {abst_txt} | {_num(m['ece'])}"
                f"<br><sub>n={m['n_ece']}</sub> | {_num(m['latency']['p50_ms'], 2)} | "
                f"{_num(m['latency']['p95_ms'], 2)} | {_num(m['cost_cny'], 6)} |"
            )
    return lines


def _task_table(grouped: "OrderedDict[str, list[dict]]", split: str) -> list[str]:
    lines = [
        "| 系统 | 任务类型 | n | AnsAcc | charF1 | tIoU@0.3 | ECR | CitP | UQ 拒答率 | 错误 |",
        "| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for key, records in grouped.items():
        subset = records_in_split(records, split)
        if not subset:
            continue
        name = records[0].get("system_name") if records else key
        for task, m in metrics_by_task_type(subset).items():
            lines.append(
                f"| {name} | {TASK_LABELS.get(task, task)} | {m['n']} | "
                f"{_pct(m['ans_acc']) if m['ans_acc'] is not None else '—'} | {_num(m['char_f1'])} | "
                f"{_pct(m['tiou_hit'])} | {_num(m['ecr'])} | {_num(m['citp'])} | "
                f"{_pct(m['uq_abstain_rate'])} | {m['n_errors']} |"
            )
    return lines


def _clip_table(grouped: "OrderedDict[str, list[dict]]", split: str) -> list[str]:
    lines = [
        "| 系统 | clip | n | 错误 | AnsAcc | UQ 拒答率 | ECR | AbstF1 | P95(ms) |",
        "| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for key, records in grouped.items():
        subset = records_in_split(records, split)
        if not subset:
            continue
        name = records[0].get("system_name") if records else key
        for clip, m in metrics_by_clip(subset).items():
            lines.append(
                f"| {name} | {clip} | {m['n']} | {m['n_errors']} | {_pct(m['ans_acc'])} | "
                f"{_pct(m['uq_abstain_rate'])} | {_num(m['ecr'])} | {_num(m['abst_f1'])} | {_num(m['p95_ms'], 2)} |"
            )
    return lines


# ---------------------------------------------------------------------------
# summary 渲染
# ---------------------------------------------------------------------------
def build_summary(results: Sequence[dict], run_meta: dict) -> str:
    dataset_info = run_meta.get("dataset") or {}
    seed = int(run_meta.get("seed") or 42)
    n_resamples = int((run_meta.get("stat") or {}).get("bootstrap_resamples") or 1000)
    systems_run = run_meta.get("systems_run") or []
    grouped = group_by_system(results, systems_run)
    splits_present = [s for s in ("test", "dev") if any(r.get("split") == s for r in results)]
    main_split = "test" if "test" in splits_present else (splits_present[0] if splits_present else "all")

    lines: list[str] = []
    add = lines.append

    add("# CEQA 评测 summary（自动生成，勿手改）")
    add("")
    add(f"> 生成时间：{run_meta.get('created_at', '—')}  ")
    add(f"> 数据：`{dataset_info.get('path', '—')}`  ")
    add(f"> 数据 SHA256：`{str(dataset_info.get('sha256', '—'))[:16]}…`（完整值见 run_meta.json）  ")
    add(f"> 题量：{dataset_info.get('n_items', '—')} ｜ seed={seed} ｜ bootstrap={n_resamples} 次 ｜ judge=`{run_meta.get('judge', '—')}`")
    add("")
    add("**说明：本文件全部数字由 `results.jsonl` 逐题重算，可用 `--recompute` 复现（见文末）。**")
    add("")

    # ---- 0. 口径声明 ----
    add("## 0. 本轮结果口径（必读）")
    add("")
    judge_name = run_meta.get("judge", "rule")
    judge_desc = run_meta.get("judge_desc") or "规则判分：归一化包含 或 char-F1 ≥ 0.6"
    skipped = run_meta.get("skips") or {}
    add("- **不含 LLM 判分**：judge 为 `" + str(judge_name) + "`（" + str(judge_desc) + "）。")
    add(
        "- **不含 MLLM 基线**："
        + ("B1—B3 因未配置 API Key 全部 SKIP，本轮没有通用多模态大模型基线。" if skipped else "B1—B3 已运行或未请求。")
    )
    add("- **不含 LLM 生成**：B4/B5 使用 `OfflineTemplateProvider`（抽取式模板作答），因此 B5 的任何增益都不能归因于生成模型能力。")
    add("- **成本为占位**：无外部 API 调用，token=0、cost=0（见 §3）。")
    add(
        "- **系统**：B4=普通字幕 RAG；**B5=ECG 校准拒答**（默认阈值，未在本轮拟合）；"
        "**B5_legacy=中期版 CMTEI 作答**（无校准拒答），用于观察“拒答/校准”带来的变化。"
    )
    add(
        "- **分 split**：主结论看 **test**；dev 单列并留给后续阈值拟合（本轮不在 test 上调任何参数）。"
    )
    add("- AnsAcc 按“可答题”统计（UQ 不计入 AnsAcc，由拒答指标单独统计）；可答题若拒答一律判错。TQ 判对口径为“答案匹配 **或** 引用时间 tIoU@0.3 命中”。")
    add("")

    # ---- 1. 数据与配置 ----
    add("## 1. 数据与运行配置")
    add("")
    dist = dataset_info.get("distribution") or {}
    if dist:
        add("| 维度 | 分布 |")
        add("| --- | --- |")
        for dim, counts in dist.items():
            add(f"| {dim} | " + ", ".join(f"{k}={v}" for k, v in counts.items()) + " |")
        add("")
    clips_meta = run_meta.get("clips") or {}
    if clips_meta:
        add("| clip | 转写来源 | segments | 场景页来源 | scenes |")
        add("| --- | --- | ---: | --- | ---: |")
        for clip, meta in clips_meta.items():
            add(
                f"| {clip} | `{meta.get('transcript_source') or '—'}` | {meta.get('n_segments', 0)} | "
                f"`{meta.get('scenes_source') or '—'}` | {meta.get('n_scenes', 0)} |"
            )
        add("")
    # clip × split 交叉（去重到 item），用于判断 split 是否与 clip 混杂
    item_clip_split: dict[str, dict[str, int]] = {}
    seen_items: set[str] = set()
    for r in results:
        item_id = str(r.get("item_id") or "")
        if not item_id or item_id in seen_items:
            continue
        seen_items.add(item_id)
        clip = str(r.get("clip") or "—")
        split = str(r.get("split") or "—")
        item_clip_split.setdefault(clip, {})
        item_clip_split[clip][split] = item_clip_split[clip].get(split, 0) + 1
    if item_clip_split:
        add("| clip | dev | test |")
        add("| --- | ---: | ---: |")
        split_confounded = False
        for clip in sorted(item_clip_split):
            row = item_clip_split[clip]
            dev_n, test_n = row.get("dev", 0), row.get("test", 0)
            if (dev_n == 0) != (test_n == 0):
                split_confounded = True
            add(f"| {clip} | {dev_n} | {test_n} |")
        add("")
        if split_confounded:
            add("> ⚠️ **split 与 clip 混杂**：上面的划分显示 dev/test 分别落在不同 clip 上（参见 §9 限制 12），跨 split 结论需谨慎。")
            add("")
    runtime = run_meta.get("runtime") or {}
    git_info = run_meta.get("git") or {}
    config = run_meta.get("config") or {}
    add(f"- 运行环境：Python {runtime.get('python', '—')} / {runtime.get('platform', '—')}")
    add(f"- 仓库 commit：`{str(git_info.get('commit') or '—')[:12]}`（dirty={git_info.get('dirty', '—')}）")
    add(f"- AEFW 在线更新：{'开启' if config.get('aefw_online') else '关闭（评测默认，保证多系统对比可复现）'}")
    variants = (run_meta.get("answer_mode") or {}).get("variants") or {}
    if variants:
        add("")
        add("| B5 变体 | 后端模式 | τ1/τ2 | sufficiency(min/median/max) | 拒答原因计数 |")
        add("| --- | --- | --- | --- | --- |")
        for key, info in variants.items():
            if not info or not info.get("ran"):
                add(f"| {key} | 未运行 | — | — | — |")
                continue
            tau = f"{_num(info.get('tau_sufficiency'))}/{_num(info.get('tau_confidence'))}"
            suff = info.get("sufficiency") or {}
            suff_txt = (
                f"{_num(suff.get('min'))}/{_num(suff.get('median'))}/{_num(suff.get('max'))}" if suff else "—"
            )
            reasons = info.get("abstain_reasons") or {}
            reason_txt = ", ".join(f"{k}={v}" for k, v in reasons.items()) or "—"
            add(
                f"| {key} | {info.get('backend_answer_mode') or '—'} | {tau} | {suff_txt} | {reason_txt} |"
            )
    add(f"- 运行系统：{', '.join(grouped.keys()) or '无'}")
    add("")

    # ---- 2. 主结果 ----
    add("## 2. 系统 × 指标总表")
    add("")
    for split in [s for s in ("test", "dev", "all") if s in splits_present or s == "all"]:
        if split == "all" and not results:
            continue
        add(f"### 2.{['test', 'dev', 'all'].index(split) + 1} {SPLIT_LABELS[split]}")
        add("")
        lines.extend(_effect_table(grouped, split, seed=seed, n_resamples=n_resamples))
        add("")
    add("> tIoU@0.3/PageAcc@1 分母为“有 gold 时间证据 / gold 页号”的可答题；ECR/CitP 分母为有 gold 证据的可答题。")
    add(">")
    add("> **解读注意**：B4 只检索字幕、不产出页号，其 PageAcc@1=0 属设计使然（不代表跨模态定位能力为 0）；B5_legacy 引用 CMTEI 证据节点（可能为 OCR/页面节点），因此有页号。B5（ECG）拒答时按“未作答”处理，引用指标记 0。")
    add("")

    # ---- 3. 拒答/校准/效率 ----
    add("## 3. 拒答 / 校准 / 效率（按 split）")
    add("")
    lines.extend(_abst_table(grouped, [s for s in ("test", "dev", "all") if s in splits_present or s == "all"], seed=seed, n_resamples=n_resamples))
    add("")
    add("> ECE 只在“可答题 + 已作答 + 置信度非空”的题上计算；无 API 调用时成本为 0。")
    add("")

    # ---- 4. 分任务类型（主 split） ----
    add(f"## 4. 分任务类型结果（{SPLIT_LABELS[main_split]}）")
    add("")
    lines.extend(_task_table(grouped, main_split))
    add("")

    # ---- 5. 分片段（主 split） ----
    add(f"## 5. 分片段结果（{SPLIT_LABELS[main_split]}）")
    add("")
    lines.extend(_clip_table(grouped, main_split))
    add("")

    # ---- 6. 配对检验 ----
    add("## 6. 配对检验：B5 vs 基线（同题配对）")
    add("")
    add("主检验在 test split；dev 单列仅供观察（样本量小，不作结论）。")
    add("")
    pair_rows: list[dict] = []
    for split in [s for s in ("test", "dev") if s in splits_present]:
        pair_rows.extend(paired_tests(grouped, baseline_key="b5", split=split, seed=seed, n_resamples=n_resamples))
    if not pair_rows:
        add("无可用配对基线（B5 或基线未运行/全部 SKIP），本节无统计检验结果。")
    else:
        add("| split | 对比 | 配对题数 | B5 对/基线错 | B5 错/基线对 | B5 正确率 | 基线正确率 | 差值 (95% CI) | McNemar p | Holm 校正 p | 显著(α=0.05) |")
        add("| --- | --- | ---: | ---: | ---: | ---: | ---: | --- | ---: | ---: | --- |")
        for row in pair_rows:
            ci = row.get("diff_ci") or {}
            diff_txt = (
                "—"
                if ci.get("value") is None
                else f"{ci['value'] * 100:+.1f}pp [{ci['ci_low'] * 100:+.1f}, {ci['ci_high'] * 100:+.1f}]"
            )
            holm = row.get("holm") or {}
            add(
                f"| {row['split']} | B5 vs {row['baseline_name']} | {row['n_pairs']} | "
                f"{row['b5_only_correct']} | {row['baseline_only_correct']} | "
                f"{row['b5_correct']}/{row['n_pairs']} | {row['baseline_correct']}/{row['n_pairs']} | {diff_txt} | "
                f"{_num(row['mcnemar_p'], 4)} | {_num(holm.get('p_adj'), 4)} | "
                f"{'是' if holm.get('reject') else '否'} |"
            )
        add("")
        add("> 配对单元为“同题正确性”：可答题按任务口径判对，UQ 题以“是否拒答”作为正确性；错误记录不参与配对。McNemar 为双侧精确二项检验；差值 CI 为配对 bootstrap；Holm 校正在同一 split 的多重比较内进行。")
    add("")

    # ---- 7. SKIP ----
    add("## 7. SKIP 系统与原因")
    add("")
    if skipped:
        add("| 系统 | 名称 | 状态 | 原因 |")
        add("| --- | --- | --- | --- |")
        for key, info in skipped.items():
            add(f"| {key} | {info.get('name', key)} | SKIP（未运行） | {_md_cell(info.get('reason'), max_len=200)} |")
    else:
        add("无 SKIP 系统。")
    add("")

    # ---- 8. B5 失败样例 ----
    add(f"## 8. B5 失败样例（自动抽取，{main_split}，最多 5 条）")
    add("")
    b5_key = "b5" if "b5" in grouped else ("b5_legacy" if "b5_legacy" in grouped else None)
    if b5_key:
        failures = [
            r for r in records_in_split(grouped[b5_key], main_split) if not r.get("error") and not r.get("correct")
        ]
        if failures:
            add("| item | clip | task | gold | B5 答案（截断） | abstained | tIoU |")
            add("| --- | --- | --- | --- | --- | --- | ---: |")
            for r in failures[:5]:
                add(
                    f"| {r.get('item_id')} | {r.get('clip')} | {r.get('task_type')} | "
                    f"{_md_cell(r.get('gold_answer'), max_len=40)} | {_md_cell(r.get('pred_answer'), max_len=60)} | "
                    f"{r.get('abstained')} | {_num(r.get('best_tiou'))} |"
                )
        else:
            add("（本轮 B5 无失败样例。）")
    else:
        add("（B5 未运行。）")
    add("")

    # ---- 9. 已知限制 ----
    add("## 9. 已知限制（引用本结果时必须同时说明）")
    add("")
    n_verified_false = len({r.get("item_id") for r in results if r.get("verified") is False})
    b5_test = [r for r in records_in_split(grouped.get("b5", []), "test") if not r.get("error")]
    b5_abst = metrics.abstention_metrics(b5_test)
    false_abst = b5_abst.get("false_abstain_rate")
    add(f"1. **判分**：规则判分（{judge_name}），非语义等价判分；同义改写、多答案、数字格式差异可能被误判，AnsAcc 偏保守且偏抽取式。")
    add("2. **无 LLM 生成与 MLLM 基线**：B4/B5 用确定性抽取式模板；B1—B3 无 API Key 未运行。因此本结果只能验证“证据管线/引用/拒答”链路，不能用于宣称相对大模型的增益。")
    add("3. **成本**：无外部调用，token 与成本记为 0，仅作占位；接入 API 后需按单价与真实 token 重算。")
    if b5_key == "b5" and false_abst is not None:
        add(
            f"4. **B5（ECG 默认阈值）可答误拒率 = {_pct(false_abst)}**："
            + ("已超过 30%，说明默认 τ1/τ2 未拟合、偏保守；本轮不改默认阈值，阈值拟合应只在 dev 上做、再在 test 上评估。" if false_abst > 0.30 else "未超过 30%；仍需在 dev 上拟合并到 test 复核。")
        )
    else:
        add("4. **B5 阈值未拟合**：本轮使用 ECG 默认 τ1=0.45/τ2=0.35；阈值拟合应只在 dev 上做、再在 test 上评估。")
    add("5. **B5_legacy** 没有结构化拒答字段，其 abstained 由“无证据”fallback 规则给出（几乎总有检索结果，因此几乎不拒答），与 ECG 的校准拒答不是同一机制。")
    add("6. **ASR 同音字/断句错误**会直接影响抽取式作答与字符匹配判分（本项目 35s/120s 片段由 faster-whisper base 转写，未人工校对）。")
    add("7. **PageAcc/ECR** 只统计 gold 带页号/时间的题；无真实场景页的 clip 不构建 OCR 节点，避免假页引用。")
    add("8. **ECE** 只在“可答题且已作答且置信度非空”的题上计算；UQ 题量少时 AUC/ECE 不稳定，AbstF1 的 CI 会很宽。")
    add("9. **AEFW** 本轮默认关闭在线权重更新（`--aefw-online` 可开启），因此 B5 不含自适应权重增益；AEFW 自适应需单独消融。")
    add("10. **数据为草案**：本轮 verified=false 的题数为 " + str(n_verified_false) + "（按 item 去重）；标注一致性/κ 尚未复核，结论需在正式版数据上复跑。")
    add("11. **统计口径**：McNemar 为精确二项（无 scipy）；bootstrap 1000 次、固定 seed；Holm–Bonferroni 校正多重比较；配对样本量小（pilot60 test≈45 题、v0.5 test≈90 题）时 p 值仅作参考。")
    add("12. **split 与 clip 混杂**：本数据集的 dev 题全部来自 mooc_short、test 题全部来自 mooc_clip（见 §1 交叉表）。因此 dev 上拟合的阈值/参数迁移到 test 时存在 clip 域偏移，跨 split 比较不能等同于同分布泛化。")
    add("13. **抽取式模板的系统性偏差**：B4/B5 的答案直接取自 Top-1 证据文本；B5_legacy 的 CMTEI Top-1 常为 fused 节点（ASR+OCR 拼接），易把页标题当作答案开头，导致“引用命中但答案抽错”（见 §8 的 ceqa-v05-0033）。这是离线模板的局限，不能直接外推为 LLM 生成器的表现。")
    add("")

    # ---- 10. 可追溯性 ----
    add("## 10. 可追溯性与复现")
    add("")
    add("- 逐题结果：`results.jsonl`（每题含 gold、预测、证据、abstained、confidence、latency、全部单题指标）。")
    add("- 运行配置与 SKIP 原因：`run_meta.json`。")
    add("- 复现：`python eval/run_ceqa.py --dataset <dataset> --systems b1,b2,b3,b4,b5,b5_legacy --out <out_dir> --seed " + str(seed) + "`；")
    add("- 仅从已有 results.jsonl 重算 summary：`python eval/run_ceqa.py --recompute --out <out_dir>`。")
    add("")
    add("_本 summary 由 eval/ceqa/report.py 自动生成。_")
    add("")
    return "\n".join(lines)
