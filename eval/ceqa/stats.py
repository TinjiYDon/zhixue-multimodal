"""CEQA 统计检验（纯标准库实现，不依赖 scipy，也不依赖 numpy）。

v1（2026-11，W2 统计协议）保留原 4 个函数的签名不变，新增：

- 正态分布 cdf/ppf（Acklam 近似，供功效计算用）
- bca_bootstrap_ci：BCa（偏差校正 + 加速）CI
- bootstrap_delta_ci：配对差值 CI，支持分层（如按 clip）重采样
- stratified_bootstrap：分层（按组内）重采样 CI
- group_values / per_group_metrics：分层指标
- cohens_kappa / cohens_kappa_ci / krippendorff_alpha：第二标一致性
- paired_signflip_permutation：配对连续量的符号翻转置换检验
- power_paired_binary / mde_paired_binary / n_required_paired_binary：
  McNemar（配对二分类）功效与最小可检测效应
- mde_paired_continuous：配对连续量的 MDE
- power_two_proportion / mde_two_proportion / n_required_two_proportion：
  非配对两比例参照（保守口径）
- brier_score / auroc / aurc / risk_coverage_curve：校准与风险-覆盖

原 4 个函数（mcnemar_exact / bootstrap_ci / paired_bootstrap_diff /
holm_bonferroni）签名与行为不变，向后兼容。
"""

from __future__ import annotations

import math
import random
from collections import Counter
from typing import Callable, Iterable, Sequence


def _mean(values: Sequence[float]) -> float:
    return sum(values) / len(values) if values else 0.0


def binomial_cdf(k: int, n: int, p: float = 0.5) -> float:
    """P(X ≤ k)，X ~ Binomial(n, p)，直接求和（n 为评测题量级，足够快）。"""
    if n <= 0:
        return 1.0
    if k < 0:
        return 0.0
    if k >= n:
        return 1.0
    total = 0.0
    for i in range(k + 1):
        total += math.comb(n, i) * (p**i) * ((1 - p) ** (n - i))
    return min(1.0, total)


def mcnemar_exact(b: int, c: int) -> float | None:
    """McNemar 精确检验（双侧）。

    b = 系统 A 对且系统 B 错的题数；c = 反之。无不一致对时返回 None
    （表示不可检验，而不是 p=1 的“无差异证据”）。
    """
    n = b + c
    if n == 0:
        return None
    k = min(b, c)
    p = 2.0 * binomial_cdf(k, n, 0.5)
    return min(1.0, p)


def quantile(sorted_values: Sequence[float], p: float) -> float | None:
    """线性插值分位数（p ∈ [0,1]），输入须已排序。"""
    n = len(sorted_values)
    if n == 0:
        return None
    if n == 1:
        return sorted_values[0]
    pos = (n - 1) * p
    lo = int(math.floor(pos))
    hi = min(lo + 1, n - 1)
    frac = pos - lo
    return sorted_values[lo] + (sorted_values[hi] - sorted_values[lo]) * frac


def bootstrap_ci(
    sample: Sequence,
    statistic: Callable[[Sequence], float] | None = None,
    *,
    n_resamples: int = 1000,
    alpha: float = 0.05,
    seed: int = 42,
) -> dict:
    """bootstrap 百分位 95% CI。

    sample 可以是数值序列（statistic 默认取均值），也可以是任意对象序列
    （此时必须提供 statistic，例如用逐题记录重算 AbstF1）。
    """
    items = list(sample)
    if not items:
        return {"value": None, "ci_low": None, "ci_high": None, "n": 0, "n_resamples": 0}
    stat = statistic or _mean
    point = float(stat(items))
    rng = random.Random(seed)
    n = len(items)
    stats: list[float] = []
    for _ in range(n_resamples):
        resample = [items[rng.randrange(n)] for _ in range(n)]
        stats.append(float(stat(resample)))
    stats.sort()
    return {
        "value": point,
        "ci_low": quantile(stats, alpha / 2),
        "ci_high": quantile(stats, 1 - alpha / 2),
        "n": n,
        "n_resamples": n_resamples,
    }


def paired_bootstrap_diff(
    a: Sequence[float],
    b: Sequence[float],
    *,
    n_resamples: int = 1000,
    alpha: float = 0.05,
    seed: int = 42,
) -> dict:
    """配对 bootstrap：mean(a - b) 的 95% CI（a、b 逐题等长配对）。"""
    if len(a) != len(b):
        raise ValueError(f"paired bootstrap requires equal length, got {len(a)} vs {len(b)}")
    if not a:
        return {"value": None, "ci_low": None, "ci_high": None, "n": 0}
    diffs = [float(x) - float(y) for x, y in zip(a, b)]
    out = bootstrap_ci(diffs, _mean, n_resamples=n_resamples, alpha=alpha, seed=seed)
    out["n_pairs"] = out.pop("n")
    return out


