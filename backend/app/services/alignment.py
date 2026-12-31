"""Text/media alignment — 时间重叠 + 文本相似综合打分（结项式 7–10）。"""

from __future__ import annotations

import difflib

from app.schemas.transcript import OcrPageResult, TranscriptSegment

# α：时间重叠权重；(1-α)：文本相似权重。可消融对比均匀切页基线。
DEFAULT_ALPHA = 0.55


def time_overlap_jaccard(seg_start: float, seg_end: float, page_start: float, page_end: float) -> float:
    """式(7)：区间 Jaccard 重叠度。"""
    if seg_end <= seg_start or page_end <= page_start:
        return 0.0
    inter = max(0.0, min(seg_end, page_end) - max(seg_start, page_start))
    union = max(seg_end, page_end) - min(seg_start, page_start)
    if union <= 0:
        return 0.0
    return inter / union


def normalized_text_similarity(a: str, b: str) -> float:
    """式(10) 的实用近似：SequenceMatcher ratio（归一化编辑相似）。"""
    a = (a or "").strip()
    b = (b or "").strip()
    if not a or not b:
        return 0.0
    return difflib.SequenceMatcher(None, a, b).ratio()


def page_text(page: OcrPageResult) -> str:
    return " ".join(b.text for b in page.blocks if b.text).strip()


def estimate_page_windows(pages: list[OcrPageResult], total_duration: float) -> list[tuple[float, float]]:
    """无显式页时间戳时，按页序均匀划分时间窗，供 overlap 使用。"""
    n = len(pages)
    if n == 0 or total_duration <= 0:
        return []
    width = total_duration / n
    return [(i * width, (i + 1) * width) for i in range(n)]


def alignment_score(
    seg: TranscriptSegment,
    page: OcrPageResult,
    page_start: float,
    page_end: float,
    *,
    alpha: float = DEFAULT_ALPHA,
) -> float:
    """式(8)：α·overlap + (1-α)·nsim。"""
    ov = time_overlap_jaccard(seg.start, seg.end, page_start, page_end)
    sim = normalized_text_similarity(seg.text, page_text(page))
    return alpha * ov + (1.0 - alpha) * sim


def align_segments_proportional(
    segments: list[TranscriptSegment],
    pages: list[OcrPageResult],
) -> list[dict]:
    """基线：均匀时间比例切页（调研对比用）。"""
    if not segments or not pages:
        return []

    total_duration = max(s.end for s in segments)
    page_count = len(pages)
    aligned: list[dict] = []

    for seg in segments:
        if total_duration <= 0:
            page_no = 1
        else:
            ratio = seg.start / total_duration
            page_no = min(page_count, max(1, int(ratio * page_count) + 1))
        page = pages[page_no - 1]
        aligned.append(
            {
                "page": page_no,
                "start": seg.start,
                "end": seg.end,
                "text": seg.text,
                "slide_text": page_text(page),
                "method": "proportional",
                "score": None,
            }
        )
    return aligned


def align_segments_to_pages(
    segments: list[TranscriptSegment],
    pages: list[OcrPageResult],
    *,
    alpha: float = DEFAULT_ALPHA,
) -> list[dict]:
    """式(9)：为每个字幕片段选择综合打分最高的页。"""
    if not segments or not pages:
        return []

    total_duration = max(s.end for s in segments)
    windows = estimate_page_windows(pages, total_duration)
    aligned: list[dict] = []

    for seg in segments:
        best_idx = 0
        best_score = -1.0
        for i, page in enumerate(pages):
            p0, p1 = windows[i]
            score = alignment_score(seg, page, p0, p1, alpha=alpha)
            if score > best_score:
                best_score = score
                best_idx = i
        page = pages[best_idx]
        aligned.append(
            {
                "page": page.page if page.page else best_idx + 1,
                "start": seg.start,
                "end": seg.end,
                "text": seg.text,
                "slide_text": page_text(page),
                "method": "overlap_text",
                "score": round(best_score, 4),
            }
        )
    return aligned


async def align_transcript_to_slides(course_id: str) -> dict:
    # Full pipeline loads transcript + OCR from storage/DB once C and D deliver.
    return {
        "course_id": course_id,
        "status": "pending",
        "aligned": [],
        "message": "Waiting for C transcription JSON and OCR results.",
    }
