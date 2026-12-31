"""CMTEI / AEFW：相对 baseline 的消融与证据链。"""

from __future__ import annotations

import asyncio

from app.schemas.timeline import TimelineCue, TimelineResponse, TimelineSlide
from app.services import aefw, agent, cmtei_index


def _demo_timeline(course_id: str = "cmtei-demo") -> TimelineResponse:
    return TimelineResponse(
        course_id=course_id,
        status="ok",
        duration_sec=50,
        cues=[
            TimelineCue(t_start=0, t_end=8, text="欢迎学习本课程，今天介绍核心概念。"),
            TimelineCue(t_start=8, t_end=20, text="第一要点：理解问题定义与边界。"),
            TimelineCue(t_start=20, t_end=35, text="第二要点：用数据验证假设。"),
            TimelineCue(t_start=35, t_end=50, text="这里演示如何更新参数。"),
        ],
        slides=[
            TimelineSlide(page=1, t_start=0, title="封面"),
            TimelineSlide(page=2, t_start=8, title="要点一：问题定义"),
            TimelineSlide(page=3, t_start=20, title="要点二：数据验证"),
            TimelineSlide(page=4, t_start=35, title="梯度下降示意"),
        ],
    )


def setup_function() -> None:
    agent.clear_for_tests()


def test_build_index_has_cross_modal_edges():
    idx = cmtei_index.build_from_timeline(_demo_timeline())
    assert any(n.modality == "asr" for n in idx.all_nodes())
    assert any(n.modality == "ocr" for n in idx.all_nodes())
    assert any(n.modality == "fused" for n in idx.all_nodes())
    asr = next(n for n in idx.all_nodes() if n.modality == "asr" and "数据验证" in n.text)
    assert asr.links, "ASR 节点应连到 OCR 页"


def test_cmtei_beats_baseline_on_slide_title_query():
    """问『梯度下降』：slide 标题有、部分 ASR 无完整词 → CMTEI 应命中 OCR/fused。"""
    tl = _demo_timeline("ablate-1")
    agent.index_from_timeline(tl)

    # baseline：纯 ASR 文本块（不含页标题）时可能脱靶
    asr_only = [c.text for c in tl.cues]
    base_hits = cmtei_index.baseline_substring_search(asr_only, "梯度下降在哪一页", top_k=3)
    assert not any("梯度" in h for h in base_hits)

    cmtei_hits = cmtei_index.search("ablate-1", "梯度下降在哪一页", top_k=3)
    assert cmtei_hits
    assert any(
        (h.node.page == 4) or ("梯度下降" in h.node.text)
        for h in cmtei_hits
    )


def test_aefw_updates_weights():
    aefw.clear_for_tests()
    before = aefw.get_weights("c-aefw")
    after = aefw.update_from_feedback(
        "c-aefw",
        lex_signal=0.1,
        temp_signal=0.9,
        xmodal_signal=0.2,
        lr=0.2,
    )
    assert after.temp > before.temp


def test_ask_returns_evidence_via_agent():
    agent.index_from_timeline(_demo_timeline("ask-ev"))
    answer, sources, evidence, meta = asyncio.run(
        agent.answer_question("ask-ev", "封面讲了什么", method="cmtei")
    )
    assert "CMTEI" in answer
    assert evidence
    assert evidence[0].chain
    assert meta["retrieval"] == "cmtei"
    assert "lex" in meta["fusion_weights"]
    assert sources


def test_ask_api_evidence_field(client):
    course_id = "api-cmtei"
    r = client.post(f"/api/v1/courses/{course_id}/timeline/from-fixture")
    assert r.status_code == 200, r.text
    resp = client.post(
        f"/api/v1/courses/{course_id}/ask",
        json={"question": "梯度下降", "method": "cmtei"},
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["retrieval"] in ("cmtei", "baseline_fallback")
    assert "fusion_weights" in body
    if body["retrieval"] == "cmtei":
        assert body["evidence"]
        assert body["evidence"][0]["node_id"]
        assert "chain" in body["evidence"][0]
