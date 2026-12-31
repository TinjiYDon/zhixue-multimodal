"""ECG — Evidence-Calibrated Guard（证据充分性 + 置信度校准 + 校准拒答）.

对应结项报告 6.7 节与式(18)–(20)。ECG 是“默认关闭”的问答模式
（``answer_mode="ecg"`` 或环境变量 ``ZHIXUE_ANSWER_MODE=ecg`` 触发），
这里提供纯计算层，不依赖检索实现，便于单独测试与消融。

式(18) 证据充分性 sufficiency
    给定答案断言数 m 与 CMTEI 命中 h_i（按 score 降序，取前 K 条）：
        K     = min(|H|, m + 2)
        s*    = max_{i≤K} score_i                          # 最强单条证据的融合分
        r     = (1/K) Σ_{i≤K} (0.6·lex_i + 0.4·xmodal_i)   # 跨模态可核对程度
        cover = |{i≤K : lex_i ≥ 0.2}| / K                  # 词法支撑覆盖率
        S     = clip(0.45·s* + 0.35·r + 0.20·cover, 0, 1)
    空命中 → S = 0。

式(19) 温度缩放校准
    logit(c) = ln(c / (1 - c));  p = σ(logit(c_raw) / T)
    T 由 ``fit(samples)`` 在网格上最小化验证集 NLL 学得（温度缩放，不引 sklearn）。

式(20) 拒答决策
    D = 无证据 ∨ S < τ1 ∨ p < τ2
    原因枚举：no_evidence | insufficient_evidence | low_retrieval_confidence
    τ1/τ2 缺省 0.45/0.35，可用 env ``ZHIXUE_TAU_SUFFICIENCY`` /
    ``ZHIXUE_TAU_CONFIDENCE`` 覆盖；训练后可 save/load JSON。
"""

from __future__ import annotations

import json
import math
import os
import re
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Iterable, Sequence

DEFAULT_TAU_SUFFICIENCY = 0.45
DEFAULT_TAU_CONFIDENCE = 0.35
DEFAULT_TEMPERATURE = 1.0
DEFAULT_TOP_K = 5

# 拒答原因（式20）
REASON_NO_EVIDENCE = "no_evidence"
REASON_INSUFFICIENT = "insufficient_evidence"
REASON_LOW_CONFIDENCE = "low_retrieval_confidence"
NO_ABSTAIN_REASON = ""

_EPS = 1e-6


# ---------------------------------------------------------------------------
# 基础工具
# ---------------------------------------------------------------------------
def _clip01(x: float) -> float:
    try:
        v = float(x)
    except (TypeError, ValueError):
        return 0.0
    if math.isnan(v):
        return 0.0
    return 0.0 if v < 0.0 else (1.0 if v > 1.0 else v)


def _logit(p: float) -> float:
    p = min(1.0 - _EPS, max(_EPS, float(p)))
    return math.log(p / (1.0 - p))


def _sigmoid(z: float) -> float:
    if z >= 0:
        ez = math.exp(-z)
        return 1.0 / (1.0 + ez)
    ez = math.exp(z)
    return ez / (1.0 + ez)


def _hit_attr(hit: Any, name: str, default: float = 0.0) -> float:
    """兼容 CMTEI EvidenceHit 对象与 dict。"""
    if isinstance(hit, dict):
        value = hit.get(name, default)
    else:
        value = getattr(hit, name, default)
    try:
        return float(value) if value is not None else float(default)
    except (TypeError, ValueError):
        return float(default)


def _env_float(name: str, default: float) -> float:
    raw = os.environ.get(name)
    if raw is None or not str(raw).strip():
        return float(default)
    try:
        return float(str(raw).strip())
    except ValueError:
        return float(default)


