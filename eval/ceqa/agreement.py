# -*- coding: utf-8 -*-
"""CEQA 两标注者一致性（Cohen's κ 等）——纯 numpy/stdlib 实现。

**先读这段再读数字**：仓库里**没有第二份人类标注**（`docs/ceqa/HUMAN_REVIEW_GUIDE.md`
规划的 review40 人工导出从未产出），所以这里算的**不是人工间 κ**，而是
「draft 标注 vs 一个明确声明为 AI 的独立盲标器（`agent_v2`，见
`data/ceqa/annotation/second_pass.jsonl`）」的一致性。它的用途是**定位两个标注者会分歧的题目**，
不能当作“标注质量已达人类水平”的证据；第二标注器本身的错误率未知，因此数字要谨慎解读。

报告的一致性维度：
1. **可答性**（answerable，二值）——有真实方差；
2. **题型**（FQ/TQ/CMQ/MQ/UQ，五分类）；
3. **时间窗**（IoU ≥ 0.3 视为一致，二值；另报平均 IoU）；
4. **页号**（严格同页 / any-hit 命中 gold 覆盖页 / 以页号为标签的 κ）；
5. **答案可核验性**（同一 gold answer 在两个标注者各自选的证据窗里是否都能读出——
   这一维衡量的是**证据选取的稳定性**，不是两个人对“答案对不对”的独立判断）。

每个维度都同时报 Po（观测一致率）、Pe（期望一致率）、κ、PABAK（=2Po−1，抗流行度偏斜），
以及 κ 的 bootstrap 95% 置信区间（1000 次重采样，seed=42）。

用法（仓库根目录）::

    $env:PYTHONPATH="backend;."
    backend/.venv/Scripts/python.exe eval/ceqa/agreement.py            # 写 JSON + MD
    ... --out-json eval/results/audit_v1/agreement.json --out-md docs/ceqa/ANNOTATION_AGREEMENT.md
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from eval.ceqa.audit_dataset import (  # noqa: E402
    AuditContext,
    PageSpace,
    norm_basic,
    read_json,
    read_jsonl,
    score_support,
)

CST = timezone(timedelta(hours=8))
SHORT = REPO_ROOT / "data/ceqa/ceqa_v0_7.jsonl"
LONG = REPO_ROOT / "data/ceqa/long/ceqa_long_v0_7.jsonl"
SECOND = REPO_ROOT / "data/ceqa/annotation/second_pass.jsonl"
CANON = REPO_ROOT / "data/ceqa/long_full/scenes_canonical.json"
IOU_THRESHOLD = 0.3
N_BOOT = 1000
SEED = 42


# ------------------------------------------------------------------ κ 基础
def cohen_kappa(a: list, b: list, labels: list | None = None) -> dict:
    """Cohen's κ + Po/Pe/PABAK + 混淆矩阵（labels 缺省取并集并排序）。"""
    if len(a) != len(b):
        raise ValueError("两个标注序列长度不一致")
    n = len(a)
    if n == 0:
        return {"n": 0, "po": None, "pe": None, "kappa": None, "pabak": None, "table": {}}
    labels = labels if labels is not None else sorted({str(x) for x in a} | {str(x) for x in b})
    idx = {lab: i for i, lab in enumerate(labels)}
    m = np.zeros((len(labels), len(labels)), dtype=int)
    for x, y in zip(a, b):
        m[idx[str(x)], idx[str(y)]] += 1
    po = float(np.trace(m)) / n
    row = m.sum(axis=1) / n
    col = m.sum(axis=0) / n
    pe = float(row @ col)
    kappa = (po - pe) / (1 - pe) if pe < 1 else None
    return {
        "n": n,
        "po": round(po, 4),
        "pe": round(pe, 4),
        "kappa": round(kappa, 4) if kappa is not None else None,
        "pabak": round(2 * po - 1, 4),
        "labels": labels,
        "table": {f"{labels[i]}->{labels[j]}": int(m[i, j]) for i in range(len(labels)) for j in range(len(labels)) if m[i, j]},
    }


