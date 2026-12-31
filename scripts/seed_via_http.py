# -*- coding: utf-8 -*-
import json
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
BASE = "http://127.0.0.1:8000/api/v1"
asr = json.loads((ROOT / "docs/video-realtime/asr_result.json").read_text(encoding="utf-8"))
slides = json.loads((ROOT / "docs/video-realtime/scene_pages.json").read_text(encoding="utf-8"))

with httpx.Client(timeout=60.0) as c:
    created = c.post(f"{BASE}/courses", json={"title": "真实视频·场景理解（90s）"})
    created.raise_for_status()
    course_id = created.json()["id"]
    print("course_id", course_id)
    body = {
        "segments": asr["segments"],
        "slides": slides,
        "message": "真实视频：ASR + 关键帧OCR + 要点整理（非原始PPT）",
    }
    ing = c.post(f"{BASE}/courses/{course_id}/timeline/from-json", json=body)
    print("ingest", ing.status_code)
    ing.raise_for_status()
    ask = c.post(
        f"{BASE}/courses/{course_id}/ask",
        json={"question": "这个片段主要在讲什么", "method": "cmtei"},
    )
    print("ask", ask.status_code, ask.json().get("answer", "")[:120])
    (ROOT / "docs/video-realtime/seeded_course_id.txt").write_text(course_id, encoding="utf-8")
