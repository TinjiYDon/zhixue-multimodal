"""judge_fair —— 带长度约束的答案判分口径（对 `eval/ceqa/metrics.py` 的补充，不改动原实现）。

## 为什么需要它

`metrics.answer_match(pred, gold)` 的判定是：

    normalized_match(pred, gold)  or  char_f1(pred, gold) >= 0.6
    normalized_match: normalized_text(gold) in normalized_text(pred)

只要 gold 是 pred 的**子串**就算对，**对 pred 的长度没有任何约束**。
于是"把 160 字证据原文整段倒出来"这种答案，只要恰好包含 3 字的 gold，
就会被判为正确。实测（v0.6 test，b5_prf）：旧口径下答案匹配率 8.9%，
而在本模块的 `answer_match_capped` 下为 **0.0%** —— 那些"命中"全部来自长度倾倒。

这不是说旧口径错了就没用：它是历史数字的口径，必须保留可比性。
但用它来比较"抽取式短答案"与"长文本倾倒"是不公平的，会把回归当成退步。

## 口径定义

    answer_match_capped = char_f1(pred, gold) >= 阈值
                          或 (gold in pred 且 len(pred) <= max(ratio*len(gold), len(gold)+slack))

默认 ratio=2.0、slack=8：允许预测比 gold 长一倍或长 8 字（覆盖"带量词/前缀"的合理表述），
但不允许靠堆长度换命中。

`task_correct_capped` 与 `metrics.task_correct` 同构，额外提供 `tq_allow_tiou`
开关：关掉后 TQ 不再用"证据时间命中"兜底，用于检验"时间题的正确率是否其实是检索指标"。
"""

from __future__ import annotations

from . import metrics

__all__ = [
    "answer_match_capped",
    "task_correct_capped",
    "JUDGE_MODES",
    "judge_answer",
    "judge_task",
]

JUDGE_MODES = ("repo", "capped")


def answer_match_capped(
    pred: str | None,
    gold: str | None,
    *,
    f1_threshold: float = 0.6,
    ratio: float = 2.0,
    slack: int = 8,
) -> bool:
    if metrics.char_f1(pred, gold) >= f1_threshold:
        return True
    p = metrics.normalized_text(pred)
    g = metrics.normalized_text(gold)
    if not p or not g:
        return False
    if g not in p:
        return False
    return len(p) <= max(ratio * len(g), len(g) + slack)


def task_correct_capped(
    *,
    answerable: bool,
    task_type: str,
    answer_match_value: bool,
    tiou_hit_value: bool,
    abstained: bool,
    tq_allow_tiou: bool = True,
) -> bool:
    if not answerable:
        return bool(abstained)
    if abstained:
        return False
    if str(task_type).upper() == "TQ":
        return bool(answer_match_value or (tq_allow_tiou and tiou_hit_value))
    return bool(answer_match_value)


def judge_answer(pred: str | None, gold: str | None, *, mode: str = "repo", **kw) -> bool:
    mode = str(mode).lower()
    if mode == "repo":
        return metrics.answer_match(pred, gold, f1_threshold=kw.get("f1_threshold", 0.6))
    if mode == "capped":
        return answer_match_capped(pred, gold, **kw)
    raise ValueError(f"未知判分口径: {mode!r}（可选 {JUDGE_MODES}）")


def judge_task(record: dict, *, mode: str = "repo", tq_allow_tiou: bool = True, **kw) -> bool:
    """对一条逐题记录按指定口径判定是否答对。"""
    tiou = metrics.best_tiou(record.get("pred_evidence"), record.get("gold_evidence")) >= 0.3
    am = judge_answer(record.get("pred_answer"), record.get("gold_answer"), mode=mode, **kw)
    if str(mode).lower() == "repo":
        return metrics.task_correct(
            answerable=bool(record.get("answerable", True)),
            task_type=record.get("task_type") or "",
            answer_match_value=am,
            tiou_hit_value=tiou,
            abstained=bool(record.get("abstained")),
        )
    return task_correct_capped(
        answerable=bool(record.get("answerable", True)),
        task_type=record.get("task_type") or "",
        answer_match_value=am,
        tiou_hit_value=tiou,
        abstained=bool(record.get("abstained")),
        tq_allow_tiou=tq_allow_tiou,
    )
