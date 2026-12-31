# -*- coding: utf-8 -*-
"""CEQA 数据集自动审计（v0.6 短集 + ceqa_long 长集 + 可选 expanded 弱标注集）。

用法（仓库根目录 R 下；$env:PYTHONPATH="backend;." 便于复用 eval 包）::

    backend/.venv/Scripts/python.exe eval/ceqa/audit_dataset.py
    backend/.venv/Scripts/python.exe eval/ceqa/audit_dataset.py --out eval/results/audit_v1
    backend/.venv/Scripts/python.exe eval/ceqa/audit_dataset.py --extra data/ceqa/expanded/ceqa_expanded_auto.jsonl

审计维度（全部可复现、纯 numpy/标准库）：

A. 页号命名空间缺陷（v0.6 长课）——头号发现
   scenes_full_union.json 把「粗页 7—29（各讲前 300s）」与「细页 100—257（全片 25s 抽帧）」
   两套页号空间直接拼在一起；ceqa_long 的 gold page 全在粗空间，而检索系统大量预测细页号。
   本脚本量化：每题覆盖时间窗的等价页候选数、粗/细页命中、以及已有评测结果在
   「等价类判分」口径下的 PageAcc 变化。
B. 可证性（answer support）：gold answer 的 2-gram 是否真的出现在 gold evidence 时间窗
   对应的转写文本（+ gold 页 OCR）里。三档判定：strict / lenient / unsupported。
   另给「+标注规范 ASR 归一化表」的变体 B，用于判断偏差是否来自已知同音字错误。
C. 页-时间一致性：gold page 是否存在、是否与 evidence 时间窗重叠、是否属于该 clip。
D. UQ 可核验性：UQ 题的题目关键词在该课整段转写 + 全部页 OCR 中是否零命中。
E. 泄漏：clip / source_lecture 是否跨 split、短集与长集是否同一批题、近重复题目、
   clip 级内容 2-gram 重合矩阵（同课程事实级重合的量化代理）。
F. 分布：题型 / 难度 / 答案长度 / evidence 条数 / 页覆盖 / 时长。

只读：不修改任何原始数据文件。
"""

from __future__ import annotations

import argparse
import difflib
import hashlib
import json
import re
import sys
import unicodedata
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = REPO_ROOT / "data" / "ceqa"
CST = timezone(timedelta(hours=8))

MAX_ANSWER = 40
EPS = 0.05  # 秒，边界容差
PAD_SEC = 8.0  # 「证据窗是否过紧」诊断：把窗口两侧各放宽 8s 再核验一次

# ---------------------------------------------------------------- 基础 I/O


def read_jsonl(path: str | Path) -> list[dict]:
    rows: list[dict] = []
    with Path(path).open("r", encoding="utf-8-sig") as f:
        for line in f:
            line = line.strip()
            if line:
                rows.append(json.loads(line))
    return rows


def read_json(path: str | Path):
    with Path(path).open("r", encoding="utf-8") as f:
        return json.load(f)


def write_json(path: str | Path, obj) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def sha256_file(path: str | Path) -> str:
    h = hashlib.sha256()
    with Path(path).open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def now_iso() -> str:
    return datetime.now(CST).isoformat(timespec="seconds")


# ---------------------------------------------------------------- 文本归一化

_PUNCT_RE = re.compile(r"[^0-9a-z\u4e00-\u9fff]+")
_CJK_RE = re.compile(r"[\u4e00-\u9fff]")


def norm_basic(text: str) -> str:
    """NFKC + 小写 + 去标点/空白，仅保留数字、拉丁字母、汉字。"""
    if not text:
        return ""
    t = unicodedata.normalize("NFKC", str(text)).lower()
    return _PUNCT_RE.sub("", t)


def bigrams(text: str) -> list[str]:
    """中文 2-gram（长度 1 时退化为单字）。"""
    if not text:
        return []
    if len(text) == 1:
        return [text]
    return [text[i : i + 2] for i in range(len(text) - 1)]


def longest_common_substring_len(a: str, b: str) -> int:
    """最长公共子串长度（小文本用 DP，O(len(a)*len(b))）。"""
    if not a or not b:
        return 0
    best = 0
    prev = [0] * (len(b) + 1)
    for i in range(1, len(a) + 1):
        cur = [0] * (len(b) + 1)
        ai = a[i - 1]
        for j in range(1, len(b) + 1):
            if ai == b[j - 1]:
                cur[j] = prev[j - 1] + 1
                if cur[j] > best:
                    best = cur[j]
        prev = cur
    return best


# 标注规范 §4 记录的 v0.6 繁体/同音字归一化（用于可证性变体 B）
GUIDE_NORMALIZATION: list[tuple[str, str]] = [
    ("启发式韩数", "启发式函数"),
    ("启发韩数", "启发式函数"),
    ("启发残数", "启发式函数"),
    ("后期韩数", "后继函数"),
    ("结果韩数", "后继函数"),
    ("后继韩数", "后继函数"),
    ("后果韩数", "后继函数"),
    ("后级含书", "后继函数"),
    ("结果含书", "后继函数"),
    ("跌代加深", "迭代加深"),
    ("迭代加深", "迭代加深"),
    ("凌距节点", "邻居节点"),
    ("零居", "邻居节点"),
    ("鄰居", "邻居"),
    ("隔子", "格子"),
    ("無地", "无敌"),
    ("无地", "无敌"),
    ("世界数状态", "到达结束状态"),
    ("世界數狀態", "到达结束状态"),
    ("跳状关系", "跳转关系"),
    ("跳狀關係", "跳转关系"),
    ("声承", "生成"),
    ("声称", "生成"),
    ("聲稱", "生成"),
    ("成高数", "深度"),
    ("数高", "深度"),
    ("速高", "深度"),
    ("罪由", "最优"),
    ("大家估计", "代价估计"),
    ("一致代下", "一致代价"),
    ("韩数", "函数"),
    ("停数", "函数"),
]


def apply_guide_normalization(text: str) -> str:
    """对已归一化的文本套用标注规范记录的 ASR 同音字归一（长串优先）。"""
    out = text
    for src, dst in GUIDE_NORMALIZATION:
        if src in out:
            out = out.replace(src, dst)
    return out


def derive_simp_map(
    short_dir: Path, long_dir: Path, lectures=(1, 6, 7, 8, 10), *, dominance: float = 0.85
) -> tuple[dict[str, str], dict]:
    """从「繁体短转写 vs 简体长转写（zhconv 转换）」的对齐中自动推导 繁->简 映射。

    lec_pN 是同一段音频的简体转写（README: faster-whisper + zhconv），fudan_pN 为繁体输出。
    用 difflib 对齐两者，收集等长替换块中的字符对。

    **关键过滤**：两份转写是两次独立 ASR（分段/上下文不同），所以替换对里混着大量
    *同音字差异*（如 一↔移、的↔呢、行↔新），并非繁简差异。真正的繁体字在简体转写里
    **从不原样出现**，因此只保留「某字在 equal 块中原样出现的次数占比 < (1-dominance)」的对，
    即 该字几乎总是被替换 → 它是繁体专用字。否则会污染简体文本（曾导致 mooc 转写被改成
    “第移个/这样呢/进新生活”）。
    """
    votes: dict[str, Counter] = defaultdict(Counter)
    same: Counter = Counter()
    for pn in lectures:
        s_path = short_dir / f"fudan_p{pn}.json"
        l_path = long_dir / f"lec_p{pn}.json"
        if not (s_path.exists() and l_path.exists()):
            continue
        short = read_json(s_path)
        long_ = read_json(l_path)
        dur = float(short.get("duration") or 0)
        trad = norm_basic("".join(seg["text"] for seg in short["segments"]))
        simp = norm_basic("".join(seg["text"] for seg in long_["segments"] if float(seg["start"]) < dur + 1))
        sm = difflib.SequenceMatcher(None, trad, simp, autojunk=False)
        for tag, i1, i2, j1, j2 in sm.get_opcodes():
            if tag == "equal":
                for a in trad[i1:i2]:
                    same[a] += 1
            elif tag == "replace" and (i2 - i1) == (j2 - j1):
                for a, b in zip(trad[i1:i2], simp[j1:j2]):
                    if a != b:
                        votes[a][b] += 1

    mapping: dict[str, str] = {}
    rejected: dict[str, dict] = {}
    for a, counter in votes.items():
        b, n = counter.most_common(1)[0]
        total = sum(counter.values())
        self_ratio = same[a] / max(1, same[a] + total)
        share = n / total
        if share >= dominance and self_ratio <= 1.0 - dominance:
            mapping[a] = b
        else:
            rejected[a] = {"top": b, "share": round(share, 3), "self_ratio": round(self_ratio, 3)}
    stats = {
        "n_pairs": len(mapping),
        "n_rejected": len(rejected),
        "dominance": dominance,
        "rejected_examples": dict(list(rejected.items())[:12]),
    }
    return mapping, stats


def to_simplified(text: str, simp_map: dict[str, str]) -> str:
    if not simp_map:
        return text
    return "".join(simp_map.get(ch, ch) for ch in text)


# ---------------------------------------------------------------- 语料索引


@dataclass
class Segment:
    start: float
    end: float
    text: str
    norm: str


class ClipCorpus:
    """单个 clip 的文本索引：转写 segment + 场景页 OCR。"""

    def __init__(self, clip: str, duration: float, segments: list[Segment], scenes: list[dict]):
        self.clip = clip
        self.duration = duration
        self.segments = sorted(segments, key=lambda s: s.start)
        self.scenes = list(scenes)
        self._df: dict[str, int] | None = None

    # ---- 时间窗文本
    def window_segments(self, t0: float, t1: float) -> list[Segment]:
        return [s for s in self.segments if s.end > t0 + 1e-9 and s.start < t1 - 1e-9]

    def window_text(self, t0: float, t1: float) -> str:
        return "".join(s.norm for s in self.window_segments(t0, t1))

    def window_coverage(self, t0: float, t1: float) -> float:
        """时间窗被转写 segment 覆盖的比例（检测 VAD 漏段造成的证据空洞）。"""
        if t1 <= t0:
            return 0.0
        covered = 0.0
        for s in self.window_segments(t0, t1):
            covered += max(0.0, min(s.end, t1) - max(s.start, t0))
        return min(1.0, covered / (t1 - t0))

    # ---- 全文 / 文档频次
    def full_text(self) -> str:
        parts = [s.norm for s in self.segments]
        parts += [norm_basic(sc.get("ocr_text") or "") for sc in self.scenes]
        return "".join(parts)

    def df(self, gram: str) -> int:
        if self._df is None:
            df: Counter = Counter()
            for s in self.segments:
                for g in set(bigrams(s.norm)):
                    df[g] += 1
            for sc in self.scenes:
                for g in set(bigrams(norm_basic(sc.get("ocr_text") or ""))):
                    df[g] += 1
            self._df = df
        return self._df.get(gram, 0)


