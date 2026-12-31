"""证据冲突检测：数字 / 正负号 / 否定 / 术语 / 简繁混排 / 空证据。"""

from __future__ import annotations

import pytest

from app.schemas.ask import EvidenceItem
from app.services import conflict

KINDS = {"数字", "正负号", "否定", "术语"}


def _ev(
    modality: str,
    text: str,
    t_start: float,
    t_end: float,
    *,
    page: int | None = None,
    index: int = 0,
) -> EvidenceItem:
    return EvidenceItem(
        node_id=f"{modality}-{index}",
        modality=modality,
        t_start=t_start,
        t_end=t_end,
        page=page,
        text=text,
    )


def _kinds(items: list[dict]) -> set[str]:
    return {c["kind"] for c in items}


# ---------------------------------------------------------------------------
# 四类冲突
# ---------------------------------------------------------------------------
def test_numeric_conflict_score():
    evidence = [
        _ev("asr", "SCORE 18 分的同学需要注意。", 0, 8),
        _ev("ocr", "评分标准 SCORE 16 分", 0, 8, page=1),
    ]
    items = conflict.detect_conflicts(evidence)
    assert len(items) == 1
    item = items[0]
    assert item["kind"] == "数字"
    assert item["page"] == 1
    assert item["t_start"] == 0 and item["t_end"] == 8
    assert "18" in item["hint"] and "16" in item["hint"]
    assert 0.0 < item["severity"] <= 1.0
    assert item["asr_text"] and item["ocr_text"]


def test_numeric_conflict_year():
    evidence = [
        _ev("asr", "这个算法 2019 年提出", 10, 20),
        _ev("ocr", "算法提出：2018 年", 10, 20, page=2),
    ]
    items = conflict.detect_conflicts(evidence)
    assert "数字" in _kinds(items)
    assert any("2019" in c["hint"] and "2018" in c["hint"] for c in items)


def test_sign_conflict_up_vs_down():
    evidence = [
        _ev("asr", "接下来梯度下降如何更新参数", 20, 35),
        _ev("ocr", "梯度上升示意", 20, 35, page=3),
    ]
    items = conflict.detect_conflicts(evidence)
    assert _kinds(items) == {"正负号"}
    assert "下降" in items[0]["hint"] and "上升" in items[0]["hint"]


def test_sign_conflict_positive_negative_correlation():
    evidence = [
        _ev("asr", "两者是正相关关系", 5, 10),
        _ev("ocr", "结论：负相关", 5, 10, page=1),
    ]
    items = conflict.detect_conflicts(evidence)
    assert "正负号" in _kinds(items)


def test_negation_conflict():
    evidence = [
        _ev("asr", "这个方法可以更新参数。", 0, 6),
        _ev("ocr", "这个方法不能更新参数", 0, 6, page=1),
    ]
    items = conflict.detect_conflicts(evidence)
    assert _kinds(items) == {"否定"}
    hint = items[0]["hint"]
    assert "肯定" in hint and "不能" in hint


def test_term_conflict_high_similarity_diff_token():
    evidence = [
        _ev("asr", "使用批量梯度下降法", 15, 25),
        _ev("ocr", "使用随机梯度下降法", 15, 25, page=2),
    ]
    items = conflict.detect_conflicts(evidence)
    assert _kinds(items) == {"术语"}
    hint = items[0]["hint"]
    assert "批量" in hint and "随机" in hint


# ---------------------------------------------------------------------------
# 简繁混排 / 页码 / 融合节点
# ---------------------------------------------------------------------------
def test_traditional_simplified_mixed_is_detected():
    # ASR 转写常为繁体，OCR 课件为简体：先归一化再比数字
    evidence = [
        _ev("asr", "轉寫：SCORE 18 分，請注意", 0, 8),
        _ev("ocr", "转写：SCORE 16 分，请注意", 0, 8, page=1),
    ]
    items = conflict.detect_conflicts(evidence)
    assert "数字" in _kinds(items)
    assert "18" in items[0]["hint"] and "16" in items[0]["hint"]


def test_traditional_simplified_identical_text_is_not_conflict():
    evidence = [
        _ev("asr", "轉寫：數據驗證的步驟", 0, 8),
        _ev("ocr", "转写：数据验证的步骤", 0, 8, page=1),
    ]
    assert conflict.detect_conflicts(evidence) == []


def test_page_reference_mismatch():
    evidence = [
        _ev("asr", "我们翻到第 2 页看评分标准", 10, 20),
        _ev("ocr", "第3页 评分标准", 10, 20, page=3),
    ]
    items = conflict.detect_conflicts(evidence)
    assert "数字" in _kinds(items)
    assert any("第2页" in c["hint"] and "第3页" in c["hint"] for c in items)


def test_consistent_pair_has_no_conflict():
    evidence = [
        _ev("asr", "第二要点：用数据验证假设。", 20, 35),
        _ev("ocr", "要点二：数据验证", 20, 35, page=3),
    ]
    assert conflict.detect_conflicts(evidence) == []


def test_non_overlapping_modalities_not_compared():
    evidence = [
        _ev("asr", "SCORE 18 分", 0, 8),
        _ev("ocr", "评分标准 SCORE 16 分", 30, 40, page=4),
    ]
    assert conflict.detect_conflicts(evidence) == []


def test_fused_evidence_fallback():
    # 没有独立 asr/ocr 节点时，退回 fused（两侧文本以 ‖ 分隔）
    evidence = [
        _ev("fused", "SCORE 18 分 ‖ 第1页·评分标准 SCORE 16 分", 0, 8, page=1),
    ]
    items = conflict.detect_conflicts(evidence)
    assert "数字" in _kinds(items)


# ---------------------------------------------------------------------------
# 空 / 异常输入 与 输出契约
# ---------------------------------------------------------------------------
def test_empty_evidence():
    assert conflict.detect_conflicts([]) == []
    assert conflict.detect_conflicts(None) == []


def test_conflict_dict_contract_and_sorting():
    evidence = [
        _ev("asr", "SCORE 18 分", 0, 8),
        _ev("ocr", "评分标准 SCORE 16 分", 0, 8, page=1),
        _ev("asr", "梯度下降", 20, 35),
        _ev("ocr", "梯度上升示意", 20, 35, page=3),
    ]
    items = conflict.detect_conflicts(evidence)
    assert len(items) >= 2
    for item in items:
        assert set(item) == {
            "t_start",
            "t_end",
            "page",
            "asr_text",
            "ocr_text",
            "kind",
            "severity",
            "hint",
        }
        assert item["kind"] in KINDS
        assert 0.0 <= item["severity"] <= 1.0
        assert isinstance(item["hint"], str) and item["hint"]
    severities = [c["severity"] for c in items]
    assert severities == sorted(severities, reverse=True)


def test_conflicts_summary():
    assert conflict.conflicts_summary([]) == ""
    evidence = [
        _ev("asr", "SCORE 18 分", 0, 8),
        _ev("ocr", "评分标准 SCORE 16 分", 0, 8, page=1),
    ]
    summary = conflict.conflicts_summary(conflict.detect_conflicts(evidence))
    assert "18" in summary and "16" in summary


def test_normalize_text_maps_traditional():
    assert conflict.normalize_text("轉寫：數據驗證") == "转写:数据验证"
    assert conflict.to_simplified("點擊頁面") == "点击页面"