def bootstrap_kappa(a: list, b: list, labels: list | None = None, n_boot: int = N_BOOT, seed: int = SEED) -> dict:
    """κ 的 percentile bootstrap 95% CI（重采样题目）。"""
    n = len(a)
    if n < 5:
        return {"lo": None, "hi": None, "n_boot": 0}
    rng = np.random.default_rng(seed)
    a_arr, b_arr = np.array([str(x) for x in a]), np.array([str(x) for x in b])
    labs = labels if labels is not None else sorted(set(a_arr) | set(b_arr))
    idx = {lab: i for i, lab in enumerate(labs)}
    ai = np.array([idx[x] for x in a_arr])
    bi = np.array([idx[x] for x in b_arr])
    k = len(labs)
    vals = []
    for _ in range(n_boot):
        s = rng.integers(0, n, n)
        m = np.zeros((k, k), dtype=float)
        np.add.at(m, (ai[s], bi[s]), 1.0)
        po = np.trace(m) / n
        row, col = m.sum(axis=1) / n, m.sum(axis=0) / n
        pe = float(row @ col)
        if pe < 1:
            vals.append((po - pe) / (1 - pe))
    if not vals:
        return {"lo": None, "hi": None, "n_boot": 0}
    lo, hi = np.percentile(vals, [2.5, 97.5])
    return {"lo": round(float(lo), 4), "hi": round(float(hi), 4), "n_boot": len(vals)}


def iou(x: tuple[float, float], y: tuple[float, float]) -> float:
    inter = max(0.0, min(x[1], y[1]) - max(x[0], y[0]))
    union = (x[1] - x[0]) + (y[1] - y[0]) - inter
    return inter / union if union > 0 else 0.0


def max_window_iou(gold: list[dict], pred: list[dict]) -> float:
    best = 0.0
    for g in gold:
        for p in pred:
            best = max(best, iou((float(g["t_start"]), float(g["t_end"])), (float(p["t_start"]), float(p["t_end"]))))
    return best


# ------------------------------------------------------------------ 数据装配
def load_pairs(ctx: AuditContext) -> tuple[list[dict], dict]:
    short = [r for r in read_jsonl(SHORT) if str(r.get("split")) == "test"]
    long_ = read_jsonl(LONG)
    second = {(r["dataset"], r["id"]): r for r in read_jsonl(SECOND)}
    canon = PageSpace("canonical", read_json(CANON))
    short_spaces: dict[str, PageSpace] = {}
    for rec in ctx.short_scenes:
        short_spaces.setdefault(str(rec.get("clip")), []).append(rec)
    short_spaces = {k: PageSpace(f"short:{k}", v) for k, v in short_spaces.items()}

    pairs, missing = [], []
    for dataset, gold_items in (("ceqa_v0_6", short), ("ceqa_long", long_)):
        for g in gold_items:
            s = second.get((dataset, g["id"]))
            if s is None:
                missing.append({"dataset": dataset, "id": g["id"]})
                continue
            ev = g.get("evidence") or []
            wins = [{"t_start": float(e["t_start"]), "t_end": float(e["t_end"])} for e in ev if e.get("t_start") is not None]
            gold_pages = [int(e["page"]) for e in ev if e.get("page") is not None]
            space = canon if dataset == "ceqa_long" else short_spaces.get(str(g["clip"]))
            covering = sorted({int(r["page"]) for r in (space.covering(min(w["t_start"] for w in wins), max(w["t_end"] for w in wins)) if wins and space else [])})
            # gold answer 在 gold 窗内是否可读（与 second 标注的窗做同一把尺子比较）
            support_gold = _support(ctx, dataset, g, wins, gold_pages)
            pred_wins = s.get("evidence") or []
            pred_pages = [int(e["page"]) for e in pred_wins if e.get("page") is not None]
            support_pred = _support(ctx, dataset, g, pred_wins, pred_pages)
            pairs.append(
                {
                    "dataset": dataset,
                    "id": g["id"],
                    "clip": g["clip"],
                    "split": g["split"],
                    "gold": {
                        "task_type": g["task_type"],
                        "answerable": bool(g.get("answerable", True)),
                        "windows": wins,
                        "pages": gold_pages,
                        "covering_pages": covering,
                        "support": support_gold,
                    },
                    "second": {
                        "task_type": s["task_type"],
                        "answerable": bool(s.get("answerable")),
                        "windows": [{"t_start": float(e["t_start"]), "t_end": float(e["t_end"])} for e in pred_wins],
                        "pages": pred_pages,
                        "answer": s.get("answer"),
                        "support": support_pred,
                    },
                }
            )
    return pairs, {"n_missing_second_label": len(missing), "missing": missing[:10]}