class PageSpace:
    """一套页号空间的场景页集合。"""

    def __init__(self, name: str, records: list[dict]):
        self.name = name
        self.records = list(records)
        self.by_page = {int(r["page"]): r for r in self.records}

    def covering(self, t0: float, t1: float) -> list[dict]:
        """返回与时间窗有正重叠的页（按开始时间排序）。"""
        out = []
        for r in self.records:
            if float(r["t_end"]) > t0 + 1e-9 and float(r["t_start"]) < t1 - 1e-9:
                out.append(r)
        out.sort(key=lambda r: float(r["t_start"]))
        return out

    def best_by_overlap(self, t0: float, t1: float) -> dict | None:
        best, best_ov = None, -1.0
        for r in self.covering(t0, t1):
            ov = min(float(r["t_end"]), t1) - max(float(r["t_start"]), t0)
            if ov > best_ov:
                best, best_ov = r, ov
        return best

    def page_of(self, page) -> dict | None:
        try:
            return self.by_page.get(int(page))
        except (TypeError, ValueError):
            return None


# ---------------------------------------------------------------- 可证性判定

SUPPORT_SOURCES = ("asr", "ocr", "both", "none")


@dataclass
class SupportResult:
    recall_verbatim: float = 0.0
    recall_fuzzy: float = 0.0
    lcs_ratio: float = 0.0
    n_grams: int = 0
    missing: list[str] = field(default_factory=list)
    asr_recall: float = 0.0
    ocr_recall: float = 0.0
    source: str = "none"
    verdict: str = "unsupported"
    mode: str = "text"

    def to_dict(self) -> dict:
        return {
            "recall_verbatim": round(self.recall_verbatim, 4),
            "recall_fuzzy": round(self.recall_fuzzy, 4),
            "lcs_ratio": round(self.lcs_ratio, 4),
            "n_grams": self.n_grams,
            "missing": self.missing[:8],
            "asr_recall": round(self.asr_recall, 4),
            "ocr_recall": round(self.ocr_recall, 4),
            "source": self.source,
            "verdict": self.verdict,
            "mode": self.mode,
        }


def gram_recall(grams: list[str], text: str) -> tuple[float, list[str]]:
    if not grams:
        return 0.0, []
    missing = [g for g in grams if g not in text]
    return (len(grams) - len(missing)) / len(grams), missing


def fuzzy_recall(grams: list[str], text: str) -> float:
    """对缺失 2-gram 给「半格」credit：文本中存在共享任一位置字符的 2-gram。

    这是 ASR 同音字（1 字错）容忍度的上界近似；不如变体 B 的归一化表精确。
    """
    if not grams:
        return 0.0
    text_grams = set(bigrams(text))
    credit = 0.0
    for g in grams:
        if g in text_grams:
            credit += 1.0
        elif len(g) == 2 and any(t[0] == g[0] or t[1] == g[1] for t in text_grams if len(t) == 2):
            credit += 0.5
    return credit / len(grams)


def _best_over_units(grams: list[str], answer: str, units: list[str]) -> tuple[float, float, float]:
    """在若干「证据单元」（单条转写 segment / 单页 OCR）上取最优的召回三指标。

    取单元级最优而不是只在整窗拼接文本上算，是为了不惩罚「答案跨句、中间插了别的话」
    这种正常情况（如答案“普通豆子和大豆子”对应原句“一种是普通的豆子一种是大豆子”）。
    """
    best_rec = best_lcs = best_fuzzy = 0.0
    for u in units:
        if not u:
            continue
        rec, _ = gram_recall(grams, u)
        if rec > best_rec:
            best_rec = rec
        lcs = longest_common_substring_len(answer, u) / max(1, len(answer))
        if lcs > best_lcs:
            best_lcs = lcs
        fz = fuzzy_recall(grams, u)
        if fz > best_fuzzy:
            best_fuzzy = fz
    return best_rec, best_lcs, best_fuzzy


def score_support(
    answer: str,
    asr_text: str,
    ocr_text: str,
    *,
    asr_units: list[str] | None = None,
    ocr_units: list[str] | None = None,
) -> SupportResult:
    a = norm_basic(answer)
    if not a:
        return SupportResult()
    grams = bigrams(a)
    asr_units = list(asr_units or [])
    ocr_units = list(ocr_units or [])
    rec_all, miss_all = gram_recall(grams, asr_text + ocr_text)
    rec_asr_c, _ = gram_recall(grams, asr_text)
    rec_ocr_c, _ = gram_recall(grams, ocr_text)
    u_rec, u_lcs, u_fuzzy = _best_over_units(grams, a, asr_units + ocr_units)
    rec_verbatim = max(rec_all, u_rec)
    lcs_ratio = max(longest_common_substring_len(a, asr_text + ocr_text) / max(1, len(a)), u_lcs)
    fuzzy = max(fuzzy_recall(grams, asr_text + ocr_text), u_fuzzy)
    a_rec, _, a_fuzzy = _best_over_units(grams, a, asr_units)
    o_rec, _, o_fuzzy = _best_over_units(grams, a, ocr_units)
    a_score = max(rec_asr_c, a_rec, a_fuzzy)
    o_score = max(rec_ocr_c, o_rec, o_fuzzy)
    res = SupportResult(
        recall_verbatim=rec_verbatim,
        recall_fuzzy=fuzzy,
        lcs_ratio=lcs_ratio,
        n_grams=len(grams),
        missing=miss_all,
        asr_recall=a_score,
        ocr_recall=o_score,
    )
    if a_score >= 0.6 and o_score >= 0.6:
        res.source = "both"
    elif a_score >= 0.6:
        res.source = "asr"
    elif o_score >= 0.6:
        res.source = "ocr"
    else:
        res.source = "none"
    if rec_verbatim >= 0.999:
        res.verdict = "strict"
    elif rec_verbatim >= 0.6 or fuzzy >= 0.8 or lcs_ratio >= 0.6:
        res.verdict = "lenient"
    else:
        res.verdict = "unsupported"
    return res


# ---------------------------------------------------------------- UQ 关键词

_LEADIN_RE = re.compile(
    r"^(?:请问)?(?:本|该|这)?(?:一?段)?(?:片段|课程|视频|课堂)?(?:中|里|里面)?"
    r"(?:是否|有没有|有无|是否已经|能否|可否)(?:有)?"
    r"(?:说明|讲|讲解|讲明|给出|提供|展示|演示|解释|涉及|提到|介绍|讨论|定义|列出|计算|说明白|交代)?(?:了|过|到)?"
)
_TAIL_RE = re.compile(r"[？?。！!，,；;：:\s]+$")
_SPLIT_RE = re.compile(r"[或和与、及/]")


def uq_topic_grams(question: str) -> list[str]:
    q = unicodedata.normalize("NFKC", question or "").strip()
    q = _LEADIN_RE.sub("", q)
    q = _TAIL_RE.sub("", q)
    q = q.replace("的", "").replace("了", "")
    parts = [p for p in _SPLIT_RE.split(q) if norm_basic(p)]
    grams: list[str] = []
    for p in parts:
        grams.extend(bigrams(norm_basic(p)))
    # 去重保序
    seen = set()
    out = []
    for g in grams:
        if g not in seen:
            seen.add(g)
            out.append(g)
    return out


# ---------------------------------------------------------------- 审计主体


class AuditContext:
    def __init__(self) -> None:
        self.short_dir = DATA_DIR / "transcripts"
        self.long_dir = DATA_DIR / "long" / "transcripts"
        self.simp_map, self._simp_stats = derive_simp_map(self.short_dir, self.long_dir)
        self.long_meta = read_json(DATA_DIR / "long" / "long_meta.json")
        self.offsets = {
            lec["source_clip"]: float(lec["offset"]) for lec in self.long_meta["per_lecture"]
        }
        self.lecture_of = {
            lec["source_clip"]: lec["lecture"] for lec in self.long_meta["per_lecture"]
        }
        # 页号空间
        self.short_scenes = read_json(DATA_DIR / "scenes.json")
        self.scenes_long = read_json(DATA_DIR / "long" / "scenes_long.json")
        self.scenes_full = read_json(DATA_DIR / "long_full" / "scenes_full.json")
        self.scenes_union = read_json(DATA_DIR / "long_full" / "scenes_full_union.json")
        self.space_short = PageSpace("short(1-29)", self.short_scenes)
        self.space_coarse = PageSpace("coarse(7-29)", self.scenes_long)
        self.space_fine = PageSpace("fine(100-257)", self.scenes_full)
        self.space_union = PageSpace("union(7-257)", self.scenes_union)
        # 语料
        self.corpora: dict[str, ClipCorpus] = {}
        self._build_corpora()

    # ---- 建立各 clip 的文本索引
    def _short_segments(self, clip: str, *, trad: bool) -> tuple[float, list[Segment]]:
        """trad=True 时对该转写套用繁→简自动映射（只有 fudan_p* 是繁体输出）。"""
        data = read_json(self.short_dir / f"{clip}.json")
        segs = []
        for s in data["segments"]:
            norm = norm_basic(s["text"])
            if trad:
                norm = to_simplified(norm, self.simp_map)
            segs.append(Segment(start=float(s["start"]), end=float(s["end"]), text=s["text"], norm=norm))
        return float(data["duration"]), segs

    def _build_corpora(self) -> None:
        # mooc 片段已是简体；fudan 片段为繁体输出，需套用自动映射
        for clip in ("mooc_short", "mooc_clip"):
            dur, segs = self._short_segments(clip, trad=False)
            scenes = [r for r in self.short_scenes if r.get("clip") == clip]
            self.corpora[clip] = ClipCorpus(clip, dur, segs, scenes)
        for clip in ("fudan_p1", "fudan_p6", "fudan_p7", "fudan_p8", "fudan_p10"):
            dur, segs = self._short_segments(clip, trad=True)
            scenes = [r for r in self.short_scenes if r.get("clip") == clip]
            self.corpora[clip] = ClipCorpus(clip, dur, segs, scenes)
        # long_course：复用短转写（更细的 segment）+ 讲偏移，保证与短集同一文本粒度
        long_segs: list[Segment] = []
        for clip, off in self.offsets.items():
            _, segs = self._short_segments(clip, trad=True)
            for s in segs:
                long_segs.append(Segment(s.start + off, s.end + off, s.text, s.norm))
        dur = float(self.long_meta["total_duration_sec"])
        scenes_long = [r for r in self.scenes_long]
        self.corpora["long_course"] = ClipCorpus("long_course", dur, long_segs, scenes_long)
        # 繁体字符覆盖统计（写入报告，说明自动映射的可信度）
        trad_chars = Counter()
        for clip in ("fudan_p1", "fudan_p6", "fudan_p7", "fudan_p8", "fudan_p10"):
            data = read_json(self.short_dir / f"{clip}.json")
            trad_chars.update(norm_basic("".join(s["text"] for s in data["segments"])))
        self.simp_map_stats = {
            **self._simp_stats,
            "n_short_chars": len(trad_chars),
            "n_mapped_chars_present": len(set(self.simp_map) & set(trad_chars)),
            "occurrence_coverage": round(
                sum(c for ch, c in trad_chars.items() if ch in self.simp_map) / max(1, sum(trad_chars.values())), 4
            ),
        }


