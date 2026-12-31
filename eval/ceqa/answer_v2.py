"""answer_v2 —— 抽取式短答案器（纯标准库，不调 API）。

动机（实测）：
- 现有 `b5_prf` 的答案是把 top-2 证据文本各截 80 字直接拼接（`" ，".join(...[:80])`），
  长度中位数正好 160/161 字符；而 gold 答案中位长度 7—19 字符。
- 因此答案失败的主因不是检索（ECR=0.992），而是"从来没有真正抽取过答案"。

做法：
1. 从 top-N 证据文本（text / page_text）切出候选片段：按结构标记与标点切分；
2. 每个候选打分 = 问题词覆盖（字符 bigram、按语料逆频率加权）
   + 证据分位置先验 + 长度先验（贴近 gold 答案长度分布）− 噪声样式惩罚；
3. 题型分流：TQ 额外给出"约 a—b 秒"形式；UQ 不做特殊处理（拒答由 ECG 路径负责）。

本模块只做"文本 → 短答案"，不依赖评测标签；IDF 语料由调用方传入全课转写文本，
避免使用任何测试集标注（无标签泄漏）。
"""

from __future__ import annotations

import math
import re
from collections import Counter
from dataclasses import dataclass, field
from typing import Iterable, Sequence

# 结构标记（场景摘要格式：第N页｜标题：…｜摘要：…｜要点：…；OCR：…）
_STRUCT_RE = re.compile(r"(第\s*\d+\s*页\s*[：:]?|标题\s*[：:]|摘要\s*[：:]|要点\s*[：:]|OCR\s*[：:]|SCORE\s*[：:])")
_SPLIT_RE = re.compile(r"[。！？；\n\r]+|[，、,;!?]|｜|\|/")
_PUNCT_RE = re.compile(r"[^\w\u4e00-\u9fff]+")

# 问题里的疑问/功能词：不参与覆盖度打分
_QSTOP = set(
    "的了是在和与及或吗呢吧啊什么哪个哪些怎样怎么如何为什么多少几第几秒时候时间课程片段讲解"
    "说讲提到出现请问一下是否能不能可以会要有无这那其吗"
)
_HEADER_HINTS = ("课程", "片段", "幻灯片", "本章", "本节", "小结", "谢谢", "回顾", "目录")

DEFAULT_CFG: dict = {
    "top_n": 4,
    "min_len": 3,
    "max_len": 28,
    "target_len": 10,
    "len_sigma": 9.0,
    "w_query": 1.0,
    "w_prior": 0.35,
    "w_len": 0.45,
    "w_noise": 1.2,
    "w_header": 0.6,
    "w_digit_only": 1.5,
}


@dataclass
class Candidate:
    text: str
    source_idx: int
    modality: str
    score: float = 0.0
    parts: dict = field(default_factory=dict)


def _clean(text: str) -> str:
    t = _STRUCT_RE.sub(" ", str(text or ""))
    t = t.replace("？", "?").replace("！", "!").replace("：", ":")
    return re.sub(r"\s+", " ", t).strip()


def _segments(text: str) -> list[str]:
    """切候选片段：先按结构标记切，再按标点/竖线切。"""
    out: list[str] = []
    for chunk in _STRUCT_RE.split(str(text or "")):
        if not chunk or _STRUCT_RE.fullmatch(chunk):
            continue
        for piece in _SPLIT_RE.split(chunk):
            p = re.sub(r"\s+", "", piece or "")
            if p:
                out.append(p)
    return out


def _content_bigrams(text: str) -> list[str]:
    """问题词元：汉字/字母 bigram，去掉纯疑问功能词。"""
    s = _PUNCT_RE.sub("", str(text or ""))
    s = "".join(ch for ch in s if ch not in _QSTOP)
    if len(s) < 2:
        return [s] if s else []
    return [s[i : i + 2] for i in range(len(s) - 1)]


class IdfCorpus:
    """在"转写 + 场景文本"上统计 bigram 逆频率（不使用任何标签）。"""

    def __init__(self, documents: Iterable[str]) -> None:
        df: Counter = Counter()
        n = 0
        for doc in documents:
            n += 1
            seen = {b for b in _content_bigrams(doc)}
            df.update(seen)
        self.n = max(1, n)
        self.df = df

    def idf(self, bigram: str) -> float:
        return math.log((self.n + 1.0) / (self.df.get(bigram, 0) + 1.0)) + 1.0


def _evidence_texts(ev: dict) -> list[tuple[str, str]]:
    out: list[tuple[str, str]] = []
    for key, modality in (("text", "asr"), ("page_text", "page")):
        v = ev.get(key)
        if v:
            out.append((str(v), modality))
    return out


