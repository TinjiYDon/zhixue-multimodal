"""场景理解与要点整理：关键帧抽帧 + OCR 画面文字 + 字幕抽取式概括。

不是把台词直接当「PPT 标题」；输出结构化场景页（title/summary/bullets/ocr/image）。
"""

from __future__ import annotations

import re
import subprocess
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class ScenePage:
    page: int
    t_start: float
    t_end: float
    title: str
    summary: str
    bullets: list[str] = field(default_factory=list)
    ocr_text: str = ""
    image_path: str | None = None
    kind: str = "scene"  # scene = 画面理解页，非原始 PPT 文件

    def as_slide_dict(self, image_url: str | None = None) -> dict:
        return {
            "page": self.page,
            "t_start": self.t_start,
            "title": self.title,
            "image_url": image_url,
            "summary": self.summary,
            "bullets": self.bullets,
            "ocr_text": self.ocr_text,
            "kind": self.kind,
            "t_end": self.t_end,
        }


_STOP = set("的了是在和不我你他她们这那有就也都而与及或被把对从上中下个一吗呢啊吧")
# 短视频客户端水印/按钮等，不当作「课件内容」
_UI_NOISE = {
    "抖音",
    "快手",
    "微信",
    "关注",
    "已关注",
    "点赞",
    "评论",
    "分享",
    "首页",
    "朋友",
    "消息",
    "我",
    "直播",
    "推荐",
}


def _clean(s: str) -> str:
    s = re.sub(r"\s+", " ", (s or "").strip())
    return s


def _is_ui_noise(line: str) -> bool:
    t = _clean(line)
    if not t:
        return True
    if t in _UI_NOISE:
        return True
    if re.match(r"^(抖音|快手)号[:：]", t):
        return True
    if re.match(r"^@?\w{3,20}$", t) and not re.search(r"[\u4e00-\u9fff]{2,}", t):
        return True
    # 纯账号/短无汉字
    if len(t) <= 2:
        return True
    return False


def filter_content_ocr(lines: list[str]) -> list[str]:
    """去掉平台 UI，保留画面字幕/板书类文字。"""
    kept = []
    for line in lines:
        if _is_ui_noise(line):
            continue
        kept.append(_clean(line))
    # 去重保序
    out: list[str] = []
    seen: set[str] = set()
    for x in kept:
        if x in seen:
            continue
        seen.add(x)
        out.append(x)
    return out


def _sentences(text: str) -> list[str]:
    parts = re.split(r"[。！？!?；;\n]+", text)
    return [_clean(p) for p in parts if len(_clean(p)) >= 4]


def _score_sentence(s: str, df: Counter[str]) -> float:
    chars = [c for c in s if "\u4e00" <= c <= "\u9fff" and c not in _STOP]
    if not chars:
        return 0.0
    # 长度适中 + 词频（字符级粗近似）
    uniq = len(set(chars))
    freq = sum(df[c] for c in set(chars)) / max(len(set(chars)), 1)
    length_pen = 1.0 if 8 <= len(s) <= 40 else 0.6
    return uniq * 0.4 + freq * 0.05 + length_pen * 2.0


def extractive_bullets(asr_chunk: str, ocr_lines: list[str], *, max_bullets: int = 4) -> list[str]:
    """抽取式要点：优先内容 OCR（字幕/板书），再补分句后的高分口述句。"""
    bullets: list[str] = []
    seen: set[str] = set()
    ocr_lines = filter_content_ocr(ocr_lines)

    def add(x: str) -> None:
        x = _clean(x)
        if not x or len(x) < 4 or _is_ui_noise(x):
            return
        key = x[:20]
        if key in seen:
            return
        seen.add(key)
        bullets.append(x[:42])

    # OCR 内容行：较长者更像画面字幕
    for line in sorted(ocr_lines, key=lambda s: -len(s)):
        if 4 <= len(line) <= 36:
            add(line)
        if len(bullets) >= 2:
            break

    # ASR：先按标点分句；无标点则按长度切窗
    sents = _sentences(asr_chunk)
    if not sents and asr_chunk:
        raw = _clean(asr_chunk)
        sents = [raw[i : i + 22] for i in range(0, min(len(raw), 80), 22) if raw[i : i + 22]]
    df: Counter[str] = Counter()
    for s in sents:
        df.update(c for c in s if "\u4e00" <= c <= "\u9fff")
    ranked = sorted(sents, key=lambda s: _score_sentence(s, df), reverse=True)
    for s in ranked:
        add(s)
        if len(bullets) >= max_bullets:
            break

    if not bullets and asr_chunk:
        add(asr_chunk[:40])
    return bullets[:max_bullets]


def make_title(ocr_lines: list[str], bullets: list[str], page: int) -> str:
    ocr_lines = filter_content_ocr(ocr_lines)
    # 优先有语义的 OCR 字幕行
    for line in sorted(ocr_lines, key=lambda s: -len(s)):
        line = _clean(line)
        if 6 <= len(line) <= 20:
            return f"场景{page}·{line}"
        if 4 <= len(line) <= 28:
            return f"场景{page}·{line[:16]}…" if len(line) > 16 else f"场景{page}·{line}"
    if bullets:
        core = bullets[0]
        if len(core) > 14:
            core = core[:14] + "…"
        return f"场景{page}·{core}"
    return f"场景{page}·画面要点"