def _support(ctx: AuditContext, dataset: str, item: dict, wins: list[dict], pages: list[int]) -> dict:
    """gold answer 在给定时间窗 + 给定页 OCR 上能否读出（两标注者用同一把尺子）。

    纯时间型 TQ（答案只写“约 X—Y 秒”）不参与可核验性比较：这类答案不可能逐字出现在
    转写里，计成 unsupported 会把“时间定位题”误算成“答案不可证”（与审计口径保持一致）。
    """
    corpus = ctx.corpora.get(str(item["clip"]))
    answer = str(item.get("answer") or "")
    if re.fullmatch(r"约?\s*\d+(?:\.\d+)?\s*[—\-–~～至到]*\s*\d+(?:\.\d+)?\s*秒", str(item.get("answer") or "").strip()):
        return {"verdict": "n/a", "recall_verbatim": 0.0}
    if corpus is None or not wins:
        return {"verdict": "n/a", "recall_verbatim": 0.0}
    asr = "".join(corpus.window_text(w["t_start"], w["t_end"]) for w in wins)
    units: list[str] = []
    for w in wins:
        units.extend(s.norm for s in corpus.window_segments(w["t_start"], w["t_end"]))
    space = ctx.space_coarse if dataset == "ceqa_long" else ctx.space_short
    ocr = ""
    for p in pages:
        rec = space.page_of(p)
        if rec:
            t = norm_basic(str(rec.get("ocr_text") or ""))
            ocr += t
            if t:
                units.append(t)
    res = score_support(answer, asr, ocr, asr_units=units, ocr_units=[u for u in units if u])
    return {"verdict": res.verdict, "recall_verbatim": round(res.recall_verbatim, 4)}


