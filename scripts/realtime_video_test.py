# -*- coding: utf-8 -*-
"""真实视频：ASR + 关键帧OCR + 要点概括 → CMTEI → 落盘（供前端/文稿）。"""
from __future__ import annotations

import asyncio
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
OUT = ROOT / "docs" / "video-realtime"
STATIC = BACKEND / "static"
OUT.mkdir(parents=True, exist_ok=True)

sys.path.insert(0, str(BACKEND))
os.chdir(BACKEND)
os.environ.setdefault("HF_ENDPOINT", "https://hf-mirror.com")


def extract_wav(mp4: Path, wav: Path) -> None:
    subprocess.run(
        ["ffmpeg", "-y", "-i", str(mp4), "-ac", "1", "-ar", "16000", str(wav)],
        check=True,
        capture_output=True,
    )


def asr_faster_whisper(wav: Path) -> dict:
    import soundfile as sf
    from faster_whisper import WhisperModel

    audio, sr = sf.read(str(wav), dtype="float32")
    if audio.ndim > 1:
        audio = audio.mean(axis=1)
    if sr != 16000:
        print("warn sample_rate", sr)
    # tiny：短片段实测优先速度（答辩演示够用）
    model = WhisperModel("tiny", device="cpu", compute_type="int8")
    segments_iter, info = model.transcribe(audio, language="zh", beam_size=1)
    segments = []
    for seg in segments_iter:
        text = (seg.text or "").strip()
        if not text:
            continue
        segments.append({"text": text, "start": float(seg.start), "end": float(seg.end)})
    return {
        "language": info.language,
        "duration": float(getattr(info, "duration", 0) or 0),
        "segments": segments,
        "backend": "faster-whisper/tiny/cpu-int8",
    }


def publish_static(video: Path, pages, course_key: str = "realtime") -> list[dict]:
    """复制视频与关键帧到 backend/static，返回带 image_url 的 slide dict。"""
    demo = STATIC / "demo"
    scene = STATIC / "scene" / course_key
    demo.mkdir(parents=True, exist_ok=True)
    scene.mkdir(parents=True, exist_ok=True)
    dest_video = demo / "sample_90s.mp4"
    if video.resolve() != dest_video.resolve():
        shutil.copy2(video, dest_video)

    slides = []
    for p in pages:
        image_url = None
        if p.image_path and Path(p.image_path).exists():
            name = f"page_{p.page:02d}.png"
            shutil.copy2(p.image_path, scene / name)
            image_url = f"/static/scene/{course_key}/{name}"
        d = p.as_slide_dict(image_url=image_url)
        slides.append(d)
    return slides


def make_collage(pages, out_path: Path) -> None:
    """图5：关键帧拼贴 + 标题/要点文字。"""
    from PIL import Image, ImageDraw, ImageFont

    frames = []
    for p in pages[:4]:
        if p.image_path and Path(p.image_path).exists():
            frames.append((p, Image.open(p.image_path).convert("RGB")))
    if not frames:
        return
    thumb_w, thumb_h = 480, 270
    pad = 16
    text_h = 110
    cols = 2
    rows = (len(frames) + 1) // 2
    W = cols * thumb_w + (cols + 1) * pad
    H = rows * (thumb_h + text_h) + (rows + 1) * pad + 40
    canvas = Image.new("RGB", (W, H), (248, 250, 252))
    draw = ImageDraw.Draw(canvas)
    try:
        font = ImageFont.truetype("msyh.ttc", 18)
        font_s = ImageFont.truetype("msyh.ttc", 14)
    except Exception:
        font = ImageFont.load_default()
        font_s = font
    draw.text((pad, 10), "场景理解：关键帧 OCR + 字幕要点整理", fill=(17, 24, 39), font=font)
    for i, (page, im) in enumerate(frames):
        r, c = divmod(i, cols)
        x = pad + c * (thumb_w + pad)
        y = 40 + pad + r * (thumb_h + text_h + pad)
        im2 = im.resize((thumb_w, thumb_h))
        canvas.paste(im2, (x, y))
        draw.rectangle([x, y + thumb_h, x + thumb_w, y + thumb_h + text_h], fill=(255, 255, 255))
        title = page.title[:28]
        summary = (page.summary or "")[:60]
        ocr = (page.ocr_text or "（无明显画面文字）")[:50]
        draw.text((x + 8, y + thumb_h + 8), title, fill=(30, 64, 175), font=font_s)
        draw.text((x + 8, y + thumb_h + 32), f"要点：{summary}", fill=(55, 65, 81), font=font_s)
        draw.text((x + 8, y + thumb_h + 56), f"OCR：{ocr}", fill=(107, 114, 128), font=font_s)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(out_path)
    print("collage", out_path)


