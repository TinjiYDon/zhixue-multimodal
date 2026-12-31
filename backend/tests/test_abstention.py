"""ECG 校准拒答：证据充分性、温度缩放、阈值拟合、拒答原因与 /ask 端到端。"""

from __future__ import annotations

import asyncio
import math
from types import SimpleNamespace

import pytest

from app.services import abstention, agent, timeline_store


def _hit(score: float, lex: float, xmodal: float = 0.5) -> SimpleNamespace:
    """最小 CMTEI 命中替身（只含式18需要的三个通道）。"""
    return SimpleNamespace(score=score, lex=lex, xmodal=xmodal)


# ---------------------------------------------------------------------------
# 式(18) 证据充分性
# ---------------------------------------------------------------------------
def test_sufficiency_bounded_and_ordered():
    high = abstention.sufficiency([_hit(0.95, 0.9, 0.8), _hit(0.9, 0.8, 0.7)])
    low = abstention.sufficiency([_hit(0.3, 0.05, 0.8), _hit(0.28, 0.02, 0.7)])
    assert 0.0 <= low < high <= 1.0
    assert abstention.sufficiency([]) == 0.0
    assert abstention.sufficiency(None) == 0.0


def test_sufficiency_penalizes_extra_claims():
    hits = [
        _hit(0.9, 0.8, 0.7),
        _hit(0.85, 0.7, 0.6),
        _hit(0.6, 0.4, 0.5),
        _hit(0.35, 0.05, 0.5),
        _hit(0.3, 0.02, 0.4),
    ]
    # 断言越多（m 越大）要求更多证据条数覆盖 → 同命中下充分性不升
    assert abstention.sufficiency(hits, 1) >= abstention.sufficiency(hits, 3)


def test_estimate_claims():
    assert abstention.estimate_claims("第二要点：用数据验证假设。") == 1
    assert abstention.estimate_claims("第一点。第二点更长一些。") == 2
    assert abstention.estimate_claims("") == 1


# ---------------------------------------------------------------------------
# 式(19) 温度缩放
# ---------------------------------------------------------------------------
def test_calibration_monotone_and_bounded():
    values = [0.01, 0.1, 0.3, 0.5, 0.7, 0.9, 0.99]
    out = [abstention.calibrate(v) for v in values]
    assert all(0.0 < p < 1.0 for p in out)
    assert out == sorted(out)
    for temperature in (0.5, 1.0, 2.0, 5.0):
        seq = [abstention.calibrate(v, temperature) for v in values]
        assert seq == sorted(seq), "温度缩放必须保持单调"
    # 无参数（T=1）时近似恒等：不改变默认排序/阈值语义
    assert abstention.calibrate(0.8) == pytest.approx(0.8, abs=1e-9)


def test_temperature_fit_reduces_nll_on_overconfident_samples():
    # 原始置信度 0.9，但只有 60% 正确 → 过自信，应学到 T > 1
    samples = [(0.9, 1)] * 6 + [(0.9, 0)] * 4
    temperature = abstention.fit_temperature(samples)
    assert temperature > 1.0
    assert abstention.nll(samples, temperature) < abstention.nll(samples, 1.0)


def test_calibrator_fit_learns_temperature_and_thresholds():
    samples = (
        [(0.95, 0.95, 1)] * 4
        + [(0.95, 0.95, 0)] * 2
        + [(0.2, 0.2, 0)] * 4
    )
    cal = abstention.Calibrator.fit(samples, target_abstain_rate=0.4, max_false_abstain=0.2)
    assert cal.temperature > 0
    assert 0.0 <= cal.tau_sufficiency <= 1.0
    assert 0.0 <= cal.tau_confidence <= 1.0
    # 校准后仍需单调
    assert cal.calibrate(0.2) < cal.calibrate(0.8)


def test_calibrator_fit_from_confidence_only_samples():
    """仅 (confidence, correct) 样本：学温度 T 与 τ2（τ1 保持缺省）。"""
    samples = [(0.9, 1)] * 3 + [(0.9, 0)] * 3 + [(0.2, 0)] * 3 + [(0.2, 1)]
    cal = abstention.Calibrator.fit(
        samples, target_abstain_rate=0.4, max_false_abstain=0.3
    )
    assert cal.temperature > 1.0  # 原始置信度过自信 → 温度放大
    assert cal.tau_sufficiency == abstention.DEFAULT_TAU_SUFFICIENCY
    # 低置信 → 拒答；高置信 → 放行
    assert cal.should_abstain(1.0, cal.calibrate(0.9), n_evidence=1)[0] is False
    assert cal.should_abstain(1.0, cal.calibrate(0.2), n_evidence=1)[0] is True


