"""AEFW — Adaptive Evidence Fusion Weights（自适应证据融合权重）.

轻量可调 / 可学习融合参数 λ=(lex, temp, xmodal)，不是端到端大模型。
可用假想点击/命中反馈做在线更新，供消融：固定 λ vs AEFW。
"""

from __future__ import annotations

from dataclasses import dataclass, asdict


@dataclass
class FusionWeights:
    """检索融合权重，须非负；检索前会归一化。"""

    lex: float = 0.50
    temp: float = 0.20
    xmodal: float = 0.30

    def normalized(self) -> FusionWeights:
        s = self.lex + self.temp + self.xmodal
        if s <= 0:
            return FusionWeights()
        return FusionWeights(self.lex / s, self.temp / s, self.xmodal / s)

    def as_dict(self) -> dict[str, float]:
        n = self.normalized()
        return asdict(n)


# 每课程独立权重；未设置则用默认
_weights: dict[str, FusionWeights] = {}
_DEFAULT = FusionWeights()


def clear_for_tests() -> None:
    _weights.clear()


def get_weights(course_id: str) -> FusionWeights:
    return _weights.get(course_id, _DEFAULT).normalized()


def set_weights(course_id: str, weights: FusionWeights) -> FusionWeights:
    w = weights.normalized()
    _weights[course_id] = w
    return w


def update_from_feedback(
    course_id: str,
    *,
    lex_signal: float,
    temp_signal: float,
    xmodal_signal: float,
    lr: float = 0.15,
) -> FusionWeights:
    """根据一次正反馈的特征强度，向该方向微调 λ（在线梯度风格的启发式更新）。"""
    cur = get_weights(course_id)
    # 信号裁剪到 [0,1]
    lx = max(0.0, min(1.0, lex_signal))
    tp = max(0.0, min(1.0, temp_signal))
    xm = max(0.0, min(1.0, xmodal_signal))
    updated = FusionWeights(
        lex=max(0.05, cur.lex + lr * lx),
        temp=max(0.05, cur.temp + lr * tp),
        xmodal=max(0.05, cur.xmodal + lr * xm),
    )
    return set_weights(course_id, updated)
