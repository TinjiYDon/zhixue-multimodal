"""CEQA 脚手架单元测试（无网络、无 API Key）。

运行：
    backend\\.venv\\Scripts\\python.exe -m pytest eval/tests -q
"""

from __future__ import annotations

import math
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
for p in (str(REPO_ROOT), str(REPO_ROOT / "backend")):
    if p not in sys.path:
        sys.path.insert(0, p)

from eval.ceqa import dataset, metrics, stats  # noqa: E402

FIXTURE = REPO_ROOT / "eval" / "tests" / "fixture_mini.jsonl"


def test_normalization_traditional_and_punctuation():
    assert metrics.normalized_text("我們看的第一個任務。") == metrics.normalized_text("我们看的第一个任务")
    assert metrics.normalized_text("SCORE:18") == "score18"
    assert metrics.normalized_text("显著提升") == metrics.normalized_text("顯著提升")


def test_answer_match_variants():
    assert metrics.answer_match("（CMTEI）在 16–20s 相关内容：對它來說目標就是吃更多的豆子", "吃更多的豆子")
    assert metrics.answer_match("变成超级的状态", "變成超級的狀態")
    assert not metrics.answer_match("完全无关的句子", "吃更多的豆子")
    assert not metrics.answer_match("", "吃更多的豆子")


def test_char_f1_bounds():
    assert metrics.char_f1("豆子", "豆子") == pytest.approx(1.0)
    assert metrics.char_f1("豆子", "") == 0.0
    assert 0.0 < metrics.char_f1("吃豆子", "吃更多的豆子") < 1.0


def test_interval_iou_and_hit():
    a = {"t_start": 8.0, "t_end": 12.0}
    b = {"t_start": 10.0, "t_end": 14.0}
    assert metrics.interval_iou(a, b) == pytest.approx(2.0 / 6.0)
    assert metrics.interval_iou(a, a) == 1.0
    assert metrics.tiou_hit([{"t_start": 10.5, "t_end": 12.5}], [a], threshold=0.3)
    assert not metrics.tiou_hit([{"t_start": 11.0, "t_end": 12.5}], [a], threshold=0.3)
    assert not metrics.tiou_hit([{"t_start": 30.0, "t_end": 35.0}], [a], threshold=0.3)


def test_page_acc():
    gold = [{"t_start": 1.75, "t_end": 13.75, "page": 1}]
    assert metrics.page_acc_at1([{"t_start": 2.0, "t_end": 3.0, "page": 1}], gold) is True
    assert metrics.page_acc_at1([{"t_start": 2.0, "t_end": 3.0, "page": 2}], gold) is False
    assert metrics.page_acc_at1([], gold) is False
    assert metrics.page_acc_at1([], [{"t_start": 0.0, "t_end": 1.0}]) is None


def test_ecr_citp():
    gold = [{"t_start": 23.0, "t_end": 26.0}, {"t_start": 26.0, "t_end": 29.0}]
    pred = [{"t_start": 23.0, "t_end": 26.0, "page": None}, {"t_start": 0.0, "t_end": 1.0, "page": None}]
    assert metrics.ecr(pred, gold) == pytest.approx(0.5)
    assert metrics.citp(pred, gold) == pytest.approx(0.5)
    assert metrics.ecr([], gold) == 0.0
    assert metrics.citp([], gold) == 0.0
    assert metrics.ecr(pred, []) is None


def test_abstention_metrics():
    records = [
        {"answerable": False, "abstained": True},
        {"answerable": False, "abstained": False},
        {"answerable": True, "abstained": True},
        {"answerable": True, "abstained": False},
    ]
    m = metrics.abstention_metrics(records)
    assert m["uq_abstain_rate"] == pytest.approx(0.5)
    assert m["false_abstain_rate"] == pytest.approx(0.5)
    assert m["abst_f1"] == pytest.approx(0.5)


def test_ece_perfect_calibration_small():
    # 同一置信度 0.5、一半正确 → 单箱 |0.5-0.5|=0
    records = [{"answerable": True, "abstained": False, "confidence": 0.5, "correct": i % 2 == 0} for i in range(10)]
    assert metrics.ece(records)["ece"] == pytest.approx(0.0)


