"""CEQA 指标实现（纯 Python，无第三方依赖）。

定义（与 docs/ceqa/eval_design.md、README.md 一致）：

- normalized_match(pred, gold)：繁简/标点/空白归一后互相包含即判对
- char_f1：归一后字符多重集 F1
- tIoU：预测时间区间与 gold 时间区间的交并比；tIoU@0.3 = 命中率
- page_acc@1：Top-1 引用页命中任一 gold 页
- ECR（Evidence Coverage Ratio）：gold 证据被引用证据覆盖的比例
  （时间 IoU≥0.3 或页号相同视为命中）
- CitP（Citation Precision）：引用证据中与 gold 证据匹配的比例；无引用记 0
- 拒答：UQ 上的拒答率、可答题上的误拒率、AbstF1
- ECE：10 箱期望校准误差（仅在“可答+已作答+有置信度”的题上计算）
- 延迟：单问 P50/P95；成本占位（离线时记 0 并标注）

注意：本模块不做判分策略决策（规则/LLM 判分在 providers.Judge），
只提供可复算的度量原语。
"""

from __future__ import annotations

import math
import re
import unicodedata
from collections import Counter
from typing import Iterable, Sequence

# ---------------------------------------------------------------------------
# 文本归一化：NFKC → 小写 → 常用繁→简 → 去标点/空白/符号
# ---------------------------------------------------------------------------
# 说明：不引入 OpenCC（评测环境未安装），下面是覆盖课堂转写常见字的子集映射，
# 非完整繁简转换；README「已知限制」已声明。映射方向：繁体 → 简体。
_T2S_PAIRS = """
個个 們们 這这 來来 會会 說说 對对 時时 間间 為为 與与 從从 還还 過过 後后
裡里 裏里 麼么 嗎吗 於于 並并 將将 給给 讓让 僅仅 現现 實实 當当 務务 樣样
經经 遊游 戲戏 黃黄 標标 種种 類类 變变 級级 狀状 態态 環环 敵敌 軌轨 觀观
點点 線线 圖图 畫画 聲声 語语 詞词 課课 師师 學学 習习 問问 題题 紹绍 講讲
義义 計计 驟骤 論论 驗验 數数 據据 練练 參参 損损 斂敛 預预 測测 輸输 準准
確确 歸归 評评 場场 項项 團团 隊队 員员 負负 責责 劃划 階阶 檢检 試试 報报
檔档 書书 頁页 轉转 寫写 錄录 鐘钟 張张 萬万 億亿 隻只 邊边 內内 開开 關关
啟启 閉闭 結结 繼继 續续 發发 長长 壞坏 錯错 須须 應应 該该 無无 離离 餘余
統统 顯显 區区 處处 總总 認认 識识 討讨 決决 議议 註注 釋释 條条 約约 範范
圍围 編编 碼码 擬拟 歷历 產产 業业 職职 網网 絡络 訓训 視视 頻频 節节 優优
機机 覺觉 別别 證证 則则 佈布 設设 閾阈 積积 連连 調调 幀帧 採采 鍵键 燈灯
績绩 遲迟 誤误 蓋盖 蘊蕴 簡简 體体 換换 單单 幾几 腳脚 暫暂 沒没 夠够 礎础
徵征 係系 繫系 達达 減减 見见 難难 進进 讀读 聽听 許许 術术 藝艺 記记 憶忆
瞭了 併并 臺台 週周 佔占 兩两
"""
# 注：繁體「著」同時承擔「著(zhù)/著(zhe)」，簡體分「著/着」。為避免「顯著→显着」
# 這類錯誤，這裡把簡體「着」單向歸一到「著」（見 _T2S 構造），兩側統一。
_T2S: dict[int, str] = {}
for _pair in _T2S_PAIRS.split():
    assert len(_pair) == 2, f"bad T2S pair: {_pair!r}"
    _T2S[ord(_pair[0])] = _pair[1]