def holm_bonferroni(pvalues: dict[str, float | None], *, alpha: float = 0.05) -> dict[str, dict]:
    """Holm–Bonferroni 校正。

    返回 {name: {p, p_adj, reject, rank}}；p 为 None 的比较不参与校正，
    p_adj 记 None、reject=False。
    """
    valid = {name: float(p) for name, p in pvalues.items() if p is not None}
    ordered = sorted(valid.items(), key=lambda kv: kv[1])
    m = len(ordered)
    out: dict[str, dict] = {
        name: {"p": None, "p_adj": None, "reject": False, "rank": None} for name in pvalues
    }
    running = 0.0
    for rank, (name, p) in enumerate(ordered, start=1):
        adj = min(1.0, p * (m - rank + 1))
        running = max(running, adj)  # 保持单调
        out[name] = {
            "p": p,
            "p_adj": running,
            "reject": running <= alpha,
            "rank": rank,
        }
    return out


# ===========================================================================
# v1 新增：分布函数（功效/样本量计算用）
# ===========================================================================
def normal_cdf(x: float) -> float:
    """标准正态 CDF。"""
    return 0.5 * (1.0 + math.erf(float(x) / math.sqrt(2.0)))


def normal_ppf(p: float) -> float | None:
    """标准正态分位数（Acklam 有理逼近，绝对误差约 1.15e-9）。

    p<=0 → -inf，p>=1 → +inf（调用方需自行判空）。
    """
    p = float(p)
    if p != p:  # NaN
        return None
    if p <= 0.0:
        return float("-inf")
    if p >= 1.0:
        return float("inf")
    a = (
        -3.969683028665376e01, 2.209460984245205e02, -2.759285104469687e02,
        1.383577518672690e02, -3.066479806614716e01, 2.506628277459239e00,
    )
    b = (
        -5.447609879822406e01, 1.615858368580409e02, -1.556989798598866e02,
        6.680131188771972e01, -1.328068155288572e01,
    )
    c = (
        -7.784894002430293e-03, -3.223964580411365e-01, -2.400758277161838e00,
        -2.549732539343734e00, 4.374664141464968e00, 2.938163982698783e00,
    )
    d = (
        7.784695709041462e-03, 3.224671290700398e-01, 2.445134137142996e00,
        3.754408661907416e00,
    )
    plow, phigh = 0.02425, 1.0 - 0.02425
    if p < plow:
        q = math.sqrt(-2.0 * math.log(p))
        return (((((c[0] * q + c[1]) * q + c[2]) * q + c[3]) * q + c[4]) * q + c[5]) / (
            (((d[0] * q + d[1]) * q + d[2]) * q + d[3]) * q + 1.0
        )
    if p > phigh:
        q = math.sqrt(-2.0 * math.log(1.0 - p))
        return -(((((c[0] * q + c[1]) * q + c[2]) * q + c[3]) * q + c[4]) * q + c[5]) / (
            (((d[0] * q + d[1]) * q + d[2]) * q + d[3]) * q + 1.0
        )
    q = p - 0.5
    r = q * q
    return (((((a[0] * r + a[1]) * r + a[2]) * r + a[3]) * r + a[4]) * r + a[5]) * q / (
        (((((b[0] * r + b[1]) * r + b[2]) * r + b[3]) * r + b[4]) * r + 1.0)
    )


def _sample_sd(values: Sequence[float]) -> float | None:
    """样本标准差（ddof=1）；n<2 返回 None。"""
    n = len(values)
    if n < 2:
        return None
    mu = sum(values) / n
    var = sum((v - mu) ** 2 for v in values) / (n - 1)
    return math.sqrt(var)


