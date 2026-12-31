#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""CEQA 统计协议执行器（W2）。

读取一个或多个 `eval/results/<run>/results.jsonl`，输出可核查的统计产物到
`eval/results/stats_v1/`：

- table_main.md        每个系统 × 指标的点估计 / n / 95%CI（百分位 + BCa）/ 分层
- table_paired.md      系统两两配对 Δ + 95%CI + McNemar(或置换) p + Holm + 判定
- table_power.md       当前样本量下的 MDE（最小可检测效应）与所需样本量
- table_calibration.md ECE / Brier / AUROC / AURC / 风险-覆盖（置信度口径单列）
- table_page_scope.md  长课页号口径敏感性阶梯 + A/B 变体的配对检验
- stability.json       seed ∈ {1,7,13,42,101} 下 CI 的波动
- judge_disagreement.json  规则判分 vs 严格判分的逐题一致性与分歧清单
- stats_raw.json       本次计算的全部原始数字（供其他同学复用，勿手改）

设计原则（与 docs/ceqa/STATS_PROTOCOL.md 一致）：
1. 只报真实算出来的数字；算不出来（分母为 0、置信度缺失、不可检验）就写 NA 并说明原因。
2. 分母严格对齐 `eval/ceqa/metrics.py` / `eval/report.py` 的实现，不另造口径。
3. 长课（n=55）与 v0.6（n=131）**不合并**报告，各自成表并标 n。
4. 长课 PageAcc 在页号空间统一前**不得**用于对外结论（见 table_page_scope.md）。

用法：
    $env:PYTHONPATH="backend;."
    backend\\.venv\\Scripts\\python.exe eval\\run_stats.py
    backend\\.venv\\Scripts\\python.exe eval\\run_stats.py --split test --n-resamples 2000
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path
from typing import Callable, Iterable, Sequence

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
_BACKEND = ROOT / "backend"
if _BACKEND.exists() and str(_BACKEND) not in sys.path:
    sys.path.insert(0, str(_BACKEND))

from eval.ceqa import metrics, stats  # noqa: E402


# ===========================================================================
# 数据集登记表
# ===========================================================================
# page_status:
#   "ok"          页号口径干净，可直接引用
#   "legacy_union" 长课旧口径（粗页 7-29 + 细页 100-257 双命名空间），页指标不可对外
#   "canon"       长课变体 A（删除与粗页重叠的细页副本，节点 181→122）
#   "alias"       长课变体 B（细页号别名重映射到粗页，节点仍 181）
DATASETS: list[dict] = [
    {
        "key": "v06",
        "dir": "eval/results/final_v06",
        "label": "v0.6 短课（MOOC + Fudan 片段）",
        "page_status": "ok",
        "note": "主结论数据集；test n=157，可答 131。",
    },
    {
        "key": "long_union",
        "dir": "eval/results/final_long",
        "label": "长课（旧 union scenes，双页号）",
        "page_status": "legacy_union",
        "note": "页号空间未统一，PageAcc 仅作缺陷例证，不得对外结论。",
    },
    {
        "key": "long_canon",
        "dir": "eval/results/lead_canon_long",
        "label": "长课（变体 A：删重复细页，节点 181→122）",
        "page_status": "canon",
        "note": "长课页指标的推荐口径；仅含 b5_prf / b5_prf_learned。",
    },
    {
        "key": "long_alias",
        "dir": "eval/results/lead_alias_long",
        "label": "长课（变体 B：细页号别名重映射，节点 181）",
        "page_status": "alias",
        "note": "页号空间统一但时间粒度仍细；与 A 是同一维度的不同取舍。",
    },
]

SCENES_LONG = ROOT / "data" / "ceqa" / "long_full" / "scenes_full_union.json"
OUT_DIR = ROOT / "eval" / "results" / "stats_v1"

SEEDS = (1, 7, 13, 42, 101)


# ===========================================================================
# 指标定义（分母严格对齐 metrics.py / report.py）
# ===========================================================================
def _scored(r: dict) -> bool:
    return not r.get("error")


def v_ansacc(r: dict) -> float | None:
    """AnsAcc：分母 = 可答题（不含 error）。拒答的可答题计错（task_correct）。"""
    if not _scored(r) or not r.get("answerable"):
        return None
    return 1.0 if r.get("correct") else 0.0


def v_charf1(r: dict) -> float | None:
    if not _scored(r) or not r.get("answerable"):
        return None
    return float(r.get("char_f1") or 0.0)


def v_tiou(r: dict) -> float | None:
    """tIoU@0.3：分母 = 有 gold 证据的可答题（与 report.system_metrics 一致）。"""
    if not _scored(r) or not r.get("answerable") or not (r.get("gold_evidence") or []):
        return None
    return 1.0 if r.get("tiou_hit03") else 0.0


def v_page(r: dict) -> float | None:
    """PageAcc@1：分母 = gold 带页号的可答题（page_acc1 is not None）。"""
    if not _scored(r) or not r.get("answerable") or r.get("page_acc1") is None:
        return None
    return 1.0 if r.get("page_acc1") else 0.0


def v_ecr(r: dict) -> float | None:
    if not _scored(r) or not r.get("answerable") or r.get("ecr") is None:
        return None
    return float(r["ecr"])


def v_citp(r: dict) -> float | None:
    if not _scored(r) or not r.get("answerable") or r.get("citp") is None:
        return None
    return float(r["citp"])


def v_uq_abstain(r: dict) -> float | None:
    if not _scored(r) or r.get("answerable"):
        return None
    return 1.0 if r.get("abstained") else 0.0


def v_false_abstain(r: dict) -> float | None:
    if not _scored(r) or not r.get("answerable"):
        return None
    return 1.0 if r.get("abstained") else 0.0


def _abst_f1_of(records: Sequence[dict]) -> float:
    val = metrics.abstention_metrics(records).get("abst_f1")
    return float(val) if val is not None else 0.0


class Metric:
    """一个可 bootstrap 的指标。

    kind:
      - "binary"      逐题 0/1 → 配对可用 McNemar 精确检验
      - "continuous"  逐题实数 → 配对用符号翻转置换检验
      - "record_stat" 依赖整个记录集合（如 AbstF1）→ 只能整表 bootstrap，配对记 NA
    """

    def __init__(self, name: str, kind: str, value: Callable[[dict], float | None] | None,
                 *, denominator: str, note: str = "", stat_fn: Callable[[Sequence[dict]], float] | None = None):
        self.name = name
        self.kind = kind
        self.value = value
        self.denominator = denominator
        self.note = note
        self.stat_fn = stat_fn

    def values(self, records: Sequence[dict]) -> list[float]:
        if self.value is None:
            return []
        out: list[float] = []
        for r in records:
            v = self.value(r)
            if v is not None:
                out.append(float(v))
        return out


METRICS: list[Metric] = [
    Metric("AnsAcc", "binary", v_ansacc, denominator="可答题",
           note="可答题拒答计错；TQ 判对 = 答案匹配 或 引用时间 tIoU≥0.3"),
    Metric("charF1", "continuous", v_charf1, denominator="可答题"),
    Metric("tIoU@0.3", "binary", v_tiou, denominator="有 gold 时间的可答题"),
    Metric("PageAcc@1", "binary", v_page, denominator="gold 带页号的可答题"),
    Metric("ECR", "continuous", v_ecr, denominator="有 gold 证据的可答题"),
    Metric("CitP", "continuous", v_citp, denominator="有 gold 证据的可答题"),
    Metric("UQ拒答率", "binary", v_uq_abstain, denominator="不可答题"),
    Metric("可答误拒率", "binary", v_false_abstain, denominator="可答题"),
    Metric("AbstF1", "record_stat", None, denominator="全部非 error 记录",
           note="以拒答为正类的 F1；依赖 tp/fp/fn 三格，无法逐题配对 → 配对检验记 NA",
           stat_fn=_abst_f1_of),
]

METRIC_BY_NAME = {m.name: m for m in METRICS}
PRIMARY_METRICS = ("AnsAcc", "charF1", "tIoU@0.3", "ECR", "PageAcc@1")

# 显示口径：(是否按百分比显示, 小数位)。所有指标本身都是 0–1 的量，
# charF1 很小（0.05–0.09），给 2 位小数才看得见差别。
DISPLAY: dict[str, tuple[bool, int]] = {
    "AnsAcc": (True, 1),
    "charF1": (True, 2),
    "tIoU@0.3": (True, 1),
    "PageAcc@1": (True, 1),
    "ECR": (True, 1),
    "CitP": (True, 1),
    "UQ拒答率": (True, 1),
    "可答误拒率": (True, 1),
    "AbstF1": (True, 1),
}


def disp(metric_name: str) -> tuple[bool, int]:
    return DISPLAY.get(metric_name, (True, 1))