# ---------------------------------------------------------------------------
# 式(18)：证据充分性
# ---------------------------------------------------------------------------
def sufficiency(
    hits: Sequence[Any] | None,
    n_claims: int = 1,
    *,
    top_k: int = DEFAULT_TOP_K,
) -> float:
    """式(18)：由 CMTEI 命中（含 score/lex/xmodal）估计证据充分性 ∈ [0,1]。

    hits 按 score 降序传入（cmtei_index.search 已排序），本函数只取前 K 条：
    K = min(|H|, n_claims + 2)，即答案断言越多，要求覆盖的证据条数越多。
    """
    items = [h for h in (hits or []) if h is not None][: max(1, int(top_k))]
    if not items:
        return 0.0

    m = max(1, int(n_claims))
    k = min(len(items), m + 2)
    top = items[:k]

    scores = [_clip01(_hit_attr(h, "score")) for h in top]
    s_star = max(scores) if scores else 0.0

    checkability = [
        _clip01(0.6 * _clip01(_hit_attr(h, "lex")) + 0.4 * _clip01(_hit_attr(h, "xmodal")))
        for h in top
    ]
    r = sum(checkability) / k
    coverage = sum(1 for h in top if _clip01(_hit_attr(h, "lex")) >= 0.2) / k

    return _clip01(0.45 * s_star + 0.35 * r + 0.20 * coverage)


def estimate_claims(text: str, *, max_claims: int = 4) -> int:
    """粗略估计一段答案文本包含的断言数（用于式18 的 m）。"""
    parts = [p for p in re.split(r"[。！？；;!?\n]+", text or "") if len(p.strip()) >= 2]
    return max(1, min(int(max_claims), len(parts)))


def raw_confidence(hits: Sequence[Any] | None, *, top_k: int = 3) -> float:
    """无参数启发式的“原始置信度” c_raw ∈ [0,1]，作为式(19) 校准的输入。

    取 Top-1 的融合分 / 词法 / 跨模态加权，并用 Top-2 的融合分做一致性微调。
    没有训练参数时（T=1）校准输出与 c_raw 数值一致，仍保持单调。
    """
    items = [h for h in (hits or []) if h is not None][: max(1, int(top_k))]
    if not items:
        return 0.0
    top = items[0]
    c = (
        0.70 * _clip01(_hit_attr(top, "score"))
        + 0.20 * _clip01(_hit_attr(top, "lex"))
        + 0.10 * _clip01(_hit_attr(top, "xmodal"))
    )
    if len(items) > 1:
        c = 0.85 * c + 0.15 * _clip01(_hit_attr(items[1], "score"))
    return _clip01(c)


# ---------------------------------------------------------------------------
# 式(19)：温度缩放
# ---------------------------------------------------------------------------
def calibrate(raw_conf: float, temperature: float = DEFAULT_TEMPERATURE) -> float:
    """式(19)：p = σ(logit(c_raw) / T)。T=1 时近似恒等且严格单调。"""
    t = max(1e-3, float(temperature))
    return _clip01(_sigmoid(_logit(raw_conf) / t))


def nll(samples: Iterable[tuple[float, int]], temperature: float = DEFAULT_TEMPERATURE) -> float:
    """验证集上的平均负对数似然（越小越好），用于选温度。"""
    raws = list(samples)
    if not raws:
        return 0.0
    total = 0.0
    for raw, correct in raws:
        p = min(1.0 - _EPS, max(_EPS, calibrate(raw, temperature)))
        y = 1.0 if int(correct) else 0.0
        total -= y * math.log(p) + (1.0 - y) * math.log(1.0 - p)
    return total / len(raws)


def _default_temperature_grid() -> list[float]:
    grid = [0.05, 0.1, 0.15, 0.2, 0.3, 0.4, 0.5, 0.6, 0.75, 0.9, 1.0]
    grid += [1.25, 1.5, 1.75, 2.0, 2.5, 3.0, 4.0, 5.0, 7.5, 10.0, 15.0, 20.0]
    return grid