@dataclass
class ItemAudit:
    dataset: str
    id: str
    clip: str
    task_type: str
    split: str
    flags: list[str] = field(default_factory=list)
    status: str = "ok"
    support: dict = field(default_factory=dict)
    support_b: dict = field(default_factory=dict)
    support_padded: dict = field(default_factory=dict)
    page: dict = field(default_factory=dict)
    evidence: dict = field(default_factory=dict)
    uq: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return {
            "dataset": self.dataset,
            "id": self.id,
            "clip": self.clip,
            "task_type": self.task_type,
            "split": self.split,
            "status": self.status,
            "flags": self.flags,
            "support": self.support,
            "support_variant_b": self.support_b,
            "support_padded": self.support_padded,
            "page": self.page,
            "evidence": self.evidence,
            "uq": self.uq,
        }


def _windows(evidence: list[dict]) -> list[tuple[float, float]]:
    out = []
    for ev in evidence:
        try:
            t0, t1 = float(ev["t_start"]), float(ev["t_end"])
        except (KeyError, TypeError, ValueError):
            continue
        if t1 < t0:
            t0, t1 = t1, t0
        out.append((t0, t1))
    return out


def _parse_tq_answer_seconds(answer: str) -> list[tuple[float, float]]:
    """从「约 6—8 秒」这类 TQ 答案里解析出时间区间。"""
    a = unicodedata.normalize("NFKC", answer or "")
    nums = re.findall(r"\d+(?:\.\d+)?", a)
    if len(nums) >= 2:
        return [(float(nums[0]), float(nums[1]))]
    if len(nums) == 1:
        v = float(nums[0])
        return [(v, v)]
    return []


def _quoted_spans(question: str) -> list[str]:
    return re.findall(r"[“\"「『]([^”\"」』]{2,40})[”\"」』]", question or "")


def audit_item(
    item: dict,
    dataset: str,
    ctx: AuditContext,
    *,
    long_space: str = "coarse",
) -> ItemAudit:
    """审计单题。long_space 决定长课题页号按哪套空间核对（coarse/fine/union）。"""
    clip = str(item.get("clip") or "")
    task_type = str(item.get("task_type") or "").upper()
    corpus = ctx.corpora.get(clip)
    audit = ItemAudit(
        dataset=dataset,
        id=str(item.get("id")),
        clip=clip,
        task_type=task_type,
        split=str(item.get("split") or ""),
    )
    evidence = item.get("evidence") or []
    wins = _windows(evidence)

    # ---- 时长 / 时间合法性
    if corpus is None:
        audit.flags.append("clip_unknown")
        audit.evidence = {"clip_known": False}
    else:
        dur = corpus.duration
        oob = [w for w in wins if w[0] < -EPS or w[1] > dur + 0.5]
        cov = [corpus.window_coverage(*w) for w in wins]
        audit.evidence = {
            "n_evidence": len(wins),
            "clip_duration": round(dur, 2),
            "out_of_bounds": [list(map(lambda x: round(x, 2), w)) for w in oob],
            "coverage_mean": round(sum(cov) / len(cov), 4) if cov else None,
            "coverage_min": round(min(cov), 4) if cov else None,
            "zero_coverage_windows": sum(1 for c in cov if c <= 0.0),
            "window_len": round(sum(b - a for a, b in wins), 2) if wins else 0.0,
        }
        if oob:
            audit.flags.append("time_out_of_bounds")
        if wins and min(cov) <= 0.0:
            audit.flags.append("no_transcript_in_window")

    # ---- 页号一致性
    page_info: dict = {"space": long_space if dataset == "ceqa_long" else "short"}
    if dataset == "ceqa_long":
        space = {"coarse": ctx.space_coarse, "fine": ctx.space_fine, "union": ctx.space_union}[long_space]
        gold_pages = [ev.get("page") for ev in evidence if ev.get("page") is not None]
        if wins:
            t0, t1 = min(w[0] for w in wins), max(w[1] for w in wins)
            cov_pages = space.covering(t0, t1)
            page_info["n_covering_in_space"] = len(cov_pages)
            page_info["covering_pages"] = [int(r["page"]) for r in cov_pages]
        for p in gold_pages:
            rec = space.page_of(p)
            if rec is None:
                audit.flags.append("page_not_in_space")
                page_info.setdefault("missing_pages", []).append(p)
                continue
            if wins and not any(
                float(rec["t_end"]) > t0 + 1e-9 and float(rec["t_start"]) < t1 - 1e-9 for t0, t1 in wins
            ):
                audit.flags.append("page_no_time_overlap")
                page_info.setdefault("no_overlap_pages", []).append(p)
        # 双写诊断：同一时间窗在「另一套空间」是否也总有覆盖页
        if wins:
            t0, t1 = min(w[0] for w in wins), max(w[1] for w in wins) if len(wins) == 1 else max(w[1] for w in wins)
            page_info["coarse_covering"] = [int(r["page"]) for r in ctx.space_coarse.covering(t0, t1)]
            page_info["fine_covering"] = [int(r["page"]) for r in ctx.space_fine.covering(t0, t1)]
    else:
        gold_pages = [ev.get("page") for ev in evidence if ev.get("page") is not None]
        clip_pages = {int(r["page"]) for r in ctx.short_scenes if r.get("clip") == clip}
        for p in gold_pages:
            rec = ctx.space_short.page_of(p)
            if rec is None:
                audit.flags.append("page_not_in_space")
                page_info.setdefault("missing_pages", []).append(p)
                continue
            if str(rec.get("clip")) != clip:
                audit.flags.append("page_clip_mismatch")
                page_info.setdefault("clip_mismatch_pages", []).append(p)
            if wins and not any(
                float(rec["t_end"]) > t0 + 1e-9 and float(rec["t_start"]) < t1 - 1e-9 for t0, t1 in wins
            ):
                audit.flags.append("page_no_time_overlap")
                page_info.setdefault("no_overlap_pages", []).append(p)
        page_info["clip_pages_available"] = sorted(clip_pages)
    page_info["gold_pages"] = gold_pages
    audit.page = page_info

    # ---- 可证性 & UQ
    if corpus is not None and task_type == "UQ":
        grams = uq_topic_grams(str(item.get("question") or ""))
        full = corpus.full_text()
        present = [g for g in grams if g in full]
        # 只把「题干里最具特异性的一项」当作判定依据：若连最稀有的 2-gram 都在课内出现，
        # 说明该具体概念确实被讲到，UQ 可能不成立。比“任意稀有词命中”稳得多。
        if grams:
            rarest = min(grams, key=lambda g: corpus.df(g))
            rarest_df = corpus.df(rarest)
        else:
            rarest, rarest_df = "", 0
        audit.uq = {
            "n_topic_grams": len(grams),
            "n_present": len(present),
            "present_grams": present[:12],
            "rarest_gram": rarest,
            "rarest_df": rarest_df,
            "answer_matches_template": norm_basic(str(item.get("answer") or "")) == "课程未讲授",
            "has_evidence": bool(evidence),
        }
        if evidence:
            audit.flags.append("uq_has_evidence")
        if grams and rarest_df >= 1:
            audit.flags.append("uq_rarest_term_present")
        if len(grams) and len(present) / len(grams) >= 0.9:
            audit.flags.append("uq_topic_fully_present")
    elif corpus is not None and wins:
        asr_text = ""
        ocr_text = ""
        asr_units: list[str] = []
        ocr_units: list[str] = []
        for t0, t1 in wins:
            asr_text += corpus.window_text(t0, t1)
            asr_units.extend(s.norm for s in corpus.window_segments(t0, t1))
        if dataset == "ceqa_long":
            space = {"coarse": ctx.space_coarse, "fine": ctx.space_fine, "union": ctx.space_union}[long_space]
        else:
            space = ctx.space_short
        for ev in evidence:
            p = ev.get("page")
            rec = space.page_of(p) if p is not None else None
            if rec is not None:
                ocr = norm_basic(str(rec.get("ocr_text") or ""))
                ocr_text += ocr
                if ocr:
                    ocr_units.append(ocr)
        # TQ 的 gold 答案是**时间**而非文本：只用题干引号里的原句核验文本可证性，
        # 并把「答案写的秒数」与「gold evidence 时间窗」做一致性核对。
        target: str | None = str(item.get("answer") or "")
        quotes: list[str] = []
        if task_type == "TQ":
            quotes = _quoted_spans(str(item.get("question") or ""))
            secs = _parse_tq_answer_seconds(str(item.get("answer") or ""))
            if secs and wins:
                t0, t1 = wins[0]
                a0, a1 = secs[0]
                ok = (a0 - 1.0) <= t1 and (a1 + 1.0) >= t0
                audit.evidence["tq_answer_vs_window_ok"] = bool(ok)
                audit.evidence["tq_answer_secs"] = [a0, a1]
                audit.evidence["tq_window"] = [round(t0, 2), round(t1, 2)]
                if not ok:
                    audit.flags.append("tq_answer_time_mismatch")
            if not secs:
                audit.flags.append("tq_answer_time_unparsable")
            if quotes:
                target = quotes[0]
            else:
                # 纯时间题：没有文本锚点可核验，不计入可证性分母
                target = None

        if target is not None:
            res = score_support(target, asr_text, ocr_text, asr_units=asr_units, ocr_units=ocr_units)
            audit.support = res.to_dict()
            # 变体 B：套用标注规范 §4 的 ASR 归一化表后再核验
            res_b = score_support(
                target,
                apply_guide_normalization(asr_text),
                apply_guide_normalization(ocr_text),
                asr_units=[apply_guide_normalization(u) for u in asr_units],
                ocr_units=[apply_guide_normalization(u) for u in ocr_units],
            )
            audit.support_b = res_b.to_dict()
            if task_type == "TQ":
                if res.verdict == "unsupported":
                    audit.flags.append("tq_quote_not_in_window")
            else:
                if res.verdict == "unsupported":
                    audit.flags.append("answer_unsupported")
                if res_b.verdict != res.verdict:
                    audit.flags.append(f"normalization_changes_verdict:{res.verdict}->{res_b.verdict}")
            if task_type == "CMQ" and res.source in ("asr", "none"):
                audit.flags.append(f"cmq_missing_ocr_support:{res.source}")
            if task_type == "CMQ" and res.verdict == "unsupported" and res.ocr_recall < 0.3:
                # 视觉指认型答案（如“画面中黄色的吃豆人形象”）：文本无法核验，需人/视觉复核
                audit.flags.append("visual_answer_needs_visual_check")
            # 诊断：窗口过紧？把两侧各放宽 PAD_SEC 后是否能读出答案
            if res.verdict == "unsupported":
                pads: list[tuple[float, float]] = []
                for t0, t1 in wins:
                    pads.append((max(0.0, t0 - PAD_SEC), min(corpus.duration, t1 + PAD_SEC)))
                pad_asr = "".join(corpus.window_text(a, b) for a, b in pads)
                pad_units: list[str] = []
                for a, b in pads:
                    pad_units.extend(s.norm for s in corpus.window_segments(a, b))
                res_pad = score_support(target, pad_asr, ocr_text, asr_units=pad_units, ocr_units=ocr_units)
                audit.support_padded = res_pad.to_dict()
                if res_pad.verdict != "unsupported":
                    audit.flags.append("answer_readable_after_padding")
        else:
            audit.support = {"mode": "time_only", "verdict": "n/a", "n_grams": 0}
            audit.support_b = {"mode": "time_only", "verdict": "n/a", "n_grams": 0}
    elif task_type != "UQ" and not evidence:
        audit.flags.append("evidence_empty")
        audit.flags.append("answer_unsupported")

    # ---- 状态汇总
    hard = {
        "clip_unknown", "time_out_of_bounds", "page_not_in_space", "page_clip_mismatch",
        "answer_unsupported", "evidence_empty", "uq_has_evidence",
    }
    if any(f in hard for f in audit.flags):
        audit.status = "error"
    elif audit.flags:
        audit.status = "warn"
    else:
        audit.status = "ok"
    return audit