# ---------------------------------------------------------------------------
# 式(20) 阈值拟合与拒答原因
# ---------------------------------------------------------------------------
def test_fit_thresholds_hits_target_abstain_rate():
    samples = (
        [(0.9, 0.9, 1)] * 3
        + [(0.9, 0.9, 0)] * 3
        + [(0.2, 0.2, 0)] * 3
        + [(0.2, 0.2, 1)] * 1
    )
    tau1, tau2 = abstention.fit_thresholds(
        samples, target_abstain_rate=0.4, max_false_abstain=0.3
    )
    decisions = [
        abstention.should_abstain(suff, conf, tau1, tau2)[0] for suff, conf, _ in samples
    ]
    rate = sum(decisions) / len(decisions)
    false_abstain = sum(
        1 for d, (_, _, correct) in zip(decisions, samples) if d and correct == 1
    ) / sum(1 for _, _, c in samples if c == 1)
    assert rate == pytest.approx(0.4, abs=0.05)
    assert false_abstain <= 0.3 + 1e-9
    # 低充分性/低置信样本被拒、高置信正确样本被放行
    assert decisions[0] is False
    assert decisions[-1] is True


def test_fit_thresholds_without_target_avoids_false_abstain():
    samples = [(0.9, 0.9, 1)] * 6 + [(0.1, 0.1, 0)] * 4
    tau1, tau2 = abstention.fit_thresholds(
        samples, max_false_abstain=0.0
    )
    decisions = [
        abstention.should_abstain(suff, conf, tau1, tau2)[0] for suff, conf, _ in samples
    ]
    assert sum(decisions[:6]) == 0  # 正确的绝不误拒
    assert sum(decisions[6:]) == 4  # 低证据的全部拒答
    assert tau2 > 0.5


def test_should_abstain_three_reasons_and_ok():
    # no_evidence：没有任何证据 / 充分性为 0
    assert abstention.should_abstain(0.0, 0.9, n_evidence=0) == (
        True,
        abstention.REASON_NO_EVIDENCE,
    )
    assert abstention.should_abstain(0.0, 0.9) == (True, abstention.REASON_NO_EVIDENCE)
    # insufficient_evidence：有证据但充分性低于 τ1
    assert abstention.should_abstain(0.2, 0.9) == (
        True,
        abstention.REASON_INSUFFICIENT,
    )
    # low_retrieval_confidence：充分性够，但校准置信度低于 τ2
    assert abstention.should_abstain(0.8, 0.2) == (
        True,
        abstention.REASON_LOW_CONFIDENCE,
    )
    # 放行
    assert abstention.should_abstain(0.8, 0.6) == (False, abstention.NO_ABSTAIN_REASON)


def test_empty_evidence_abstains_no_evidence():
    assert abstention.sufficiency([]) == 0.0
    ok, reason = abstention.should_abstain(
        abstention.sufficiency([]), 0.0, n_evidence=0
    )
    assert ok is True and reason == abstention.REASON_NO_EVIDENCE


# ---------------------------------------------------------------------------
# 参数持久化 & env 覆盖
# ---------------------------------------------------------------------------
def test_calibrator_save_load_roundtrip(tmp_path):
    cal = abstention.Calibrator(
        temperature=2.5, tau_sufficiency=0.5, tau_confidence=0.4
    )
    path = cal.save(tmp_path / "ecg_params.json")
    loaded = abstention.Calibrator.load(path)
    assert loaded.to_dict() == cal.to_dict()
    assert abstention.Calibrator.from_json(cal.to_json()).to_dict() == cal.to_dict()


def test_env_threshold_override(monkeypatch):
    monkeypatch.setenv("ZHIXUE_TAU_SUFFICIENCY", "0.7")
    monkeypatch.setenv("ZHIXUE_TAU_CONFIDENCE", "0.5")
    assert abstention.default_taus() == (0.7, 0.5)
    cal = abstention.Calibrator.from_env()
    assert cal.tau_sufficiency == 0.7
    assert cal.tau_confidence == 0.5
    ok, reason = cal.should_abstain(0.6, 0.9)
    assert ok is True and reason == abstention.REASON_INSUFFICIENT


