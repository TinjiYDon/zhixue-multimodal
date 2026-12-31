# -*- coding: utf-8 -*-
"""把弱标注自动扩充集（459 题）严格过滤成 `ceqa_expanded_v2.jsonl`。

输入：`data/ceqa/expanded/ceqa_expanded_auto.jsonl`（459 题，annotator=auto_weak，weak_label=true）
输出：`data/ceqa/expanded/ceqa_expanded_v2.jsonl` + `ceqa_expanded_v2_report.json`

**为什么必须过滤**（上一轮的真实教训）：这批题是模板自动生成的，
- 316 道 TQ 是「引用原句出现在第几秒」，答案直接取自生成时那个 segment 的起点——
  **答案与证据是同一个东西**，属于自指伪任务，没有任何监督价值，还会把 LTR 排序带偏；
- FQ 的证据窗是整条 ASR segment（常见 30—40s），精度很低；
- 部分是改写/归纳型答案，词面无法核验。

过滤规则（每条都可复现，drop 原因会逐题记账）：
1. 删 `task_type == "TQ"`（自指伪任务，见上）；
2. 删 gold 页不在 canonical 页集合（`long_full/scenes_canonical.json`）的题；
3. 删证据窗总长 > 60s 或 < 3s 的题（窗太宽 = 精度不可用；太窄 = 无上下文）；
4. 只保留 **answer 能在证据窗转写里严格读出**（逐字 2-gram 全命中，strict）的题；
5. 删与评测集（v0_6 240 + 长集 120）题干近重复（字符 2-gram Jaccard ≥ 0.7）的题——
   弱标注集只进训练，绝不能把评测题换个说法漏进来；
6. 删答案 < 3 字或等于「课程未讲授」的题。

产物字段在输入基础上增加：`dataset_version=v2`、`weak_label=true`、`split="train"`、
`filter_policy`、`filter_checks`、`audit_support`、`page_in_canonical_index`、`window_span_sec`。

用法：``backend/.venv/Scripts/python.exe data/ceqa/expanded/build_expanded_v2.py``
"""

from __future__ import annotations

import json
import sys
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from eval.ceqa.audit_dataset import (  # noqa: E402
    AuditContext,
    bigrams,
    norm_basic,
    read_json,
    read_jsonl,
    score_support,
)

CST = timezone(timedelta(hours=8))
SRC = HERE / "ceqa_expanded_auto.jsonl"
OUT = HERE / "ceqa_expanded_v2.jsonl"
REPORT = HERE / "ceqa_expanded_v2_report.json"
CANON = REPO_ROOT / "data/ceqa/long_full/scenes_canonical.json"
EVAL_FILES = [
    REPO_ROOT / "data/ceqa/ceqa_v0_7.jsonl",
    REPO_ROOT / "data/ceqa/long/ceqa_long_v0_7.jsonl",
]
MAX_WINDOW = 60.0
MIN_WINDOW = 3.0
NEAR_DUP_JACCARD = 0.7


