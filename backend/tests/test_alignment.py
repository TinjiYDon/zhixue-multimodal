"""对齐算法：综合打分应优于「文不对题」的均匀切页。"""

from app.schemas.transcript import OcrBlock, OcrPageResult, TranscriptSegment
from app.services.alignment import (
    align_segments_proportional,
    align_segments_to_pages,
    normalized_text_similarity,
    time_overlap_jaccard,
)


def _pages() -> list[OcrPageResult]:
    return [
        OcrPageResult(page=1, blocks=[OcrBlock(text="绪论与课程安排")]),
        OcrPageResult(page=2, blocks=[OcrBlock(text="反向传播算法推导")]),
        OcrPageResult(page=3, blocks=[OcrBlock(text="实验小结与作业")]),
    ]


def test_jaccard_and_text_sim_basics():
    assert time_overlap_jaccard(0, 10, 5, 15) == 5 / 15
    assert normalized_text_similarity("反向传播", "反向传播算法") > 0.5
    assert normalized_text_similarity("绪论", "实验小结") < 0.5


def test_overlap_text_prefers_matching_slide():
    pages = _pages()
    # 全程 90s、片段在前 10%：比例基线必落第 1 页；文本含「反向传播」→ 综合打分应落到第 2 页
    segments = [
        TranscriptSegment(text="下面推导反向传播算法", start=2.0, end=8.0),
        TranscriptSegment(text="本节课结束布置作业", start=80.0, end=90.0),
    ]
    # 用第二段拉长 total_duration，保证第一段落在早期时间窗
    fused = align_segments_to_pages(segments, pages)
    baseline = align_segments_proportional(segments, pages)

    assert fused[0]["method"] == "overlap_text"
    assert fused[0]["page"] == 2
    assert fused[0]["score"] is not None
    assert baseline[0]["page"] == 1
    assert fused[0]["page"] != baseline[0]["page"]


def test_empty_inputs():
    assert align_segments_to_pages([], _pages()) == []
    assert align_segments_to_pages(
        [TranscriptSegment(text="x", start=0, end=1)],
        [],
    ) == []