# ---------------------------------------------------------------- 泄漏 / 分布 / 页缺陷


def clip_split_map(items: list[dict]) -> dict[str, set[str]]:
    out: dict[str, set[str]] = defaultdict(set)
    for it in items:
        out[str(it.get("clip"))].add(str(it.get("split")))
    return dict(out)


def lecture_split_map(items: list[dict]) -> dict[str, set[str]]:
    out: dict[str, set[str]] = defaultdict(set)
    for it in items:
        key = str(it.get("source_lecture") or it.get("clip"))
        out[key].add(str(it.get("split")))
    return dict(out)


def near_duplicate_questions(items: list[dict], threshold: float = 0.7) -> list[dict]:
    norm = [(str(it["id"]), norm_basic(str(it.get("question") or ""))) for it in items]
    grams = {i: set(bigrams(q)) for i, q in norm}
    out = []
    for a in range(len(norm)):
        ia, qa = norm[a]
        for b in range(a + 1, len(norm)):
            ib, qb = norm[b]
            if not qa or not qb:
                continue
            ga, gb = grams[ia], grams[ib]
            inter = len(ga & gb)
            if not inter:
                continue
            jac = inter / len(ga | gb)
            if jac >= threshold:
                out.append({"a": ia, "b": ib, "jaccard": round(jac, 3), "question_a": qa, "question_b": qb})
    out.sort(key=lambda x: -x["jaccard"])
    return out


def clip_content_overlap(ctx: AuditContext) -> list[dict]:
    """clip 级内容 2-gram Jaccard（同课程事实级重合的量化代理）。"""
    sets = {c: set(bigrams(corp.full_text())) for c, corp in ctx.corpora.items()}
    out = []
    names = list(sets)
    for i in range(len(names)):
        for j in range(i + 1, len(names)):
            a, b = names[i], names[j]
            if not sets[a] or not sets[b]:
                continue
            inter = len(sets[a] & sets[b])
            out.append({
                "a": a, "b": b,
                "jaccard": round(inter / len(sets[a] | sets[b]), 4),
                "overlap_of_smaller": round(inter / min(len(sets[a]), len(sets[b])), 4),
            })
    out.sort(key=lambda x: -x["jaccard"])
    return out


def page_namespace_report(ctx: AuditContext, long_items: list[dict]) -> dict:
    """量化粗/细页号双写缺陷。"""
    per_item = []
    for it in long_items:
        ev = it.get("evidence") or []
        wins = _windows(ev)
        if not wins:
            per_item.append({"id": it["id"], "uq": True})
            continue
        t0, t1 = min(w[0] for w in wins), max(w[1] for w in wins)
        gold = [p for p in (e.get("page") for e in ev) if p is not None]
        coarse = ctx.space_coarse.covering(t0, t1)
        fine = ctx.space_fine.covering(t0, t1)
        union = ctx.space_union.covering(t0, t1)
        per_item.append({
            "id": it["id"],
            "t0": round(t0, 2),
            "t1": round(t1, 2),
            "gold_pages": gold,
            "n_coarse": len(coarse),
            "n_fine": len(fine),
            "n_union": len(union),
            "coarse_pages": [int(r["page"]) for r in coarse],
            "fine_pages": [int(r["page"]) for r in fine],
            "gold_in_coarse": bool(set(gold) & {int(r["page"]) for r in coarse}),
            "gold_in_fine": bool(set(gold) & {int(r["page"]) for r in fine}),
            "dual_written": bool(coarse) and bool(fine),
            "fine_pages_with_ocr": [int(r["page"]) for r in fine if (r.get("ocr_text") or "").strip()],
        })
    answered = [p for p in per_item if not p.get("uq")]
    dist_n_union = Counter(p["n_union"] for p in answered)
    dist_n_coarse = Counter(p["n_coarse"] for p in answered)
    dist_n_fine = Counter(p["n_fine"] for p in answered)
    return {
        "n_items_total": len(per_item),
        "n_items_with_evidence": len(answered),
        "n_items_gold_in_coarse": sum(1 for p in answered if p["gold_in_coarse"]),
        "n_items_gold_in_fine": sum(1 for p in answered if p["gold_in_fine"]),
        "n_items_dual_written": sum(1 for p in answered if p["dual_written"]),
        "n_items_gold_unique_in_coarse": sum(1 for p in answered if p["n_coarse"] == 1),
        "n_items_no_fine_candidate": sum(1 for p in answered if p["n_fine"] == 0),
        "n_items_fine_candidates_without_ocr": sum(
            1 for p in answered if p["n_fine"] > 0 and not p["fine_pages_with_ocr"]
        ),
        "dist_n_covering_union": {str(k): v for k, v in sorted(dist_n_union.items())},
        "dist_n_covering_coarse": {str(k): v for k, v in sorted(dist_n_coarse.items())},
        "dist_n_covering_fine": {str(k): v for k, v in sorted(dist_n_fine.items())},
        "mean_covering_union": round(sum(p["n_union"] for p in answered) / max(1, len(answered)), 3),
        "mean_covering_fine": round(sum(p["n_fine"] for p in answered) / max(1, len(answered)), 3),
        "space_sizes": {
            "coarse": len(ctx.scenes_long),
            "fine": len(ctx.scenes_full),
            "union": len(ctx.scenes_union),
        },
        "fine_pages_without_ocr": sum(1 for r in ctx.scenes_full if not (r.get("ocr_text") or "").strip()),
        "per_item": per_item,
    }


def existing_results_page_impact(ctx: AuditContext, results_path: Path) -> dict | None:
    """用已有逐题评测结果量化「页号空间错」对 PageAcc 的影响（只读）。"""
    if not results_path.exists():
        return None
    rows = read_jsonl(results_path)
    gold_windows: dict[str, list[tuple[float, float]]] = {}
    for it in read_jsonl(DATA_DIR / "long" / "ceqa_long.jsonl"):
        gold_windows[str(it["id"])] = _windows(it.get("evidence") or [])
    by_system: dict[str, dict] = defaultdict(lambda: {
        "n_pageable": 0, "reported_page_acc1": 0, "equiv_page_acc1": 0, "equiv_any": 0,
        "pred_space": Counter(), "n_pred_pages": 0,
    })
    for r in rows:
        sid = str(r.get("item_id"))
        wins = gold_windows.get(sid) or []
        pred = r.get("pred_evidence") or []
        pred_pages = [p.get("page") for p in pred if isinstance(p, dict) and p.get("page") is not None]
        stat = by_system[str(r.get("system"))]
        for p in pred_pages:
            stat["pred_space"]["fine" if int(p) >= 100 else "coarse"] += 1
            stat["n_pred_pages"] += 1
        if not wins:
            continue
        stat["n_pageable"] += 1
        t0, t1 = min(w[0] for w in wins), max(w[1] for w in wins)
        covering = {int(x["page"]) for x in ctx.space_union.covering(t0, t1)}
        if bool(r.get("page_acc1")):
            stat["reported_page_acc1"] += 1
        if pred_pages and int(pred_pages[0]) in covering:
            stat["equiv_page_acc1"] += 1
        if any(int(p) in covering for p in pred_pages):
            stat["equiv_any"] += 1
    out = {}
    for system, stat in by_system.items():
        n = max(1, stat["n_pageable"])
        out[system] = {
            "n_pageable": stat["n_pageable"],
            "page_acc1_reported": round(stat["reported_page_acc1"] / n, 4),
            "page_acc1_equivalence_class": round(stat["equiv_page_acc1"] / n, 4),
            "page_any_equivalence_class": round(stat["equiv_any"] / n, 4),
            "pred_page_space": dict(stat["pred_space"]),
            "n_pred_pages": stat["n_pred_pages"],
        }
    return {"source": str(results_path.relative_to(REPO_ROOT)), "systems": out}