# ------------------------------------------------------------------ 汇总
def summarise(pairs: list[dict]) -> dict:
    out: dict = {"n_pairs": len(pairs)}

    def dim_answerability(sub: list[dict]) -> dict:
        a = [str(p["gold"]["answerable"]) for p in sub]
        b = [str(p["second"]["answerable"]) for p in sub]
        res = cohen_kappa(a, b, ["True", "False"])
        res["ci"] = bootstrap_kappa(a, b, ["True", "False"])
        return res

    def dim_task(sub: list[dict]) -> dict:
        labels = ["FQ", "TQ", "CMQ", "MQ", "UQ"]
        a = [p["gold"]["task_type"] for p in sub]
        b = [p["second"]["task_type"] for p in sub]
        res = cohen_kappa(a, b, labels)
        res["ci"] = bootstrap_kappa(a, b, labels)
        return res

    def dim_time(sub: list[dict]) -> dict:
        ious = [max_window_iou(p["gold"]["windows"], p["second"]["windows"]) for p in sub]
        a = ["1" if v >= IOU_THRESHOLD else "0" for v in ious]
        b = ["1"] * len(ious)  # 参考标注者始终“判为一致”的退化基线不参与 κ；改用金标是否可判
        # 二值一致性：gold 有窗 & second 有窗 且 IoU≥0.3
        has = ["1" if (p["gold"]["windows"] and p["second"]["windows"]) else "0" for p in sub]
        res = cohen_kappa(a, has, ["1", "0"])
        both = [p for p in sub if p["gold"]["windows"]]
        res["n_gold_with_window"] = len(both)
        res["mean_iou"] = round(float(np.mean(ious)) if ious else 0.0, 4)
        res["mean_iou_when_gold_has_window"] = (
            round(float(np.mean([max_window_iou(p["gold"]["windows"], p["second"]["windows"]) for p in both])), 4) if both else None
        )
        res["pct_iou_ge_threshold"] = round(
            float(np.mean([1 if max_window_iou(p["gold"]["windows"], p["second"]["windows"]) >= IOU_THRESHOLD else 0 for p in both])) if both else 0.0, 4
        )
        res["threshold"] = IOU_THRESHOLD
        return res

    def dim_page(sub: list[dict]) -> dict:
        both = [p for p in sub if p["gold"]["pages"] and p["second"]["pages"]]
        exact = ["1" if p["second"]["pages"][0] in p["gold"]["pages"] else "0" for p in both]
        anyhit = ["1" if p["second"]["pages"][0] in (p["gold"]["covering_pages"] or p["gold"]["pages"]) else "0" for p in both]
        page_a = [str(p["gold"]["pages"][0]) for p in both]
        page_b = [str(p["second"]["pages"][0]) for p in both]
        res = cohen_kappa(page_a, page_b)  # 标签空间 = 出现过的页号
        res["ci"] = bootstrap_kappa(page_a, page_b)
        res["n_both_has_page"] = len(both)
        res["page_acc1_exact"] = round(float(np.mean([x == "1" for x in exact])) if both else 0.0, 4)
        res["page_anyhit"] = round(float(np.mean([x == "1" for x in anyhit])) if both else 0.0, 4)
        # 页号二值一致（同页/不同页）的 κ 与 PABAK 更有解释力
        res_bin = cohen_kappa(exact, ["1"] * len(exact), ["1", "0"])
        res["agreement_binarized"] = {"po": res_bin["po"], "pabak": res_bin["pabak"], "n": res_bin["n"]}
        return res

    def dim_verifiability(sub: list[dict]) -> dict:
        # 同一 gold answer：gold 窗能否读出 vs second 窗能否读出（衡量证据选取稳定性）
        sup = {"strict": 1, "lenient": 1, "unsupported": 0}
        usable = [p for p in sub if p["gold"]["support"]["verdict"] in sup and p["second"]["support"]["verdict"] in sup]
        a = [str(sup[p["gold"]["support"]["verdict"]]) for p in usable]
        b = [str(sup[p["second"]["support"]["verdict"]]) for p in usable]
        res = cohen_kappa(a, b, ["1", "0"])
        res["ci"] = bootstrap_kappa(a, b, ["1", "0"])
        res["n_excluded_na"] = len(sub) - len(usable)
        res["pct_gold_supported"] = round(float(np.mean([x == "1" for x in a])) if a else 0.0, 4)
        res["pct_second_supported"] = round(float(np.mean([x == "1" for x in b])) if b else 0.0, 4)
        return res

    for name, sub in (
        ("all", pairs),
        ("short_test", [p for p in pairs if p["dataset"] == "ceqa_v0_6"]),
        ("long_all", [p for p in pairs if p["dataset"] == "ceqa_long"]),
    ):
        if not sub:
            continue
        out[name] = {
            "n": len(sub),
            "answerability": dim_answerability(sub),
            "task_type": dim_task(sub),
            "time_window": dim_time(sub),
            "page": dim_page(sub),
            "answer_verifiability": dim_verifiability(sub),
        }
    return out