def make_summary(bullets: list[str], ocr_text: str) -> str:
    # 优先画面文字作导语，再补 1～2 条口述要点，避免整段台词堆砌
    lead = ""
    if ocr_text:
        lead = ocr_text.split(" / ")[0][:28]
    rest = [b for b in bullets if lead not in b][:2]
    parts = ([lead] if lead else []) + rest
    if parts:
        return "；".join(parts)
    if bullets:
        return "；".join(bullets[:2])
    return "本段以口述为主，画面未检出显著文字。"


def extract_keyframes(video: Path, out_dir: Path, *, every_sec: float = 15.0, max_frames: int = 6) -> list[tuple[float, Path]]:
    """按固定间隔抽关键帧。"""
    out_dir.mkdir(parents=True, exist_ok=True)
    # 先探测时长
    probe = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "format=duration",
            "-of",
            "default=noprint_wrappers=1:nokey=1",
            str(video),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    try:
        duration = float((probe.stdout or "90").strip() or "90")
    except ValueError:
        duration = 90.0

    times: list[float] = []
    t = min(2.0, duration * 0.05)
    while t < duration - 0.5 and len(times) < max_frames:
        times.append(round(t, 2))
        t += every_sec

    frames: list[tuple[float, Path]] = []
    for i, ts in enumerate(times):
        path = out_dir / f"frame_{i+1:02d}_{int(ts)}s.png"
        subprocess.run(
            [
                "ffmpeg",
                "-y",
                "-ss",
                str(ts),
                "-i",
                str(video),
                "-frames:v",
                "1",
                "-update",
                "1",
                str(path),
            ],
            capture_output=True,
            check=False,
        )
        if path.exists() and path.stat().st_size > 0:
            frames.append((ts, path))
    return frames


def ocr_image(path: Path) -> list[str]:
    try:
        from rapidocr_onnxruntime import RapidOCR
    except ImportError:
        return []
    engine = RapidOCR()
    result, _ = engine(str(path))
    lines: list[str] = []
    if not result:
        return lines
    for _box, text, _score in result:
        t = _clean(str(text))
        if t:
            lines.append(t)
    return lines


def build_scene_pages(
    video: Path,
    segments: list[dict],
    work_dir: Path,
    *,
    every_sec: float = 18.0,
    max_pages: int = 5,
) -> list[ScenePage]:
    frames = extract_keyframes(video, work_dir / "frames", every_sec=every_sec, max_frames=max_pages)
    if not frames:
        # 无画面时仍做字幕分窗概括
        duration = max((float(s.get("end", 0)) for s in segments), default=60.0)
        n = min(max_pages, max(2, len(segments) // 8 or 2))
        width = duration / n
        pages: list[ScenePage] = []
        for i in range(n):
            t0, t1 = i * width, (i + 1) * width
            chunk = " ".join(
                str(s.get("text", ""))
                for s in segments
                if float(s.get("start", 0)) >= t0 and float(s.get("start", 0)) < t1
            )
            bullets = extractive_bullets(chunk, [])
            pages.append(
                ScenePage(
                    page=i + 1,
                    t_start=t0,
                    t_end=t1,
                    title=make_title([], bullets, i + 1),
                    summary=make_summary(bullets, ""),
                    bullets=bullets,
                    ocr_text="",
                    image_path=None,
                )
            )
        return pages

    pages = []
    for i, (ts, fpath) in enumerate(frames):
        t0 = ts
        t1 = frames[i + 1][0] if i + 1 < len(frames) else (
            max((float(s.get("end", 0)) for s in segments), default=ts + every_sec)
        )
        ocr_lines = filter_content_ocr(ocr_image(fpath))
        chunk = "。".join(
            str(s.get("text", "")).strip()
            for s in segments
            if t0 - 1 <= float(s.get("start", 0)) < t1 + 1
            if str(s.get("text", "")).strip()
        )
        bullets = extractive_bullets(chunk, ocr_lines)
        ocr_text = " / ".join(ocr_lines[:6])
        pages.append(
            ScenePage(
                page=i + 1,
                t_start=t0,
                t_end=t1,
                title=make_title(ocr_lines, bullets, i + 1),
                summary=make_summary(bullets, ocr_text),
                bullets=bullets,
                ocr_text=ocr_text,
                image_path=str(fpath),
            )
        )
    return _drop_cross_page_watermarks(pages)


def _drop_cross_page_watermarks(pages: list[ScenePage]) -> list[ScenePage]:
    """多页重复出现的短 OCR（如账号水印）从标题/要点中降权剔除。"""
    if len(pages) < 2:
        return pages
    counter: Counter[str] = Counter()
    for p in pages:
        for part in (p.ocr_text or "").split(" / "):
            part = _clean(part)
            if 2 <= len(part) <= 12:
                counter[part] += 1
    watermarks = {k for k, v in counter.items() if v >= max(2, len(pages) // 2 + 1)}
    if not watermarks:
        return pages
    cleaned: list[ScenePage] = []
    for p in pages:
        ocr_lines = [x for x in (p.ocr_text or "").split(" / ") if _clean(x) not in watermarks]
        bullets = [b for b in p.bullets if not any(w in b for w in watermarks)]
        if not bullets:
            bullets = p.bullets
        title = make_title(ocr_lines, bullets, p.page)
        cleaned.append(
            ScenePage(
                page=p.page,
                t_start=p.t_start,
                t_end=p.t_end,
                title=title,
                summary=make_summary(bullets, " / ".join(ocr_lines)),
                bullets=bullets,
                ocr_text=" / ".join(ocr_lines),
                image_path=p.image_path,
                kind=p.kind,
            )
        )
    return cleaned
