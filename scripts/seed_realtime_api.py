# -*- coding: utf-8 -*-
"""把真实 ASR 结果写入运行中的后端（timeline + CMTEI），便于前端截图。"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
REPORT = ROOT / "docs" / "video-realtime" / "asr_result.json"
SLIDES = ROOT / "docs" / "video-realtime" / "slides_auto.json"
BASE = "http://127.0.0.1:8000/api/v1"
COURSE_ID = "realtime-demo"


def main() -> None:
    asr = json.loads(REPORT.read_text(encoding="utf-8"))
    slides = json.loads(SLIDES.read_text(encoding="utf-8"))
    with httpx.Client(timeout=30.0) as c:
        login = c.post(f"{BASE}/auth/login", json={"code": "demo-shot"})
        login.raise_for_status()
        token = login.json()["access_token"]
        h = {"Authorization": f"Bearer {token}"}
        # create course if needed
        courses = c.get(f"{BASE}/courses", headers=h).json()
        if not any(x.get("id") == COURSE_ID for x in courses):
            c.post(
                f"{BASE}/courses",
                headers=h,
                json={"id": COURSE_ID, "title": "真实视频实测（90s）"},
            )
        # use internal path: from-fixture then overwrite via agent API isn't enough
        # Directly call ingest by posting to a small internal helper — use Test approach:
        # We'll hit from-fixture then overwrite timeline store via a custom script import.
    # 进程内写入更可靠
    sys.path.insert(0, str(ROOT / "backend"))
    from app.services import agent, timeline_store
    from app.schemas.timeline import TimelineCue, TimelineResponse, TimelineSlide

    tl = TimelineResponse(
        course_id=COURSE_ID,
        status="ok",
        duration_sec=max((s["end"] for s in asr["segments"]), default=90.0),
        cues=[
            TimelineCue(t_start=s["start"], t_end=s["end"], text=s["text"])
            for s in asr["segments"]
        ],
        slides=[
            TimelineSlide(page=s["page"], t_start=s["t_start"], title=s["title"])
            for s in slides
        ],
        message="真实视频 faster-whisper 转写（90s 片段）",
    )
    timeline_store.set_timeline(COURSE_ID, tl)
    agent.index_from_timeline(tl)
    print("seeded in-process only — note: separate uvicorn process has own memory")
    print("Use API fixture + ask for UI; for realtime data inject via HTTP endpoint below")


if __name__ == "__main__":
    main()