# ===========================================================================
# IO / 基础工具
# ===========================================================================
def read_jsonl(path: Path) -> list[dict]:
    rows: list[dict] = []
    with path.open(encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if line:
                rows.append(json.loads(line))
    return rows


def load_dataset(spec: dict, split: str) -> dict | None:
    path = ROOT / spec["dir"] / "results.jsonl"
    if not path.exists():
        return None
    all_records = read_jsonl(path)
    records = all_records
    if split != "all":
        records = [r for r in records if r.get("split") == split]
    if not records:
        return None
    by_sys: dict[str, list[dict]] = {}
    for r in records:
        by_sys.setdefault(str(r.get("system") or ""), []).append(r)
    meta_path = ROOT / spec["dir"] / "run_meta.json"
    meta = json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.exists() else {}
    return {
        "spec": spec,
        "key": spec["key"],
        "records": records,
        "all_records": all_records,
        "by_system": by_sys,
        "systems": sorted(by_sys),
        "run_id": (records[0].get("run_id") if records else None),
        "meta": meta,
    }


def system_label(records: Sequence[dict], key: str) -> str:
    for r in records:
        if r.get("system_name"):
            return str(r["system_name"])
    return key


def pct(v: float | None, digits: int = 1) -> str:
    if v is None:
        return "NA"
    return f"{v * 100:.{digits}f}%"


def num(v: float | None, digits: int = 3) -> str:
    if v is None:
        return "NA"
    return f"{v:.{digits}f}"


def ci_txt(lo: float | None, hi: float | None, *, as_pct: bool = True, digits: int = 1) -> str:
    if lo is None or hi is None:
        return "NA"
    if as_pct:
        return f"[{lo * 100:.{digits}f}, {hi * 100:.{digits}f}]"
    return f"[{lo:.{digits}f}, {hi:.{digits}f}]"


def fmt_p(p: float | None) -> str:
    if p is None:
        return "NA"
    if p < 1e-4:
        return f"{p:.2e}"
    return f"{p:.4f}"


def fmt_signed(v: float | None, *, as_pct: bool = True, digits: int = 1) -> str:
    if v is None:
        return "NA"
    if as_pct:
        return f"{v * 100:+.{digits}f}"
    return f"{v:+.{digits}f}"


def md_table(headers: Sequence[str], rows: Iterable[Sequence[str]]) -> list[str]:
    out = ["| " + " | ".join(headers) + " |",
           "| " + " | ".join("---" for _ in headers) + " |"]
    for r in rows:
        out.append("| " + " | ".join(str(x) for x in r) + " |")
    return out


# ===========================================================================
# 主表：点估计 + 双 CI
# ===========================================================================
def single_metric(
    records: Sequence[dict],
    metric: Metric,
    *,
    n_resamples: int,
    seed: int,
) -> dict:
    """一个系统 × 一个指标的完整统计（百分位 CI + BCa CI）。"""
    if metric.kind == "record_stat":
        items = [r for r in records if _scored(r)]
        if not items or metric.stat_fn is None:
            return {"metric": metric.name, "n": 0, "value": None, "pct": None, "bca": None,
                    "denominator": metric.denominator, "kind": metric.kind, "note": "无记录"}
        # 点估计必须用原始定义（abst_f1 可能为 None → NA，不能悄悄当 0 报）
        point_value = metrics.abstention_metrics(items).get("abst_f1")
        if point_value is None:
            return {
                "metric": metric.name, "n": len(items), "value": None, "pct": None, "bca": None,
                "denominator": metric.denominator, "kind": metric.kind,
                "note": "tp=fp=0 或 tp+fn=0 → precision/recall 无定义，AbstF1 记 NA（不是 0）",
            }
        stat_fn = metric.stat_fn
        pct_ci = stats.bootstrap_ci(items, stat_fn, n_resamples=n_resamples, seed=seed)
        bca = stats.bca_bootstrap_ci(items, stat_fn, n_resamples=n_resamples, seed=seed)
        return {
            "metric": metric.name, "n": len(items), "value": float(point_value),
            "pct": pct_ci, "bca": bca, "denominator": metric.denominator,
            "kind": metric.kind, "note": None,
        }
    vals = metric.values(records)
    if not vals:
        return {"metric": metric.name, "n": 0, "value": None, "pct": None, "bca": None,
                "denominator": metric.denominator, "kind": metric.kind}
    mean = sum(vals) / len(vals)
    pct_ci = stats.bootstrap_ci(vals, n_resamples=n_resamples, seed=seed)
    bca = stats.bca_bootstrap_ci(vals, n_resamples=n_resamples, seed=seed)
    strat_ci = None
    strata = [str(r.get("clip") or "") for r in records if metric.value(r) is not None]
    if len(set(strata)) > 1:
        strat_ci = stats.stratified_bootstrap(vals, strata, n_resamples=n_resamples, seed=seed)
    return {
        "metric": metric.name, "n": len(vals), "value": mean,
        "pct": pct_ci, "bca": bca, "stratified": strat_ci,
        "denominator": metric.denominator, "kind": metric.kind,
    }


def build_table_main(loaded: list[dict], *, n_resamples: int, seed: int) -> tuple[list[str], dict]:
    raw: dict = {}
    lines = [
        "# 表 1：点估计 + 95% CI（百分位法 vs BCa）",
        "",
        "> 由 `eval/run_stats.py` 生成；所有数字可复算（`stats_raw.json` 保存全量）。",
        "> CI 方法：百分位 bootstrap 与 BCa bootstrap 并列，重采样次数 "
        f"B={n_resamples}，seed={seed}；BCa 的加速常数用 jackknife 估计。",
        "> **BCa 与百分位差异很大的格子说明分布偏斜，应谨慎解读**（脚本会在差异 >1.5pp 时标注 ⚠）。",
        "",
        "## 0. 口径与样本量总览",
        "",
    ]
    overview = []
    for ds in loaded:
        recs = ds["records"]
        first = ds["by_system"][ds["systems"][0]]
        scored = [r for r in first if _scored(r)]
        n_items = len({r.get("item_id") for r in first})
        n_ans = sum(1 for r in scored if r.get("answerable"))
        n_uq = sum(1 for r in scored if not r.get("answerable"))
        n_ev = sum(1 for r in scored if r.get("answerable") and (r.get("gold_evidence") or []))
        n_pg = sum(1 for r in scored if r.get("answerable") and r.get("page_acc1") is not None)
        n_abst_f1 = sum(1 for s in ds["systems"]
                        if metrics.abstention_metrics(
                            [r for r in ds["by_system"][s] if _scored(r)]).get("abst_f1") is not None)
        overview.append([
            ds["key"], ds["spec"]["label"], str(len(ds["systems"])), str(n_items),
            str(n_ans), str(n_uq), str(n_ev), str(n_pg), f"{n_abst_f1}/{len(ds['systems'])}",
        ])
    lines += md_table(
        ["数据集", "说明", "系统数", "题数/系统", "可答题/系统", "不可答题/系统",
         "有gold时间/系统", "有gold页号/系统", "AbstF1 可算的系统数"],
        overview,
    )
    lines += [
        "",
        "分母口径（与 `eval/ceqa/metrics.py`、`eval/report.py` 一致，未另造）：",
        "- **AnsAcc**：分母 = 可答题；可答题拒答一律计错；TQ 判对 = 答案匹配 **或** 引用时间 tIoU≥0.3。",
        "- **charF1 / 可答误拒率**：分母 = 可答题。",
        "- **tIoU@0.3**：分母 = 有 gold 证据时间的可答题。",
        "- **PageAcc@1**：分母 = gold 证据带页号的可答题（`page_acc1 is not None`）。",
        "- **ECR / CitP**：分母 = 有 gold 证据的可答题。",
        "- **UQ拒答率**：分母 = 不可答题。",
        "",
        "⚠️ **n 不可混读**：v0.6 可答 131 题、长课可答 55 题。两张表的 CI 宽度不可直接比较，",
        "更不可把长课的百分点差与 v0.6 的百分点差放进同一句话。",
        "",
    ]
    # clip × split 交叉表（诚实说明分层是否被 split 混杂）
    xt_rows = []
    for ds in loaded:
        first_sys = ds["systems"][0]
        recs = [r for r in ds["all_records"] if r.get("system") == first_sys]
        crosstab: dict[str, dict[str, int]] = {}
        for r in recs:
            clip = str(r.get("clip") or "")
            split_key = str(r.get("split") or "")
            crosstab.setdefault(clip, {}).setdefault(split_key, 0)
            crosstab[clip][split_key] += 1
        for clip in sorted(crosstab):
            row = crosstab[clip]
            xt_rows.append([ds["key"], clip, str(row.get("dev", 0)), str(row.get("test", 0))])
    if xt_rows:
        lines += ["### 0.1 clip × split 交叉表（每系统题数）", ""]
        lines += md_table(["数据集", "clip", "dev", "test"], xt_rows)
        lines += [
            "",
            "**这条很重要**：若某 clip 只出现在 dev、另一个只出现在 test，则\"分层 CI\"与\"跨 split 泛化\"",
            "两件事被混在一起——分层 CI 只反映该 clip 内部的不确定性，**不能**当作跨课程泛化证据。",
            "",
        ]
        raw["clip_split_crosstab"] = xt_rows
    raw["overview"] = overview

    for ds in loaded:
        spec = ds["spec"]
        lines += [f"## {ds['key']}：{spec['label']}", ""]
        if spec["page_status"] == "legacy_union":
            lines += [
                "> ⚠️ **PageAcc@1 口径待修正**：本数据集 scenes 同时含粗页（7–29）与细页（100–257）", 
                "> 两套页号，gold 全在粗页空间。下表 PageAcc@1 列仅作\"口径缺陷存在的例证\"，",
                "> **不得**作为系统能力对外结论；灵敏度分析见 `table_page_scope.md`。",
                "",
            ]
        elif spec["page_status"] in ("canon", "alias"):
            lines += [f"> 页号口径：{spec['note']}", ""]

        for syskey in ds["systems"]:
            recs = ds["by_system"][syskey]
            label = system_label(recs, syskey)
            rows = []
            per_metric: dict[str, dict] = {}
            for metric in METRICS:
                res = single_metric(recs, metric, n_resamples=n_resamples, seed=seed)
                per_metric[metric.name] = res
                as_pct, digs = disp(metric.name)
                if res["value"] is None:
                    rows.append([metric.name, str(res["n"]), "NA", "NA", "NA",
                                 res.get("note") or "分母为空"])
                    continue
                bca = res["bca"]
                flag = ""
                if bca and res["pct"] and bca["ci_low"] is not None and res["pct"]["ci_low"] is not None:
                    dw = abs((bca["ci_high"] - bca["ci_low"]) - (res["pct"]["ci_high"] - res["pct"]["ci_low"]))
                    if dw > 0.015:
                        flag = "⚠"
                bca_note = "" if not bca or bca.get("fallback") is None else f"（退回百分位：{bca['fallback']}）"
                rows.append([
                    metric.name,
                    str(res["n"]),
                    pct(res["value"], digs) if as_pct else num(res["value"], digs),
                    ci_txt(res["pct"]["ci_low"], res["pct"]["ci_high"], as_pct=as_pct, digits=digs),
                    ci_txt(bca["ci_low"], bca["ci_high"], as_pct=as_pct, digits=digs) + flag + bca_note,
                    res["denominator"],
                ])
            lines += [f"### {syskey} — {label}", ""]
            lines += md_table(["指标", "n", "点估计", "95%CI（百分位）", "95%CI（BCa）", "分母"], rows)
            lines += [""]
            raw.setdefault("main", {}).setdefault(ds["key"], {})[syskey] = per_metric

        # ---- 判对来源分解 ----
        lines += [f"### {ds['key']}：AnsAcc 判对来源分解（关键诚实性检查）", ""]
        lines += [
            "AnsAcc 是**两种判对规则**的复合：非 TQ 题靠答案文本匹配，TQ 题还可以靠引用时间 tIoU≥0.3 直接判对。",
            "下面把\"对\"拆开，避免把时间定位能力误读成答案正确率。",
            "",
        ]
        rows = []
        decomp_raw = {}
        for syskey in ds["systems"]:
            recs = ds["by_system"][syskey]
            ans = [r for r in recs if _scored(r) and r.get("answerable")]
            if not ans:
                continue
            n = len(ans)
            n_corr = sum(1 for r in ans if r.get("correct"))
            n_am = sum(1 for r in ans if r.get("answer_match"))
            tq = [r for r in ans if r.get("task_type") == "TQ"]
            tq_only = sum(1 for r in tq if r.get("tiou_hit03") and not r.get("answer_match"))
            non_tq = [r for r in ans if r.get("task_type") != "TQ"]
            non_tq_ok = sum(1 for r in non_tq if r.get("answer_match"))
            rows.append([
                syskey, str(n), f"{n_corr} ({pct(n_corr / n)})",
                f"{n_am} ({pct(n_am / n)})",
                f"{tq_only} ({pct(tq_only / n)})",
                f"{len(tq)}",
                f"{non_tq_ok}/{len(non_tq)} ({pct(non_tq_ok / max(1, len(non_tq)))})",
            ])
            decomp_raw[syskey] = {
                "n_answerable": n, "n_correct": n_corr, "n_answer_match": n_am,
                "n_correct_via_tq_tiou_only": tq_only, "n_tq": len(tq),
                "n_non_tq": len(non_tq), "n_non_tq_answer_match": non_tq_ok,
            }
        lines += md_table(
            ["系统", "可答题 n", "判对合计", "其中答案文本匹配", "其中仅靠 TQ 时间命中",
             "TQ 题数", "非 TQ 答案匹配率"],
            rows,
        )
        lines += [
            "",
            "读法：若\"仅靠 TQ 时间命中\"占比高，则 AnsAcc 主要反映**时间定位**而非**答案抽取**，",
            "对外表述必须说明这一点（本仓库要求在 README/汇报里避免直接说\"答对率 X%\"）。",
            "",
        ]
        raw.setdefault("ansacc_decomposition", {})[ds["key"]] = decomp_raw

        # ---- 分层：按 clip / 按题型 ----
        lines += [f"### {ds['key']}：分层 AnsAcc（按 clip 与题型）", ""]
        lines += [
            "分层 CI 用组内 bootstrap（n 很小的组 CI 会极宽，这本身是\"样本量不足\"的证据）。",
            "",
        ]
        for syskey in ds["systems"]:
            recs = ds["by_system"][syskey]
            for gname, gkey in (("clip", "clip"), ("题型", "task_type")):
                grouped = stats.per_group_metrics(
                    recs, gkey, v_ansacc, n_resamples=max(200, n_resamples // 4), seed=seed,
                )
                if not grouped:
                    continue
                rows = [
                    [g, str(v["n"]), pct(v["value"]),
                     (ci_txt(v["ci_low"], v["ci_high"]) if v["ci_low"] is not None else "NA（n<2）")]
                    for g, v in grouped.items()
                ]
                lines += [f"**{syskey} · 按{gname}**", ""]
                lines += md_table(["分组", "n", "AnsAcc", "95%CI"], rows)
                lines += [""]
                raw.setdefault("stratified", {}).setdefault(ds["key"], {}).setdefault(syskey, {})[gkey] = grouped
    return lines, raw


# ===========================================================================
# 配对比较
# ===========================================================================
def align_pair(recs_a: Sequence[dict], recs_b: Sequence[dict], metric: Metric) -> dict | None:
    """按 item_id 对齐两系统，只保留两侧该指标都有定义的题。"""
    da = {r["item_id"]: r for r in recs_a if r.get("item_id") and _scored(r)}
    db = {r["item_id"]: r for r in recs_b if r.get("item_id") and _scored(r)}
    common = sorted(set(da) & set(db))
    if metric.kind == "record_stat":
        if not common:
            return None
        return {
            "a_records": [da[i] for i in common],
            "b_records": [db[i] for i in common],
            "item_ids": common,
            "a": [], "b": [], "strata": [],
        }
    a_vals, b_vals, strata, items = [], [], [], []
    for iid in common:
        va = metric.value(da[iid]) if metric.value else None
        vb = metric.value(db[iid]) if metric.value else None
        if va is None or vb is None:
            continue
        a_vals.append(float(va))
        b_vals.append(float(vb))
        strata.append(str(da[iid].get("clip") or ""))
        items.append(iid)
    if not a_vals:
        return None
    return {"a": a_vals, "b": b_vals, "strata": strata, "item_ids": items,
            "a_records": None, "b_records": None}


def paired_test(paired: dict, metric: Metric, *, n_resamples: int, seed: int) -> dict:
    """Δ + 双 CI + 检验 p（binary→McNemar 精确；continuous→符号翻转置换）。"""
    out: dict = {
        "n_pairs": 0, "delta": None, "pct": None, "bca": None,
        "mcnemar_p": None, "perm_p": None, "b": None, "c": None,
        "test": "NA", "note": None,
    }
    if metric.kind == "record_stat":
        out["note"] = "AbstF1 依赖 tp/fp/fn 三格，无逐题配对定义 → 配对检验记 NA"
        return out
    a, b = paired["a"], paired["b"]
    n = len(a)
    out["n_pairs"] = n
    if n == 0:
        out["note"] = "无共同题"
        return out
    delta = stats.bootstrap_delta_ci(a, b, n_resamples=n_resamples, seed=seed)
    delta_bca = stats.bootstrap_delta_ci(a, b, n_resamples=n_resamples, seed=seed, method="bca")
    out["delta"] = delta["value"]
    out["pct"] = delta
    out["bca"] = delta_bca
    if metric.kind == "binary":
        b_only = sum(1 for x, y in zip(a, b) if x > y)
        c_only = sum(1 for x, y in zip(a, b) if x < y)
        out["b"] = b_only
        out["c"] = c_only
        out["mcnemar_p"] = stats.mcnemar_exact(b_only, c_only)
        out["test"] = "mcnemar_exact"
        if out["mcnemar_p"] is None:
            out["note"] = "无不一致对（b=c=0），McNemar 不可检验"
    else:
        diffs = [x - y for x, y in zip(a, b)]
        perm = stats.paired_signflip_permutation(diffs, n_resamples=min(20000, n_resamples * 5), seed=seed)
        out["perm_p"] = perm["p_value"]
        out["test"] = "signflip_permutation"
        # 符号检验（精确二项）：只看差值符号，对离群值稳健，且不受置换次数粒度影响。
        # 与 McNemar 精确检验同分布，可直接复用。
        n_pos = sum(1 for d in diffs if d > 1e-15)
        n_neg = sum(1 for d in diffs if d < -1e-15)
        out["n_pos_diff"] = n_pos
        out["n_neg_diff"] = n_neg
        out["n_zero_diff"] = len(diffs) - n_pos - n_neg
        out["sign_test_p"] = stats.mcnemar_exact(n_pos, n_neg)
        if perm["note"]:
            out["note"] = perm["note"]
    # 分层（按 clip）重采样，用于检查 CI 是否被某个 clip 主导
    if len(set(paired["strata"])) > 1:
        out["stratified"] = stats.bootstrap_delta_ci(
            a, b, strata=paired["strata"], n_resamples=n_resamples, seed=seed)
    return out


def _verdict(res: dict, holm: dict | None, holm_sign: dict | None = None) -> str:
    """显著性判定。

    二分类：Holm 校正后 p<0.05 → 显著。
    连续：**置换检验与符号检验都要** Holm 校正后 <0.05 才叫显著；只有一方显著 →
    \"检验不一致\"（不宣称差异）。理由见 table_paired.md 的 A2 说明。
    """
    p_adj = (holm or {}).get("p_adj")
    ci = res.get("bca") or res.get("pct")
    if res.get("delta") is None or ci is None or ci.get("ci_low") is None:
        return "NA"
    # 两系统逐题完全一致：没有可检验的差
    if res.get("b") == 0 and res.get("c") == 0 and res.get("test") == "mcnemar_exact":
        return "完全一致（无差异可检）"
    if (res.get("n_pos_diff") == 0 and res.get("n_neg_diff") == 0
            and res.get("test") == "signflip_permutation"):
        return "完全一致（无差异可检）"
    excludes_zero = (ci["ci_low"] > 0) or (ci["ci_high"] < 0)
    p_raw = res.get("mcnemar_p") if res.get("test") == "mcnemar_exact" else res.get("perm_p")
    if res.get("test") == "signflip_permutation":
        p_sign_adj = (holm_sign or {}).get("p_adj")
        perm_sig = p_adj is not None and p_adj <= 0.05
        sign_sig = p_sign_adj is not None and p_sign_adj <= 0.05
        if perm_sig and sign_sig:
            return "显著（两种检验一致）"
        if perm_sig or sign_sig:
            which = "置换显著/符号不显著" if perm_sig else "符号显著/置换不显著"
            return f"检验不一致（{which}）→ 不宣称"
        if p_raw is not None and p_raw <= 0.05 and excludes_zero:
            return "未校正显著（校正后不显著）"
        return "不显著"
    if p_adj is not None and p_adj <= 0.05:
        return "显著（Holm 校正后）"
    if p_raw is not None and p_raw <= 0.05 and excludes_zero:
        return "未校正显著（校正后不显著）"
    if p_raw is None and excludes_zero:
        return "CI 判定显著（无 p）"
    return "不显著"


def build_table_paired(loaded: list[dict], *, n_resamples: int, seed: int) -> tuple[list[str], dict]:
    raw: dict = {}
    lines = [
        "# 表 2：系统两两配对比较",
        "",
        "> Δ = 系统 A − 系统 B（同一批题逐题配对，`item_id` 对齐）。",
        f"> 配对 bootstrap 重采样 B={n_resamples}，seed={seed}；同时给百分位与 BCa 区间。",
        "> 二分类指标用 **McNemar 精确检验**（双侧，b/c 为不一致对）；",
        "> 连续指标（charF1/ECR/CitP）不能做 McNemar，用 **配对符号翻转置换检验**（B=10000）给 p。",
        "> 多重比较：先在同一 (数据集, 指标) 内对全部系统对做 **Holm–Bonferroni**（族 = 该指标的全部两两比较），",
        "> 另给一层更严的 **Holm（族 = 该数据集全部指标×全部系统对）**，用来看\"全族校正后还剩几条结论\"。",
        "> **AbstF1 不做配对检验**：它依赖 tp/fp/fn 三格，没有逐题配对定义，配对检验记 NA（不是 0，也不是 p=1）。",
        "",
    ]
    for ds in loaded:
        spec = ds["spec"]
        systems = ds["systems"]
        if len(systems) < 2:
            lines += [f"## {ds['key']}：{spec['label']}", "", "> 只有 1 个系统，无可配对比较。", ""]
            continue
        lines += [f"## {ds['key']}：{spec['label']}", ""]
        if spec["page_status"] == "legacy_union":
            lines += ["> ⚠️ 本表 PageAcc@1 行同样受旧双页号口径污染，仅作缺陷例证（见 `table_page_scope.md`）。", ""]
        pairs = [(systems[i], systems[j]) for i in range(len(systems)) for j in range(i + 1, len(systems))]

        # 先算全部，便于全族 Holm
        all_results: dict[str, dict] = {}
        family_p: dict[str, float | None] = {}
        family_p_sign: dict[str, float | None] = {}
        for metric in METRICS:
            if metric.kind == "record_stat":
                continue
            for (sa, sb) in pairs:
                paired = align_pair(ds["by_system"][sa], ds["by_system"][sb], metric)
                if paired is None:
                    continue
                res = paired_test(paired, metric, n_resamples=n_resamples, seed=seed)
                key = f"{metric.name}|{sa}|{sb}"
                all_results[key] = res
                family_p[key] = res.get("mcnemar_p") if res["test"] == "mcnemar_exact" else res.get("perm_p")
                if metric.kind == "continuous":
                    family_p_sign[key] = res.get("sign_test_p")
        # 全局 Holm
        holm_all = stats.holm_bonferroni(family_p, alpha=0.05)
        holm_sign_all = stats.holm_bonferroni(family_p_sign, alpha=0.05)
        # 每个指标内 Holm
        holm_by_metric: dict[str, dict] = {}
        holm_sign_by_metric: dict[str, dict] = {}
        for metric in METRICS:
            sub = {k: v for k, v in family_p.items() if k.startswith(metric.name + "|")}
            if sub:
                holm_by_metric[metric.name] = stats.holm_bonferroni(sub, alpha=0.05)
            sub_sign = {k: v for k, v in family_p_sign.items() if k.startswith(metric.name + "|")}
            if sub_sign:
                holm_sign_by_metric[metric.name] = stats.holm_bonferroni(sub_sign, alpha=0.05)

        lines += ["### A. 关键指标 × 全部系统对", ""]
        for mname in ("AnsAcc", "tIoU@0.3", "PageAcc@1", "charF1", "ECR"):
            metric = METRIC_BY_NAME[mname]
            rows = []
            is_cont = metric.kind == "continuous"
            for (sa, sb) in pairs:
                key = f"{mname}|{sa}|{sb}"
                res = all_results.get(key)
                if res is None:
                    continue
                h = holm_by_metric.get(mname, {}).get(key, {})
                hs = holm_sign_by_metric.get(mname, {}).get(key, {})
                ha = holm_all.get(key, {})
                as_pct, digs = disp(mname)
                ci = res["bca"] if res["bca"] and res["bca"].get("ci_low") is not None else res["pct"]
                p_show = res.get("mcnemar_p") if res["test"] == "mcnemar_exact" else res.get("perm_p")
                row = [
                    f"{sa} − {sb}", str(res["n_pairs"]),
                    fmt_signed(res["delta"], as_pct=as_pct) + ("pp" if as_pct else ""),
                    ci_txt((res["pct"] or {}).get("ci_low"), (res["pct"] or {}).get("ci_high"), as_pct=as_pct),
                    ci_txt((ci or {}).get("ci_low"), (ci or {}).get("ci_high"), as_pct=as_pct),
                    fmt_p(p_show),
                ]
                if is_cont:
                    row += [fmt_p(h.get("p_adj")), fmt_p(res.get("sign_test_p")), fmt_p(hs.get("p_adj"))]
                row += [fmt_p(ha.get("p_adj")), _verdict(res, h, hs if is_cont else None)]
                rows.append(row)
            if not rows:
                continue
            lines += [f"**{mname}**（分母：{metric.denominator}）", ""]
            if is_cont:
                header = ["对比 (A−B)", "n 对", "Δ", "95%CI 百分位", "95%CI BCa",
                          "p（置换）", "Holm(置换)", "p（符号，精确）", "Holm(符号)",
                          "Holm(全族,置换)", "判定"]
                lines += [
                    "> 该指标的逐题差值分布是**\"大量相等 + 少数大差值\"**（零膨胀/重尾），"
                    "均值差与符号检验会给出相反答案。",
                    "> 本报告的规则：**两种检验在 Holm 校正后都 <0.05 才算显著**；只有一方显著时标为\"检验不一致\"，",
                    "> 即**不宣称差异**。这是为了避免\"挑一个能出显著的检验\"。",
                    "",
                ]
            else:
                header = ["对比 (A−B)", "n 对", "Δ", "95%CI 百分位", "95%CI BCa",
                          "p（McNemar）", "Holm(指标内)", "Holm(全族)", "判定"]
            lines += md_table(header, rows)
            lines += [""]
            raw.setdefault("paired", {}).setdefault(ds["key"], {})[mname] = {
                k.split("|", 1)[1]: v for k, v in all_results.items() if k.startswith(mname + "|")
            }

        # 连续指标：符号检验对照（置换检验的 p 有 1/B 粒度，且对离群值不稳健）
        sign_rows = []
        for metric in METRICS:
            if metric.kind != "continuous":
                continue
            for (sa, sb) in pairs:
                res = all_results.get(f"{metric.name}|{sa}|{sb}")
                if not res or res.get("n_pos_diff") is None:
                    continue
                sign_rows.append([
                    metric.name, f"{sa} − {sb}", str(res["n_pairs"]),
                    str(res["n_pos_diff"]), str(res["n_neg_diff"]), str(res["n_zero_diff"]),
                    fmt_p(res.get("perm_p")), fmt_p(res.get("sign_test_p")),
                ])
        if sign_rows:
            lines += ["### A2. 连续指标的符号检验（稳健性对照）", ""]
            lines += [
                "置换检验的 p 有 1/B 的粒度，且对少数大差值敏感。符号检验只数\"哪边更好的题更多\"，",
                "对离群值稳健、且是**精确** p（不依赖重采样次数）。两者结论一致才可信。",
                "",
            ]
            lines += md_table(
                ["指标", "对比", "n 对", "A>B 的题数", "A<B 的题数", "相等", "置换检验 p", "符号检验 p（精确）"],
                sign_rows)
            lines += [""]

        lines += ["### B. 全部分类指标 × 参照系统（b5_prf）", ""]
        ref = "b5_prf" if "b5_prf" in systems else systems[0]
        sec_b_rows: list[list[str]] = []
        for metric in METRICS:
            if metric.kind == "record_stat":
                continue
            for other in systems:
                if other == ref:
                    continue
                sa, sb = other, ref
                key_fwd = f"{metric.name}|{sa}|{sb}"
                key_rev = f"{metric.name}|{sb}|{sa}"
                if key_fwd in all_results:
                    res, pair_key = all_results[key_fwd], key_fwd
                elif key_rev in all_results:
                    res, pair_key = all_results[key_rev], key_rev
                    # 反向：取负
                    res = dict(res)
                    res["delta"] = -(res["delta"] or 0.0) if res["delta"] is not None else None
                    for field in ("pct", "bca"):
                        if res.get(field):
                            r = dict(res[field])
                            r["ci_low"], r["ci_high"] = -(res[field]["ci_high"]), -(res[field]["ci_low"])
                            r["value"] = -res[field]["value"]
                            res[field] = r
                    res["b"], res["c"] = res.get("c"), res.get("b")
                else:
                    continue
                h = holm_by_metric.get(metric.name, {}).get(pair_key, {})
                hs = holm_sign_by_metric.get(metric.name, {}).get(pair_key, {})
                ha = holm_all.get(pair_key, {})
                as_pct, digs = disp(metric.name)
                ci = res["bca"] if res["bca"] and res["bca"].get("ci_low") is not None else res["pct"]
                p_show = res.get("mcnemar_p") if res["test"] == "mcnemar_exact" else res.get("perm_p")
                sec_b_rows.append([
                    metric.name, f"{sa} − {ref}", str(res["n_pairs"]),
                    fmt_signed(res["delta"], as_pct=as_pct) + ("pp" if as_pct else ""),
                    ci_txt((ci or {}).get("ci_low"), (ci or {}).get("ci_high"), as_pct=as_pct),
                    fmt_p(p_show), fmt_p(h.get("p_adj")), fmt_p(ha.get("p_adj")),
                    _verdict(res, h, hs),
                ])
        if sec_b_rows:
            lines += md_table(
                ["指标", "对比 (A−B)", "n 对", "Δ", "95%CI(BCa)", "p（原始）",
                 "Holm(指标内)", "Holm(全族)", "判定"], sec_b_rows)
        lines += [""]
        rows_all = []
        for metric in METRICS:
            if metric.kind == "record_stat":
                continue
            for other in systems:
                if other == ref:
                    continue
                key_fwd = f"{metric.name}|{other}|{ref}"
                key_rev = f"{metric.name}|{ref}|{other}"
                pair_key = key_fwd if key_fwd in all_results else key_rev
                if pair_key not in all_results:
                    continue
                res = all_results[pair_key]
                sign = 1.0 if pair_key == key_fwd else -1.0
                ci = res["bca"] if res["bca"] and res["bca"].get("ci_low") is not None else res["pct"]
                as_pct, digs = disp(metric.name)
                rows_all.append([
                    metric.name, f"{other} − {ref}", str(res["n_pairs"]),
                    fmt_signed(sign * (res["delta"] or 0.0) if res["delta"] is not None else None,
                               as_pct=as_pct),
                    ci_txt((ci or {}).get("ci_low"), (ci or {}).get("ci_high"), as_pct=as_pct),
                    fmt_p(res.get("mcnemar_p") if res["test"] == "mcnemar_exact" else res.get("perm_p")),
                    fmt_p(holm_all.get(pair_key, {}).get("p_adj")),
                ])
        if rows_all:
            lines += ["### C. 全部指标相对参照系统（紧凑视图）", ""]
            lines += md_table(
                ["指标", "对比", "n 对", "Δ", "95%CI(Bca)", "p", "Holm(全族)"], rows_all)
            lines += [""]
        # 存原始
        raw.setdefault("paired_raw", {})[ds["key"]] = all_results
        raw.setdefault("holm_all", {})[ds["key"]] = holm_all
        raw.setdefault("holm_sign_all", {})[ds["key"]] = holm_sign_all
        # 汇总：全族校正后存活的比较数 + 检验冲突数
        n_survive = sum(1 for v in holm_all.values() if v.get("reject"))
        n_conflict = 0
        for metric in METRICS:
            if metric.kind != "continuous":
                continue
            for (sa, sb) in pairs:
                key = f"{metric.name}|{sa}|{sb}"
                if key not in all_results:
                    continue
                p_perm = holm_sign_by_metric.get(metric.name, {}).get(key) or holm_by_metric.get(metric.name, {}).get(key) or {}
                hp = (holm_by_metric.get(metric.name, {}).get(key) or {}).get("p_adj")
                hs = (holm_sign_by_metric.get(metric.name, {}).get(key) or {}).get("p_adj")
                if (hp is not None and hp <= 0.05) != (hs is not None and hs <= 0.05):
                    n_conflict += 1
        lines += [
            f"**多重比较统计**：本数据集共 {len(family_p)} 个可检验比较；"
            f"Holm（全族）校正后 p<0.05 的有 **{n_survive}** 个。",
            f"其中连续指标上\"置换检验显著但符号检验不显著（或反之）\"的有 **{n_conflict}** 组，"
            "这些一律记为**不宣称差异**——它们说明该指标的差异方向依赖离群值，而不是稳定存在的差异。",
            "",
        ]
        raw.setdefault("multiplicity", {})[ds["key"]] = {
            "n_tests": len(family_p), "n_survive_global_holm": n_survive,
            "n_continuous_test_conflicts": n_conflict,
        }
    return lines, raw


# ===========================================================================
# 功效 / MDE
# ===========================================================================
def build_table_power(loaded: list[dict], *, n_resamples: int, seed: int) -> tuple[list[str], dict]:
    raw: dict = {}
    lines = [
        "# 表 3：功效与最小可检测效应（MDE）——\"当前 n 能证明多大的提升\"",
        "",
        "> 这是本报告最需要被读懂的一张表。**MDE 不是效应大小，是分辨率**：",
        "> 当观测到的 Δ 小于 MDE 时，\"没显著\"并不等于\"没效果\"，只能说\"这批数据分辨不出来\"。",
        "",
        "## 3.0 方法（可复算）",
        "",
        "**二分类指标（AnsAcc / tIoU / PageAcc / UQ拒答率 / 可误拒率）— 配对 McNemar**",
        "",
        "设配对题数 n，两系统正确率之差 δ=|p₁−p₂|，不一致率 ψ=(b+c)/n。由 b−c=nδ、b+c=nψ 得",
        "π = P(A对B错 | 不一致) = 0.5 + δ/(2ψ)。b ~ Bin(nψ, π)，McNemar 精确检验的近似功效：",
        "",
        "```",
        "power ≈ Φ( [2√(nψ)(π−0.5) − z_{1−α/2}] / [2√(π(1−π))] )",
        "```",
        "",
        "反解 δ 即得 MDE（二分搜索，δ ∈ [0, ψ]）。ψ 取**当前数据实测的不一致率**；",
        "另外给出 ψ∈{0.10, 0.20, 0.30} 的计划用网格（因为 ψ 本身随样本变化）。",
        "",
        "**连续指标（charF1 / ECR / CitP）— 配对 t 近似**",
        "",
        "```",
        "MDE = (z_{1−α/2} + z_{1−β}) · sd(逐题配对差) / √n        （α=0.05, 1−β=0.80）",
        "```",
        "",
        "**经典两比例（非配对，保守参照）**",
        "",
        "```",
        "MDE = (z_{1−α/2}+z_{1−β})·√(2p̄(1−p̄)/n)；  n/组 = (z_{1−α/2}+z_{1−β})²·2p̄(1−p̄)/δ²",
        "```",
        "",
        "⚠️ **本报告不做 post-hoc 功效**（\"用观测效应反算功效\"）。post-hoc power 是 p 值的单调变换，",
        "不提供 p 值以外的信息，且在\"不显著\"时必然很低，容易被误读成\"研究无效\"。",
        "我们报 MDE + 实测 CI，让读者自己判断分辨率够不够。",
        "",
        "## 3.1 各数据集的检验分辨率（按指标）",
        "",
    ]

    rows = []
    for ds in loaded:
        spec = ds["spec"]
        systems = ds["systems"]
        if len(systems) < 2:
            continue
        for metric in METRICS:
            if metric.kind == "record_stat":
                rows.append([ds["key"], metric.name, "NA", "NA", "NA", "NA", "无可配对定义"])
                continue
            n_pairs = 0
            deltas = []
            psis = []
            sds = []
            for i in range(len(systems)):
                for j in range(i + 1, len(systems)):
                    paired = align_pair(ds["by_system"][systems[i]], ds["by_system"][systems[j]], metric)
                    if paired is None or not paired["a"]:
                        continue
                    n_pairs = max(n_pairs, len(paired["a"]))
                    diffs = [x - y for x, y in zip(paired["a"], paired["b"])]
                    deltas.append(sum(diffs) / len(diffs))
                    if metric.kind == "binary":
                        nd = sum(1 for d in diffs if abs(d) > 1e-12)
                        psis.append(nd / len(diffs))
                    else:
                        sd = stats._sample_sd(diffs)
                        if sd is not None:
                            sds.append(sd)
            if not deltas:
                rows.append([ds["key"], metric.name, "NA", "NA", "NA", "NA", "无共同题"])
                continue
            abs_deltas = [abs(d) for d in deltas]
            max_abs_delta = max(abs_deltas)
            if metric.kind == "binary":
                psi = max(psis) if psis else 0.0
                psi_med = sorted(psis)[len(psis) // 2] if psis else 0.0
                if psi_med <= 0:
                    rows.append([
                        ds["key"], metric.name, str(n_pairs), "0.0%", "NA", "0.0pp",
                        "两系统逐题完全一致（无不一致对）→ 配对检验无信息",
                    ])
                    continue
                if n_pairs * psi_med < 6:
                    rows.append([
                        ds["key"], metric.name, str(n_pairs), f"{psi_med*100:.1f}%", "NA",
                        f"{max_abs_delta*100:.1f}pp",
                        f"不一致对仅 {n_pairs * psi_med:.1f} 个（<6）→ McNemar 无法达 p<0.05，MDE 不可算",
                    ])
                    continue
                mde = stats.mde_paired_binary(n_pairs, psi_med, power=0.8)
                mde_txt = f"{mde['mde']*100:.1f}pp" if mde["mde"] is not None else "NA"
                rows.append([
                    ds["key"], metric.name, str(n_pairs), f"{psi_med*100:.1f}%",
                    mde_txt, f"{max_abs_delta*100:.1f}pp",
                    "可检测" if (mde["mde"] is not None and max_abs_delta >= mde["mde"]) else "分辨不出",
                ])
            else:
                # 用最大 sd（最不利）估 MDE
                sd = max(sds) if sds else None
                if sd is None:
                    rows.append([ds["key"], metric.name, str(n_pairs), "—", "NA", "—", "sd 无定义"])
                    continue
                if sd <= 1e-12:
                    rows.append([
                        ds["key"], metric.name, str(n_pairs), "sd=0.000", "NA", "0.000",
                        "各系统该指标逐题完全相同 → 差值 sd=0，无变异可分辨",
                    ])
                    continue
                z = stats.normal_ppf(0.975) + stats.normal_ppf(0.8)
                mde = z * sd / math.sqrt(n_pairs)
                rows.append([
                    ds["key"], metric.name, str(n_pairs), f"sd={sd:.3f}",
                    f"{mde:.3f}", f"{max_abs_delta:.3f}",
                    "可检测" if max_abs_delta >= mde else "分辨不出",
                ])
    lines += md_table(
        ["数据集", "指标", "n 对", "不一致率 ψ 中位 / 差值 sd", "MDE (80%功效)", "实测最大|Δ|", "分辨率"], rows)
    lines += [
        "",
        "`可检测` 仅表示\"该指标上存在过 MDE 的观测差异\"，不是显著性结论；显著性看表 2。",
        "",
        "**MDE 的适用条件（不满足就记 NA，不硬算）**：",
        "",
        "1. 不一致对 b+c 至少 **6** 个（最好 ≥10）：b+c≤5 时 McNemar 精确检验的双侧 p 最小也只有 0.0625，",
        "   根本不可能显著；此时任何 MDE 都是假的，一律记 NA。",
        "2. δ 必须小于 ψ：若两系统的不一致**全部单向**（δ=ψ），则 π=1、方差为 0，公式退化，记 NA。",
        "3. 配对 McNemar 的所需样本量**与基线水平 p₀ 无关**，只依赖 δ 与 ψ；",
        "   所以下表里\"配对\"那几行在不同 p₀ 场景下给出相同的 n（这不是填错）。",
        "",
        "## 3.2 关键对比的 MDE 明细（AnsAcc，v0.6）",
        "",
    ]

    v06 = next((d for d in loaded if d["key"] == "v06"), None)
    detail_rows = []
    if v06:
        systems = v06["systems"]
        for i in range(len(systems)):
            for j in range(i + 1, len(systems)):
                sa, sb = systems[i], systems[j]
                paired = align_pair(v06["by_system"][sa], v06["by_system"][sb], METRIC_BY_NAME["AnsAcc"])
                if paired is None:
                    continue
                diffs = [x - y for x, y in zip(paired["a"], paired["b"])]
                n = len(diffs)
                nd = sum(1 for d in diffs if abs(d) > 1e-12)
                psi = nd / n if n else 0.0
                if n * psi < 6:
                    mde_txt = f"NA（不一致对 {nd} 个 <6，无法达 p<0.05）"
                else:
                    mde = stats.mde_paired_binary(n, psi, power=0.8)
                    mde_txt = f"{mde['mde']*100:.1f}pp" if mde["mde"] is not None else "NA"
                obs = sum(diffs) / n
                detail_rows.append([
                    f"{sa} − {sb}", str(n), f"{psi*100:.1f}%（{nd} 对）",
                    mde_txt, fmt_signed(obs, as_pct=True) + "pp",
                ])
    if detail_rows:
        lines += md_table(["对比", "n 对", "不一致率 ψ", "MDE (80%功效)", "实测 Δ"], detail_rows)
        lines += [""]

    lines += [
        "## 3.3 要\"再检出 +10pp\"需要多少题？（直接回答\"数据集够不够大\"）",
        "",
        "下表用 `n_required` 公式反解：给定基线比例 p₀ 与不一致率 ψ，",
        "以 80% 功效、双侧 α=0.05 检出 **+10 个百分点**，需要多少配对题。",
        "",
    ]
    scen_rows = []
    # 基线一律从数据现算，不写死
    def _baseline(dskey: str, syskey: str, mname: str) -> tuple[str, float | None, int]:
        ds = next((d for d in loaded if d["key"] == dskey), None)
        if ds is None or syskey not in ds["systems"]:
            return (f"{dskey} · {mname} · {syskey}", None, 0)
        res = single_metric(ds["by_system"][syskey], METRIC_BY_NAME[mname],
                            n_resamples=200, seed=seed)
        return (ds["spec"]["label"], res["value"], res["n"])

    base_specs = [
        ("v06", "b5_prf", "AnsAcc", "v0.6 · AnsAcc 基线 b5_prf"),
        ("long_union", "b5_prf", "PageAcc@1", "长课 · PageAcc 基线 b5_prf（旧口径 union）"),
        ("long_canon", "b5_prf", "PageAcc@1", "长课 · PageAcc 基线 b5_prf（变体 A）"),
        ("long_canon", "b5_prf_learned", "PageAcc@1", "长课 · PageAcc 基线 b5_prf_learned（变体 A）"),
    ]
    base_computed: dict[str, dict] = {}
    for dskey, syskey, mname, label in base_specs:
        _lbl, base_val, base_n = _baseline(dskey, syskey, mname)
        base_computed[f"{dskey}|{syskey}|{mname}"] = {"value": base_val, "n": base_n, "label": label}
        if base_val is None:
            scen_rows.append([label, "NA", "NA", "NA"])
            continue
        for design, psi in (("配对 McNemar ψ=0.10", 0.10), ("配对 McNemar ψ=0.20", 0.20),
                            ("配对 McNemar ψ=0.30", 0.30)):
            nreq = stats.n_required_paired_binary(0.10, psi, power=0.8)
            scen_rows.append([
                label, f"{base_val*100:.1f}%（n={base_n}）", design,
                str(nreq["n_required"]) if nreq["n_required"] is not None else "NA(δ≥ψ，公式不适用)",
            ])
        unpaired = stats.n_required_two_proportion(base_val, 0.10, power=0.8)
        scen_rows.append([
            label, f"{base_val*100:.1f}%（n={base_n}）", "非配对两比例（保守上界）",
            str(unpaired["n_per_group"]) if unpaired["n_per_group"] is not None else "NA",
        ])
    lines += md_table(["场景", "基线 p₀（实测 n）", "设计假设", "所需 n（80% 功效，+10pp）"], scen_rows)
    n_req_psi20 = stats.n_required_paired_binary(0.10, 0.20, power=0.8)["n_required"]
    long_n = base_computed["long_canon|b5_prf|PageAcc@1"]["n"]
    lines += [
        "",
        "**直接回答\"数据集够不够大\"**：",
        "",
        f"- 若长课 PageAcc 的真实不一致率 ψ≈0.20，要以 80% 功效检出 +10pp，需要约 **{n_req_psi20} 个配对题**；",
        f"  当前长课可答且 gold 带页号的配对题只有 **{long_n}** 个（差约 {n_req_psi20 / max(1, long_n):.1f} 倍）。",
        "- 非配对两比例口径给出的 n 更大（更保守），可作为扩数据时的上界规划。",
        "- 注意 ψ 本身随数据变化；计划样本量时按 ψ 的情景区间取**最大 n**。",
        "",
        "## 3.4 结论：哪些现有结论\"样本量不足\"",
        "",
    ]
    insufficient = []
    for ds in loaded:
        for row in rows:
            if row[0] != ds["key"]:
                continue
            if row[-1] == "分辨不出":
                insufficient.append((ds["key"], row[1], row[4], row[5]))
    if insufficient:
        lines += md_table(["数据集", "指标", "MDE", "实测最大|Δ|"], [list(map(str, r)) for r in insufficient])
    else:
        lines += ["（无）"]
    # 从实际 MDE 行取区间，用于下面的文字结论（只取以 pp 计的二分类指标，
    # 连续指标的单位是原始分而不是百分点，混在一起算区间会得到无意义的数）
    mde_by_ds: dict[str, list[float]] = {}
    for row in rows:
        mde_txt = str(row[4])
        if not mde_txt.endswith("pp"):
            continue
        try:
            val = float(mde_txt[:-2])
        except ValueError:
            continue
        mde_by_ds.setdefault(row[0], []).append(val)
    long_mde_rng = (min(mde_by_ds.get("long_union", [0])), max(mde_by_ds.get("long_union", [0])))
    v06_mde_rng = (min(mde_by_ds.get("v06", [0])), max(mde_by_ds.get("v06", [0])))
    # b5_prf vs b5_prf_learned 的 AnsAcc 差
    gap_txt = "NA"
    v06 = next((d for d in loaded if d["key"] == "v06"), None)
    if v06 and {"b5_prf", "b5_prf_learned"} <= set(v06["systems"]):
        a = single_metric(v06["by_system"]["b5_prf"], METRIC_BY_NAME["AnsAcc"], n_resamples=200, seed=seed)
        b = single_metric(v06["by_system"]["b5_prf_learned"], METRIC_BY_NAME["AnsAcc"], n_resamples=200, seed=seed)
        if a["value"] is not None and b["value"] is not None:
            gap_txt = f"{abs(a['value'] - b['value']) * 100:.1f}pp"
    lines += [
        "",
        "**明确写出的负面结论**：",
        f"1. 长课各指标 n={long_n}，本表算出的 MDE 区间为 {long_mde_rng[0]:.1f}–{long_mde_rng[1]:.1f}pp；",
        "   任何小于该量级的差异（包括 A/B 变体之间的 1–4pp）都**不能**宣称为真实差异。",
        f"2. v0.6 各指标的 MDE 区间为 {v06_mde_rng[0]:.1f}–{v06_mde_rng[1]:.1f}pp；",
        f"   b5_prf 与 b5_prf_learned 的 AnsAcc 只差 {gap_txt}，处在分辨极限之下，",
        "   **不应**说\"learned 更好/更差\"。",
        "3. AbstF1 在 b5_prf / b5_prf_learned 上为 NA（完全不拒答 → tp=fp=0，precision 无定义），",
        "   任何\"拒答能力提升\"的说法在这两个系统上都没有可报告的分母。",
        "4. 分层（按 clip / 题型）的组内 n 常在 12–40，CI 宽到 ±20pp 以上；这些分层结果只能用于",
        "   **生成假设**，不能用于验证假设。",
        "",
    ]
    raw["mde_rows"] = rows
    raw["n_required_scenarios"] = scen_rows
    raw["mde_ranges"] = {"long": long_mde_rng, "v06": v06_mde_rng}
    return lines, raw


# ===========================================================================
# 校准
# ===========================================================================
def _conf_of(r: dict, source: str) -> float | None:
    if source == "field":
        c = r.get("confidence")
    else:
        ev = r.get("pred_evidence") or []
        c = ev[0].get("score") if ev else None
    if c is None:
        return None
    try:
        return min(1.0, max(0.0, float(c)))
    except (TypeError, ValueError):
        return None


def build_table_calibration(loaded: list[dict], *, n_resamples: int, seed: int) -> tuple[list[str], dict]:
    raw: dict = {}
    lines = [
        "# 表 4：校准（ECE / Brier / AUROC / AURC / 风险-覆盖）",
        "",
        "## 4.0 先说清楚\"置信度\"到底是什么",
        "",
        "**本仓库当前没有任何一个系统输出经过校准的概率。** 各系统的 `confidence_source`：",
        "",
        "| confidence_source | 含义 |",
        "| --- | --- |",
        "| `b4_lexical_heuristic` | B4 的词法命中率启发式，**未校准分数** |",
        "| `fallback:no_evidence+heuristic_top_score` | 无证据时回退到 Top-1 证据分，**未校准分数** |",
        "| `prf_lexical` | PRF 融合分，**未校准分数**；且 `confidence` 字段为 None，必须回退到 `pred_evidence[0].score` |",
        "",
        "因此：**ECE/Brier 不能解读为\"概率误差\"**，只能用于系统间同位比较与\"有没有排序能力\"的判断。",
        "`AUROC` 与 `AURC` 只依赖排序，不受\"不是概率\"影响，是这里最可信的两个数。",
        "",
        "口径：只统计**可答 + 未拒答 + 有置信度**的题（与 `metrics.ece` 完全一致）。",
        "缺失置信度的题数单列，避免用\"有效样本\"悄悄缩小分母。",
        "",
        "## 4.1 用 `confidence` 字段（仅 b4 / b5_legacy 有值）",
        "",
    ]
    for source, title in (("field", "4.1 置信度来源：`confidence` 字段"),
                          ("score", "4.2 置信度来源：`pred_evidence[0].score`（回退口径，全部系统）")):
        if source == "score":
            lines += [f"## {title}", ""]
            lines += [
                "b5_prf / b5_prf_learned 的 `confidence` 为 None，只能用 Top-1 证据的融合分。",
                "该分数是检索相关度，**不是答对概率**，其数值范围与准确率不在同一尺度。",
                "",
            ]
        rows = []
        for ds in loaded:
            for syskey in ds["systems"]:
                recs = ds["by_system"][syskey]
                usable = []
                missing = 0
                for r in recs:
                    if not _scored(r) or not r.get("answerable") or r.get("abstained"):
                        continue
                    c = _conf_of(r, source)
                    if c is None:
                        missing += 1
                        continue
                    usable.append((c, bool(r.get("correct"))))
                if not usable:
                    rows.append([ds["key"], syskey, "NA", str(missing), "NA", "NA", "NA", "NA",
                                 "无可用置信度"])
                    raw.setdefault("calibration", {}).setdefault(source, {}).setdefault(ds["key"], {})[syskey] = {
                        "n": 0, "n_missing": missing}
                    continue
                scores = [c for c, _ in usable]
                labels = [y for _, y in usable]
                n = len(usable)
                ece_val = metrics.ece(
                    [{"answerable": True, "abstained": False, "confidence": c, "correct": y}
                     for c, y in usable]
                )
                brier = stats.brier_score(scores, labels)
                auc = stats.auroc(scores, labels)
                au = stats.aurc(scores, labels)
                acc = sum(1 for y in labels if y) / n
                sd_scores = stats._sample_sd(scores)
                rows.append([
                    ds["key"], syskey, str(n), str(missing),
                    num(ece_val["ece"]), num(brier["brier"]),
                    num(auc["auroc"]), num(au["aurc"]),
                    f"{num(acc)}（score {min(scores):.2f}–{max(scores):.2f}）",
                ])
                raw.setdefault("calibration", {}).setdefault(source, {}).setdefault(ds["key"], {})[syskey] = {
                    "n": n, "n_missing": missing, "ece": ece_val["ece"], "brier": brier["brier"],
                    "auroc": auc["auroc"], "aurc": au["aurc"], "base_risk": au["base_risk"],
                    "acc": acc, "score_min": min(scores), "score_max": max(scores),
                    "score_sd": sd_scores,
                    "risk_coverage": stats.risk_coverage_curve(scores, labels, n_points=10),
                    "bins": ece_val["bins"],
                }
        if not rows:
            continue
        lines += md_table(
            ["数据集", "系统", "n（可答+作答+有分）", "缺置信度", "ECE", "Brier", "AUROC", "AURC", "准确率 / 分数范围"],
            rows)
        lines += [""]

    lines += [
        "## 4.3 风险-覆盖（按置信度从高到低保留，看保留比例 vs 错误率）",
        "",
        "覆盖 100% 时风险 = 1−准确率；若分数有排序能力，风险应随覆盖率下降而单调下降。",
        "平缓或反跳说明该分数**不能**用来做\"低置信就拒答\"的阈值。",
        "",
    ]
    for ds in loaded:
        for syskey in ds["systems"]:
            entry = raw.get("calibration", {}).get("score", {}).get(ds["key"], {}).get(syskey)
            if not entry or not entry.get("risk_coverage"):
                continue
            pts = entry["risk_coverage"]
            rows = [[f"{p['coverage']*100:.0f}%", str(p["n"]), pct(p["acc"]), pct(p["risk"])] for p in pts]
            lines += [f"**{ds['key']} · {syskey}**（AURC={num(entry['aurc'])}，随机基线风险={num(entry['base_risk'])}）", ""]
            lines += md_table(["覆盖", "保留题数", "准确率", "风险"], rows)
            lines += [""]
    return lines, raw


# ===========================================================================
# 页号口径（长课）
# ===========================================================================
def load_scenes() -> dict[int, tuple[float, float]]:
    if not SCENES_LONG.exists():
        return {}
    data = json.loads(SCENES_LONG.read_text(encoding="utf-8"))
    return {int(s["page"]): (float(s["t_start"]), float(s["t_end"])) for s in data}


def _min_iou(a: tuple[float, float], b: tuple[float, float]) -> float:
    """overlap / min(len) —— \"较短窗被覆盖的比例\"（不用 gold page 反查）。"""
    ov = max(0.0, min(a[1], b[1]) - max(a[0], b[0]))
    short = min(a[1] - a[0], b[1] - b[0])
    if short <= 1e-9:
        return 1.0 if abs(a[0] - b[0]) <= 1e-9 else 0.0
    return ov / short


def lenient_page_hit(record: dict, win: dict[int, tuple[float, float]], criterion: str) -> float | None:
    """宽松口径页命中（只用 gold 证据时间窗 + scenes 查页集合，不用 gold page）。"""
    if not _scored(record) or not record.get("answerable"):
        return None
    gold = record.get("gold_evidence") or []
    if not any(g.get("page") is not None for g in gold):
        return None
    pe = record.get("pred_evidence") or []
    top = metrics.evidence_page(pe[0]) if pe else None
    if top is None or top not in win:
        return 0.0
    pw = win[top]
    gwins = [(float(g["t_start"]), float(g["t_end"])) for g in gold]
    if criterion == "exact":
        gp = {g.get("page") for g in gold if g.get("page") is not None}
        return 1.0 if top in gp else 0.0
    if criterion == "overlap":
        return 1.0 if any(metrics.interval_iou(pw, g) > 0 for g in gwins) else 0.0
    if criterion.startswith("minIoU>="):
        th = float(criterion.split(">=")[1])
        return 1.0 if max(_min_iou(pw, g) for g in gwins) >= th else 0.0
    if criterion == "any_overlap":
        pages = [metrics.evidence_page(p) for p in pe]
        for pg in pages:
            if pg is None or pg not in win:
                continue
            if any(metrics.interval_iou(win[pg], g) > 0 for g in gwins):
                return 1.0
        return 0.0
    raise ValueError(f"unknown criterion {criterion!r}")


def build_table_page_scope(loaded: list[dict], *, n_resamples: int, seed: int) -> tuple[list[str], dict]:
    raw: dict = {}
    win = load_scenes()
    lines = [
        "# 表 5：长课 PageAcc 的页号口径缺陷与敏感性分析",
        "",
        "## 5.1 缺陷是什么（已核实，可复算）",
        "",
        "`data/ceqa/long_full/scenes_full_union.json` 把**两套页号**拼在一条时间轴上：",
        "",
        "| 页号空间 | 页号 | 节点数 | 覆盖范围 |",
        "| --- | --- | ---: | --- |",
        "| 粗页（真实幻灯片） | 7–29 | 23 | 只覆盖 5 段源课的前 ~300s，时间轴覆盖极稀疏 |",
        "| 细页（25s 抽帧） | 100–257 | 158 | 连续平铺 2.0–3897.1s 全片 |",
        "",
        "题库 `data/ceqa/long/ceqa_long.jsonl` 的 gold page **全部落在粗页空间**。",
        "因此在粗页覆盖的时间段里，同一时刻存在\"一粗一细\"两个等价页；系统报细页号时按精确匹配判错，",
        "但内容其实可能是**同一张幻灯片**（具体实例见 5.2 末尾的\"等价页实例\"表，由脚本从数据里抽出）。",
        "",
        "结论：**长课 PageAcc@1 在页号空间统一前不得用于对外结论**。下面的敏感性阶梯量化\"被低估了多少\"。",
        "",
        "## 5.2 敏感性阶梯（数据：`eval/results/final_long`，长课 test，分母 n=55）",
        "",
        "判定口径（全部只用 **gold 证据时间窗 + scenes 查页窗**，不用 gold page 反查）：",
        "",
        "| 口径 | 定义 |",
        "| --- | --- |",
        "| `exact`（原口径） | Top-1 引用页 == gold 页号 |",
        "| `overlap`（宽松，Lead 指定） | Top-1 页的 scenes 时间窗与 gold 时间窗**有正重叠** |",
        "| `minIoU>=0.5` / `>=0.8` / `>=0.95`（推荐折中） | 重叠 / 较短窗长度 ≥ 阈值，即\"预测页的抽帧时刻确实落在 gold 证据时段内\" |",
        "| `any_overlap`（参考，偏乐观） | 任一条 pred_evidence 的页与 gold 时间窗有正重叠 |",
        "",
        "⚠️ 注意不要用 `interval_iou ≥ 0` 做\"重叠\"判据——IoU 恒 ≥ 0，该判据恒真，会得到 100% 的假结果。",
        "",
    ]
    ds_union = next((d for d in loaded if d["key"] == "long_union"), None)
    if ds_union is None:
        lines += ["> 缺少 `eval/results/final_long`，本节跳过。", ""]
        return lines, raw
    crits = ["exact", "overlap", "minIoU>=0.5", "minIoU>=0.8", "minIoU>=0.95", "any_overlap"]
    ladder_rows = []
    ladder_raw: dict = {}
    for syskey in ds_union["systems"]:
        recs = ds_union["by_system"][syskey]
        entry = {}
        row = [syskey]
        for crit in crits:
            vals = [lenient_page_hit(r, win, crit) for r in recs]
            vals = [v for v in vals if v is not None]
            if not vals:
                row.append("NA")
                entry[crit] = {"n": 0, "value": None}
                continue
            val = sum(vals) / len(vals)
            ci = stats.bootstrap_ci(vals, n_resamples=n_resamples, seed=seed)
            row.append(f"{pct(val)}  {ci_txt(ci['ci_low'], ci['ci_high'])}")
            entry[crit] = {"n": len(vals), "value": val, "ci": ci}
        ladder_rows.append(row)
        ladder_raw[syskey] = entry
    lines += md_table(["系统"] + crits, ladder_rows)
    lines += [""]
    # 差值
    diff_rows = []
    for syskey, entry in ladder_raw.items():
        if entry["exact"]["value"] is None:
            continue
        more = entry["minIoU>=0.5"]
        loose = entry["overlap"]
        if more["value"] is not None:
            diff_rows.append([
                syskey,
                pct(entry["exact"]["value"]),
                pct(loose["value"]) if loose["value"] is not None else "NA",
                fmt_signed(loose["value"] - entry["exact"]["value"], as_pct=True) + "pp"
                if loose["value"] is not None else "NA",
                pct(more["value"]),
                fmt_signed(more["value"] - entry["exact"]["value"], as_pct=True) + "pp",
            ])
    if diff_rows:
        lines += ["**口径差值的量级（这就是\"页号空间错\"造成的低估）**", ""]
        lines += md_table(
            ["系统", "原口径 exact", "宽松 overlap", "Δ(overlap−exact)", "推荐 minIoU≥0.5", "Δ(minIoU−exact)"],
            diff_rows)
        # 全部由数据生成，不写死数字
        pairs_txt = []
        deltas_loose, deltas_more = [], []
        for syskey, entry in ladder_raw.items():
            if entry["exact"]["value"] is None:
                continue
            for crit, bucket in (("minIoU>=0.5", deltas_more), ("overlap", deltas_loose)):
                if entry[crit]["value"] is not None:
                    bucket.append(entry[crit]["value"] - entry["exact"]["value"])
            more = entry["minIoU>=0.5"]
            loose = entry["overlap"]
            if more["value"] is not None and loose["value"] is not None:
                pairs_txt.append(
                    f"{syskey}：exact {pct(entry['exact']['value'])} → overlap {pct(loose['value'])}"
                    f"（{fmt_signed(loose['value'] - entry['exact']['value'], as_pct=True)}pp）"
                    f" / minIoU≥0.5 {pct(more['value'])}"
                    f"（{fmt_signed(more['value'] - entry['exact']['value'], as_pct=True)}pp）")
        if deltas_more:
            lines += ["", "读法（关键结论，数字全部由本脚本算出）："]
            lines += [f"- {t}" for t in pairs_txt]
            lines += [
                f"- 以最保守的 `minIoU≥0.5` 计，旧口径低估了 "
                f"{min(deltas_more)*100:.1f}–{max(deltas_more)*100:.1f}pp；"
                f"用宽松的正重叠口径则为 {min(deltas_loose)*100:.1f}–{max(deltas_loose)*100:.1f}pp。",
                "- 这个差距本身已达到/超过长课样本能分辨的 MDE，所以**不能**据此宣称某个系统"
                "\"页能力很强\"，只能说明旧口径确实系统性偏低。",
                "",
            ]
    # ---- 等价页实例（从数据里抽真实例子，不写死） ----
    eq_rows = []
    for syskey in ds_union["systems"]:
        for r in ds_union["by_system"][syskey]:
            exact = lenient_page_hit(r, win, "exact")
            loose = lenient_page_hit(r, win, "overlap")
            if exact == 0.0 and loose == 1.0:
                gold = r.get("gold_evidence") or []
                gp = [g.get("page") for g in gold if g.get("page") is not None]
                pe = r.get("pred_evidence") or []
                top = metrics.evidence_page(pe[0]) if pe else None
                gw = [(float(g["t_start"]), float(g["t_end"])) for g in gold]
                eq_rows.append([
                    syskey, str(r.get("item_id")), str(gp),
                    str(top), (f"{win[top][0]:.1f}–{win[top][1]:.1f}s" if top in win else "NA"),
                    (f"{gw[0][0]:.1f}–{gw[0][1]:.1f}s" if gw else "NA"),
                ])
                break
    if eq_rows:
        lines += [
            "**等价页实例（原口径判错、宽松口径判对的真实题目，每系统取 1 例）**",
            "",
        ]
        lines += md_table(["系统", "题号", "gold 页", "pred Top-1 页", "pred 页时间窗", "gold 证据时间窗"], eq_rows)
        lines += [""]
    raw["ladder"] = ladder_raw
    raw["equivalent_page_examples"] = eq_rows

    # ---- A/B 变体配对检验 ----
    lines += [
        "## 5.3 页号统一变体 A / B 的配对检验（vs 旧 union 基线）",
        "",
        "两个变体（Lead 跑出，`eval/results/lead_canon_long` 与 `eval/results/lead_alias_long`）：",
        "",
        "| 变体 | 做法 | 索引节点 |",
        "| --- | --- | ---: |",
        "| A (`long_canon`) | 删除与粗页时间重叠的细页副本 | 122（−32.6%） |",
        "| B (`long_alias`) | 细页号别名重映射到粗页号，节点不变 | 181 |",
        "",
        "⚠️ **A/B 与基线是同一套系统在三种 scenes 下的结果，不是三个不同模型**；按 `item_id` 配对。",
        "⚠️ 长课 test 可答配对题 n=55，**所有 CI 都会很宽**，请只读方向与量级，不要读小数点。",
        "",
    ]
    ref_key = "long_union"
    ref_ds = ds_union
    pair_specs = [("long_canon", "A"), ("long_alias", "B")]
    ab_rows = []
    ab_raw: dict = {}
    for variant_key, vname in pair_specs:
        var_ds = next((d for d in loaded if d["key"] == variant_key), None)
        if var_ds is None:
            continue
        for syskey in var_ds["systems"]:
            if syskey not in ref_ds["systems"]:
                continue
            for mname in ("PageAcc@1", "ECR", "tIoU@0.3", "AnsAcc"):
                metric = METRIC_BY_NAME[mname]
                paired = align_pair(var_ds["by_system"][syskey], ref_ds["by_system"][syskey], metric)
                if paired is None or not paired["a"]:
                    continue
                # 方向：变体 − 基线
                res = paired_test(paired, metric, n_resamples=n_resamples, seed=seed)
                as_pct, digs = disp(mname)
                ci = res["bca"] if res["bca"] and res["bca"].get("ci_low") is not None else res["pct"]
                ab_rows.append([
                    vname, syskey, mname, str(res["n_pairs"]),
                    fmt_signed(res["delta"], as_pct=as_pct) + ("pp" if as_pct else ""),
                    ci_txt((ci or {}).get("ci_low"), (ci or {}).get("ci_high"), as_pct=as_pct),
                    fmt_p(res.get("mcnemar_p") if res["test"] == "mcnemar_exact" else res.get("perm_p")),
                ])
                ab_raw[f"{vname}|{syskey}|{mname}"] = res
    if ab_rows:
        lines += md_table(["变体", "系统", "指标", "n 对", "Δ（变体−基线）", "95%CI(BCa)", "p"], ab_rows)
        lines += [""]
    # A vs B
    ab2_rows = []
    dsA = next((d for d in loaded if d["key"] == "long_canon"), None)
    dsB = next((d for d in loaded if d["key"] == "long_alias"), None)
    if dsA and dsB:
        for syskey in dsA["systems"]:
            if syskey not in dsB["systems"]:
                continue
            for mname in ("PageAcc@1", "ECR", "tIoU@0.3"):
                metric = METRIC_BY_NAME[mname]
                paired = align_pair(dsA["by_system"][syskey], dsB["by_system"][syskey], metric)
                if paired is None or not paired["a"]:
                    continue
                res = paired_test(paired, metric, n_resamples=n_resamples, seed=seed)
                as_pct, digs = disp(mname)
                ci = res["bca"] if res["bca"] and res["bca"].get("ci_low") is not None else res["pct"]
                ab2_rows.append([
                    syskey, mname, str(res["n_pairs"]),
                    fmt_signed(res["delta"], as_pct=as_pct) + ("pp" if as_pct else ""),
                    ci_txt((ci or {}).get("ci_low"), (ci or {}).get("ci_high"), as_pct=as_pct),
                    fmt_p(res.get("mcnemar_p") if res["test"] == "mcnemar_exact" else res.get("perm_p")),
                ])
                ab_raw[f"A_vs_B|{syskey}|{mname}"] = res
        if ab2_rows:
            lines += ["**A vs B（同一系统、两种页号统一方案）**", ""]
            lines += md_table(["系统", "指标", "n 对", "Δ（A−B）", "95%CI(BCa)", "p"], ab2_rows)
            lines += [""]

    # ---- 5.4 指标冲突：全部由数据生成 ----
    n_pg_long = single_metric(ds_union["by_system"][ds_union["systems"][0]],
                              METRIC_BY_NAME["PageAcc@1"],
                              n_resamples=200, seed=seed)["n"]
    lines += [
        "## 5.4 指标冲突：这不是同一维度的等价改进",
        "",
        f"下面的数字全部由本脚本从三个结果目录重算（PageAcc/ECR/tIoU 的分母为长课可答且 gold 带页号的 {n_pg_long} 题）。",
        "",
    ]
    var_tbl = []
    systems_common = [s for s in ds_union["systems"] if s in (dsA["systems"] if dsA else [])]
    for syskey in systems_common:
        row = [syskey]
        for dskey, dsobj in (("long_union", ds_union), ("long_canon", dsA), ("long_alias", dsB)):
            if dsobj is None or syskey not in dsobj["systems"]:
                row.append("NA")
                continue
            recs = dsobj["by_system"][syskey]
            row.append(" / ".join([
                pct(single_metric(recs, METRIC_BY_NAME["PageAcc@1"], n_resamples=200, seed=seed)["value"]),
                num(single_metric(recs, METRIC_BY_NAME["ECR"], n_resamples=200, seed=seed)["value"], 3),
                pct(single_metric(recs, METRIC_BY_NAME["tIoU@0.3"], n_resamples=200, seed=seed)["value"]),
            ]))
        var_tbl.append(row)
    if var_tbl:
        lines += md_table(
            ["系统", "旧 union（PageAcc / ECR / tIoU）", "变体 A", "变体 B"], var_tbl)
        lines += [
            "",
            "**必须写进汇报的口径声明**：",
            "",
            "1. **页粒度与时间粒度是权衡关系**：变体 A 删掉 25s 细页后 PageAcc 上升、tIoU 下降；",
            "   变体 B 保留细粒度后 ECR/tIoU 略好、PageAcc 略低。这不是\"都变好了\"，也不是矛盾，",
            "   而是同一份数据上两个指标互相拉扯。",
            "2. 任何跨变体的指标比较都必须带 n 与 95%CI；n=55 时长课能分辨的差异在十几到二十几 pp 量级",
            "   （见 `table_power.md`），A 与 B 之间 1–4pp 的差**不足为凭**。",
            "3. 历史对外材料里出现的长课 PageAcc（旧口径 9.1% / 18.2%）一律标注",
            "   **\"旧口径（双页号），已被变体 A 替换\"**，不得与新口径数字并列比较。",
            "",
        ]
    raw["ab_pairs"] = ab_raw
    return lines, raw


# ===========================================================================
# 判分器一致性（rule vs strict）
# ===========================================================================
def strict_match(
    pred: str | None,
    gold: str | None,
    *,
    f1_threshold: float = 0.80,
    min_len_ratio: float = 0.10,
) -> bool:
    """严格判分：规范化完全相等，或"包含且长度可比"，或 charF1 ≥ 更高阈值。

    动机：规则判分的 `normalized_match` 是**双向包含**。当 gold 只有 2–4 个字
    （"损耗""开始状态"）而 pred 是整页 OCR/摘要拼接（70–130 字）时，`gold in pred`
    几乎恒真 → 大量"判对"其实只是"gold 出现在那一页里"。

    实测（v0.6 test，b5_prf）：rule 判对的 14 题里，`len(短)/len(长)` 的中位数只有 0.052，
    最大 0.271 —— 也就是说 gold 平均只占返回串的 5%。本判分器把这一路假阳性挡掉。

    注意：`strict` 是**敏感性上界，不是"真值"**。被判掉的题里有相当一部分实质答对了，
    只是答案被包在整页文本里。正确修法是做答案片段抽取（answer_v2），而不是换更严的判分器。
    """
    p = metrics.normalized_text(pred)
    g = metrics.normalized_text(gold)
    if not p or not g:
        return False
    if p == g:
        return True
    shorter, longer = (p, g) if len(p) <= len(g) else (g, p)
    if shorter in longer and len(shorter) / len(longer) >= min_len_ratio:
        return True
    return metrics.char_f1(pred, gold) >= f1_threshold


def rule_match(pred: str | None, gold: str | None, *, f1_threshold: float = 0.6) -> bool:
    return metrics.answer_match(pred, gold, f1_threshold=f1_threshold)


def build_judge_analysis(loaded: list[dict], *, seed: int) -> tuple[list[str], dict]:
    raw: dict = {"per_dataset": {}, "disagreements": [], "sensitivity": {}}
    lines = [
        "# 表 6：判分器一致性（规则判分 vs 严格判分）",
        "",
        "## 6.1 两个判分器",
        "",
        "| 判分器 | 规则 |",
        "| --- | --- |",
        "| `rule:v1`（现用） | 归一化后**双向包含** 判对，或 charF1 ≥ 0.60 |",
        "| `strict:v1`（本次新增） | 归一化后**完全相等**，或包含且 `len(短)/len(长) ≥ 0.10`，或 charF1 ≥ 0.80 |",
        "",
        "严格判分针对的已知缺陷：gold 常见 2–4 字短答案（\"损耗\"、\"开始状态\"），",
        "而 b5_prf 的 `pred_answer` 常是整页摘要拼接，`gold in pred` 几乎恒真。",
        "下表量化这块\"水分\"，并在 6.4 给出**判分严格度曲线**而不是单一阈值下的结论。",
        "",
        "口径：只统计**可答题且未拒答**的题（拒答题两侧都判错，不进入一致性检验）；",
        "同时验证\"用结果文件里的 pred/gold 重算 rule 判决\"与存储的 `answer_match` 是否完全一致（可复现性检查）。",
        "",
        "⚠️ **关于 Cohen's κ 的读法**：当一方判分器几乎没有正例（本例 strict 侧接近 0）时，",
        "κ 会因边际分布退化而趋近 0，**即使 po 很高**；这是已知的 κ 悖论（prevalence/kappa paradox），",
        "不能读成\"两个判分器毫无一致性\"。因此本表并列给出四格计数与 po，κ 只作参考。",
        "",
    ]
    sens_rows = []
    overall_a, overall_b = [], []
    for ds in loaded:
        ds_entry = {"systems": {}}
        lines += [f"## {ds['key']}：{ds['spec']['label']}", ""]
        rows = []
        for syskey in ds["systems"]:
            recs = [r for r in ds["by_system"][syskey]
                    if _scored(r) and r.get("answerable") and not r.get("abstained")]
            if not recs:
                continue
            rules, stricts, mismatch = [], [], 0
            ratios = []
            for r in recs:
                p, g = r.get("pred_answer"), r.get("gold_answer")
                rm = rule_match(p, g)
                if bool(r.get("answer_match")) != rm:
                    mismatch += 1
                rules.append(rm)
                stricts.append(strict_match(p, g))
                if rm:
                    pn = metrics.normalized_text(p or "")
                    gn = metrics.normalized_text(g or "")
                    if pn and gn:
                        ratios.append(min(len(pn), len(gn)) / max(len(pn), len(gn)))
            kap = stats.cohens_kappa_ci(rules, stricts, n_resamples=2000, seed=seed)
            po = sum(1 for a, b in zip(rules, stricts) if a == b) / len(rules)
            n_rule = sum(1 for x in rules if x)
            n_strict = sum(1 for x in stricts if x)
            both = sum(1 for a, b in zip(rules, stricts) if a and b)
            rule_only = sum(1 for a, b in zip(rules, stricts) if a and not b)
            strict_only = sum(1 for a, b in zip(rules, stricts) if not a and b)
            both_wrong = len(rules) - both - rule_only - strict_only
            ratios.sort()
            med_ratio = ratios[len(ratios) // 2] if ratios else None
            rows.append([
                syskey, str(len(recs)),
                f"{both}/{rule_only}/{strict_only}/{both_wrong}",
                str(n_rule), pct(n_rule / len(recs)),
                str(n_strict), pct(n_strict / len(recs)),
                pct(po), num(kap["kappa"]),
                (f"[{kap['ci_low']:.2f}, {kap['ci_high']:.2f}]" if kap["ci_low"] is not None else "NA"),
                (f"{med_ratio:.3f}（max {ratios[-1]:.3f}）" if ratios else "NA"),
                str(mismatch),
            ])
            overall_a.extend(rules)
            overall_b.extend(stricts)
            ds_entry["systems"][syskey] = {
                "n": len(recs), "n_rule_correct": n_rule, "n_strict_correct": n_strict,
                "cells": {"both": both, "rule_only": rule_only,
                          "strict_only": strict_only, "both_wrong": both_wrong},
                "rule_acc": n_rule / len(recs), "strict_acc": n_strict / len(recs),
                "agreement": po, "kappa": kap["kappa"], "kappa_ci": [kap["ci_low"], kap["ci_high"]],
                "median_len_ratio_of_rule_positives": med_ratio,
                "max_len_ratio_of_rule_positives": ratios[-1] if ratios else None,
                "rule_vs_stored_mismatch": mismatch,
            }
        if rows:
            lines += md_table(
                ["系统", "n（可答+未拒答）", "四格 对/对,对/错,错/对,错/错",
                 "rule 判对", "rule 一致率", "strict 判对", "strict 一致率",
                 "po", "Cohen's κ", "κ 95%CI", "rule 正例的长度比（中位/max）", "重算不一致"],
                rows)
            lines += [""]
        raw["per_dataset"][ds["key"]] = ds_entry

        # 对 AnsAcc 的实际影响（含 TQ 的时间命中路径）
        impact = []
        for syskey in ds["systems"]:
            recs = ds["by_system"][syskey]
            ans = [r for r in recs if _scored(r) and r.get("answerable")]
            if not ans:
                continue
            n = len(ans)
            n_rule = 0
            n_strict = 0
            for r in ans:
                abst = bool(r.get("abstained"))
                rr = False if abst else rule_match(r.get("pred_answer"), r.get("gold_answer"))
                ss = False if abst else strict_match(r.get("pred_answer"), r.get("gold_answer"))
                if metrics.task_correct(
                    answerable=True, task_type=str(r.get("task_type") or ""),
                    answer_match_value=rr, tiou_hit_value=bool(r.get("tiou_hit03")),
                    abstained=abst,
                ):
                    n_rule += 1
                if metrics.task_correct(
                    answerable=True, task_type=str(r.get("task_type") or ""),
                    answer_match_value=ss, tiou_hit_value=bool(r.get("tiou_hit03")),
                    abstained=abst,
                ):
                    n_strict += 1
            impact.append([
                syskey, str(n), f"{n_rule} ({pct(n_rule / n)})", f"{n_strict} ({pct(n_strict / n)})",
                fmt_signed((n_strict - n_rule) / n, as_pct=True) + "pp",
            ])
            raw["per_dataset"][ds["key"]]["systems"].setdefault(syskey, {}).update({
                "ansacc_n": n, "ansacc_rule": n_rule / n, "ansacc_strict": n_strict / n,
            })
        if impact:
            lines += [
                f"**对 AnsAcc 的影响（{ds['key']}）**：换判分器后 AnsAcc 会掉多少？",
                "",
                "注意：`strict` 是**下界**（把\"答案被包在整页里但实质答对\"也判错），`rule` 是**上界**",
                "（把\"gold 恰好出现在整页里\"判对）。真实值在这两者之间，精确值需要 answer_v2 的答案片段抽取。",
                "",
            ]
            lines += md_table(
                ["系统", "可答 n", "AnsAcc（rule，上界）", "AnsAcc（strict，下界）", "差值（strict−rule）"],
                impact)
            lines += [""]

    if overall_a:
        kap_all = stats.cohens_kappa_ci(overall_a, overall_b, n_resamples=2000, seed=seed)
        lines += [
            "## 6.3 合并（所有数据集全部系统，仅作一致性总览）",
            "",
            f"- 题数 n = {len(overall_a)}；rule 判对 {sum(overall_a)}，strict 判对 {sum(overall_b)}。",
            f"- 一致率 po = {num(kap_all['po'])}；Cohen's κ = {num(kap_all['kappa'])}"
            + (f"（95%CI [{kap_all['ci_low']:.2f}, {kap_all['ci_high']:.2f}]）" if kap_all["ci_low"] is not None else ""),
            "- 解读尺度（Landis & Koch, 1977）：<0.20 微弱 / 0.21–0.40 一般 / 0.41–0.60 中等 / "
            "0.61–0.80 较强 / 0.81–1.00 很强。",
            "",
        ]
        raw["overall"] = {
            "n": len(overall_a), "n_rule_correct": sum(overall_a),
            "n_strict_correct": sum(overall_b), "po": kap_all["po"],
            "kappa": kap_all["kappa"], "kappa_ci": [kap_all["ci_low"], kap_all["ci_high"]],
        }

    # 判分严格度曲线：只调长度比阈值，看 rule 的判对能存活多少
    lines += [
        "## 6.4 判分严格度曲线（关键证据：rule 的判对有多脆弱）",
        "",
        "固定 charF1 阈值 = 0.60（与 `rule:v1` 相同），只逐级提高\"长度比\"门槛：",
        "`len(短)/len(长) ≥ ρ`。`ρ=0` 等价于原 rule 判分（只用包含关系，不限长度）。",
        "每一格是\"在该门槛下仍判对\"的题数，分母为该数据集的可答且未拒答题数。",
        "",
    ]
    curve_rows = []
    rhos = (0.0, 0.02, 0.05, 0.10, 0.15, 0.20, 0.30, 0.50)
    for ds in loaded:
        for syskey in ds["systems"]:
            recs = [r for r in ds["by_system"][syskey]
                    if _scored(r) and r.get("answerable") and not r.get("abstained")]
            if not recs:
                continue
            row = [ds["key"], syskey, str(len(recs))]
            base = None
            for rho in rhos:
                cnt = sum(1 for r in recs
                          if strict_match(r.get("pred_answer"), r.get("gold_answer"),
                                          f1_threshold=0.60, min_len_ratio=rho))
                if rho == 0.0:
                    base = cnt
                row.append(f"{cnt}")
                raw["sensitivity"][f"{ds['key']}|{syskey}|ratio={rho}"] = cnt / len(recs)
            row.append(f"{base}" if base is not None else "NA")
            curve_rows.append(row)
    lines += md_table(
        ["数据集", "系统", "n"] + [f"ρ={r}" for r in rhos] + ["rule 原判对（应等于 ρ=0）"],
        curve_rows)
    lines += [
        "",
        "读法：只要给\"包含\"加上任何长度可比要求，b5_prf 系的判对数就大幅塌缩——",
        "说明这些判对**主要来自\"gold 出现在整页文本里\"，而不是\"系统给出了这个答案\"**。",
        "这不是判分器调参问题，而是 `pred_answer` 没有做答案片段抽取（见 `docs/ceqa/STATS_PROTOCOL.md` 的改进项）。",
        "",
    ]

    # 分歧样例
    lines += [
        "## 6.5 分歧清单（前 20 条，全量见 `judge_disagreement.json`）",
        "",
        "`rule=对 / strict=错` = 规则判分的假阳性，是\"AnsAcc 被高估\"的直接证据。",
        "",
    ]
    dis_rows = []
    for ds in loaded:
        for syskey in ds["systems"]:
            for r in ds["by_system"][syskey]:
                if not _scored(r) or not r.get("answerable") or r.get("abstained"):
                    continue
                p, g = r.get("pred_answer"), r.get("gold_answer")
                rm = rule_match(p, g)
                sm = strict_match(p, g)
                if rm != sm:
                    pn = metrics.normalized_text(p or "")
                    gn = metrics.normalized_text(g or "")
                    ratio = (min(len(pn), len(gn)) / max(len(pn), len(gn))) if (pn and gn) else None
                    item = {
                        "dataset": ds["key"], "system": syskey, "item_id": r.get("item_id"),
                        "task_type": r.get("task_type"), "clip": r.get("clip"),
                        "rule": rm, "strict": sm,
                        "char_f1": r.get("char_f1"),
                        "gold_answer": (g or "")[:200],
                        "pred_answer": (p or "")[:300],
                        "gold_len": len(gn),
                        "pred_len": len(pn),
                        "len_ratio": ratio,
                        "kind": "rule假阳性" if (rm and not sm) else "rule假阴性",
                        "needs_human_review": bool(ratio is not None and ratio >= 0.10),
                    }
                    raw["disagreements"].append(item)
                    if len(dis_rows) < 20:
                        dis_rows.append([
                            item["dataset"] + "/" + syskey, item["item_id"], item["task_type"],
                            "对/错(假阳性)" if item["kind"] == "rule假阳性" else "错/对(假阴性)",
                            f"{item['gold_len']}/{item['pred_len']}",
                            num(item["char_f1"], 3),
                            (g or "")[:18], (p or "")[:30],
                        ])
    if dis_rows:
        lines += md_table(
            ["数据集/系统", "题号", "题型", "rule/strict", "gold/pred 归一长度", "charF1", "gold", "pred（截断）"],
            dis_rows)
        lines += [""]
    n_fp = sum(1 for d in raw["disagreements"] if d["kind"] == "rule假阳性")
    n_fn = sum(1 for d in raw["disagreements"] if d["kind"] == "rule假阴性")
    n_review = sum(1 for d in raw["disagreements"] if d.get("needs_human_review"))
    total_rule_pos = sum(v.get("n_rule_correct", 0)
                         for ds_entry in raw["per_dataset"].values()
                         for v in ds_entry["systems"].values())
    n_strict_all = sum(v.get("n_strict_correct", 0)
                       for ds_entry in raw["per_dataset"].values()
                       for v in ds_entry["systems"].values())
    lines += [
        f"分歧总数 {len(raw['disagreements'])} 条，其中 **rule 假阳性 {n_fp} 条**、rule 假阴性 {n_fn} 条。",
        "",
        "**这批分歧不能一概叫\"假阳性\"，必须再分两类（这是本轮算不出来、需要人工的那部分）**：",
        "",
        f"- 长度比 < 0.10 的 **{n_fp - n_review}** 条：pred 是整页导读串，gold 只是被\"包含\"进去。",
        "  这类几乎必然是**确凿假阳性**（判分器把\"这一页提到过\"当成\"答对了\"）。",
        f"- 长度比 ≥ 0.10 的 **{n_review}** 条：例如 gold=\"16\"、pred=\"…Q 的這個節點代價值就是 16\"，",
        "  **实质上是答对的**，属于 strict 判分的误杀（`needs_human_review=true`）。",
        "",
        "结论只写到这里为止：本轮**没有**做逐例人工复核，因此**不给出\"假阳性率\"**，",
        "只说两件有据可查的事——(1) 全部系统合计 rule 判对 "
        f"{total_rule_pos} 条、strict 判对 {n_strict_all} 条，两者的差就是判分器不确定区间；",
        "(2) 只要加上长度可比要求，rule 的判对数就从两位数塌到个位数（见 6.4 曲线）。",
        "逐例复核清单已写入 `judge_disagreement.json`，供后续标注工作直接使用。",
        "",
    ]
    raw["n_false_positive"] = n_fp
    raw["n_false_negative"] = n_fn
    raw["n_needs_human_review"] = n_review
    return lines, raw


# ===========================================================================
# 多 seed 稳定性
# ===========================================================================
def build_stability(loaded: list[dict], *, n_resamples: int) -> dict:
    out: dict = {
        "seeds": list(SEEDS),
        "n_resamples": n_resamples,
        "note": "点估计不随 seed 变化；这里只看 CI 端点的 seed 波动。"
                "波动大 = CI 对重采样敏感 = 该格子的结论不稳健（通常因 n 小或分布偏斜）。",
        "datasets": {},
    }
    key_metrics = ("AnsAcc", "tIoU@0.3", "PageAcc@1", "ECR", "charF1")
    for ds in loaded:
        ds_out: dict = {"systems": {}, "pairs": {}}
        for syskey in ds["systems"]:
            recs = ds["by_system"][syskey]
            sys_out: dict = {}
            for mname in key_metrics:
                metric = METRIC_BY_NAME[mname]
                vals = metric.values(recs)
                if not vals:
                    continue
                points = []
                for seed in SEEDS:
                    pct_ci = stats.bootstrap_ci(vals, n_resamples=n_resamples, seed=seed)
                    bca = stats.bca_bootstrap_ci(vals, n_resamples=n_resamples, seed=seed)
                    points.append({
                        "seed": seed,
                        "pct_low": pct_ci["ci_low"], "pct_high": pct_ci["ci_high"],
                        "bca_low": bca["ci_low"], "bca_high": bca["ci_high"],
                        "bca_fallback": bca.get("fallback"),
                    })
                lows = [p["pct_low"] for p in points if p["pct_low"] is not None]
                highs = [p["pct_high"] for p in points if p["pct_high"] is not None]
                bl = [p["bca_low"] for p in points if p["bca_low"] is not None]
                bh = [p["bca_high"] for p in points if p["bca_high"] is not None]
                sys_out[mname] = {
                    "n": len(vals),
                    "value": sum(vals) / len(vals),
                    "per_seed": points,
                    "pct_low_range": (max(lows) - min(lows)) if lows else None,
                    "pct_high_range": (max(highs) - min(highs)) if highs else None,
                    "bca_low_range": (max(bl) - min(bl)) if bl else None,
                    "bca_high_range": (max(bh) - min(bh)) if bh else None,
                }
            ds_out["systems"][syskey] = sys_out
        # 配对 Δ 的 seed 波动（对 b5_prf 参照）
        ref = "b5_prf" if "b5_prf" in ds["systems"] else None
        if ref:
            for other in ds["systems"]:
                if other == ref:
                    continue
                pair_out: dict = {}
                for mname in key_metrics:
                    metric = METRIC_BY_NAME[mname]
                    paired = align_pair(ds["by_system"][other], ds["by_system"][ref], metric)
                    if paired is None or not paired["a"]:
                        continue
                    pts = []
                    for seed in SEEDS:
                        d = stats.bootstrap_delta_ci(paired["a"], paired["b"],
                                                    n_resamples=n_resamples, seed=seed)
                        pts.append({"seed": seed, "low": d["ci_low"], "high": d["ci_high"]})
                    lows = [p["low"] for p in pts if p["low"] is not None]
                    highs = [p["high"] for p in pts if p["high"] is not None]
                    pair_out[mname] = {
                        "n_pairs": len(paired["a"]),
                        "delta": sum(paired["a"]) / len(paired["a"]) - sum(paired["b"]) / len(paired["b"]),
                        "per_seed": pts,
                        "low_range": (max(lows) - min(lows)) if lows else None,
                        "high_range": (max(highs) - min(highs)) if highs else None,
                    }
                ds_out["pairs"][f"{other}_vs_{ref}"] = pair_out
        out["datasets"][ds["key"]] = ds_out
    return out


def stability_markdown(stab: dict) -> list[str]:
    lines = [
        "# 表 7：多 seed 稳定性",
        "",
        "点估计不受 seed 影响；下表只报 CI 端点在 "
        + ", ".join(str(s) for s in stab["seeds"])
        + f" 五个 seed（各 B={stab['n_resamples']} 次重采样）下的**极差**。",
        "",
        "判读：极差 < 1pp → CI 稳健；1–3pp → 一般，引用时给区间而非单点；",
        "> 3pp → CI 本身不稳定，该格子的\"显著/不显著\"结论不可靠。全量数据见 `stability.json`。",
        "",
    ]
    rows = []
    worst = []
    for dskey, ds in stab["datasets"].items():
        for syskey, sys_out in ds["systems"].items():
            for mname, m in sys_out.items():
                if m["pct_low_range"] is None:
                    continue
                rng = max(m["pct_low_range"], m["pct_high_range"])
                verdict = "稳健" if rng < 0.01 else ("一般" if rng < 0.03 else "不稳健")
                rows.append([
                    dskey, syskey, mname, str(m["n"]),
                    f"{m['pct_low_range']*100:.2f}pp", f"{m['pct_high_range']*100:.2f}pp", verdict,
                ])
                if rng >= 0.03:
                    worst.append(f"{dskey}/{syskey}/{mname}（极差 {rng*100:.1f}pp）")
    lines += md_table(["数据集", "系统", "指标", "n", "CI 下限极差", "CI 上限极差", "稳健性"], rows)
    lines += [""]
    if worst:
        lines += ["**不稳健的格子（引用时必须谨慎）**：", ""]
        lines += [f"- {w}" for w in worst]
        lines += [""]
    else:
        lines += ["所有格子 CI 的 seed 极差 < 3pp（但仍不等于结论稳健——见 MDE 表）。", ""]
    rows2 = []
    for dskey, ds in stab["datasets"].items():
        for pairname, pair_out in ds.get("pairs", {}).items():
            for mname, m in pair_out.items():
                if m["low_range"] is None:
                    continue
                rng = max(m["low_range"], m["high_range"])
                rows2.append([dskey, pairname, mname, str(m["n_pairs"]),
                              f"{m['delta']*100:+.1f}pp", f"{m['low_range']*100:.2f}pp",
                              f"{m['high_range']*100:.2f}pp",
                              "稳健" if rng < 0.01 else ("一般" if rng < 0.03 else "不稳健")])
    if rows2:
        lines += ["## 配对 Δ 的 seed 波动（相对 b5_prf）", ""]
        lines += md_table(["数据集", "对比", "指标", "n 对", "Δ", "CI 下限极差", "CI 上限极差", "稳健性"], rows2)
        lines += [""]
    return lines


# ===========================================================================
# 主流程
# ===========================================================================
def write_text(path: Path, lines: Sequence[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def write_json(path: Path, obj: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2, default=str) + "\n", encoding="utf-8")


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(description="CEQA 统计协议执行器（W2）")
    p.add_argument("--split", default="test", choices=["all", "dev", "test"])
    p.add_argument("--out", default=str(OUT_DIR))
    p.add_argument("--n-resamples", type=int, default=2000)
    p.add_argument("--stab-resamples", type=int, default=1000)
    p.add_argument("--seed", type=int, default=42)
    p.add_argument("--skip-stability", action="store_true")
    return p.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    out_dir = Path(args.out)
    if not out_dir.is_absolute():
        out_dir = (ROOT / out_dir).resolve()

    loaded: list[dict] = []
    for spec in DATASETS:
        ds = load_dataset(spec, args.split)
        if ds is None:
            print(f"[skip] {spec['key']}: 缺少 {spec['dir']}/results.jsonl 或无 {args.split} 数据")
            continue
        loaded.append(ds)
    if not loaded:
        print("没有可用的 results.jsonl", file=sys.stderr)
        return 2
    print(f"[load] {len(loaded)} 个数据集：{[d['key'] for d in loaded]}")
    for ds in loaded:
        print(f"   {ds['key']}: {len(ds['systems'])} 系统 {ds['systems']}  "
              f"records={len(ds['records'])} split={args.split}")

    print("[1/6] table_main.md ...")
    main_lines, main_raw = build_table_main(loaded, n_resamples=args.n_resamples, seed=args.seed)
    write_text(out_dir / "table_main.md", main_lines)

    print("[2/6] table_paired.md ...")
    paired_lines, paired_raw = build_table_paired(loaded, n_resamples=args.n_resamples, seed=args.seed)
    write_text(out_dir / "table_paired.md", paired_lines)

    print("[3/6] table_power.md ...")
    power_lines, power_raw = build_table_power(loaded, n_resamples=args.n_resamples, seed=args.seed)
    write_text(out_dir / "table_power.md", power_lines)

    print("[4/6] table_calibration.md ...")
    cal_lines, cal_raw = build_table_calibration(loaded, n_resamples=args.n_resamples, seed=args.seed)
    write_text(out_dir / "table_calibration.md", cal_lines)

    print("[5/6] table_page_scope.md + judge_disagreement.json ...")
    page_lines, page_raw = build_table_page_scope(loaded, n_resamples=args.n_resamples, seed=args.seed)
    write_text(out_dir / "table_page_scope.md", page_lines)
    judge_lines, judge_raw = build_judge_analysis(loaded, seed=args.seed)
    write_text(out_dir / "table_judge.md", judge_lines)
    write_json(out_dir / "judge_disagreement.json", {
        "judges": {
            "rule:v1": "normalized containment (双向包含) OR charF1 >= 0.60",
            "strict:v1": "normalized equality OR containment with len_ratio >= 0.50 OR charF1 >= 0.85",
        },
        "note": "只对可答题且未拒答的题做一致性检验；拒答题两侧都判错，不进入 κ。",
        "overall": judge_raw["overall"],
        "per_dataset": judge_raw["per_dataset"],
        "threshold_sensitivity": judge_raw["sensitivity"],
        "n_disagreements": len(judge_raw["disagreements"]),
        "n_rule_false_positive": judge_raw.get("n_false_positive"),
        "n_rule_false_negative": judge_raw.get("n_false_negative"),
        "disagreements": judge_raw["disagreements"],
    })

    print("[6/6] stability.json ...")
    if args.skip_stability:
        stab = {"skipped": True}
        write_json(out_dir / "stability.json", stab)
    else:
        stab = build_stability(loaded, n_resamples=args.stab_resamples)
        write_json(out_dir / "stability.json", stab)
        write_text(out_dir / "table_stability.md", stability_markdown(stab))

    raw = {
        "meta": {
            "split": args.split, "seed": args.seed, "n_resamples": args.n_resamples,
            "datasets": [
                {"key": d["key"], "dir": d["spec"]["dir"], "label": d["spec"]["label"],
                 "page_status": d["spec"]["page_status"], "run_id": d["run_id"],
                 "n_records": len(d["records"]), "systems": d["systems"]}
                for d in loaded
            ],
        },
        "main": main_raw,
        "paired": paired_raw,
        "power": {
            "mde_rows": power_raw.get("mde_rows"),
            "n_required_scenarios": power_raw.get("n_required_scenarios"),
        },
        "calibration": cal_raw,
        "page_scope": page_raw,
        "judge": {
            "overall": judge_raw["overall"],
            "per_dataset": judge_raw["per_dataset"],
            "threshold_sensitivity": judge_raw["sensitivity"],
        },
        "stability_summary": {
            k: {"seeds": stab.get("seeds"), "n_resamples": stab.get("n_resamples")}
            for k in ("ok",) if True
        } if not args.skip_stability else {"skipped": True},
    }
    write_json(out_dir / "stats_raw.json", raw)

    index = [
        "# stats_v1 产物索引",
        "",
        f"split=`{args.split}`，seed={args.seed}，bootstrap B={args.n_resamples}（稳定性表 B={args.stab_resamples}）。",
        "由 `eval/run_stats.py` 生成，所有数字可从 `eval/results/*/results.jsonl` 复算。",
        "",
        "| 文件 | 内容 |",
        "| --- | --- |",
        "| `table_main.md` | 各系统 × 各指标点估计、n、95%CI（百分位 + BCa）、分层、判对来源分解 |",
        "| `table_paired.md` | 系统两两配对 Δ、双 95%CI、McNemar / 置换检验 p、Holm、判定 |",
        "| `table_power.md` | **MDE（当前 n 能检测多大的效应）与所需样本量** |",
        "| `table_calibration.md` | ECE / Brier / AUROC / AURC / 风险-覆盖（含\"未校准分数\"声明） |",
        "| `table_page_scope.md` | 长课页号口径缺陷、敏感性阶梯、A/B 变体配对检验 |",
        "| `table_judge.md` | 规则判分 vs 严格判分的 κ 与对 AnsAcc 的影响 |",
        "| `table_stability.md` | 多 seed 下 CI 的波动 |",
        "| `judge_disagreement.json` | 逐题分歧清单（全量） |",
        "| `stability.json` | 多 seed 原始数据 |",
        "| `stats_raw.json` | 本文所有数字的机器可读版本 |",
        "",
        "协议与证据强度分级见 `docs/ceqa/STATS_PROTOCOL.md`。",
        "",
        "## 口径警告（引用前必读）",
        "",
        "1. 长课 PageAcc@1 在 `final_long`（旧 union scenes）上是缺陷口径，见 `table_page_scope.md`。",
        "2. 所有系统的置信度都是**未校准分数**，ECE/Brier 不可解读为概率误差。",
        "3. n 不可混读：v0.6 可答 131 题，长课可答 55 题。",
        "",
    ]
    write_text(out_dir / "README.md", index)
    print(f"[done] 产物已写入 {out_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