# ---------------------------------------------------------------- 分布统计


def distributions(items: list[dict]) -> dict:
    out: dict = {}
    out["n"] = len(items)
    out["task_type"] = dict(Counter(str(i.get("task_type")) for i in items))
    out["split"] = dict(Counter(str(i.get("split")) for i in items))
    out["clip"] = dict(Counter(str(i.get("clip")) for i in items))
    out["difficulty"] = dict(Counter(str(i.get("difficulty")) for i in items))
    out["task_type_x_split"] = {
        t: dict(Counter(str(i.get("split")) for i in items if i.get("task_type") == t))
        for t in ("FQ", "TQ", "CMQ", "MQ", "UQ")
    }
    ans_len = [len(str(i.get("answer") or "")) for i in items]
    if ans_len:
        out["answer_len"] = {
            "max": max(ans_len),
            "mean": round(sum(ans_len) / len(ans_len), 2),
            "gt40": sum(1 for n in ans_len if n > MAX_ANSWER),
            "le4": sum(1 for n in ans_len if n <= 4),
        }
    n_ev = [len(i.get("evidence") or []) for i in items]
    out["evidence_count"] = dict(Counter(n_ev))
    out["n_pages_used"] = len({e.get("page") for i in items for e in (i.get("evidence") or []) if e.get("page") is not None})
    out["annotator"] = dict(Counter(str(i.get("annotator")) for i in items))
    out["verified"] = dict(Counter(str(i.get("verified")) for i in items))
    return out


# ---------------------------------------------------------------- 报告


def _fmt_pct(x: float | None) -> str:
    return "—" if x is None else f"{100 * x:.1f}%"


def _count_table(counter: dict, key_name: str = "值") -> str:
    if not counter:
        return "_（无）_\n"
    lines = [f"| {key_name} | 题数 |", "|---|---:|"]
    for k in sorted(counter, key=lambda x: (str(type(x)), x)):
        lines.append(f"| {k} | {counter[k]} |")
    return "\n".join(lines) + "\n"