# ===========================================================================
# v1 新增：BCa bootstrap
# ===========================================================================
def bca_bootstrap_ci(
    sample: Sequence,
    statistic: Callable[[Sequence], float] | None = None,
    *,
    n_resamples: int = 2000,
    alpha: float = 0.05,
    seed: int = 42,
) -> dict:
    """BCa（bias-corrected and accelerated）bootstrap CI。

    与 `bootstrap_ci`（百分位法）并列输出，用于检查 CI 对偏态分布是否稳健。
    加速常数 a 用 jackknife 估计；若 jackknife 退化（n<2、分母为 0）或
    调整后的分位点非有限，则**退回百分位法**并在 `fallback` 里说明原因
    （不静默替换，调用方必须能看到）。

    返回 {value, ci_low, ci_high, n, n_resamples, method, fallback,
          z0, a, percentile_ci_low, percentile_ci_high}
    """
    items = list(sample)
    n = len(items)
    empty = {
        "value": None, "ci_low": None, "ci_high": None, "n": 0, "n_resamples": 0,
        "method": "none", "fallback": "empty_sample", "z0": None, "a": None,
        "percentile_ci_low": None, "percentile_ci_high": None,
    }
    if n == 0:
        return empty
    stat = statistic or _mean
    point = float(stat(items))
    rng = random.Random(seed)
    boots: list[float] = []
    for _ in range(int(n_resamples)):
        boots.append(float(stat([items[rng.randrange(n)] for _ in range(n)])))
    boots.sort()
    p_lo = quantile(boots, alpha / 2)
    p_hi = quantile(boots, 1 - alpha / 2)
    out = {
        "value": point, "ci_low": p_lo, "ci_high": p_hi, "n": n,
        "n_resamples": int(n_resamples), "method": "bca", "fallback": None,
        "z0": None, "a": None,
        "percentile_ci_low": p_lo, "percentile_ci_high": p_hi,
    }
    if n < 2:
        out["method"] = "percentile"
        out["fallback"] = "n<2, jackknife_undefined"
        return out

    # --- 偏差校正 z0 ---
    n_less = sum(1 for x in boots if x < point)
    n_eq = sum(1 for x in boots if x == point)
    prop = (n_less + 0.5 * n_eq) / float(len(boots))
    prop = min(max(prop, 1.0 / (2 * len(boots))), 1.0 - 1.0 / (2 * len(boots)))
    z0 = normal_ppf(prop)
    if z0 is None or not math.isfinite(z0):
        out["method"] = "percentile"
        out["fallback"] = "z0_not_finite"
        return out

    # --- 加速常数 a（jackknife）---
    jack: list[float] = []
    try:
        for i in range(n):
            jack.append(float(stat(items[:i] + items[i + 1:])))
    except Exception as exc:  # noqa: BLE001 - 统计量在子样本上可能报错
        out["method"] = "percentile"
        out["fallback"] = f"jackknife_error:{type(exc).__name__}"
        return out
    jbar = sum(jack) / n
    num = sum((jbar - x) ** 3 for x in jack)
    den = 6.0 * (sum((jbar - x) ** 2 for x in jack) ** 1.5)
    a = (num / den) if den > 0 else 0.0
    out["z0"] = z0
    out["a"] = a

    def _adjusted(z: float) -> float | None:
        denom = 1.0 - a * (z0 + z)
        if abs(denom) < 1e-12:
            return None
        val = normal_cdf(z0 + (z0 + z) / denom)
        return val if math.isfinite(val) else None

    a_lo = _adjusted(normal_ppf(alpha / 2))
    a_hi = _adjusted(normal_ppf(1 - alpha / 2))
    if a_lo is None or a_hi is None or not (0.0 < a_lo < a_hi < 1.0):
        out["method"] = "percentile"
        out["fallback"] = "adjusted_quantile_invalid"
        return out
    out["ci_low"] = quantile(boots, a_lo)
    out["ci_high"] = quantile(boots, a_hi)
    return out


# ===========================================================================
# v1 新增：分层 / 配对差值 CI
# ===========================================================================
def _strata_groups(n: int, strata: Sequence[str] | None) -> list[tuple[str, list[int]]] | None:
    """把 0..n-1 按 strata 分组成 (label, 索引列表)（按 label 排序）。"""
    if strata is None:
        return None
    labels = list(strata)
    if len(labels) != n:
        raise ValueError(f"strata length {len(labels)} != sample length {n}")
    buckets: dict[str, list[int]] = {}
    for i, key in enumerate(labels):
        buckets.setdefault(str(key), []).append(i)
    return [(k, buckets[k]) for k in sorted(buckets)]


def stratified_bootstrap(
    sample: Sequence,
    strata: Sequence[str],
    statistic: Callable[[Sequence], float] | None = None,
    *,
    n_resamples: int = 1000,
    alpha: float = 0.05,
    seed: int = 42,
) -> dict:
    """分层 bootstrap（组内重采样）：每组独立有放回重采样，拼接后算统计量。

    用于 clip / 课程分层的 CI——避免某一 clip 在重采样中被整体抽空或放大。
    返回 {value, ci_low, ci_high, n, n_resamples, method, strata_n}
    """
    items = list(sample)
    n = len(items)
    if n == 0:
        return {"value": None, "ci_low": None, "ci_high": None, "n": 0,
                "n_resamples": 0, "method": "stratified_percentile", "strata_n": {}}
    stat = statistic or _mean
    groups = _strata_groups(n, strata)
    assert groups is not None
    point = float(stat(items))
    rng = random.Random(seed)
    stats: list[float] = []
    for _ in range(int(n_resamples)):
        resample: list = []
        for _label, idx in groups:
            k = len(idx)
            resample.extend(items[idx[rng.randrange(k)]] for _ in range(k))
        stats.append(float(stat(resample)))
    stats.sort()
    return {
        "value": point,
        "ci_low": quantile(stats, alpha / 2),
        "ci_high": quantile(stats, 1 - alpha / 2),
        "n": n,
        "n_resamples": int(n_resamples),
        "method": "stratified_percentile",
        "strata_n": {label: len(idx) for label, idx in groups},
    }


