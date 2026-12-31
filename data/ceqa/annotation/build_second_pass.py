# -*- coding: utf-8 -*-
"""生成「第二标注器」独立盲标结果 `data/ceqa/annotation/second_pass.jsonl`。

**为什么是规则而不是人**：`docs/ceqa/HUMAN_REVIEW_GUIDE.md` 规划的 review40 人工复核
导出从未产出，仓库里**不存在第二份人类标注**，因此算不出人类间 κ。这里退一步：
用一个**明确声明为 AI 的、只读题干+转写+OCR 的规则检索标注器**（`annotator=agent_v2`）
独立重标一遍，再与 draft 比一致性。它的作用是**暴露 draft 里“两个标注者会不一致”的地方**，
**不能**代替人工 κ。

**盲标约束（代码层面保证）**：只从每条题里取 `id` / `dataset` / `clip` / `split` / `question`
五个字段；`answer` / `evidence` / `page` / `task_type` / `answerable` 一律不读。
检索只在 ASR 转写与页 OCR 上做，不看 gold 时间窗。

标注流程（每题）：
1. 题干去模板（“本片段是否说明了…”“课程说…”“语音说的…”等），切 2-gram；
2. 在该片段（短集）或整讲（长集）的 ASR 段落上算题干 2-gram 覆盖率，取覆盖最高的段落；
3. 向左右扩展邻居段，只要还能提高覆盖率；得到时间窗；
4. 页 = 覆盖该窗中点的页（短集 scenes.json；长集 canonical 122 节点）；
5. 答案 = 覆盖窗内文本中，题干命中位置附近 ≤24 字的抽取片段；无事前证据则 `课程未讲授`；
6. 题型按规则从题干判定（FQ/TQ/CMQ/MQ/UQ）。

用法（仓库根目录）::

    $env:PYTHONPATH="backend;."
    backend/.venv/Scripts/python.exe data/ceqa/annotation/build_second_pass.py
"""

from __future__ import annotations

import json
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from eval.ceqa.audit_dataset import (  # noqa: E402
    AuditContext,
    PageSpace,
    bigrams,
    norm_basic,
    read_json,
    read_jsonl,
)

CST = timezone(timedelta(hours=8))
SHORT = REPO_ROOT / "data/ceqa/ceqa_v0_7.jsonl"
LONG = REPO_ROOT / "data/ceqa/long/ceqa_long_v0_7.jsonl"
CANON = REPO_ROOT / "data/ceqa/long_full/scenes_canonical.json"
OUT = HERE / "second_pass.jsonl"

# 题干模板：去掉这些不含信息的引子，避免“本片段/语音/幻灯片”这类词把检索带偏
TEMPLATES = [
    r"^本片段(是否)?(说明|讲|介绍|给出|提到|包含|涉及|讨论)了?",
    r"^(课程|教师|老师|讲师)(是否)?(说明|讲|介绍|给出|提到|包含|涉及|讨论|说)了?",
    r"^(这段|该段|本课|这一讲)(是否)?(说明|讲|介绍|给出|提到|包含|涉及|讨论)了?",
    r"^语音(中|里)?(所)?(说的?|讲的?|提到)的?",
    r"^(幻灯片|画面|PPT|课件)(中|上|里)?(的|所)?(原文|标题|文字|写着)?",
    r"^(请问|那么|所以)",
]
TEMPLATE_RE = re.compile("|".join(TEMPLATES))


def content_grams(question: str) -> list[str]:
    q = norm_basic(question)
    for _ in range(3):
        q2 = TEMPLATE_RE.sub("", q)
        if q2 == q:
            break
        q = q2
    return [g for g in bigrams(q) if len(g) == 2]


CLAIM_RE = re.compile(
    r"^(本片段|这段|该段|本课|这一讲|课程|教师|老师)"
    r".{0,10}?是否"
)
CLAIM_RE2 = re.compile(r"是否(说明|讲|介绍|给出|提到|包含|涉及|讨论|出现|有|讲到了)")


def is_claim_check(question: str) -> bool:
    """“本片段是否说明了 X”这类判断题：答案口径是“讲到/没讲到”，可行细粒度判定。

    CMQ 的“画面里是否出现…”不算：那是跨模态指认，不是可答性判断题。
    """
    q = norm_basic(question)
    if re.search(r"画面|幻灯片|PPT|课件|屏幕|图中|左上|底部", q) and "是否" in q:
        return False
    return bool(CLAIM_RE.search(q) or CLAIM_RE2.search(q))


def classify(question: str, hit_coverage: float) -> str:
    q = norm_basic(question)
    if is_claim_check(q) and hit_coverage < 0.5:
        return "UQ"
    if re.search(r"第几秒|多少秒|几秒|什么时候|什么时刻|出现在(第)?(几|多少)", q):
        return "TQ"
    if re.search(r"画面|幻灯片|PPT|课件|屏幕|图中", q) and re.search(r"语音|说到|边说|同时", q):
        return "CMQ"
    if re.search(r"为什么|如何|怎么|哪些方面|哪几点|分别|结合|相比|区别", q):
        return "MQ"
    return "FQ"


def coverage(grams: list[str], text: str) -> tuple[float, list[int]]:
    """返回 (覆盖率, 每个 gram 在 text 中的首个命中位置；-1 = 未命中)。"""
    if not grams:
        return 0.0, []
    pos = [text.find(g) for g in grams]
    hit = sum(1 for p in pos if p >= 0)
    return hit / len(grams), pos


