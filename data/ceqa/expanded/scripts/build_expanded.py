# -*- coding: utf-8 -*-
"""Auto-expand CEQA with weak-labeled long-course questions (400–600).

IMPORTANT: this is **weak supervision**, not human double annotation.  The generated
rows are marked `annotator=auto`, `verified=false`, `weak_label=true` and should only
be used for training/robustness experiments.  The human test sets stay untouched.

Run from repo root:
    backend/.venv/Scripts/python.exe data/ceqa/expanded/scripts/build_expanded.py
"""
from __future__ import annotations
import json, re, sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[4]
LONG = REPO / "data" / "ceqa" / "long"
UNION = REPO / "data" / "ceqa" / "long_full" / "scenes_full_union.json"
OUT = REPO / "data" / "ceqa" / "expanded"
FILLERS = ("那么", "然后", "这个", "我们", "大家", "就是", "可以", "所以", "看到", "一下", "其实", "如果", "但是", "那", "好")


def read_json(p: Path):
    return json.loads(p.read_text(encoding="utf-8-sig"))


def cjk(s: str) -> str:
    return "".join(c for c in s if "\u4e00" <= c <= "\u9fff")


def clauses(text: str) -> list[str]:
    return [p.strip() for p in re.split(r"[。！？；，、,.!?;\n]+", text or "") if len(cjk(p)) >= 5]


def clean(s: str) -> str:
    s = s.strip()
    changed = True
    while changed:
        changed = False
        for f in FILLERS:
            if s.startswith(f) and len(cjk(s)) > len(f) + 4:
                s = s[len(f):].lstrip("，, "); changed = True
    return s


def page_at(pages: list[dict], t: float) -> dict | None:
    for p in pages:
        if float(p["t_start"]) <= t < float(p["t_end"]):
            return p
    return min(pages, key=lambda p: abs(float(p["t_start"]) - t)) if pages else None


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    lectures = read_json(LONG / "transcripts" / "long_course.json")["lectures"]
    union = read_json(UNION)
    pages = [p for p in union if p.get("page") is not None]
    rows: list[dict] = []
    summary = {}
    for lec in lectures:
        name = lec["lecture"]; offset = float(lec["offset"]); duration = float(lec["duration"])
        data = read_json(LONG / "transcripts" / f"{name}.json")
        segs = sorted(data["segments"], key=lambda s: float(s["start"]))
        picked = segs
        # cap to keep total 400–600
        if len(picked) > 110:
            step = len(picked) / 110
            picked = [picked[int(i * step)] for i in range(110)]
        for seg in picked:
            cs = clauses(str(seg.get("text") or ""))
            if not cs:
                continue
            phrase = clean(cs[0])[:26]
            if len(cjk(phrase)) < 5:
                continue
            abs_start = round(offset + float(seg["start"]), 2)
            abs_end = round(offset + float(seg["end"]), 2)
            pg = page_at(pages, abs_start)
            if pg is None:
                continue
            if len(cs) >= 2:
                task = "FQ"; answer = clean(cs[1])[:80]
                q = f"课程在讲解「{phrase}」时，还说了什么？"
            else:
                task = "TQ"; answer = f"约 {abs_start:.0f}—{abs_end:.0f} 秒"
                q = f"课程在什么时候讲到「{phrase}」？"
            rows.append({
                "id": f"expand-{len(rows)+1:04d}", "clip": "long_course",
                "course_title": "人工智能导论（长课程·自动扩充弱标注）", "task_type": task,
                "question": q, "answer": answer,
                "evidence": [{"t_start": abs_start, "t_end": abs_end, "page": int(pg["page"])}],
                "answerable": True, "difficulty": "auto", "split": "train",
                "annotator": "auto_weak", "verified": False, "auto_generated": True,
                "weak_label": True, "source_lecture": name,
                "source_t_start": round(float(seg["start"]), 2), "source_t_end": round(float(seg["end"]), 2),
                "notes": "weak-labeled auto expansion; NOT human double annotation",
            })
        summary[name] = len(rows)
    # cap 600, keep all if under
    rows = rows[:600]
    path = OUT / "ceqa_expanded_auto.jsonl"
    with path.open("w", encoding="utf-8", newline="\n") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    meta = {"kind": "weakly_labeled_auto_expansion", "n": len(rows),
            "source": "long_course transcripts + scenes_full_union pages",
            "warning": "auto labels only; human double annotation is still required",
            "split": "all train", "per_lecture": summary}
    (OUT / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(meta, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    for s in (sys.stdout, sys.stderr):
        try: s.reconfigure(encoding="utf-8", errors="replace")
        except Exception: pass
    raise SystemExit(main())