def bootstrap_delta_ci(
    a: Sequence[float],
    b: Sequence[float],
    *,
    strata: Sequence[str] | None = None,
    n_resamples: int = 2000,
    alpha: float = 0.05,
    seed: int = 42,
    method: str = "percentile",
) -> dict:
    """配对差值 mean(a-b) 的 bootstrap CI，支持按 strata 分层重采样与 BCa。

    - strata=None：普通配对 bootstrap（与 `paired_bootstrap_diff` 等价，但
      统计量固定为均值差，可返回 BCa）
    - strata 给定：在每个 stratum 内部独立重采样（保持各层 n 不变）
    - method="bca"：对差值序列做 BCa（jackknife 加速）

    返回 {value, ci_low, ci_high, n_pairs, n_resamples, method, fallback,
          stratified, strata_n}
    """
    if len(a) != len(b):
        raise ValueError(f"paired delta requires equal length, got {len(a)} vs {len(b)}")
    diffs = [float(x) - float(y) for x, y in zip(a, b)]
    n = len(diffs)
    if n == 0:
        return {"value": None, "ci_low": None, "ci_high": None, "n_pairs": 0,
                "n_resamples": 0, "method": "none", "fallback": "empty",
                "stratified": strata is not None, "strata_n": {}}
    point = sum(diffs) / n
    groups = _strata_groups(n, strata)
    rng = random.Random(seed)
    stats: list[float] = []
    if groups is None:
        for _ in range(int(n_resamples)):
            idx = [rng.randrange(n) for _ in range(n)]
            stats.append(sum(diffs[i] for i in idx) / n)
    else:
        for _ in range(int(n_resamples)):
            total = 0.0
            for _label, g in groups:
                k = len(g)
                for _ in range(k):
                    total += diffs[g[rng.randrange(k)]]
            stats.append(total / n)
    stats.sort()
    lo = quantile(stats, alpha / 2)
    hi = quantile(stats, 1 - alpha / 2)
    out = {
        "value": point, "ci_low": lo, "ci_high": hi, "n_pairs": n,
        "n_resamples": int(n_resamples),
        "method": "stratified_percentile" if groups is not None else "percentile",
        "fallback": None,
        "stratified": groups is not None,
        "strata_n": ({label: len(g) for label, g in groups} if groups is not None else {}),
        "percentile_ci_low": lo, "percentile_ci_high": hi,
    }
    if method.lower() != "bca":
        return out

    # BCa 版（对差值均值做 jackknife 加速）
    if n < 2:
        out["method"] += "+bca_skipped(n<2)"
        return out
    n_less = sum(1 for x in stats if x < point)
    n_eq = sum(1 for x in stats if x == point)
    prop = (n_less + 0.5 * n_eq) / float(len(stats))
    prop = min(max(prop, 1.0 / (2 * len(stats))), 1.0 - 1.0 / (2 * len(stats)))
    z0 = normal_ppf(prop)
    jack = [(sum(diffs) - diffs[i]) / (n - 1) for i in range(n)]
    jbar = sum(jack) / n
    num = sum((jbar - x) ** 3 for x in jack)
    den = 6.0 * (sum((jbar - x) ** 2 for x in jack) ** 1.5)
    acc = (num / den) if den > 0 else 0.0
    if z0 is None or not math.isfinite(z0):
        out["method"] += "+bca_skipped(z0)"
        return out

    def _adj(z: float) -> float | None:
        d = 1.0 - acc * (z0 + z)
        if abs(d) < 1e-12:
            return None
        val = normal_cdf(z0 + (z0 + z) / d)
        return val if math.isfinite(val) else None

    lo_q, hi_q = _adj(normal_ppf(alpha / 2)), _adj(normal_ppf(1 - alpha / 2))
    if lo_q is None or hi_q is None or not (0.0 < lo_q < hi_q < 1.0):
        out["method"] += "+bca_skipped(quantile)"
        return out
    out["ci_low"] = quantile(stats, lo_q)
    out["ci_high"] = quantile(stats, hi_q)
    out["method"] = ("stratified_" if groups is not None else "") + "bca"
    out["z0"] = z0
    out["a"] = acc
    return out