def fit_temperature(
    samples: Iterable[Any],
    *,
    grid: Sequence[float] | None = None,
) -> float:
    """网格搜索最小化 NLL 的温度 T（式19）。samples 支持 (c, correct) 与 (S, c, correct)。"""
    parsed = _parse_samples(samples)
    pairs = [(p["confidence"], p["correct"]) for p in parsed]
    if not pairs:
        return DEFAULT_TEMPERATURE
    candidates = list(grid) if grid else _default_temperature_grid()
    best_t = DEFAULT_TEMPERATURE
    best_loss = float("inf")
    for t in candidates:
        if t <= 0:
            continue
        loss = nll(pairs, t)
        if loss < best_loss - 1e-12 or (abs(loss - best_loss) <= 1e-12 and t < best_t):
            best_loss = loss
            best_t = float(t)
    return best_t


# ---------------------------------------------------------------------------
# 样本解析 / 阈值拟合（式20）
# ---------------------------------------------------------------------------
def _parse_samples(samples: Iterable[Any] | None) -> list[dict[str, Any]]:
    """兼容多种样本形状：

    - (confidence, correct)               → 2-tuple，无充分性
    - (sufficiency, confidence, correct)  → 3-tuple，可同时拟合 τ1/τ2
    - dict(confidence=?, correct=?, sufficiency=?)
    """
    parsed: list[dict[str, Any]] = []
    for item in samples or []:
        if isinstance(item, dict):
            if "confidence" in item:
                conf = item.get("confidence")
            else:
                conf = item.get("raw_conf", item.get("conf"))
            correct = item.get("correct")
            suff = item.get("sufficiency", item.get("suff"))
        elif isinstance(item, (tuple, list)):
            if len(item) == 2:
                conf, correct = item
                suff = None
            elif len(item) >= 3:
                suff, conf, correct = item[0], item[1], item[2]
            else:
                continue
        else:
            continue
        if conf is None or correct is None:
            continue
        parsed.append(
            {
                "sufficiency": None if suff is None else _clip01(float(suff)),
                "confidence": _clip01(float(conf)),
                "correct": 1 if int(correct) else 0,
            }
        )
    return parsed


def _candidate_thresholds(values: list[float]) -> list[float]:
    vals = sorted({round(v, 4) for v in values})
    if not vals:
        return [0.0]
    candidates = {0.0}
    for i in range(21):
        q = i / 20.0
        idx = min(len(vals) - 1, max(0, int(round(q * (len(vals) - 1)))))
        candidates.add(vals[idx])
    return sorted(candidates)


def _abstained(suff: float | None, conf: float, tau1: float, tau2: float) -> bool:
    if suff is not None and suff < tau1:
        return True
    return conf < tau2


def _fit_thresholds_arrays(
    parsed: list[dict[str, Any]],
    *,
    target_abstain_rate: float | None,
    max_false_abstain: float | None,
) -> tuple[float, float]:
    n = len(parsed)
    if n == 0:
        return DEFAULT_TAU_SUFFICIENCY, DEFAULT_TAU_CONFIDENCE
    if target_abstain_rate is None and max_false_abstain is None:
        max_false_abstain = 0.2

    suffs = [p["sufficiency"] for p in parsed]
    confs = [p["confidence"] for p in parsed]
    labels = [p["correct"] for p in parsed]
    n_correct = sum(labels)
    n_incorrect = n - n_correct

    tau1_cands = _candidate_thresholds([s for s in suffs if s is not None]) if any(
        s is not None for s in suffs
    ) else [0.0]
    tau2_cands = _candidate_thresholds(confs)

    best_key: tuple | None = None
    best: tuple[float, float] = (DEFAULT_TAU_SUFFICIENCY, DEFAULT_TAU_CONFIDENCE)
    for tau1 in tau1_cands:
        for tau2 in tau2_cands:
            abstained = [
                _abstained(p["sufficiency"], p["confidence"], tau1, tau2) for p in parsed
            ]
            rate = sum(abstained) / n
            false_abstain = (
                sum(1 for a, y in zip(abstained, labels) if a and y == 1) / n_correct
                if n_correct
                else 0.0
            )
            if max_false_abstain is not None and false_abstain > max_false_abstain + 1e-9:
                continue
            hit = sum(
                1
                for a, y in zip(abstained, labels)
                if (a and y == 0) or ((not a) and y == 1)
            ) / n
            if target_abstain_rate is not None:
                err = abs(rate - float(target_abstain_rate))
                key = (round(err, 6), -round(hit, 6), round(false_abstain, 6))
            else:
                # 未给拒答率目标：优先“答对 + 该拒未答”命中率，其次少误拒
                key = (-round(hit, 6), round(false_abstain, 6), round(rate, 6))
            if best_key is None or key < best_key:
                best_key = key
                best = (round(float(tau1), 4), round(float(tau2), 4))
    return best