_T2S[ord("着")] = "著"

# 少量短语级替换（单字映射会破坏「甚至」等词，故用短语）
_PHRASE_FIXUPS = (("甚麼", "什么"), ("什麽", "什么"), ("甚麽", "什么"))


def to_simplified(text: str) -> str:
    """常用繁→简（子集映射，幂等近似）。"""
    if not text:
        return ""
    s = unicodedata.normalize("NFKC", str(text))
    for old, new in _PHRASE_FIXUPS:
        s = s.replace(old, new)
    return s.translate(_T2S)


def normalized_text(text: str) -> str:
    """归一化：繁简/大小写/全半角/标点/空白/符号全部抹平，只留文字与数字。"""
    if not text:
        return ""
    s = to_simplified(text).lower()
    out: list[str] = []
    for ch in s:
        if ch.isspace():
            continue
        if unicodedata.category(ch)[0] in ("P", "Z", "S", "C"):
            continue
        out.append(ch)
    return "".join(out)


def normalized_match(pred: str | None, gold: str | None) -> bool:
    """归一后互相包含即判对（空串一律为 False）。"""
    p = normalized_text(pred)
    g = normalized_text(gold)
    if not p or not g:
        return False
    return g in p or p in g


def char_f1(pred: str | None, gold: str | None) -> float:
    """归一后字符多重集 F1。空/空视作 1，单边空视作 0。"""
    p = normalized_text(pred)
    g = normalized_text(gold)
    if not p and not g:
        return 1.0
    if not p or not g:
        return 0.0
    cp, cg = Counter(p), Counter(g)
    overlap = sum((cp & cg).values())
    if overlap <= 0:
        return 0.0
    prec = overlap / len(p)
    rec = overlap / len(g)
    return 2 * prec * rec / (prec + rec)


def answer_match(pred: str | None, gold: str | None, *, f1_threshold: float = 0.6) -> bool:
    """规则判分：归一包含 或 char-F1 ≥ 阈值。"""
    if normalized_match(pred, gold):
        return True
    return char_f1(pred, gold) >= f1_threshold


# ---------------------------------------------------------------------------
# 时间区间 / 页号
# ---------------------------------------------------------------------------
def as_interval(ev: object) -> tuple[float, float]:
    """证据 → (t_start, t_end)；支持 dict 与 (start,end) 元组。"""
    if isinstance(ev, dict):
        s = ev.get("t_start", ev.get("start", 0.0))
        e = ev.get("t_end", ev.get("end", s))
    else:  # tuple/list
        seq = list(ev)  # type: ignore[arg-type]
        s = seq[0] if len(seq) > 0 else 0.0
        e = seq[1] if len(seq) > 1 else s
    s = float(s or 0.0)
    e = float(e if e is not None else s)
    if e < s:
        s, e = e, s
    return s, e


def interval_iou(a: object, b: object) -> float:
    """两个时间区间的交并比；零长度区间按点匹配处理。"""
    a0, a1 = as_interval(a)
    b0, b1 = as_interval(b)
    inter = max(0.0, min(a1, b1) - max(a0, b0))
    union = max(a1, b1) - min(a0, b0)
    if union <= 1e-9:
        return 1.0 if abs(a0 - b0) <= 1e-9 else 0.0
    return max(0.0, min(1.0, inter / union))


def best_tiou(pred_evidence: Sequence[object] | None, gold_evidence: Sequence[object] | None) -> float:
    """所有预测×gold 区间对中的最大 tIoU；任一侧为空返回 0。"""
    if not pred_evidence or not gold_evidence:
        return 0.0
    best = 0.0
    for p in pred_evidence:
        for g in gold_evidence:
            best = max(best, interval_iou(p, g))
    return best


def tiou_hit(
    pred_evidence: Sequence[object] | None,
    gold_evidence: Sequence[object] | None,
    *,
    threshold: float = 0.3,
) -> bool:
    return best_tiou(pred_evidence, gold_evidence) >= threshold