# ===========================================================================
# v1 新增：分层指标
# ===========================================================================
def group_values(
    records: Iterable[dict],
    group_key: str | Callable[[dict], str],
    value_fn: Callable[[dict], float | None],
) -> dict[str, list[float]]:
    """按 group_key 把逐题 value 分组；value_fn 返回 None 的题不计入该组。"""
    key_fn = group_key if callable(group_key) else (lambda r, k=group_key: str(r.get(k) or ""))
    out: dict[str, list[float]] = {}
    for r in records:
        v = value_fn(r)
        if v is None:
            continue
        out.setdefault(str(key_fn(r)), []).append(float(v))
    return out


def per_group_metrics(
    records: Iterable[dict],
    group_key: str | Callable[[dict], str],
    value_fn: Callable[[dict], float | None],
    *,
    n_resamples: int = 500,
    alpha: float = 0.05,
    seed: int = 42,
    with_ci: bool = True,
) -> dict[str, dict]:
    """每个分组的 n / 点估计 / 95%CI（组内 n 很小时 CI 会很宽，如实返回）。"""
    grouped = group_values(records, group_key, value_fn)
    out: dict[str, dict] = {}
    for key in sorted(grouped):
        vals = grouped[key]
        row = {
            "n": len(vals),
            "value": (sum(vals) / len(vals)) if vals else None,
            "ci_low": None,
            "ci_high": None,
        }
        if with_ci and len(vals) >= 2:
            ci = bootstrap_ci(vals, _mean, n_resamples=n_resamples, alpha=alpha, seed=seed)
            row["ci_low"], row["ci_high"] = ci["ci_low"], ci["ci_high"]
        out[key] = row
    return out


# ===========================================================================
# v1 新增：一致性（第二标）
# ===========================================================================
def cohens_kappa(a: Sequence, b: Sequence) -> dict:
    """两个评分者（或两个判分器）的 Cohen's κ（名义尺度）。

    pe=1（两者都把全部样本放进同一个类别）时 κ 无定义 → kappa=None 并说明。
    """
    if len(a) != len(b):
        raise ValueError(f"kappa requires equal length, got {len(a)} vs {len(b)}")
    n = len(a)
    if n == 0:
        return {"n": 0, "po": None, "pe": None, "kappa": None, "note": "empty"}
    pairs = list(zip(a, b))
    po = sum(1 for x, y in pairs if x == y) / n
    ca, cb = Counter(a), Counter(b)
    cats = set(ca) | set(cb)
    pe = sum((ca[c] / n) * (cb[c] / n) for c in cats)
    if pe >= 1.0 - 1e-12:
        return {"n": n, "po": po, "pe": pe, "kappa": None,
                "note": "pe=1（全部落在同一类），κ 无定义"}
    return {"n": n, "po": po, "pe": pe, "kappa": (po - pe) / (1.0 - pe), "note": None}


def cohens_kappa_ci(
    a: Sequence,
    b: Sequence,
    *,
    n_resamples: int = 2000,
    alpha: float = 0.05,
    seed: int = 42,
) -> dict:
    """Cohen's κ 的 bootstrap 百分位 CI（重采样题对，不重采样评分者）。"""
    n = len(a)
    out = cohens_kappa(a, b)
    if n < 2 or out.get("kappa") is None:
        out.update({"ci_low": None, "ci_high": None, "n_resamples": 0})
        return out
    rng = random.Random(seed)
    vals: list[float] = []
    for _ in range(int(n_resamples)):
        idx = [rng.randrange(n) for _ in range(n)]
        k = cohens_kappa([a[i] for i in idx], [b[i] for i in idx]).get("kappa")
        if k is not None:
            vals.append(float(k))
    vals.sort()
    out.update({
        "ci_low": quantile(vals, alpha / 2) if vals else None,
        "ci_high": quantile(vals, 1 - alpha / 2) if vals else None,
        "n_resamples": len(vals),
    })
    return out


def krippendorff_alpha(units: Sequence[Sequence], *, level: str = "nominal") -> dict:
    """Krippendorff's α（名义尺度）。units = 每个分析单元的评分者取值列表。

    允许缺失（同一 unit 的评分者数可以不同，m_u < 2 的 unit 自动跳过）。
    level 仅支持 nominal（interval/ordinal 未实现，显式报错而不是近似）。
    """
    if level != "nominal":
        raise NotImplementedError(f"krippendorff_alpha 仅实现 nominal，收到 {level!r}")
    usable = [[v for v in u if v is not None] for u in units]
    usable = [u for u in usable if len(u) >= 2]
    if not usable:
        return {"alpha": None, "n_units": 0, "n_values": 0, "do": None, "de": None,
                "note": "no unit with >=2 ratings"}
    co: Counter = Counter()
    n_values = 0
    for u in usable:
        m = len(u)
        n_values += m
        for i in range(m):
            for j in range(m):
                if i != j:
                    co[(u[i], u[j])] += 1.0 / (m - 1)
    if n_values < 2:
        return {"alpha": None, "n_units": len(usable), "n_values": n_values,
                "do": None, "de": None, "note": "too few values"}
    marg = Counter()
    for (x, _y), w in co.items():
        marg[x] += w
    observed_disagree = sum(w for (x, y), w in co.items() if x != y)
    do = observed_disagree / n_values
    n = float(n_values)
    de = (n * n - sum(v * v for v in marg.values())) / (n * (n - 1))
    if de <= 0:
        return {"alpha": None, "n_units": len(usable), "n_values": n_values,
                "do": do, "de": de, "note": "de=0（全部同类），α 无定义"}
    return {"alpha": 1.0 - do / de, "n_units": len(usable), "n_values": n_values,
            "do": do, "de": de, "note": None}