def extract_answer(text: str, grams: list[str], width: int = 24) -> str:
    pos = [text.find(g) for g in grams if text.find(g) >= 0]
    if not pos:
        return "课程未讲授"
    center = min(pos) + 1
    lo = max(0, center - width // 3)
    hi = min(len(text), lo + width)
    return text[lo:hi]


def main() -> int:
    ctx = AuditContext()
    canon_records = read_json(CANON)
    space_canon = PageSpace("canonical", canon_records)
    short_pages_by_clip: dict[str, PageSpace] = {}
    for rec in ctx.short_scenes:
        short_pages_by_clip.setdefault(str(rec.get("clip")), []).append(rec)
    spaces_short = {k: PageSpace(f"short:{k}", v) for k, v in short_pages_by_clip.items()}

    rows: list[dict] = []
    items = []
    for r in read_jsonl(SHORT):
        if str(r.get("split")) == "test":
            items.append(("ceqa_v0_6", r))
    for r in read_jsonl(LONG):
        items.append(("ceqa_long", r))

    for dataset, it in items:
        clip = str(it["clip"])
        grams = content_grams(str(it["question"]))
        corpus = ctx.corpora.get(clip)
        segs = list(corpus.segments) if corpus is not None else []
        if not segs or not grams:
            rows.append(_row(dataset, it, grams, None, None, 0.0, "FQ"))
            continue
        scores = [coverage(grams, s.norm)[0] for s in segs]
        best_i = max(range(len(segs)), key=lambda k: (scores[k], -k))
        best = scores[best_i]
        lo = hi = best_i
        # 邻居扩展：只要加入后覆盖率不降就继续（最多各 2 段）
        while True:
            cand = []
            if lo > 0:
                cand.append((lo - 1, coverage(grams, segs[lo - 1].norm + segs[lo].norm)[0]))
            if hi < len(segs) - 1:
                cand.append((hi + 1, coverage(grams, segs[hi].norm + segs[hi + 1].norm)[0]))
            if not cand:
                break
            j, sc = max(cand, key=lambda x: x[1])
            if sc <= best + 1e-9 or (hi - lo) >= 2:
                break
            best = sc
            if j < lo:
                lo = j
            else:
                hi = j
        win = (float(segs[lo].start), float(segs[hi].end))
        mid = (win[0] + win[1]) / 2
        if dataset == "ceqa_long":
            page_rec = space_canon.best_by_overlap(*win)
        else:
            page_rec = spaces_short[clip].best_by_overlap(*win) if clip in spaces_short else None
        page = int(page_rec["page"]) if page_rec else None
        text = "".join(s.norm for s in segs[lo : hi + 1])
        ttype = classify(str(it["question"]), best)
        ans = extract_answer(text, grams)
        # 判断题按“最稀有题干 2-gram 是否在整讲出现”定 answerable，才有真实方差
        if is_claim_check(str(it["question"])):
            full = corpus.full_text() if corpus is not None else ""
            rarest = min(grams, key=lambda g: sum(1 for s in segs if g in s.norm))
            if rarest not in full:
                rows.append(_row(dataset, it, grams, None, None, best, "UQ", "课程未讲授"))
                continue
            ttype = "FQ" if best >= 0.5 else ttype
        rows.append(_row(dataset, it, grams, win, page, best, ttype, ans))

    OUT.parent.mkdir(parents=True, exist_ok=True)
    with OUT.open("w", encoding="utf-8", newline="\n") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    n_uq = sum(1 for r in rows if r["task_type"] == "UQ")
    print(f"[second_pass] wrote {OUT} ({len(rows)} items)")
    print(f"[second_pass] answerable={sum(1 for r in rows if r['answerable'])}/{len(rows)} "
          f"UQ-like={n_uq} 无页={sum(1 for r in rows if not r['evidence'])}")
    return 0


def _row(dataset, it, grams, win, page, cov, ttype, ans=None) -> dict:
    answer = ans if ans is not None else "课程未讲授"
    evidence = []
    if win and page is not None:
        evidence = [{"t_start": round(win[0], 2), "t_end": round(win[1], 2), "page": page}]
    answerable = bool(evidence) and answer != "课程未讲授"
    return {
        "id": it["id"],
        "dataset": dataset,
        "clip": it["clip"],
        "split": it["split"],
        "question": it["question"],
        "task_type": ttype,
        "answer": answer,
        "evidence": evidence,
        "answerable": answerable,
        "annotator": "agent_v2",
        "verified": False,
        "method": "gold-blind 规则检索：题干 2-gram 覆盖率最高的 ASR 段落窗 + 覆盖该窗的页",
        "blind": True,
        "gold_fields_used": ["id", "dataset", "clip", "split", "question"],
        "provenance": {
            "script": "data/ceqa/annotation/build_second_pass.py",
            "generator": "rule-based-v1",
            "generated_at": datetime.now(CST).isoformat(timespec="seconds"),
        },
        "notes": (
            "AI 二次标注（规则检索代理），**不是人工标注**；未读取 gold 的 answer/evidence/page/task_type。"
            f"检索覆盖率={cov:.2f}，题干 2-gram={grams[:6]}。"
        ),
    }


if __name__ == "__main__":
    raise SystemExit(main())