def candidates(evidence: Sequence[dict], *, cfg: dict | None = None) -> list[Candidate]:
    c = {**DEFAULT_CFG, **(cfg or {})}
    out: list[Candidate] = []
    seen: set[str] = set()
    for idx, ev in enumerate(list(evidence)[: int(c["top_n"])]):
        for text, modality in _evidence_texts(ev):
            for seg in _segments(text):
                if seg in seen:
                    continue
                if not (int(c["min_len"]) <= len(seg) <= int(c["max_len"]) * 2):
                    continue
                seen.add(seg)
                out.append(Candidate(text=seg, source_idx=idx, modality=modality))
    return out


def score_candidates(
    question: str,
    cands: list[Candidate],
    evidence: Sequence[dict],
    idf: IdfCorpus | None = None,
    *,
    cfg: dict | None = None,
) -> list[Candidate]:
    c = {**DEFAULT_CFG, **(cfg or {})}
    qgrams = _content_bigrams(question)
    if not qgrams:
        return cands
    total_w = sum((idf.idf(g) if idf else 1.0) for g in qgrams) or 1.0

    for cand in cands:
        grams = set(_content_bigrams(cand.text))
        cover = sum((idf.idf(g) if idf else 1.0) for g in qgrams if g in grams) / total_w

        # 证据位置先验：靠前证据、高融合分的证据更可信
        ev = evidence[cand.source_idx] if cand.source_idx < len(evidence) else {}
        ev_score = float(ev.get("score") or 0.0)
        prior = (1.0 / (1.0 + cand.source_idx)) * (0.5 + 0.5 * min(1.0, ev_score))

        # 长度先验：贴近 gold 答案长度分布（中位 ~10 字）
        z = (len(cand.text) - float(c["target_len"])) / float(c["len_sigma"])
        len_score = math.exp(-0.5 * z * z)

        # 噪声惩罚
        noise = 0.0
        if re.fullmatch(r"[\d\s.:：\-—~～]+", cand.text):
            noise += float(c["w_digit_only"])
        if len(_PUNCT_RE.sub("", cand.text)) < int(c["min_len"]):
            noise += 1.0
        if any(h in cand.text for h in _HEADER_HINTS) and len(cand.text) <= 8:
            noise += float(c["w_header"])
        if "?" in cand.text:
            noise += 0.5

        cand.parts = {"cover": cover, "prior": prior, "len": len_score, "noise": noise}
        cand.score = (
            float(c["w_query"]) * cover
            + float(c["w_prior"]) * prior
            + float(c["w_len"]) * len_score
            - float(c["w_noise"]) * noise
        )
    cands.sort(key=lambda x: (-x.score, len(x.text)))
    return cands


def _fmt_time(ev: dict) -> str | None:
    try:
        s = float(ev.get("t_start"))
        e = float(ev.get("t_end"))
    except (TypeError, ValueError):
        return None
    if e < s:
        s, e = e, s
    return f"约 {s:.0f}—{e:.0f} 秒"


def extract_answer(
    question: str,
    task_type: str,
    evidence: Sequence[dict],
    idf: IdfCorpus | None = None,
    *,
    cfg: dict | None = None,
    tq_time_first: bool = True,
) -> dict:
    """返回 {"answer", "span", "source_idx", "score", "candidates"}。"""
    c = {**DEFAULT_CFG, **(cfg or {})}
    cands = candidates(evidence, cfg=c)
    ranked = score_candidates(question, cands, evidence, idf, cfg=c)

    t = str(task_type or "").upper()
    if t == "TQ" and tq_time_first and evidence:
        tm = _fmt_time(evidence[0])
        if tm:
            return {
                "answer": tm,
                "span": tm,
                "source_idx": 0,
                "score": 1.0,
                "n_candidates": len(ranked),
                "kind": "time_format",
            }

    if not ranked:
        # 退化：没有任何可用片段时，取 top-1 证据前 max_len 字
        fallback = ""
        for ev in list(evidence)[:1]:
            for text, _ in _evidence_texts(ev):
                fallback = _clean(text)[: int(c["max_len"])]
                break
        return {"answer": fallback, "span": fallback, "source_idx": 0, "score": 0.0,
                "n_candidates": 0, "kind": "fallback"}

    best = ranked[0]
    return {
        "answer": best.text,
        "span": best.text,
        "source_idx": best.source_idx,
        "score": best.score,
        "n_candidates": len(ranked),
        "kind": "span",
        "parts": best.parts,
        "runner_up": ranked[1].text if len(ranked) > 1 else None,
    }