# ===========================================================================
# v1 新增：配对置换检验（连续量）
# ===========================================================================
def paired_signflip_permutation(
    diffs: Sequence[float],
    *,
    n_resamples: int = 10000,
    alpha: float = 0.05,
    seed: int = 42,
) -> dict:
    """配对符号翻转置换检验（双侧）。H0：差值分布关于 0 对称。

    连续指标（charF1/ECR/CitP）不能做 McNemar，用这个给出可报告的 p 值。
    小样本时用 B 次蒙特卡洛近似（+1 修正，p 不会报 0）。
    """
    d = [float(x) for x in diffs]
    n = len(d)
    if n == 0:
        return {"p_value": None, "n": 0, "observed_mean_diff": None,
                "n_resamples": 0, "note": "empty"}
    obs = sum(d) / n
    if all(abs(x) < 1e-15 for x in d):
        return {"p_value": 1.0, "n": n, "observed_mean_diff": 0.0,
                "n_resamples": 0, "note": "all_zero_diffs"}
    rng = random.Random(seed)
    target = abs(obs)
    hits = 0
    for _ in range(int(n_resamples)):
        s = 0.0
        for x in d:
            s += x if rng.random() < 0.5 else -x
        if abs(s / n) >= target - 1e-15:
            hits += 1
    return {
        "p_value": (hits + 1.0) / (int(n_resamples) + 1.0),
        "n": n,
        "observed_mean_diff": obs,
        "n_resamples": int(n_resamples),
        "note": None,
    }


# ===========================================================================
# v1 新增：功效 / 最小可检测效应（MDE）
# ===========================================================================
def power_paired_binary(
    n_pairs: int,
    delta: float,
    discordance: float,
    *,
    alpha: float = 0.05,
) -> dict:
    """McNemar（配对二分类）在给定效应量下的近似功效。

    参数
    - n_pairs：配对题数
    - delta：两系统正确率的绝对差 |p1-p2|（例如 0.10）
    - discordance：不一致率 ψ=(b+c)/n（例如 0.15）

    推导：b-c = n·delta，b+c = n·ψ ⇒ π = P(A对B错 | 不一致) = 0.5 + delta/(2ψ)。
    b ~ Bin(n·ψ, π)，McNemar 精确检验的双侧水平按二项检验近似，
    用正态近似算功效（n 较大时可用；小样本请以实测 CI 为准）。
    """
    nd = discordance * n_pairs
    if discordance <= 0 or nd <= 0:
        return {"power": None, "note": "discordance=0（无任何不一致对，不可检验）",
                "pi": None, "n_discordant": 0}
    if delta < 0:
        delta = -delta
    pi = 0.5 + delta / (2.0 * discordance)
    if pi >= 1.0:
        return {"power": 1.0, "note": "pi>=1（delta 超过不一致率，必然全对）",
                "pi": pi, "n_discordant": nd}
    z_crit = normal_ppf(1 - alpha / 2)
    z = (2.0 * math.sqrt(nd) * (pi - 0.5) - z_crit) / (2.0 * math.sqrt(pi * (1 - pi)))
    return {"power": normal_cdf(z), "note": None, "pi": pi, "n_discordant": nd}