# ---------------------------------------------------------------------------
# ECG 端到端（现有 fixture timeline）
# ---------------------------------------------------------------------------
def _ingest_fixture(course_id: str) -> None:
    agent.clear_for_tests()
    asyncio.run(
        timeline_store.ingest_job_result_to_timeline(
            course_id, None, use_fixture_on_fail=True
        )
    )


def test_ecg_agent_answer_format_with_fixture():
    _ingest_fixture("ecg-e2e-answer")
    answer, sources, evidence, meta = asyncio.run(
        agent.answer_question("ecg-e2e-answer", "数据验证", answer_mode="ecg")
    )
    assert answer.startswith("结论：")
    assert "（时间 " in answer and "s" in answer
    assert "· 第" in answer and "页）" in answer
    assert "引用：" in answer
    assert sources and evidence
    assert meta["answer_mode"] == "ecg"
    assert meta["abstained"] is False
    assert meta["sufficiency"] >= abstention.DEFAULT_TAU_SUFFICIENCY
    assert meta["confidence"] >= abstention.DEFAULT_TAU_CONFIDENCE
    assert meta["conflicts"] == []


def test_ecg_agent_abstains_when_evidence_insufficient():
    _ingest_fixture("ecg-e2e-abstain")
    answer, _, evidence, meta = asyncio.run(
        agent.answer_question("ecg-e2e-abstain", "考试重点", answer_mode="ecg")
    )
    assert answer.startswith("证据不足：课程中未找到足够支撑，最接近的是")
    assert "s" in answer and "第" in answer  # 含最接近证据的时间戳/页号
    assert meta["answer_mode"] == "ecg"
    assert meta["abstained"] is True
    assert meta["reason"] == abstention.REASON_INSUFFICIENT
    assert meta["sufficiency"] < abstention.DEFAULT_TAU_SUFFICIENCY
    assert evidence


def test_legacy_mode_unchanged_by_default():
    _ingest_fixture("ecg-legacy")
    answer, sources, evidence, meta = asyncio.run(
        agent.answer_question("ecg-legacy", "数据验证")
    )
    assert answer.startswith("（CMTEI）")
    assert evidence and sources
    assert "abstained" not in meta
    assert "sufficiency" not in meta
    assert "answer_mode" not in meta


def test_ecg_env_switch(monkeypatch):
    _ingest_fixture("ecg-env")
    monkeypatch.setenv("ZHIXUE_ANSWER_MODE", "ecg")
    answer, _, _, meta = asyncio.run(agent.answer_question("ecg-env", "数据验证"))
    assert answer.startswith("结论：")
    assert meta["answer_mode"] == "ecg"


# ---------------------------------------------------------------------------
# /ask API：新增可选字段 & 旧客户端兼容
# ---------------------------------------------------------------------------
def test_ask_api_ecg_fields_and_legacy_compat(client):
    course_id = "api-ecg-fields"
    r = client.post(f"/api/v1/courses/{course_id}/timeline/from-fixture")
    assert r.status_code == 200, r.text

    legacy = client.post(
        f"/api/v1/courses/{course_id}/ask", json={"question": "数据验证"}
    )
    assert legacy.status_code == 200, legacy.text
    legacy_body = legacy.json()
    assert legacy_body["abstained"] is False
    assert legacy_body["confidence"] is None
    assert legacy_body["sufficiency"] is None
    assert legacy_body["conflicts"] == []
    assert "（CMTEI）" in legacy_body["answer"]

    ecg = client.post(
        f"/api/v1/courses/{course_id}/ask",
        json={"question": "数据验证", "answer_mode": "ecg"},
    )
    assert ecg.status_code == 200, ecg.text
    body = ecg.json()
    assert body["answer"].startswith("结论：")
    assert body["abstained"] is False
    assert body["confidence"] is not None and 0.0 <= body["confidence"] <= 1.0
    assert body["sufficiency"] is not None and 0.0 <= body["sufficiency"] <= 1.0
    assert body["conflicts"] == []

    abstain = client.post(
        f"/api/v1/courses/{course_id}/ask",
        json={"question": "考试重点", "answer_mode": "ecg"},
    )
    assert abstain.status_code == 200, abstain.text
    abstain_body = abstain.json()
    assert abstain_body["answer"].startswith("证据不足：")
    assert abstain_body["abstained"] is True
    assert abstain_body["sufficiency"] < abstention.DEFAULT_TAU_SUFFICIENCY