def fit_thresholds(
    samples: Iterable[Any] | None,
    *,
    target_abstain_rate: float | None = None,
    max_false_abstain: float | None = None,
) -> tuple[float, float]:
    """式(20)：在验证样本上网格选择 (τ1, τ2)。

    约束 ``max_false_abstain``（有证据本可答对却被拒的比例上限）后，
    若给 ``target_abstain_rate`` 则让整体拒答率贴近目标，否则最大化
    “答对 + 该拒未答”命中率。样本形状见 ``_parse_samples``。
    """
    parsed = _parse_samples(samples)
    tau1, tau2 = _fit_thresholds_arrays(
        parsed,
        target_abstain_rate=target_abstain_rate,
        max_false_abstain=max_false_abstain,
    )
    if parsed and _no_sufficiency_samples(parsed):
        # 样本只有 (confidence, correct) 时无法学习 τ1，保持保守缺省
        tau1 = DEFAULT_TAU_SUFFICIENCY
    return tau1, tau2


def _no_sufficiency_samples(samples: list[dict[str, Any]]) -> bool:
    return all(p["sufficiency"] is None for p in samples)


# ---------------------------------------------------------------------------
# 式(20)：拒答决策
# ---------------------------------------------------------------------------
def should_abstain(
    sufficiency_value: float,
    calibrated_conf: float,
    tau1: float = DEFAULT_TAU_SUFFICIENCY,
    tau2: float = DEFAULT_TAU_CONFIDENCE,
    *,
    n_evidence: int | None = None,
) -> tuple[bool, str]:
    """式(20)：返回 (是否拒答, 原因)。原因取值为 no_evidence /
    insufficient_evidence / low_retrieval_confidence，答时原因为空串。
    """
    if n_evidence is not None and int(n_evidence) <= 0:
        return True, REASON_NO_EVIDENCE
    s = _clip01(sufficiency_value)
    if s <= 0.0 and (n_evidence is None or int(n_evidence) <= 0):
        return True, REASON_NO_EVIDENCE
    if s < float(tau1):
        return True, REASON_INSUFFICIENT
    if _clip01(calibrated_conf) < float(tau2):
        return True, REASON_LOW_CONFIDENCE
    return False, NO_ABSTAIN_REASON


def default_taus() -> tuple[float, float]:
    """读取 env 覆盖后的缺省阈值 (τ1, τ2)。"""
    return (
        _env_float("ZHIXUE_TAU_SUFFICIENCY", DEFAULT_TAU_SUFFICIENCY),
        _env_float("ZHIXUE_TAU_CONFIDENCE", DEFAULT_TAU_CONFIDENCE),
    )


