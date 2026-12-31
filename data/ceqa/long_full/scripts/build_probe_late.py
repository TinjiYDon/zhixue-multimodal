# -*- coding: utf-8 -*-
"""后段检索探针：从每讲第 300 秒之后的完整转写里各选 12 条信息量高的 segment，自动构造 60 题。

目的：只评估**检索召回 / 定位**（ECR、tIoU@0.3、PageAcc@1），不用于答案质量结论。
- 题目模板：FQ = "课程在讲解「X」时，还说了什么？"（gold = 同 segment 另一分句）
            TQ = "课程在什么时候讲到「X」？"（gold = 该 segment 的绝对时间区间）
- X = 该 segment 的核心分句（原话片段），保证题目能从该 segment 回答。
- evidence = segment 的绝对时间（讲偏移 + 局部时间）；page = 覆盖该时间窗的 scenes_full 页（page≥100）。
- split 统一为 test；题量 5 讲 × 12 = 60。

前置：先运行 build_scenes_full.py 生成 data/ceqa/long_full/scenes_full.json。
用法（仓库根目录 R 下）：
    backend\\.venv\\Scripts\\python.exe data/ceqa/long_full/scripts/build_probe_late.py
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[4]
LONG_DIR = REPO / "data" / "ceqa" / "long"
OUT_DIR = REPO / "data" / "ceqa" / "long_full"
LECTURE_ORDER = ["lec_p1", "lec_p6", "lec_p7", "lec_p8", "lec_p10"]
START_AFTER = 300.0
PER_LECTURE = 12
LONG_CLIP = "long_course"
FILLERS = ("那么", "然后", "这个", "我们", "大家", "就是", "可以", "所以", "看到", "一下", "其实", "如果", "但是", "那", "好")


def _read_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def _write_json(path: Path, obj) -> None:
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")


def _cjk(s: str) -> str:
    return "".join(c for c in s if "\u4e00" <= c <= "\u9fff")


def _clauses(text: str) -> list[str]:
    parts = re.split(r"[。！？；，、,.!?;\n]+", text or "")
    out = []
    for p in parts:
        p = p.strip()
        if len(_cjk(p)) >= 5:
            out.append(p)
    return out


def _strip_lead(s: str) -> str:
    s = s.strip()
    changed = True
    while changed:
        changed = False
        for f in FILLERS:
            if s.startswith(f) and len(_cjk(s)) > len(f) + 4:
                s = s[len(f):].lstrip("，, ")
                changed = True
    return s


def _clause_score(c: str) -> float:
    cj = _cjk(c)
    if not cj:
        return 0.0
    uniq = len(set(cj))
    filler_pen = sum(1 for f in FILLERS if f in c[:4]) * 1.5
    length_bonus = 2.0 if 8 <= len(cj) <= 30 else 1.0
    return uniq + 0.5 * len(cj) + length_bonus - filler_pen


def _core_phrases(text: str) -> list[str]:
    cls = _clauses(text)
    if not cls:
        t = _strip_lead(text or "")[:20]
        return [t] if t else []
    ranked = sorted(cls, key=_clause_score, reverse=True)
    out = []
    for c in ranked:
        c = _strip_lead(c)
        if len(_cjk(c)) < 5:
            continue
        if len(c) > 26:
            c = c[:26]
        if c not in out:
            out.append(c)
    return out


def _segment_score(seg: dict) -> float:
    text = str(seg.get("text") or "")
    cj = _cjk(text)
    if len(cj) < 14:
        return -1.0
    uniq = len(set(cj))
    filler_pen = sum(1 for f in FILLERS if f in text[:6]) * 3.0
    return uniq + 0.4 * len(cj) - filler_pen


def _pick_segments(segments: list[dict], duration: float, n: int) -> list[dict]:
    """把 [START_AFTER, duration] 均分 n 个 bin，每 bin 选一条信息量最高的 segment。"""
    post = [s for s in segments if float(s["start"]) >= START_AFTER and float(s["end"]) <= duration + 0.5]
    if not post:
        return []
    lo, hi = START_AFTER, duration
    width = (hi - lo) / n
    picked: list[dict] = []
    used: set[int] = set()
    for b in range(n):
        t0, t1 = lo + b * width, lo + (b + 1) * width
        cands = [s for s in post if t0 <= float(s["start"]) < t1 and id(s) not in used]
        if not cands:
            # 回退：取时间上最近的未用 segment
            pool = [s for s in post if id(s) not in used]
            if not pool:
                break
            cands = sorted(pool, key=lambda s: abs(float(s["start"]) - (t0 + t1) / 2))[:4]
        best = max(cands, key=_segment_score)
        used.add(id(best))
        picked.append(best)
    return picked


def _find_page(pages: list[dict], t: float) -> dict | None:
    for p in pages:
        if float(p["t_start"]) <= t < float(p["t_end"]):
            return p
    # 边界兜底：取最近页
    if not pages:
        return None
    return min(pages, key=lambda p: abs(float(p["t_start"]) - t))


def main() -> int:
    transcripts: dict[str, dict] = {}
    offsets: dict[str, float] = {}
    durations: dict[str, float] = {}
    cursor = 0.0
    for lec in LECTURE_ORDER:
        data = _read_json(LONG_DIR / "transcripts" / f"{lec}.json")
        dur = float(data["duration"])
        transcripts[lec] = data
        offsets[lec] = round(cursor, 2)
        durations[lec] = dur
        cursor += dur
    total_duration = round(cursor, 2)

    scenes_full = _read_json(OUT_DIR / "scenes_full.json")
    new_pages = [p for p in scenes_full if int(p["page"]) >= 100]
    if not new_pages:
        print("[fatal] scenes_full.json 没有 page>=100 的全片页，请先跑 build_scenes_full.py", file=sys.stderr)
        return 1

    rows: list[dict] = []
    per_lecture: dict[str, int] = {}
    idx = 0
    for lec in LECTURE_ORDER:
        segs = transcripts[lec]["segments"]
        picked = _pick_segments(segs, durations[lec], PER_LECTURE)
        if len(picked) < PER_LECTURE:
            print(f"[warn] {lec} 只选到 {len(picked)} 条（目标 {PER_LECTURE}）", flush=True)
        n_fq = n_tq = 0
        for j, seg in enumerate(picked):
            idx += 1
            start = float(seg["start"])
            end = float(seg["end"])
            phrases = _core_phrases(str(seg["text"]))
            if not phrases:
                continue
            phrase = phrases[0]
            abs_start = round(offsets[lec] + start, 2)
            abs_end = round(offsets[lec] + end, 2)
            page = _find_page(new_pages, abs_start)
            if page is None:
                continue
            ev = [{"t_start": abs_start, "t_end": abs_end, "page": int(page["page"])}]
            # 多分句 segment 优先做 FQ（gold=另一分句）；单分句只能做 TQ（gold=时间区间）
            make_tq = len(phrases) < 2
            if make_tq:
                n_tq += 1
                task = "TQ"
                question = f"课程在什么时候讲到「{phrase}」？"
                answer = f"约 {abs_start:.0f}—{abs_end:.0f} 秒"
                notes = f"自动构造的检索/定位探针（TQ）：源 segment 局部 {start:.1f}—{end:.1f}s（{lec}）"
            else:
                n_fq += 1
                task = "FQ"
                gold_clause = phrases[1]
                question = f"课程在讲解「{phrase}」时，还说了什么？"
                answer = gold_clause
                notes = f"自动构造的检索探针（FQ）：源 segment 局部 {start:.1f}—{end:.1f}s（{lec}），gold 为同段另一分句"
            rows.append({
                "id": f"probe-late-{idx:04d}",
                "clip": LONG_CLIP,
                "course_title": "人工智能导论（长课程·后段检索探针）",
                "task_type": task,
                "question": question,
                "answer": answer,
                "evidence": ev,
                "answerable": True,
                "difficulty": "auto",
                "split": "test",
                "annotator": "auto",
                "verified": False,
                "auto_generated": True,
                "probe": "late_retrieval",
                "source_lecture": lec,
                "source_t_start": round(start, 2),
                "source_t_end": round(end, 2),
                "notes": notes,
            })
        per_lecture[lec] = n_fq + n_tq

    # ---- 校验 ----
    problems: list[str] = []
    if not (40 <= len(rows) <= 60):
        problems.append(f"题量 {len(rows)} 不在 40—60")
    ids = [r["id"] for r in rows]
    if len(set(ids)) != len(ids):
        problems.append("id 重复")
    page_by_no = {int(p["page"]): p for p in new_pages}
    for r in rows:
        lec = r["source_lecture"]
        lo, hi = offsets[lec], offsets[lec] + durations[lec]
        for e in r["evidence"]:
            if not (lo - 0.01 <= float(e["t_start"]) < float(e["t_end"]) <= hi + 0.01):
                problems.append(f"{r['id']} 证据时间超出 {lec} 区间 [{lo:.0f},{hi:.0f}]: {e}")
            pg = page_by_no.get(int(e["page"]))
            if pg is None:
                problems.append(f"{r['id']} page={e['page']} 不在 scenes_full")
            elif not (float(pg["t_start"]) <= float(e["t_start"]) < float(pg["t_end"])):
                problems.append(f"{r['id']} page={e['page']} 未覆盖证据 t_start")
        if float(r["source_t_start"]) < START_AFTER - 0.01:
            problems.append(f"{r['id']} 源 segment 早于 300s: {r['source_t_start']}")
    if problems:
        for p in problems[:15]:
            print(f"[validate][fail] {p}", file=sys.stderr)
        print(f"[fatal] 校验失败 {len(problems)} 项", file=sys.stderr)
        return 1

    out_path = OUT_DIR / "probe_late.jsonl"
    with out_path.open("w", encoding="utf-8", newline="\n") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")

    fq = sum(1 for r in rows if r["task_type"] == "FQ")
    tq = sum(1 for r in rows if r["task_type"] == "TQ")
    meta = {
        "kind": "auto_constructed_retrieval_probe",
        "purpose": "评估后段（每讲 300s 之后）检索召回与时间/页定位；不用于答案质量结论",
        "n_items": len(rows),
        "task_type": {"FQ": fq, "TQ": tq},
        "per_lecture": per_lecture,
        "total_duration_sec": total_duration,
        "start_after_sec": START_AFTER,
        "templates": {
            "FQ": "课程在讲解「{X}」时，还说了什么？（gold = 同 segment 另一分句）",
            "TQ": "课程在什么时候讲到「{X}」？（gold = segment 绝对时间区间）",
        },
        "evidence": "abs time = 讲偏移 + 局部时间；page = 覆盖该时间的 scenes_full 页（page>=100）",
        "split": "全部 test",
        "note": "自动构造，仅评检索/定位（ECR/tIoU/PageAcc），query 含 segment 原话片段，AnsAcc 不代表真实答题质量",
    }
    _write_json(OUT_DIR / "probe_meta.json", meta)
    print(f"[ok] probe_late: {len(rows)} 题（FQ {fq} / TQ {tq}），每讲 {per_lecture}")
    print(f"[ok] -> {out_path}")
    print(f"[ok] -> {OUT_DIR / 'probe_meta.json'}")
    return 0


if __name__ == "__main__":
    for _s in (sys.stdout, sys.stderr):
        try:
            _s.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
    raise SystemExit(main())