def mde_paired_binary(
    n_pairs: int,
    discordance: float,
    *,
    alpha: float = 0.05,
    power: float = 0.8,
) -> dict:
    """给定 n 与不一致率 ψ，求 80% 功效下的最小可检测率差（MDE）。

    二分搜索 delta ∈ [0, ψ]（配对二分类下 |p1-p2| ≤ ψ 恒成立）。
    返回 {mde, n_pairs, discordance, power, alpha, note}
    """
    if n_pairs <= 0 or discordance <= 0:
        return {"mde": None, "n_pairs": n_pairs, "discordance": discordance,
                "power": power, "alpha": alpha,
                "note": "n 或不等率率为 0：MDE 无定义"}
    lo, hi = 0.0, min(discordance, 1.0)
    if power_paired_binary(n_pairs, hi, discordance, alpha=alpha)["power"] < power:
        return {"mde": None, "n_pairs": n_pairs, "discordance": discordance,
                "power": power, "alpha": alpha,
                "note": f"即使 delta=psi={discordance:.3f} 也达不到 {power:.0%} 功效（n 太小）"}
    for _ in range(80):
        mid = (lo + hi) / 2.0
        pw = power_paired_binary(n_pairs, mid, discordance, alpha=alpha)["power"]
        if pw is None:
            break
        if pw < power:
            lo = mid
        else:
            hi = mid
    return {"mde": hi, "n_pairs": n_pairs, "discordance": discordance,
            "power": power, "alpha": alpha, "note": None}


def n_required_paired_binary(
    delta: float,
    discordance: float,
    *,
    alpha: float = 0.05,
    power: float = 0.8,
) -> dict:
    """检出给定 delta（率差）所需的配对数 n（McNemar 正态近似，ψ 视为已知常数）。

    ⚠️ 假设：ψ 在更大样本下不变。若扩数据后不一致率上升，所需 n 会变小；
    若下降，所需 n 会变大。计划样本量时应按 ψ 的情景区间取最大 n。
    """
    if delta <= 0 or discordance <= 0:
        return {"n_required": None, "delta": delta, "discordance": discordance,
                "note": "delta 或 ψ 为 0：n 无定义"}
    delta = abs(delta)
    if delta >= discordance:
        return {"n_required": None, "delta": delta, "discordance": discordance,
                "note": "delta >= psi：在不一致对全部同向的极限下，n 只需 O(1)，公式不适用"}
    pi = 0.5 + delta / (2.0 * discordance)
    z_a = normal_ppf(1 - alpha / 2)
    z_b = normal_ppf(power)
    nd = ((z_b * 2.0 * math.sqrt(pi * (1 - pi)) + z_a) / (2.0 * (pi - 0.5))) ** 2
    return {"n_required": int(math.ceil(nd / discordance)), "n_discordant": nd,
            "delta": delta, "discordance": discordance, "alpha": alpha, "power": power,
            "note": None}


def mde_paired_continuous(
    diffs: Sequence[float],
    *,
    alpha: float = 0.05,
    power: float = 0.8,
) -> dict:
    """配对连续指标的 MDE：delta = (z_{1-α/2}+z_power)·sd(diffs)/√n。

    sd 用**当前数据**的配对差值标准差估计。这是"当前数据下能分辨的最小
    平均差"，不是真实效应大小。
    """
    d = [float(x) for x in diffs]
    n = len(d)
    sd = _sample_sd(d)
    if n < 2 or sd is None:
        return {"mde": None, "n": n, "sd_diff": None, "note": "n<2 或 sd 无定义"}
    if sd == 0.0:
        return {"mde": 0.0, "n": n, "sd_diff": 0.0,
                "note": "所有配对差值相同（sd=0），MDE 退化为 0"}
    z = normal_ppf(1 - alpha / 2) + normal_ppf(power)
    return {"mde": z * sd / math.sqrt(n), "n": n, "sd_diff": sd,
            "alpha": alpha, "power": power, "note": None}


def power_two_proportion(
    n1: int,
    p1: float,
    n2: int,
    p2: float,
    *,
    alpha: float = 0.05,
) -> float | None:
    """非配对两比例 z 检验的近似功效（保守参照；本项目实际是配对设计）。"""
    if n1 <= 0 or n2 <= 0:
        return None
    pbar = (p1 * n1 + p2 * n2) / (n1 + n2)
    se0 = math.sqrt(pbar * (1 - pbar) * (1.0 / n1 + 1.0 / n2))
    se1 = math.sqrt(p1 * (1 - p1) / n1 + p2 * (1 - p2) / n2)
    if se0 <= 0 or se1 <= 0:
        return None
    z_crit = normal_ppf(1 - alpha / 2)
    z = (abs(p2 - p1) - z_crit * se0) / se1
    return normal_cdf(z)


def mde_two_proportion(
    n_per_group: int,
    p0: float,
    *,
    alpha: float = 0.05,
    power: float = 0.8,
) -> dict:
    """非配对两比例、等样本量的 MDE（迭代求解，p̄ 依赖 delta）。"""
    if n_per_group <= 0:
        return {"mde": None, "n_per_group": n_per_group, "p0": p0,
                "note": "n<=0"}
    z = normal_ppf(1 - alpha / 2) + normal_ppf(power)
    delta = 0.10
    for _ in range(100):
        pbar = min(1.0, max(0.0, p0 + delta / 2.0))
        new = z * math.sqrt(2.0 * pbar * (1 - pbar) / n_per_group)
        if abs(new - delta) < 1e-10:
            delta = new
            break
        delta = new
    return {"mde": delta, "n_per_group": n_per_group, "p0": p0,
            "alpha": alpha, "power": power, "note": None}