async def run_cmtei_asks(course_id: str, segments: list[dict], slides: list[dict]) -> dict:
    from app.schemas.timeline import TimelineCue, TimelineResponse, TimelineSlide
    from app.services import agent

    agent.clear_for_tests()
    tl = TimelineResponse(
        course_id=course_id,
        status="ok",
        duration_sec=max((s["end"] for s in segments), default=0.0),
        cues=[TimelineCue(t_start=s["start"], t_end=s["end"], text=s["text"]) for s in segments],
        slides=[TimelineSlide(**{k: v for k, v in sl.items() if k in TimelineSlide.model_fields}) for sl in slides],
        message="真实视频：ASR + 关键帧OCR + 要点整理",
    )
    agent.index_from_timeline(tl)
    questions = ["这个片段主要在讲什么", "画面里出现了哪些文字或信息", "请概括中间一段的要点"]
    asks = []
    for q in questions:
        answer, sources, evidence, meta = await agent.answer_question(course_id, q, method="cmtei")
        asks.append(
            {
                "question": q,
                "answer": answer,
                "sources": sources,
                "evidence": [e.model_dump() for e in evidence],
                "meta": meta,
            }
        )
    return {"timeline_cues": len(tl.cues), "asks": asks}


def main() -> None:
    from app.services.scene_digest import build_scene_pages

    mp4 = BACKEND / "tests" / "fixtures" / "realtime" / "mooc_short.mp4"
    if not mp4.exists():
        mp4 = BACKEND / "tests" / "fixtures" / "realtime" / "mooc_clip.mp4"
    if not mp4.exists():
        mp4 = BACKEND / "tests" / "fixtures" / "realtime" / "sample_90s.mp4"
    wav = OUT / "mooc_short.wav"
    print("media", mp4, flush=True)
    extract_wav(mp4, wav)
    print("wav ok", flush=True)
    asr = asr_faster_whisper(wav)
    (OUT / "asr_result.json").write_text(json.dumps(asr, ensure_ascii=False, indent=2), encoding="utf-8")
    print("segments", len(asr["segments"]), flush=True)

    work = OUT / "scene_work"
    # 短片：少关键帧，加快 OCR
    pages = build_scene_pages(mp4, asr["segments"], work, every_sec=12.0, max_pages=3)
    slides = publish_static(mp4, pages, course_key="realtime")
    (OUT / "scene_pages.json").write_text(json.dumps(slides, ensure_ascii=False, indent=2), encoding="utf-8")
    make_collage(pages, OUT / "screens" / "05-scene-collage.png")

    cmtei = asyncio.run(run_cmtei_asks("realtime-scene", asr["segments"], slides))
    report = {
        "media": str(mp4),
        "clip_sec": 35,
        "asr_backend": asr["backend"],
        "n_segments": len(asr["segments"]),
        "n_scene_pages": len(slides),
        "preview_segments": asr["segments"][:6],
        "scene_pages": slides,
        "cmtei": cmtei,
        "note": "场景页=关键帧OCR+字幕抽取式要点，不是原始PPT文件解析",
    }
    (OUT / "realtime_report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    lines = [
        "# 真实视频实测纪要（场景理解版）",
        "",
        f"- 媒体：`{mp4.name}`（慕课课堂短片段约 35s）",
        f"- ASR：{asr['backend']} · {len(asr['segments'])} 段",
        f"- 场景页：{len(slides)}（关键帧 OCR + 要点整理）",
        "",
        "## 场景页预览",
        "",
    ]
    for sl in slides:
        lines.append(f"### 第{sl['page']}页 {sl['title']}")
        lines.append(f"- 时间：{sl['t_start']:.1f}s–{sl.get('t_end', '')}")
        lines.append(f"- 摘要：{sl.get('summary')}")
        lines.append(f"- OCR：{sl.get('ocr_text') or '（无）'}")
        for b in sl.get("bullets") or []:
            lines.append(f"  - {b}")
        lines.append("")
    lines.append("## CMTEI 问答")
    for item in cmtei["asks"]:
        lines.append(f"### Q: {item['question']}")
        lines.append(f"- {item['answer']}")
        lines.append("")
    (OUT / "realtime_report.md").write_text("\n".join(lines), encoding="utf-8")
    print("DONE", OUT / "realtime_report.json")


if __name__ == "__main__":
    main()