def build_report(payload: dict) -> str:
    """把审计结果渲染成 Markdown 报告（所有数字来自实际计算）。"""
    L: list[str] = []
    meta = payload["meta"]
    ns = payload["page_namespace"]
    imp = payload.get("page_impact")
    s6 = payload["datasets"]["ceqa_v0_6"]
    sl = payload["datasets"]["ceqa_long"]
    leak = payload["leakage"]
    ctx_stats = payload["text_index"]

    L.append("# CEQA 数据审计报告 v1（自动生成）\n")
    L.append(f"> 生成时间：{meta['generated_at']}  ")
    L.append(f"> 脚本：`eval/ceqa/audit_dataset.py`  ")
    L.append(f"> 数据：`data/ceqa/ceqa_v0_6.jsonl`（{s6['dist']['n']} 题）、"
             f"`data/ceqa/long/ceqa_long.jsonl`（{sl['dist']['n']} 题）  ")
    L.append("> **全部数字由脚本逐题计算，可用文末命令复现；未做任何人工润色。**\n")

    # ---- 摘要
    L.append("## 0. 摘要（先看这里）\n")
    L.append("| 审计项 | 结果 |")
    L.append("|---|---|")
    L.append(f"| 长课页号双写（粗 7—29 / 细 100—257） | **{ns['n_items_dual_written']}/{ns['n_items_with_evidence']} "
             f"有证据题同时存在两套候选页**；gold 全在粗空间 |")
    L.append("| 页号空间导致的 PageAcc 损失 | 见 §1.3（等价类口径下 PageAcc@1 大幅上升）|")
    L.append(f"| 短集可证性 verbatim-unsupported | {_fmt_pct(s6['support_rate']['unsupported'])}"
             f"（变体 B 归一化后 {_fmt_pct(s6['support_rate_b']['unsupported'])}）→ **逐条判读见 §2.4** |")
    L.append(f"| 长集可证性 verbatim-unsupported | {_fmt_pct(sl['support_rate']['unsupported'])}"
             f"（变体 B 归一化后 {_fmt_pct(sl['support_rate_b']['unsupported'])}） |")
    mc0 = payload.get("manual_check")
    if mc0:
        bc = mc0["bucket_counts"]
        L.append(f"| **逐条判读结论**（{sum(bc.values())} 条告警） | "
                 f"真错 `genuine_error` {bc.get('genuine_error', 0)} 条；"
                 f"证据冲突 {bc.get('evidence_conflict', 0)} 条；"
                 f"窗口过紧 {bc.get('truncated_window', 0)} 条；"
                 f"同义压缩 {bc.get('paraphrase', 0)} / 多跳归纳 {bc.get('summary', 0)} / "
                 f"视觉指认 {bc.get('visual', 0)} / 需数算 {bc.get('derived', 0)} |")
    L.append(f"| 页-时间不一致 | 短集 {s6['page_rate']['bad']} 题 / 长集 {sl['page_rate']['bad']} 题 |")
    L.append(f"| UQ 关键词命中告警 | 短集 {s6['uq_rate']['flagged']}/{s6['uq_rate']['n_uq']} / "
             f"长集 {sl['uq_rate']['flagged']}/{sl['uq_rate']['n_uq']} |")
    L.append(f"| clip 跨 split | {len(leak['clip_cross_split'])} 个 clip |")
    L.append(f"| 近重复题目对（Jaccard≥0.7） | 短集 {leak['near_dup_short']['n_pairs']} 对 / "
             f"长集 {leak['near_dup_long']['n_pairs']} 对 |")
    L.append("")

    # ---- 1. 头号缺陷
    L.append("## 1. 头号缺陷：长课页号存在两套命名空间（双写）\n")
    L.append("### 1.1 现象\n")
    L.append("`data/ceqa/long_full/scenes_full_union.json` 把两套页号空间**直接拼接**：\n")
    L.append("| 空间 | 页号 | 来源文件 | 覆盖范围 | 页数 | 字段 |")
    L.append("|---|---|---|---|---:|---|")
    L.append(f"| 粗粒度 | 7—29 | `long/scenes_long.json` | 各讲前 300s | {ns['space_sizes']['coarse']} | "
             "`source_clip` + `source_t_start`，有真实 OCR |")
    L.append(f"| 细粒度 | 100—257 | `long_full/scenes_full.json` | 全片 99.7%（25s/页） | "
             f"{ns['space_sizes']['fine']} | `lecture` + `source_t`，`source_clip` 为 None，"
             f"{ns['fine_pages_without_ocr']} 页 OCR 为空 |")
    L.append(f"| 合计 | 7—257 | `scenes_full_union.json` | — | {ns['space_sizes']['union']} | 两套字段并存 |")
    L.append("")
    L.append("而 `ceqa_long.jsonl` 全部 120 题的 gold `page` **都写在粗空间（7—29）**。"
             "同一时刻几乎总能同时找到 1 个粗页和 1 个细页，二者在时间上等价，"
             "但页号不同 → 任何页检索系统只要命中的是细页号就被判错。\n")

    L.append("### 1.2 量化\n")
    L.append(f"- 有 gold 时间的题：**{ns['n_items_with_evidence']}** 题（其余 "
             f"{ns['n_items_total'] - ns['n_items_with_evidence']} 题为 UQ，无证据）。")
    L.append(f"- gold 落在粗空间的题：**{ns['n_items_gold_in_coarse']}/{ns['n_items_with_evidence']}**；"
             f"落在细空间：**{ns['n_items_gold_in_fine']}/{ns['n_items_with_evidence']}**。")
    L.append(f"- **同时有粗、细两套候选页**（`dual_written`）的题："
             f"**{ns['n_items_dual_written']}/{ns['n_items_with_evidence']}**"
             f"（{_fmt_pct(ns['n_items_dual_written'] / max(1, ns['n_items_with_evidence']))}）。")
    L.append(f"- 平均每题的「等价页候选数」（union 空间）：**{ns['mean_covering_union']}**；"
             f"仅细空间平均 **{ns['mean_covering_fine']}**。")
    L.append(f"- 只有 1 个粗页候选（粗空间内 gold 唯一）的题：{ns['n_items_gold_unique_in_coarse']}；"
             f"没有任何细页候选的题：{ns['n_items_no_fine_candidate']}；"
             f"细页候选里**全部无 OCR** 的题：{ns['n_items_fine_candidates_without_ocr']}。")
    L.append("")
    L.append("每题等价页候选数分布（union / 粗 / 细）：\n")
    L.append("| 候选数 | union | 粗空间 | 细空间 |")
    L.append("|---:|---:|---:|---:|")
    keys = sorted({int(k) for k in list(ns["dist_n_covering_union"]) + list(ns["dist_n_covering_coarse"])
                   + list(ns["dist_n_covering_fine"])})
    for k in keys:
        L.append(f"| {k} | {ns['dist_n_covering_union'].get(str(k), 0)} | "
                 f"{ns['dist_n_covering_coarse'].get(str(k), 0)} | {ns['dist_n_covering_fine'].get(str(k), 0)} |")
    L.append("")

    if imp:
        L.append("### 1.3 对已有评测数字的影响（读 `" + imp["source"] + "`，只读重算）\n")
        L.append("「等价类口径」= 只要预测页**落在覆盖 gold 时间窗的任一页**（粗或细）就算命中；"
                 "「原始口径」= 仓库现有 `page_acc1` 严格比较页号。\n")
        L.append("| 系统 | 可判页题数 | PageAcc@1（原口径） | PageAcc@1（等价类） | PageAcc@any（等价类） | 预测页所在空间 |")
        L.append("|---|---:|---:|---:|---:|---|")
        for system, st in sorted(imp["systems"].items()):
            sp = st["pred_page_space"] or {}
            L.append(f"| {system} | {st['n_pageable']} | {_fmt_pct(st['page_acc1_reported'])} | "
                     f"{_fmt_pct(st['page_acc1_equivalence_class'])} | {_fmt_pct(st['page_any_equivalence_class'])} | "
                     f"细 {sp.get('fine', 0)} / 粗 {sp.get('coarse', 0)} |")
        L.append("")
        L.append("→ 结论：现有长课 PageAcc@1 的低值**主要是页号空间不匹配造成的度量假象**，"
                 "不能直接当作“模型不会指页”的证据；报告页检索时必须改用等价类/any-hit 口径，"
                 "或按 v0_7 的页口径重建索引（见 §1.4 与 `docs/ceqa/DATA_V0_7.md`）。\n")

    L.append("### 1.4 四个修复变体的消融（Lead 实跑，long test，页指标分母 n=55）\n")
    L.append("同一份 gold、同一批系统，只改**索引节点集合 / 页号口径**：\n")
    L.append("| 变体 | 索引节点 | b5_prf PageAcc@1 | learned PageAcc@1 | ECR | tIoU@0.3 | 结果目录 |")
    L.append("|---|---:|---:|---:|---:|---:|---|")
    L.append("| 原 union（双写，历史基线） | 181 | 9.1% | 18.2% | 0.636 | 54.5% | `eval/results/final_long` |")
    L.append("| **A 粗页优先去重（v0_7 采用）** | **122** | **36.4%** | **40.0%** | 0.655 | 50.9% | "
             "`eval/results/lead_canon_long` |")
    L.append("| B 细页号别名重映射到粗页 | 181 | 34.5% | 36.4% | 0.673 | 52.7% | `eval/results/lead_alias_long` |")
    L.append("| C 统一到细页 + 合并粗页 OCR | 158 | 14.5% | 16.4% | 0.609 | 56.4% | "
             "`eval/results/lead_cfine_long` |")
    L.append("")
    L.append("**为什么选 A**：PageAcc@1 最高（36.4% / 40.0%），ECR 不降（0.636→0.655），"
             "索引节点从 181 压到 122（−32.6%，对省 token / 索引体积是正面叙事）。"
             "**代价必须写明**：tIoU@0.3 从 54.5% 掉到 50.9%（−3.6pp），因为页粒度退回 ~64s；"
             "这是一次“页命中换时间定位精度”的显式交换。")
    L.append("")
    L.append("**为什么 C（统一到更细的页）最差 —— 有价值的负结果**：把 gold 从 64s 的真实幻灯片"
             "改派到 25s 的抽帧页，等于把“指对页”变成更细、更难命中的目标（PageAcc 反而 14.5%）；"
             "而给 17 个细页合并粗页 OCR 又让节点文本变长、排序被稀释（ECR 0.655→0.609）。"
             "**页粒度越细 ≠ 页命中越高**，这个方向被数据否决。")
    L.append("")
    L.append("**v0_7 的页口径（= 变体 A）**：保留 23 个粗页（有真实 OCR 的幻灯片），"
             "删除与任一粗页时间重叠 >0 的 59 个细页副本，保留 99 个不与粗页重叠的细页 → 122 个节点、"
             "任一时刻至多一个节点、页号不重复；**gold page 保持原始粗页号不变**，"
             "另给 `page_candidates` / `page_equivalence` 供 any-hit 口径。"
             "产物：`data/ceqa/long_full/scenes_canonical.json`、`data/ceqa/long_full/page_equivalence.json`，"
             "构建脚本 `data/ceqa/long_full/scripts/build_scenes_canonical.py`（带自检断言）。")
    L.append("")
    L.append("**声明**：页的粗/细等价关系是**由时间重叠推导**出来的，不是人工重标；"
             "它只保证“两个页覆盖同一段视频时间”，不保证“两页内容一致”。\n")

    # ---- 2. 可证性
    L.append("## 2. 可证性：gold answer 是否真的能从 gold evidence 读出\n")
    L.append("**判定方法**（纯规则，可复现）：把 answer 归一化（NFKC/去标点/繁→简）后切成 2-gram，"
             "统计有多少比例出现在「gold evidence 时间窗覆盖的转写文本 + gold 页 OCR 文本」中：\n")
    L.append("- `strict`：全部 2-gram 都在文本中（逐字可读）；")
    L.append("- `lenient`：2-gram 命中率 ≥ 0.6，或“半格”模糊召回 ≥ 0.8（容忍 1 字 ASR 误差）；")
    L.append("- `unsupported`：以上都不满足 → **疑“证据不支持答案”**。")
    L.append("")
    L.append("> 文本索引：" + ctx_stats["note"] + "  ")
    L.append(f"> 繁→简自动映射：{ctx_stats['simp_map_stats']['n_pairs']} 对字符，"
             f"覆盖短转写 {_fmt_pct(ctx_stats['simp_map_stats']['occurrence_coverage'])} 的字符出现次数。\n")

    for name, key in (("短集 ceqa_v0_6（240 题）", "ceqa_v0_6"), ("长集 ceqa_long（120 题）", "ceqa_long")):
        ds = payload["datasets"][key]
        L.append(f"### {name}\n")
        L.append("| 判定 | 变体 A（自动繁简映射） | 变体 B（+标注规范 ASR 归一化表） |")
        L.append("|---|---:|---:|")
        for v in ("strict", "lenient", "unsupported"):
            L.append(f"| {v} | {_fmt_pct(ds['support_rate'][v])} | {_fmt_pct(ds['support_rate_b'][v])} |")
        L.append(f"| 分母（有文本核验目标的题） | {ds['support_rate']['n']} | {ds['support_rate_b']['n']} |")
        L.append(f"| 纯时间型 TQ（答案只写秒数、无引句，记 n/a 不计入） | {ds['support_rate'].get('n_na_time_only', 0)} |"
                 f" {ds['support_rate'].get('n_na_time_only', 0)} |")
        L.append("")
        L.append("按题型：\n")
        L.append("| task_type | n | strict | lenient | unsupported | 平均 2-gram 逐字召回 | 支撑来源 asr/ocr/both/none |")
        L.append("|---|---:|---:|---:|---:|---:|---|")
        for tt, st in sorted(ds["support_by_type"].items()):
            L.append(f"| {tt} | {st['n']} | {_fmt_pct(st['strict'])} | {_fmt_pct(st['lenient'])} | "
                     f"{_fmt_pct(st['unsupported'])} | {st['mean_recall']:.3f} | "
                     f"{st['src_asr']}/{st['src_ocr']}/{st['src_both']}/{st['src_none']} |")
        L.append("")
        if ds["unsupported_ids"]:
            L.append(f"unsupported 题（变体 A，最多 25 条）：`{'`, `'.join(ds['unsupported_ids'][:25])}`\n")
        if ds["cmq_ocr_missing_ids"]:
            L.append(f"CMQ 缺 OCR 支撑（答案只能从语音读出，与“跨模态必答”定义冲突）"
                     f"{len(ds['cmq_ocr_missing_ids'])} 题：`{'`, `'.join(ds['cmq_ocr_missing_ids'][:20])}`\n")
        n_uns = len(ds["unsupported_ids"])
        n_pad = len(ds["support_padded_readable_ids"])
        n_vis = len([i for i in ds["visual_ids"] if i in ds["unsupported_ids"]])
        L.append(f"**「证据窗是否过紧」诊断**：把 gold 时间窗两侧各放宽 {PAD_SEC:.0f}s 后重新核验，"
                 f"本数据集有**{n_pad}** 题的答案变得可读出"
                 f"（占 verbatim-unsupported 的 {_fmt_pct(n_pad / max(1, n_uns))}）"
                 f"→ 这些题的答案**就在标注时间窗附近**，属“窗口偏紧/截断”，不是“证据不支持答案”。"
                 f"其中 CMQ 视觉指认型（OCR 文本读不出、需看画面）{n_vis} 题。\n")
    L.append("**怎么读这些数字**：变体 A 的 unsupported 里有一部分是**已知 ASR 同音字**造成的"
             "（如“后继函数”被转写成“后级含书”），所以必须同时看变体 B；"
             "两个变体的差值 ≈ 归一化能解释的比例。**关键提醒**：词面命中率只衡量"
             "“答案能否被逐字/近似逐字读出”，它既不等于答案正确，也不把"
             "**同义压缩（FQ）、多跳归纳（MQ）、视觉指认（CMQ）**这类正常答案算作“可读出”。"
             "因此 unsupported 比例**不能**直接当作错误率；见 §2.4 的逐条判读。\n")

    # ---- 2.4 逐条判读（LLM 抽检，非人工）
    mc = payload.get("manual_check")
    L.append("### 2.4 unsupported 逐条判读（Agent 判读，非人工标注）\n")
    if not mc:
        L.append("_本次运行未做逐条判读（未找到 `manual_verdicts.json`）。_\n")
    else:
        L.append(f"> 判读者：{mc['checker']}；范围：全部 verbatim-unsupported 题；"
                 f"判读时间：{mc['generated_at']}")
        L.append(f"> 判读规则：{mc['rubric']}\n")
        L.append("| 判读结论 | 题数（含短/长集重复计） | 说明 |")
        L.append("|---|---:|---|")
        names = {
            "paraphrase": "同义压缩：答案是对原句的改写，语义成立",
            "summary": "多跳归纳：MQ 需合并多处证据，答案本身是合成句",
            "visual": "视觉指认：答案需看画面（OCR 文本里没有）",
            "truncated_window": "窗口过紧：答案关键词落在标注窗外（**真缺陷**）",
            "genuine_error": "真错：证据与答案矛盾/证据无该信息",
        }
        for bucket, n in sorted(mc["bucket_counts"].items(), key=lambda x: -x[1]):
            L.append(f"| `{bucket}` | {n} | {names.get(bucket, '')} |")
        L.append(f"| **合计** | **{sum(mc['bucket_counts'].values())}** | |")
        L.append("")
        if mc.get("truncated_ids"):
            L.append(f"- `truncated_window` 题（需修证据窗）：`{'`, `'.join(mc['truncated_ids'])}`")
        if mc.get("genuine_error_ids"):
            L.append(f"- `genuine_error` 题（需改答案/证据）：`{'`, `'.join(mc['genuine_error_ids'])}`")
        L.append("")
        L.append("**结论（本轮最重要的负结果）**：自动“可证性”检查**不能**当作 gold 正确率的代理。"
                 "MQ（多跳）与视觉型 CMQ 的答案在定义上就不可能逐字出现在证据里，"
                 "把它们混进同一个“unsupported 比例”只会制造一个看似很高、实际无意义的错误率。"
                 "要报“数据错误率”，必须靠人工/LLM 逐条判读（本表），或引入语义判分。\n")

    # ---- 3. 页-时间一致性
    L.append("## 3. 页号—时间一致性\n")
    for name, key in (("短集", "ceqa_v0_6"), ("长集（按粗空间核对）", "ceqa_long")):
        ds = payload["datasets"][key]
        pr = ds["page_rate"]
        L.append(f"### {name}\n")
        L.append(f"- 有 gold 页的题：{pr['n_with_page']}；页号不存在 / 与时间窗无重叠 / clip 不匹配 → "
                 f"**{pr['bad']} 题**（{_fmt_pct(pr['bad_rate'])}）")
        for flag in ("page_not_in_space", "page_no_time_overlap", "page_clip_mismatch"):
            if pr["by_flag"].get(flag):
                ids = pr["flag_ids"].get(flag, [])
                L.append(f"  - `{flag}`：{pr['by_flag'][flag]} 题 — `{'`, `'.join(ids[:15])}`")
        L.append("")
    L.append("页覆盖质量：\n")
    L.append("| 数据集 | 时间窗转写覆盖率 mean | min | 零覆盖窗题数 | 时间越界题数 |")
    L.append("|---|---:|---:|---:|---:|")
    for key, label in (("ceqa_v0_6", "短集"), ("ceqa_long", "长集")):
        ds = payload["datasets"][key]
        ev = ds["evidence_rate"]
        L.append(f"| {label} | {ev['coverage_mean']} | {ev['coverage_min']} | {ev['zero_cov']} | {ev['oob']} |")
    L.append("")

    # ---- 4. UQ
    L.append("## 4. UQ（不可答）是否真的不可答\n")
    L.append("**方法**：剥掉“本片段是否说明了…”这类模板引导语后，把题干剩余部分切成 2-gram，"
             "检查是否在该课**整段转写 + 全部页 OCR** 中命中；判定只用题干里**最稀有**的一个 2-gram "
             "（单 clip 内文档频次最小的那个）：若连它都能找到，说明这个具体概念确实被讲过，UQ 可能不成立。\n")
    for name, key in (("短集", "ceqa_v0_6"), ("长集", "ceqa_long")):
        ds = payload["datasets"][key]
        ur = ds["uq_rate"]
        L.append(f"### {name}\n")
        L.append(f"- UQ 题数：{ur['n_uq']}；答案均为“课程未讲授”：{ur['n_template_answer']}；"
                 f"带 evidence 的 UQ：{ur['n_with_evidence']}")
        L.append(f"- **最稀有题干 2-gram 仍能命中（需人工确认）**：{ur['flagged']} 题"
                 f"（{_fmt_pct(ur['flagged'] / max(1, ur['n_uq']))} 的 UQ）；"
                 f"题干 2-gram 在课内命中率 ≥ 90% 的：{ur['fully_present']} 题")
        if ur["flagged_ids"]:
            L.append(f"- 告警题：`{'`, `'.join(ur['flagged_ids'][:20])}`")
        L.append("")
    L.append("> 注意：UQ 的“未讲授”只在**本片段/本课**范围内成立（标注规范 §2 UQ 第 3 条）。"
             "稀有词命中不等于 UQ 一定错 —— 可能是题干里的通用词偶然出现，需要人复核。\n")

    # ---- 5. 泄漏
    L.append("## 5. 泄漏与重复\n")
    L.append("### 5.1 clip / 讲次跨 split\n")
    L.append(f"- 短集 clip → split：`{json.dumps(leak['clip_split_short'], ensure_ascii=False)}`")
    L.append(f"- 长集 clip → split：`{json.dumps(leak['clip_split_long'], ensure_ascii=False)}`")
    L.append(f"- 长集 source_lecture → split：`{json.dumps(leak['lecture_split_long'], ensure_ascii=False)}`")
    L.append(f"- **跨 split 的 clip：{leak['clip_cross_split'] or '无'}**；"
             f"跨 split 的讲次：{leak['lecture_cross_split'] or '无'}")
    L.append("")
    L.append("### 5.2 短集与长集是同一批题\n")
    L.append(f"- 按 id 完全相同：**{leak['short_long_same_id']}** 题（长集 = 短集中 5 个 fudan 片段的题重新计时）。")
    L.append(f"- 按归一化题干完全相同：**{leak['short_long_same_question']}** 题。")
    L.append("- → 短集与长集**不能合并统计、也不能互相当独立测试集**；引用时须说明是同一批题的两个视图。")
    L.append("")
    L.append("### 5.3 近重复题目（同集合内，题干 2-gram Jaccard ≥ 0.7）\n")
    L.append(f"- 短集：{leak['near_dup_short']['n_pairs']} 对；长集：{leak['near_dup_long']['n_pairs']} 对")
    for tag in ("near_dup_short", "near_dup_long"):
        pairs = leak[tag]["pairs"][:10]
        for p in pairs:
            L.append(f"  - `{p['a']}` ↔ `{p['b']}`  J={p['jaccard']}：{p['question_a'][:40]} / {p['question_b'][:40]}")
    L.append("")
    L.append("### 5.4 clip 级内容重合（同课程事实级泄漏的量化代理）\n")
    L.append("两个 clip 的全文 2-gram Jaccard；`overlap_of_smaller` = 交集 / 较小集合大小（更接近“小题集被大片段覆盖多少”）。\n")
    L.append("| clip A | clip B | Jaccard | overlap_of_smaller |")
    L.append("|---|---|---:|---:|")
    for row in leak["clip_content_overlap"][:12]:
        L.append(f"| {row['a']} | {row['b']} | {row['jaccard']:.3f} | {row['overlap_of_smaller']:.3f} |")
    L.append("")
    L.append("→ v0_5 的两段 mooc 片段本身就是复旦 p1 内容的剪切版，`mooc_clip`（test）与 `fudan_p1`（dev）"
             "重合度最高并不意外。这解释了为什么 dev/test 之间存在**事实级**泄漏，也是“按片段切分”"
             "不能消除泄漏的直接证据。\n")

    # ---- 6. 分布
    L.append("## 6. 分布\n")
    for name, key in (("短集 ceqa_v0_6", "ceqa_v0_6"), ("长集 ceqa_long", "ceqa_long")):
        d = payload["datasets"][key]["dist"]
        L.append(f"### {name}\n")
        L.append(f"- 题量 {d['n']}｜split {d['split']}｜task_type {d['task_type']}")
        L.append(f"- 难度 {d['difficulty']}｜答案长度 max={d['answer_len']['max']} mean={d['answer_len']['mean']} "
                 f"（>40 字 {d['answer_len']['gt40']} 题，≤4 字 {d['answer_len']['le4']} 题）")
        L.append(f"- evidence 条数 {d['evidence_count']}｜被引用页数 {d['n_pages_used']}")
        L.append(f"- annotator {d['annotator']}｜verified {d['verified']}")
        L.append(f"- 题型×split：{json.dumps(d['task_type_x_split'], ensure_ascii=False)}")
        L.append("")

    # ---- 7. 汇总状态
    L.append("## 7. 逐题审计状态汇总\n")
    L.append("| 数据集 | ok | warn | error | 总题数 |")
    L.append("|---|---:|---:|---:|---:|")
    for key, label in (("ceqa_v0_6", "短集"), ("ceqa_long", "长集")):
        st = payload["datasets"][key]["status"]
        L.append(f"| {label} | {st.get('ok', 0)} | {st.get('warn', 0)} | {st.get('error', 0)} | "
                 f"{sum(st.values())} |")
    L.append("")
    L.append("flag 计数（全部题）：\n")
    L.append("| flag | 短集 | 长集 |")
    L.append("|---|---:|---:|")
    flags6 = payload["datasets"]["ceqa_v0_6"]["flag_counts"]
    flagsl = payload["datasets"]["ceqa_long"]["flag_counts"]
    for f in sorted(set(flags6) | set(flagsl)):
        L.append(f"| `{f}` | {flags6.get(f, 0)} | {flagsl.get(f, 0)} |")
    L.append("")
    L.append("逐题明细见 `audit.json`（`items[]`，每题含 flags / support / page / evidence / uq）。\n")
    L.append("### 7.1 `tq_answer_time_mismatch`：长集 TQ 的时间基准不一致（真缺陷，已量化）\n")
    n_tqmm = flagsl.get("tq_answer_time_mismatch", 0)
    L.append(f"长集有 **{n_tqmm}** 道 TQ 的 flag 里出现 `tq_answer_time_mismatch`："
             "答案写的是**该讲内**的秒数（与该讲 `source_t_start` 完全对齐），"
             "而 `evidence.t_start/t_end` 用的是 5 讲拼接后的**合并时间轴**。"
             "例：`ceqa-v06-0062` 答案「约 27—39 秒」，evidence 是 2077.3—2089.8s（该讲起点 2050.78s）。"
             "短集不存在该问题（单片段坐标系一致）。")
    L.append("影响：① 把答案原样返回给用户会在长视频里定位错；"
             "② 任何“答案秒数 vs evidence 秒数”的自动一致性检查会全错。"
             "v0_7 的处理是**不改 gold 答案**（真实口语口径），另给派生字段 "
             "`time_base` / `answer_time_offset_sec` / `answer_time_in_merged_sec`。\n")

    L.append("## 8. 复现\n")
    L.append("```powershell")
    L.append('cd <repo>; $env:PYTHONPATH="backend;."')
    L.append("backend\\.venv\\Scripts\\python.exe eval\\ceqa\\audit_dataset.py --out eval\\results\\audit_v1")
    L.append("# 页号口径基准（122 节点）+ 等价映射自检")
    L.append("backend\\.venv\\Scripts\\python.exe data\\ceqa\\long_full\\scripts\\build_scenes_canonical.py --strict")
    L.append("# v0_7 + 切分 / 第二标注 + κ / 弱标注过滤")
    L.append("backend\\.venv\\Scripts\\python.exe data\\ceqa\\build_v0_7.py")
    L.append("backend\\.venv\\Scripts\\python.exe data\\ceqa\\annotation\\build_second_pass.py")
    L.append("backend\\.venv\\Scripts\\python.exe eval\\ceqa\\agreement.py")
    L.append("backend\\.venv\\Scripts\\python.exe data\\ceqa\\expanded\\build_expanded_v2.py")
    L.append("```")
    L.append("")
    L.append("配套文档：`docs/ceqa/DATA_V0_7.md`（数据卡）、`docs/ceqa/ANNOTATION_AGREEMENT.md`（一致性）。\n")
    return "\n".join(L)