def n_required_two_proportion(
    p0: float,
    delta: float,
    *,
    alpha: float = 0.05,
    power: float = 0.8,
) -> dict:
    """非配对两比例检验、检出 p0 → p0+delta 所需每组 n。"""
    if delta <= 0:
        return {"n_per_group": None, "note": "delta<=0"}
    z = normal_ppf(1 - alpha / 2) + normal_ppf(power)
    pbar = min(1.0, max(0.0, p0 + delta / 2.0))
    n = (z * z) * 2.0 * pbar * (1 - pbar) / (delta * delta)
    return {"n_per_group": int(math.ceil(n)), "p0": p0, "delta": delta,
            "alpha": alpha, "power": power, "note": None}


# ===========================================================================
# v1 新增：校准与风险-覆盖
# ===========================================================================
def brier_score(scores: Sequence[float], correct: Sequence[bool]) -> dict:
    """Brier 分数 = mean((score - y)^2)，score 视为"答对概率"。

    若 score 不是概率（例如未校准融合分），该值只能用于**系统间同位比较**，
    不能解释为概率误差。
    """
    if len(scores) != len(correct):
        raise ValueError("brier_score requires equal length")
    if not scores:
        return {"brier": None, "n": 0}
    vals = []
    for s, y in zip(scores, correct):
        c = min(1.0, max(0.0, float(s)))
        vals.append((c - (1.0 if y else 0.0)) ** 2)
    return {"brier": sum(vals) / len(vals), "n": len(vals)}


def auroc(scores: Sequence[float], labels: Sequence[bool]) -> dict:
    """AUROC（Mann–Whitney U / 秩和），并列取平均秩。"""
    if len(scores) != len(labels):
        raise ValueError("auroc requires equal length")
    n = len(scores)
    pos = sum(1 for y in labels if y)
    neg = n - pos
    if pos == 0 or neg == 0:
        return {"auroc": None, "n": n, "n_pos": pos, "n_neg": neg,
                "note": "单一类别，AUROC 无定义"}
    order = sorted(range(n), key=lambda i: float(scores[i]))
    ranks = [0.0] * n
    i = 0
    while i < n:
        j = i
        while j + 1 < n and float(scores[order[j + 1]]) == float(scores[order[i]]):
            j += 1
        avg = (i + j) / 2.0 + 1.0
        for k in range(i, j + 1):
            ranks[order[k]] = avg
        i = j + 1
    rank_sum_pos = sum(ranks[i] for i in range(n) if labels[i])
    u = rank_sum_pos - pos * (pos + 1) / 2.0
    return {"auroc": u / (pos * neg), "n": n, "n_pos": pos, "n_neg": neg, "note": None}


def risk_coverage_curve(
    scores: Sequence[float],
    correct: Sequence[bool],
    *,
    n_points: int = 10,
) -> list[dict]:
    """按置信度从高到低保留前 k 题，输出覆盖率-风险（risk = 1 - 准确率）。"""
    if len(scores) != len(correct) or not scores:
        return []
    order = sorted(range(len(scores)), key=lambda i: -float(scores[i]))
    ys = [1 if correct[i] else 0 for i in order]
    n = len(ys)
    pts = []
    for k in range(1, n_points + 1):
        cov = k / n_points
        m = max(1, int(round(cov * n)))
        acc = sum(ys[:m]) / m
        pts.append({"coverage": m / n, "n": m, "risk": 1.0 - acc, "acc": acc})
    return pts


def aurc(scores: Sequence[float], correct: Sequence[bool]) -> dict:
    """AURC：风险-覆盖曲线下面积（越低越好，= 逐步保留时的平均风险）。

    定义：按 score 降序，AURC = (1/n)Σ_{k=1..n} risk(前 k 题)。
    随机排序的期望约为全局错误率；AURC 明显低于全局错误率才说明
    score 有排序能力。
    """
    if len(scores) != len(correct) or not scores:
        return {"aurc": None, "n": 0, "base_risk": None}
    order = sorted(range(len(scores)), key=lambda i: -float(scores[i]))
    ys = [1 if correct[i] else 0 for i in order]
    n = len(ys)
    errs = 0
    total = 0.0
    for k, y in enumerate(ys, start=1):
        errs += 0 if y else 1
        total += errs / k
    return {"aurc": total / n, "n": n, "base_risk": 1.0 - sum(ys) / n,
            "eaurc": total / n - (1.0 - sum(ys) / n)}