def evidence_page(ev: object) -> int | None:
    if not isinstance(ev, dict):
        return None
    page = ev.get("page")
    if page is None:
        return None
    try:
        return int(page)
    except (TypeError, ValueError):
        return None


def page_acc_at1(pred_evidence: Sequence[object] | None, gold_evidence: Sequence[object] | None) -> bool | None:
    """Top-1 引用页是否命中任一 gold 页；gold 无页号时返回 None（不参与统计）。"""
    gold_pages = {evidence_page(g) for g in (gold_evidence or [])}
    gold_pages.discard(None)
    if not gold_pages:
        return None
    if not pred_evidence:
        return False
    top_page = evidence_page(pred_evidence[0])
    return top_page in gold_pages if top_page is not None else False


def _evidence_hits(p: object, g: object, *, tiou_threshold: float = 0.3) -> bool:
    if interval_iou(p, g) >= tiou_threshold:
        return True
    pp = evidence_page(p)
    gp = evidence_page(g)
    return pp is not None and gp is not None and pp == gp


def ecr(
    pred_evidence: Sequence[object] | None,
    gold_evidence: Sequence[object] | None,
    *,
    tiou_threshold: float = 0.3,
) -> float | None:
    """Evidence Coverage Ratio：gold 证据被覆盖的比例（无 gold 证据返回 None）。"""
    if not gold_evidence:
        return None
    matched = sum(
        1
        for g in gold_evidence
        if any(_evidence_hits(p, g, tiou_threshold=tiou_threshold) for p in (pred_evidence or []))
    )
    return matched / len(gold_evidence)


def citp(
    pred_evidence: Sequence[object] | None,
    gold_evidence: Sequence[object] | None,
    *,
    tiou_threshold: float = 0.3,
) -> float | None:
    """Citation Precision：引用中与 gold 匹配的比例；无引用记 0；无 gold 返回 None。"""
    if not gold_evidence:
        return None
    if not pred_evidence:
        return 0.0
    ok = sum(
        1
        for p in pred_evidence
        if any(_evidence_hits(p, g, tiou_threshold=tiou_threshold) for g in gold_evidence)
    )
    return ok / len(pred_evidence)


# ---------------------------------------------------------------------------
# 拒答 / 校准 / 延迟 / 抽取式解析
# ---------------------------------------------------------------------------
def abstention_metrics(records: Iterable[dict]) -> dict:
    """由逐题记录计算拒答指标。

    records 需含 answerable(bool)/abstained(bool)；error 记录自动跳过。
    - uq_abstain_rate：不可答题上的拒答率（召回）
    - false_abstain_rate：可答题上的误拒率
    - abst_f1：以“拒答”为正类的 F1
    """
    tp = fp = fn = 0
    n_uq = n_ans = n_false_abstain = 0
    for r in records:
        if r.get("error"):
            continue
        abstained = bool(r.get("abstained"))
        if r.get("answerable"):
            n_ans += 1
            if abstained:
                n_false_abstain += 1
                fp += 1
        else:
            n_uq += 1
            if abstained:
                tp += 1
            else:
                fn += 1
    precision = tp / (tp + fp) if (tp + fp) > 0 else None
    recall = tp / (tp + fn) if (tp + fn) > 0 else None
    if precision is None or recall is None:
        f1 = None
    elif precision + recall <= 0:
        f1 = 0.0
    else:
        f1 = 2 * precision * recall / (precision + recall)
    return {
        "n_unanswerable": n_uq,
        "n_answerable": n_ans,
        "tp": tp,
        "fp": fp,
        "fn": fn,
        "uq_abstain_rate": (tp / n_uq) if n_uq else None,
        "false_abstain_rate": (n_false_abstain / n_ans) if n_ans else None,
        "abst_precision": precision,
        "abst_recall": recall,
        "abst_f1": f1,
    }