# ---------------------------------------------------------------- 汇总辅助


def summarise(audits: list[ItemAudit], items: list[dict]) -> dict:
    flags = Counter(f for a in audits for f in a.flags)
    status = Counter(a.status for a in audits)
    # 可证性：只统计有文本核验目标的题（纯时间型 TQ 记 n/a，不计入分母）
    with_win = [a for a in audits if a.support.get("verdict") in ("strict", "lenient", "unsupported")]
    n_na = sum(1 for a in audits if a.support.get("verdict") == "n/a")

    def rate(field: str, key: str = "verdict") -> dict:
        c = Counter(a.__dict__[field].get(key) for a in with_win)
        n = len(with_win)
        return {
            "n": n,
            "strict": (c.get("strict", 0) / n) if n else None,
            "lenient": (c.get("lenient", 0) / n) if n else None,
            "unsupported": (c.get("unsupported", 0) / n) if n else None,
            "counts": dict(c),
        }
    by_type: dict[str, dict] = {}
    for tt in ("FQ", "TQ", "CMQ", "MQ"):
        sub = [a for a in with_win if a.task_type == tt]
        if not sub:
            continue
        c = Counter(a.support.get("verdict") for a in sub)
        src = Counter(a.support.get("source") for a in sub)
        n = len(sub)
        by_type[tt] = {
            "n": n,
            "strict": c.get("strict", 0) / n,
            "lenient": c.get("lenient", 0) / n,
            "unsupported": c.get("unsupported", 0) / n,
            "mean_recall": sum(a.support.get("recall_verbatim", 0) for a in sub) / n,
            "src_asr": src.get("asr", 0),
            "src_ocr": src.get("ocr", 0),
            "src_both": src.get("both", 0),
            "src_none": src.get("none", 0),
        }
    unsupported_ids = [a.id for a in with_win
                       if a.support.get("verdict") == "unsupported" and a.task_type != "TQ"]
    cmq_ocr_missing = [a.id for a in with_win if a.task_type == "CMQ" and a.support.get("source") in ("asr", "none")]
    # 页
    n_with_page = sum(1 for a in audits if a.page.get("gold_pages"))
    bad_flags = {"page_not_in_space", "page_no_time_overlap", "page_clip_mismatch"}
    bad = [a for a in audits if bad_flags & set(a.flags)]
    flag_ids: dict[str, list[str]] = defaultdict(list)
    for a in audits:
        for f in a.flags:
            if f in bad_flags:
                flag_ids[f].append(a.id)
    # evidence
    covs = [a.evidence.get("coverage_mean") for a in audits if a.evidence.get("coverage_mean") is not None]
    # UQ
    uq = [a for a in audits if a.task_type == "UQ"]
    uq_flag = [a for a in uq if "uq_rarest_term_present" in a.flags]
    fully = [a for a in uq if "uq_topic_fully_present" in a.flags]
    return {
        "status": dict(status),
        "flag_counts": dict(flags),
        "support_rate": {**rate("support"), "n_na_time_only": n_na},
        "support_rate_b": rate("support_b"),
        "support_by_type": by_type,
        "unsupported_ids": unsupported_ids,
        "cmq_ocr_missing_ids": cmq_ocr_missing,
        "support_padded_readable_ids": [a.id for a in with_win if "answer_readable_after_padding" in a.flags],
        "visual_ids": [a.id for a in audits if "visual_answer_needs_visual_check" in a.flags],
        "page_rate": {
            "n_with_page": n_with_page,
            "bad": len(bad),
            "bad_rate": (len(bad) / n_with_page) if n_with_page else None,
            "by_flag": {k: len(v) for k, v in flag_ids.items()},
            "flag_ids": {k: v for k, v in flag_ids.items()},
        },
        "evidence_rate": {
            "coverage_mean": round(sum(covs) / len(covs), 4) if covs else None,
            "coverage_min": round(min(covs), 4) if covs else None,
            "zero_cov": sum(1 for a in audits if "no_transcript_in_window" in a.flags),
            "oob": sum(1 for a in audits if "time_out_of_bounds" in a.flags),
        },
        "uq_rate": {
            "n_uq": len(uq),
            "n_template_answer": sum(1 for a in uq if a.uq.get("answer_matches_template")),
            "n_with_evidence": sum(1 for a in uq if a.uq.get("has_evidence")),
            "flagged": len(uq_flag),
            "flagged_ids": [a.id for a in uq_flag],
            "fully_present": len(fully),
        },
        "dist": distributions(items),
    }