def test_mcnemar_exact_known_values():
    assert stats.mcnemar_exact(0, 0) is None
    assert stats.mcnemar_exact(10, 0) == pytest.approx(2 * 0.5**10)
    assert stats.mcnemar_exact(5, 5) == pytest.approx(1.0)
    assert stats.mcnemar_exact(8, 2) == pytest.approx(min(1.0, 2 * sum(math.comb(10, i) * 0.5**10 for i in range(3))))


def test_bootstrap_ci_and_holm():
    ci = stats.bootstrap_ci([1.0] * 20, seed=42)
    assert ci["ci_low"] == 1.0 and ci["ci_high"] == 1.0
    diff = stats.paired_bootstrap_diff([1, 1, 0, 0], [0, 1, 0, 0], seed=42)
    assert diff["n_pairs"] == 4
    holm = stats.holm_bonferroni({"a": 0.01, "b": 0.04, "c": None})
    # m=2：a 校正后 0.02，b 校正后 0.04（且单调不减）
    assert holm["a"]["p_adj"] == pytest.approx(0.02)
    assert holm["b"]["p_adj"] == pytest.approx(0.04)
    assert holm["b"]["reject"] is True
    assert holm["c"]["p_adj"] is None


def test_dataset_fixture_loads_and_filters():
    items, warnings = dataset.load_items(FIXTURE)
    assert len(items) == 6
    assert {it.task_type for it in items} == {"FQ", "TQ", "CMQ", "MQ", "UQ"}
    assert sum(1 for it in items if it.task_type == "UQ") == 1
    assert sum(1 for it in items if it.answerable) == 5
    test_items = dataset.filter_items(items, split="test")
    assert len(test_items) == 3
    assert dataset.filter_items(items, task_types=["FQ"]).__len__() == 2
    # 6 题都标注 verified=false，应产生 6 条“草案数据”警告
    assert len(warnings) == 6
    assert all("verified=false" in w for w in warnings)


def test_dataset_rejects_uq_with_evidence(tmp_path):
    bad = tmp_path / "bad.jsonl"
    bad.write_text(
        '{"id":"x1","clip":"c","task_type":"UQ","question":"q","answer":"a","evidence":[{"t_start":1,"t_end":2}],"answerable":false,"split":"dev"}\n',
        encoding="utf-8",
    )
    with pytest.raises(dataset.DatasetValidationError):
        dataset.load_items(bad)


def test_score_item_task_rules():
    base = {
        "pred_answer": "在 8–12s 讲到小黄人",
        "gold_answer": "8–12秒",
        "pred_evidence": [{"t_start": 8.0, "t_end": 12.0}],
        "gold_evidence": [{"t_start": 8.0, "t_end": 12.0}],
        "answerable": True,
        "task_type": "TQ",
        "abstained": False,
    }
    scored = metrics.score_item(base)
    assert scored["tiou_hit03"] is True
    assert scored["correct"] is True
    uq = {
        "pred_answer": "无法确定：课程片段中未提及。",
        "gold_answer": "课程未讲授",
        "pred_evidence": [],
        "gold_evidence": [],
        "answerable": False,
        "task_type": "UQ",
        "abstained": True,
    }
    assert metrics.score_item(uq)["correct"] is True
    uq["abstained"] = False
    assert metrics.score_item(uq)["correct"] is False


def test_abstain_on_answerable_is_wrong_even_if_text_quotes_gold():
    rec = {
        "pred_answer": "证据不足：最接近的是 对于他来说目标就是吃更多的豆子（16–20s · 第2页）",
        "gold_answer": "吃更多的豆子",
        "pred_evidence": [{"t_start": 15.88, "t_end": 19.52, "page": 2}],
        "gold_evidence": [{"t_start": 16.0, "t_end": 20.0}],
        "answerable": True,
        "task_type": "FQ",
        "abstained": True,
    }
    scored = metrics.score_item(rec, answer_match_value=True)
    assert scored["answer_match"] is False
    assert scored["char_f1"] == 0.0
    assert scored["ecr"] == 0.0
    assert scored["citp"] == 0.0
    assert scored["correct"] is False