def ece(records: Iterable[dict], *, n_bins: int = 10) -> dict:
    """期望校准误差 ECE（可答+已作答+有置信度的题）。

    返回 {ece, n, bins:[{bin, n, avg_conf, acc}]}；无样本时 ece=None。
    """
    pairs: list[tuple[float, bool]] = []
    for r in records:
        if r.get("error") or not r.get("answerable") or r.get("abstained"):
            continue
        conf = r.get("confidence")
        if conf is None:
            continue
        try:
            c = float(conf)
        except (TypeError, ValueError):
            continue
        c = min(1.0, max(0.0, c))
        pairs.append((c, bool(r.get("correct"))))
    if not pairs:
        return {"ece": None, "n": 0, "bins": []}
    bins: list[list[tuple[float, bool]]] = [[] for _ in range(n_bins)]
    for c, ok in pairs:
        idx = min(int(c * n_bins), n_bins - 1)
        bins[idx].append((c, ok))
    total = len(pairs)
    ece_val = 0.0
    bin_rows = []
    for i, items in enumerate(bins):
        if not items:
            bin_rows.append({"bin": i, "n": 0, "avg_conf": None, "acc": None})
            continue
        avg_conf = sum(c for c, _ in items) / len(items)
        acc = sum(1 for _, ok in items if ok) / len(items)
        ece_val += (len(items) / total) * abs(acc - avg_conf)
        bin_rows.append({"bin": i, "n": len(items), "avg_conf": avg_conf, "acc": acc})
    return {"ece": ece_val, "n": total, "bins": bin_rows}


def percentile(values: Iterable[float], p: float) -> float | None:
    """线性插值分位数（p ∈ [0,100]）；空序列返回 None。"""
    v = sorted(float(x) for x in values)
    n = len(v)
    if n == 0:
        return None
    if n == 1:
        return v[0]
    pos = (n - 1) * p / 100.0
    lo = int(math.floor(pos))
    hi = min(lo + 1, n - 1)
    frac = pos - lo
    return v[lo] + (v[hi] - v[lo]) * frac


def latency_summary(values: Iterable[float]) -> dict:
    vals = [float(v) for v in values]
    if not vals:
        return {"n": 0, "mean_ms": None, "p50_ms": None, "p95_ms": None}
    return {
        "n": len(vals),
        "mean_ms": sum(vals) / len(vals),
        "p50_ms": percentile(vals, 50),
        "p95_ms": percentile(vals, 95),
    }


def cost_placeholder(tokens_prompt: int = 0, tokens_completion: int = 0, price_per_1k_cny: float = 0.0) -> dict:
    """成本占位：无 API 时 token=0、cost=0，并显式标注 offline。"""
    tokens = int(tokens_prompt or 0) + int(tokens_completion or 0)
    cost = tokens / 1000.0 * float(price_per_1k_cny or 0.0)
    return {
        "tokens_prompt": int(tokens_prompt or 0),
        "tokens_completion": int(tokens_completion or 0),
        "prompt": int(tokens_prompt or 0),
        "completion": int(tokens_completion or 0),
        "tokens_total": tokens,
        "price_per_1k_cny": float(price_per_1k_cny or 0.0),
        "cost_cny": round(cost, 6),
        "note": "offline: no external API call; cost recorded as 0" if tokens == 0 else "",
    }


_TIME_RANGE_RE = re.compile(
    r"(\d+(?:\.\d+)?)\s*(?:s|秒|sec(?:ond)?s?|秒钟)?\s*(?:-|–|—|~|～|至|到)\s*"
    r"(\d+(?:\.\d+)?)\s*(?:s|秒|sec(?:ond)?s?|秒钟)?",
    re.IGNORECASE,
)
_TIME_POINT_RE = re.compile(r"(\d+(?:\.\d+)?)\s*(?:s|秒)(?![\u4e00-\u9fff])", re.IGNORECASE)
_PAGE_RE = re.compile(r"第\s*(\d+)\s*[页頁]|page\s*(\d+)", re.IGNORECASE)