def jaccard(a: set, b: set) -> float:
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def main() -> int:
    ctx = AuditContext()
    canon_pages = {int(r["page"]) for r in read_json(CANON)}
    eq_path = REPO_ROOT / "data/ceqa/long_full/page_equivalence.json"
    alias = {}
    if eq_path.exists():
        alias = {int(k): int(v) for k, v in (read_json(eq_path).get("fine_to_coarse") or {}).items()}
    rows = read_jsonl(SRC)

    eval_grams = []
    for f in EVAL_FILES:
        if f.exists():
            for r in read_jsonl(f):
                eval_grams.append((r["id"], set(bigrams(norm_basic(str(r.get("question") or ""))))))

    kept, dropped = [], []
    reasons = Counter()
    for it in rows:
        ev = it.get("evidence") or []
        wins = [(float(e["t_start"]), float(e["t_end"])) for e in ev if e.get("t_start") is not None]
        span = sum(b - a for a, b in wins)
        pages = [int(e["page"]) for e in ev if e.get("page") is not None]
        answer = str(it.get("answer") or "")
        reasons_here = []
        # 页号口径修正：偶然落到「被去重的细页」上的，用等价映射改写到粗页（不丢题）
        remapped = []
        for e in ev:
            if e.get("page") is None:
                continue
            p = int(e["page"])
            if p not in canon_pages and p in alias:
                e["page"] = alias[p]
                remapped.append(p)
        pages = [int(e["page"]) for e in ev if e.get("page") is not None]
        if str(it.get("task_type")) == "TQ":
            reasons_here.append("tq_self_referential")
        if not pages or any(p not in canon_pages for p in pages):
            reasons_here.append("page_not_in_canonical")
        if span > MAX_WINDOW:
            reasons_here.append("window_too_wide")
        if span < MIN_WINDOW:
            reasons_here.append("window_too_narrow")
        if len(norm_basic(answer)) < 3 or norm_basic(answer) == "课程未讲授":
            reasons_here.append("answer_too_short")

        corpus = ctx.corpora.get(str(it.get("clip")))
        support = {"verdict": "n/a", "recall_verbatim": 0.0}
        if corpus is not None and wins:
            asr = "".join(corpus.window_text(a, b) for a, b in wins)
            units: list[str] = []
            for a, b in wins:
                units.extend(s.norm for s in corpus.window_segments(a, b))
            ocr = ""
            for p in pages:
                rec = ctx.space_coarse.page_of(p)
                if rec:
                    ocr += norm_basic(str(rec.get("ocr_text") or ""))
            res = score_support(answer, asr, ocr, asr_units=units, ocr_units=[ocr] if ocr else [])
            support = {"verdict": res.verdict, "recall_verbatim": round(res.recall_verbatim, 4)}
        if support["verdict"] != "strict":
            reasons_here.append(f"support_{support['verdict']}")

        qg = set(bigrams(norm_basic(str(it.get("question") or ""))))
        dup = next(((rid, round(jaccard(qg, g), 3)) for rid, g in eval_grams if jaccard(qg, g) >= NEAR_DUP_JACCARD), None)
        if dup:
            reasons_here.append("near_duplicate_of_eval")

        if reasons_here:
            dropped.append({"id": it["id"], "reasons": reasons_here})
            reasons.update(reasons_here)
            continue

        row = dict(it)
        row.update(
            {
                "dataset_version": "v2",
                "weak_label": True,
                "split": "train",
                "filter_policy": "expanded-v2-strict",
                "filter_checks": {
                    "task_type_not_tq": True,
                    "page_in_canonical_index": True,
                    "window_span_sec": round(span, 2),
                    "min_window_sec": MIN_WINDOW,
                    "max_window_sec": MAX_WINDOW,
                    "answer_support": support,
                    "near_dup_jaccard_threshold": NEAR_DUP_JACCARD,
                },
                "audit_support": support,
                "page_in_canonical_index": True,
                "page_remapped_from_fine": sorted(set(remapped)) if remapped else None,
                "window_span_sec": round(span, 2),
                "notes": (
                    "weak label (auto_weak) filtered by expanded-v2-strict; "
                    "训练/索引专用，禁止进入任何 test 评测"
                ),
            }
        )
        kept.append(row)

    OUT.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in kept), encoding="utf-8")
    in_types = Counter(str(r.get("task_type")) for r in rows)
    kept_types = Counter(str(r["task_type"]) for r in kept)
    per_type = {
        t: {
            "n_input": in_types[t],
            "n_kept": kept_types.get(t, 0),
            "kept_pct": round(100 * kept_types.get(t, 0) / in_types[t], 1) if in_types[t] else None,
        }
        for t in sorted(in_types)
    }
    bad_pages = sorted(
        {
            int(e["page"])
            for r in dropped
            for e in (next((x for x in rows if x["id"] == r["id"]), {}) or {}).get("evidence", [])
            if e.get("page") is not None and "page_not_in_canonical" in r["reasons"] and int(e["page"]) not in canon_pages
        }
    )
    report = {
        "generated_at": datetime.now(CST).isoformat(timespec="seconds"),
        "generator": "data/ceqa/expanded/build_expanded_v2.py",
        "source": "data/ceqa/expanded/ceqa_expanded_auto.jsonl",
        "output": "data/ceqa/expanded/ceqa_expanded_v2.jsonl",
        "policy": {
            "max_window_sec": MAX_WINDOW,
            "min_window_sec": MIN_WINDOW,
            "support": "strict only",
            "near_dup_jaccard": NEAR_DUP_JACCARD,
            "drop_task_types": ["TQ"],
            "reason": "TQ 是模板自指（答案=证据窗起点），无监督价值；FQ 需逐字可证、窗宽可控、且与评测集不近重复",
        },
        "n_input": len(rows),
        "n_kept": len(kept),
        "n_dropped": len(dropped),
        "per_type": per_type,
        "pages_not_in_canonical": bad_pages,
        "kept_task_types": dict(kept_types),
        "drop_reasons": dict(reasons),
        "dropped_sample": dropped[:30],
        "kept_ids": [r["id"] for r in kept],
    }
    REPORT.write_text(json.dumps(report, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")

    print(f"[expanded_v2] input={len(rows)} kept={len(kept)} dropped={len(dropped)}")
    print(f"[expanded_v2] drop_reasons={dict(reasons)}")
    print(f"[expanded_v2] kept_task_types={dict(Counter(str(r['task_type']) for r in kept))}")
    print(f"[expanded_v2] wrote {OUT.name} + {REPORT.name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