def render_md(summary: dict, meta: dict, ctx_note: str) -> str:
    L: list[str] = []
    L.append("# CEQA 标注一致性（Cohen's κ）v1\n")
    L.append(f"> 生成：{meta['generated_at']}  ")
    L.append(f"> 脚本：`eval/ceqa/agreement.py`（纯 numpy/stdlib，无 sklearn/scipy）  ")
    L.append(f"> draft：`data/ceqa/ceqa_v0_7.jsonl`（test 157 题）+ `data/ceqa/long/ceqa_long_v0_7.jsonl`（120 题）  ")
    L.append(f"> 第二标注：`data/ceqa/annotation/second_pass.jsonl`（{meta['n_second']} 题，`annotator=agent_v2`，**AI 规则盲标，不是人**）\n")
    L.append("## 0. 先看这篇的边界（别把 κ 读成“人工一致性”）\n")
    L.append(ctx_note.strip() + "\n")
    L.append("## 1. 汇总表\n")
    L.append("| 维度 | 题数 | Po | Pe | **κ** | κ 95% CI | PABAK |")
    L.append("|---|---:|---:|---:|---:|---|---:|")
    for scope, key in (("短集 test", "short_test"), ("长集全量", "long_all"), ("合计", "all")):
        blk = summary.get(key)
        if not blk:
            continue
        for dim, label in (
            ("answerability", f"{scope} · 可答性"),
            ("task_type", f"{scope} · 题型"),
            ("page", f"{scope} · 页号"),
            ("answer_verifiability", f"{scope} · 答案可核验"),
        ):
            d = blk[dim]
            ci = d.get("ci") or {}
            ci_txt = f"[{ci['lo']}, {ci['hi']}]" if ci.get("lo") is not None else "—"
            k = d.get("kappa")
            L.append(f"| {label} | {d.get('n')} | {d.get('po')} | {d.get('pe')} | "
                     f"**{k if k is not None else '—'}** | {ci_txt} | {d.get('pabak')} |")
        tw = blk["time_window"]
        L.append(f"| {scope} · 时间窗 IoU≥{tw['threshold']} 一致率 | {tw['n_gold_with_window']} | "
                 f"{tw['pct_iou_ge_threshold']} | — | 见下 | — | — |")
    L.append("")
    L.append("> 时间窗维度报的是**一致率**而不是 κ：它的“正例”天然稀少（参考标注者只有一个窗），"
             "κ 会被流行度压到接近 0，读起来反而误导。`mean_iou` 与 `pct_iou_ge_threshold` 更直观。\n")
    L.append("## 2. 逐维度解读\n")
    for key, title in (("short_test", "短集 test（157 题）"), ("long_all", "长集全量（120 题）")):
        blk = summary.get(key)
        if not blk:
            continue
        L.append(f"### 2.{1 if key == 'short_test' else 2} {title}\n")
        ans = blk["answerability"]
        L.append(f"- **可答性**：Po={ans['po']}，κ={ans['kappa']}（CI {ans.get('ci', {}).get('lo')}—"
                 f"{ans.get('ci', {}).get('hi')}），PABAK={ans['pabak']}。"
                 f"混淆矩阵：`{ans['table']}`")
        tt = blk["task_type"]
        L.append(f"- **题型**：Po={tt['po']}，κ={tt['kappa']}（CI {tt.get('ci', {}).get('lo')}—"
                 f"{tt.get('ci', {}).get('hi')}）。混淆矩阵：`{tt['table']}`")
        tw = blk["time_window"]
        L.append(f"- **时间窗**：gold 有窗的 {tw['n_gold_with_window']} 题里，IoU≥{tw['threshold']} 的比例 "
                 f"**{tw['pct_iou_ge_threshold']}**，平均 IoU={tw['mean_iou_when_gold_has_window']}；"
                 f"全量平均 IoU={tw['mean_iou']}")
        pg = blk["page"]
        L.append(f"- **页号**：双方都有页的 {pg['n_both_has_page']} 题中，严格同页 {pg['page_acc1_exact']}，"
                 f"any-hit（命中 gold 覆盖页集合）{pg['page_anyhit']}；以页号为标签 κ={pg['kappa']}"
                 f"（标签空间大 ⇒ Pe 接近 0，κ≈Po，别过度解读）")
        vf = blk["answer_verifiability"]
        L.append(f"- **答案可核验性**：同一 gold answer 在 gold 窗可读率 {vf['pct_gold_supported']}，"
                 f"在 second 窗可读率 {vf['pct_second_supported']}，一致率 Po={vf['po']}，κ={vf['kappa']}"
                 f"，PABAK={vf['pabak']}（排除 n/a {vf['n_excluded_na']} 题）")
        L.append("")
    L.append("## 3. 怎么用这些数字（诚实结论）\n")
    L.append("1. **这不是人类间 κ**。没有第二份人工标注，`review40` 导出从未产出；"
             "第二标注者是我写的规则盲标器，它的错误率未知，因此这里的 κ 是“draft 与一个弱独立标注器的分歧量”，"
             "既不能证明 draft 可靠，也不能证明 draft 不可靠。")
    L.append("2. **κ 低不代表数据错**：规则的答案是抽取式片段，天然与 draft 的改写/归纳型答案不同文本；"
             "时间窗也是用“题干覆盖率”选出来的，选题策略与人工标注（按讲解段落）系统性不同。"
             "所以**时间窗与页号的低一致性主要反映“两种标注策略不同”，不是“谁标错了”**。")
    L.append("3. **真正可用的结论**：`second_pass.jsonl` 里的每一行都能当“第二意见”用来抽查——"
             "一致率低的那批题应优先送人工复核（文件里 `notes` 记录了检索覆盖率，覆盖率低的题就是"
             "“自动方法也找不到证据”的题）。")
    L.append("4. **要拿到可信 κ 只有一条路**：真做 40—60 题的人工双标（两人独立、盲标、按 "
             "`docs/ceqa/HUMAN_REVIEW_GUIDE.md` 的口径），本文件可以原样复用 `agreement.py` 计算。\n")
    L.append("## 4. 复现\n")
    L.append("```powershell")
    L.append('$env:PYTHONPATH="backend;."')
    L.append("backend/.venv/Scripts/python.exe data/ceqa/annotation/build_second_pass.py")
    L.append("backend/.venv/Scripts/python.exe eval/ceqa/agreement.py")
    L.append("```")
    L.append("")
    return "\n".join(L)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="CEQA 两标注者一致性（κ）")
    ap.add_argument("--out-json", default=str(REPO_ROOT / "eval/results/audit_v1/agreement.json"))
    ap.add_argument("--out-md", default=str(REPO_ROOT / "docs/ceqa/ANNOTATION_AGREEMENT.md"))
    args = ap.parse_args(argv)

    ctx = AuditContext()
    pairs, join_info = load_pairs(ctx)
    summary = summarise(pairs)
    second = read_jsonl(SECOND)
    note = (
        "**边界声明（必读）**：本仓库**没有人工第二标注**。`docs/ceqa/HUMAN_REVIEW_GUIDE.md` 规划的 "
        "review40 人工复核导出从未产出，因此**无法计算人类间 κ**。本文所有 κ 都是 "
        "`draft 标注 vs agent_v2（规则检索盲标器）` 的一致性；第二标注者是一个 AI 流水线，"
        "不是标注员。它能告诉你“哪里两个标注者会分歧”，**不能**告诉你“标注质量达不达标”。"
        "要可信的 κ，必须补 40—60 题人工双标（`agreement.py` 可直接复用）。"
    )
    meta = {
        "generated_at": datetime.now(CST).isoformat(timespec="seconds"),
        "n_second": len(second),
        "join": join_info,
        "iou_threshold": IOU_THRESHOLD,
        "n_boot": N_BOOT,
        "seed": SEED,
    }
    payload = {"meta": meta, "summary": summary, "pairs": pairs}
    out_json = Path(args.out_json)
    out_json.parent.mkdir(parents=True, exist_ok=True)
    out_json.write_text(json.dumps(payload, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    md = render_md(summary, meta, note)
    out_md = Path(args.out_md)
    out_md.parent.mkdir(parents=True, exist_ok=True)
    out_md.write_text(md, encoding="utf-8")

    for scope in ("short_test", "long_all"):
        blk = summary.get(scope) or {}
        if not blk:
            continue
        print(f"[agreement] {scope}: n={blk['n']} "
              f"kappa_answer={blk['answerability']['kappa']} "
              f"kappa_task={blk['task_type']['kappa']} "
              f"kappa_page={blk['page']['kappa']} "
              f"iou>=.3={blk['time_window']['pct_iou_ge_threshold']} "
              f"kappa_verify={blk['answer_verifiability']['kappa']}")
    print(f"[agreement] wrote {out_json}")
    print(f"[agreement] wrote {out_md}")
    if join_info["n_missing_second_label"]:
        print(f"[agreement] 缺少第二标注: {join_info['n_missing_second_label']} 题（前 10: {join_info['missing']}）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