# ---------------------------------------------------------------------------
# 可序列化参数容器
# ---------------------------------------------------------------------------
@dataclass
class Calibrator:
    """ECG 校准参数：温度 T + 两个阈值 (τ1, τ2)。可 JSON 序列化持久化。"""

    temperature: float = DEFAULT_TEMPERATURE
    tau_sufficiency: float = DEFAULT_TAU_SUFFICIENCY
    tau_confidence: float = DEFAULT_TAU_CONFIDENCE

    # -- 校准 / 决策 --------------------------------------------------------
    def calibrate(self, raw_conf: float) -> float:
        return calibrate(raw_conf, self.temperature)

    def sufficiency(self, hits: Sequence[Any] | None, n_claims: int = 1) -> float:
        return sufficiency(hits, n_claims)

    def should_abstain(
        self,
        sufficiency_value: float,
        calibrated_conf: float,
        *,
        n_evidence: int | None = None,
    ) -> tuple[bool, str]:
        return should_abstain(
            sufficiency_value,
            calibrated_conf,
            self.tau_sufficiency,
            self.tau_confidence,
            n_evidence=n_evidence,
        )

    # -- 序列化 -------------------------------------------------------------
    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any] | None) -> "Calibrator":
        data = data or {}
        cal = cls()
        try:
            cal.temperature = max(1e-3, float(data.get("temperature", cal.temperature)))
        except (TypeError, ValueError):
            pass
        try:
            cal.tau_sufficiency = _clip01(
                float(data.get("tau_sufficiency", cal.tau_sufficiency))
            )
        except (TypeError, ValueError):
            pass
        try:
            cal.tau_confidence = _clip01(
                float(data.get("tau_confidence", cal.tau_confidence))
            )
        except (TypeError, ValueError):
            pass
        return cal

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), ensure_ascii=False, indent=2)

    @classmethod
    def from_json(cls, text: str) -> "Calibrator":
        return cls.from_dict(json.loads(text or "{}"))

    def save(self, path: str | Path) -> Path:
        p = Path(path)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(self.to_json(), encoding="utf-8")
        return p

    @classmethod
    def load(cls, path: str | Path) -> "Calibrator":
        return cls.from_json(Path(path).read_text(encoding="utf-8"))

    # -- 环境变量 -----------------------------------------------------------
    @classmethod
    def from_env(cls) -> "Calibrator":
        """缺省参数 + env 覆盖；设置 ZHIXUE_CALIBRATION_PATH 时先加载 JSON。"""
        path = os.environ.get("ZHIXUE_CALIBRATION_PATH")
        if path and Path(path).is_file():
            try:
                cal = cls.load(path)
            except (OSError, ValueError, json.JSONDecodeError):
                cal = cls()
        else:
            cal = cls()
        if "ZHIXUE_TEMPERATURE" in os.environ:
            cal.temperature = max(1e-3, _env_float("ZHIXUE_TEMPERATURE", cal.temperature))
        tau1, tau2 = default_taus()
        if "ZHIXUE_TAU_SUFFICIENCY" in os.environ:
            cal.tau_sufficiency = tau1
        if "ZHIXUE_TAU_CONFIDENCE" in os.environ:
            cal.tau_confidence = tau2
        return cal

    # -- 拟合 ---------------------------------------------------------------
    @classmethod
    def fit(
        cls,
        samples: Iterable[Any] | None,
        *,
        target_abstain_rate: float | None = None,
        max_false_abstain: float | None = None,
    ) -> "Calibrator":
        """从验证样本学 T（式19）与 (τ1, τ2)（式20）。

        样本可以是 (confidence, correct)，也可以是 (sufficiency, confidence,
        correct)；后者才能同时学习 τ1。返回新的 ``Calibrator``。
        """
        parsed = _parse_samples(samples)
        if not parsed:
            return cls()
        temperature = fit_temperature(parsed)
        calibrated = [
            {
                "sufficiency": p["sufficiency"],
                "confidence": calibrate(p["confidence"], temperature),
                "correct": p["correct"],
            }
            for p in parsed
        ]
        tau1, tau2 = _fit_thresholds_arrays(
            calibrated,
            target_abstain_rate=target_abstain_rate,
            max_false_abstain=max_false_abstain,
        )
        if _no_sufficiency_samples(calibrated):
            tau1 = DEFAULT_TAU_SUFFICIENCY
        return cls(
            temperature=temperature,
            tau_sufficiency=tau1,
            tau_confidence=tau2,
        )