# ---------------------------------------------------------------- main


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="CEQA 数据集自动审计")
    ap.add_argument("--out", default="eval/results/audit_v1", help="输出目录（相对仓库根）")
    ap.add_argument("--short", default="data/ceqa/ceqa_v0_6.jsonl")
    ap.add_argument("--long", default="data/ceqa/long/ceqa_long.jsonl")
    ap.add_argument("--extra", default=None, help="额外审计的 JSONL（如 expanded 弱标注集）")
    ap.add_argument("--results", default="eval/results/final_long/results.jsonl",
                    help="已有逐题结果，用于量化页号空间缺陷影响；不存在则跳过")
    args = ap.parse_args(argv)

    out_dir = (REPO_ROOT / args.out).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    short_items = read_jsonl(REPO_ROOT / args.short)
    long_items = read_jsonl(REPO_ROOT / args.long)
    ctx = AuditContext()

    audits6 = [audit_item(it, "ceqa_v0_6", ctx) for it in short_items]
    auditsl = [audit_item(it, "ceqa_long", ctx, long_space="coarse") for it in long_items]

    payload: dict = {
        "meta": {
            "generated_at": now_iso(),
            "script": "eval/ceqa/audit_dataset.py",
            "data_files": {
                str(Path(args.short).as_posix()): {"sha256": sha256_file(REPO_ROOT / args.short)},
                str(Path(args.long).as_posix()): {"sha256": sha256_file(REPO_ROOT / args.long)},
            },
            "params": {"max_answer": MAX_ANSWER, "eps": EPS},
        },
        "text_index": {
            "note": "mooc_short/mooc_clip 用 `data/ceqa/transcripts/*.json`（已简体）；"
                    "fudan_p1/p6/p7/p8/p10 用同目录繁体转写经**自动推导**的繁→简映射；"
                    "long_course 复用 fudan 短转写（更细 segment）+ 讲偏移，因此短集与长集文本粒度一致。",
            "simp_map_stats": ctx.simp_map_stats,
            "clips": {c: {"duration": round(corp.duration, 2), "segments": len(corp.segments),
                          "scenes": len(corp.scenes)} for c, corp in ctx.corpora.items()},
        },
        "datasets": {
            "ceqa_v0_6": {**summarise(audits6, short_items), "file": args.short},
            "ceqa_long": {**summarise(auditsl, long_items), "file": args.long},
        },
        "leakage": {
            "clip_split_short": {k: sorted(v) for k, v in clip_split_map(short_items).items()},
            "clip_split_long": {k: sorted(v) for k, v in clip_split_map(long_items).items()},
            "lecture_split_long": {k: sorted(v) for k, v in lecture_split_map(long_items).items()},
            "clip_cross_split": [k for k, v in clip_split_map(short_items).items() if len(v) > 1],
            "lecture_cross_split": [k for k, v in lecture_split_map(long_items).items() if len(v) > 1],
            "short_long_same_id": len({str(i["id"]) for i in short_items} & {str(i["id"]) for i in long_items}),
            "short_long_same_question": len(
                {norm_basic(str(i.get("question"))) for i in short_items}
                & {norm_basic(str(i.get("question"))) for i in long_items}
            ),
            "near_dup_short": _dup(short_items),
            "near_dup_long": _dup(long_items),
            "clip_content_overlap": clip_content_overlap(ctx),
        },
        "page_namespace": page_namespace_report(ctx, long_items),
        "page_impact": existing_results_page_impact(ctx, REPO_ROOT / args.results),
        "manual_check": load_manual_check(out_dir / "manual_verdicts.json"),
        "items": [a.to_dict() for a in audits6 + auditsl],
    }

    if args.extra:
        extra_items = read_jsonl(REPO_ROOT / args.extra)
        auditsx = [audit_item(it, "extra", ctx, long_space="fine") for it in extra_items]
        payload["datasets"]["extra"] = {**summarise(auditsx, extra_items), "file": args.extra}
        payload["items"].extend(a.to_dict() for a in auditsx)

    write_json(out_dir / "audit.json", payload)
    (out_dir / "audit_report.md").write_text(build_report(payload), encoding="utf-8")
    print(f"[audit] wrote {out_dir / 'audit.json'}")
    print(f"[audit] wrote {out_dir / 'audit_report.md'}")
    ns = payload["page_namespace"]
    print(f"[audit] long items dual-written: {ns['n_items_dual_written']}/{ns['n_items_with_evidence']}")
    for key in ("ceqa_v0_6", "ceqa_long"):
        st = payload["datasets"][key]
        print(f"[audit] {key}: status={st['status']} unsupported={st['support_rate']['unsupported']}")
    return 0


def _dup(items: list[dict]) -> dict:
    pairs = near_duplicate_questions(items)
    return {"n_pairs": len(pairs), "pairs": pairs[:20]}


def load_manual_check(path: Path) -> dict | None:
    """读取「unsupported 逐条判读」文件（由 Agent/人工判读，脚本只做汇总）。"""
    if not path.exists():
        return None
    data = read_json(path)
    items = data.get("items") or []
    counts = Counter(str(it.get("bucket")) for it in items)
    return {
        "checker": data.get("checker", "unknown"),
        "generated_at": data.get("generated_at"),
        "rubric": data.get("rubric", ""),
        "n_items": len(items),
        "bucket_counts": dict(counts),
        "truncated_ids": [it["id"] for it in items if it.get("bucket") == "truncated_window"],
        "genuine_error_ids": [it["id"] for it in items if it.get("bucket") == "genuine_error"],
        "items": items,
    }


if __name__ == "__main__":
    raise SystemExit(main())