def extract_intervals_from_text(text: str | None) -> list[dict]:
    """从自由文本中抽取时间区间（用于 B1—B3 这类无结构化证据的系统）。"""
    if not text:
        return []
    out: list[dict] = []
    for m in _TIME_RANGE_RE.finditer(text):
        s, e = float(m.group(1)), float(m.group(2))
        if e >= s:
            out.append({"t_start": s, "t_end": e, "page": None, "text": m.group(0)})
    if not out:
        for m in _TIME_POINT_RE.finditer(text):
            x = float(m.group(1))
            out.append({"t_start": x, "t_end": x, "page": None, "text": m.group(0)})
    return out


def extract_pages_from_text(text: str | None) -> list[int]:
    if not text:
        return []
    pages: list[int] = []
    for m in _PAGE_RE.finditer(text):
        val = m.group(1) or m.group(2)
        if val is not None:
            pages.append(int(val))
    return pages


# ---------------------------------------------------------------------------
# 单题打分
# ---------------------------------------------------------------------------
def task_correct(
    *,
    answerable: bool,
    task_type: str,
    answer_match_value: bool,
    tiou_hit_value: bool,
    abstained: bool,
) -> bool:
    """任务相关“是否答对”口径。

    - UQ：拒答即对（需要系统明确 abstain）
    - 可答题拒答：视为未作答，判错（即使拒答话术里复述了正确证据也不算答对）
    - TQ：答案匹配 或 引用时间 tIoU@0.3 命中
    - 其他可答题：答案匹配
    """
    if not answerable:
        return bool(abstained)
    if abstained:
        return False
    if task_type == "TQ":
        return bool(answer_match_value or tiou_hit_value)
    return bool(answer_match_value)


def score_item(record: dict, *, answer_match_value: bool | None = None, f1_threshold: float = 0.6) -> dict:
    """对一条逐题记录计算全部单题指标（不修改入参）。

    record 需含：pred_answer, gold_answer, pred_evidence, gold_evidence,
    answerable, task_type, abstained。

    口径：可答题若 abstained，则答案匹配记 False、char-F1 记 0、引用证据按空处理
    （拒答话术里的“最接近证据”不算作答引用）。
    """
    pred = record.get("pred_answer") or ""
    gold = record.get("gold_answer") or ""
    pred_ev = record.get("pred_evidence") or []
    gold_ev = record.get("gold_evidence") or []
    abstained = bool(record.get("abstained"))
    answerable = bool(record.get("answerable", True))
    abstained_on_answerable = answerable and abstained

    if abstained_on_answerable:
        effective_pred_ev: list = []
        am = False
        f1 = 0.0
    else:
        effective_pred_ev = list(pred_ev)
        am = (
            answer_match(pred, gold, f1_threshold=f1_threshold)
            if answer_match_value is None
            else bool(answer_match_value)
        )
        f1 = char_f1(pred, gold)
    best = best_tiou(effective_pred_ev, gold_ev)
    hit = best >= 0.3
    page = page_acc_at1(effective_pred_ev, gold_ev)
    coverage = ecr(effective_pred_ev, gold_ev)
    citation_precision = citp(effective_pred_ev, gold_ev)
    correct = task_correct(
        answerable=answerable,
        task_type=str(record.get("task_type") or ""),
        answer_match_value=am,
        tiou_hit_value=hit,
        abstained=abstained,
    )
    return {
        "answer_match": am,
        "char_f1": round(f1, 6),
        "best_tiou": round(best, 6),
        "tiou_hit03": hit,
        "page_acc1": page,
        "ecr": None if coverage is None else round(coverage, 6),
        "citp": None if citation_precision is None else round(citation_precision, 6),
        "correct": correct,
    }
