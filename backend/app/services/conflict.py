"""证据冲突检测 — 讲解（ASR）与课件（OCR）不一致提示（对应报告 6.8 节）。

目标：在 CMTEI 证据对（时间重叠的 ASR ↔ OCR，必要时用 fused）上检测
“讲解与课件讲的不一样”，给前端/答案追加中文提示，而不是静默融合。

检测四类冲突：
1. 数字：分数 / 年份 / 系数等数值不一致（含“第 N 页”页码与对齐页不一致）；
2. 正负号：正相关/负相关、上升/下降、增加/减少等方向相反；
3. 否定：一边肯定一边否定（不是 / 不能 / 没有 / 未 …）；
4. 术语：文本高度相似、但关键术语不同（如 批量梯度下降 vs 随机梯度下降）。

简繁混排：ASR 转写常用繁体而 OCR 课件为简体，比较前先做轻量繁→简
字符映射（仅覆盖常用字，不引第三方库）并做 NFKC 归一化，避免把简繁差异
误判为冲突。

纯 Python（标准库）实现，便于单元测试与消融。
"""

from __future__ import annotations

import difflib
import re
import unicodedata
from typing import Any, Iterable

# 常用繁 → 简单字映射（只覆盖课程转写/课件里高频字；宁缺毋滥，不做词组替换）
_TRAD_TO_SIMP = str.maketrans(
    {
        "這": "这", "裡": "里", "個": "个", "們": "们", "為": "为", "與": "与",
        "對": "对", "錯": "错", "課": "课", "講": "讲", "說": "说", "寫": "写",
        "轉": "转", "錄": "录", "時": "时", "間": "间", "鏈": "链", "應": "应",
        "該": "该", "證": "证", "據": "据", "驗": "验", "標": "标", "準": "准",
        "評": "评", "頁": "页", "數": "数", "學": "学", "習": "习", "訓": "训",
        "練": "练", "資": "资", "預": "预", "測": "测", "確": "确", "認": "认",
        "識": "识", "別": "别", "課": "课", "圖": "图", "層": "层", "經": "经",
        "過": "过", "網": "网", "絡": "络", "記": "记", "憶": "忆", "點": "点",
        "線": "线", "擊": "击", "夠": "够", "機": "机", "會": "会", "後": "后",
        "麼": "么", "幾": "几", "當": "当", "發": "发", "現": "现", "實": "实",
        "際": "际", "體": "体", "變": "变", "化": "化", "負": "负", "責": "责",
        "總": "总", "結": "结", "論": "论", "關": "关", "鍵": "键", "值": "值",
        "誤": "误", "差": "差", "題": "题", "問": "问", "訓": "训", "練": "练",
        "步": "步", "驟": "骤", "演": "演", "示": "示", "範": "范", "圍": "围",
        "單": "单", "調": "调", "參": "参", "權": "权", "重": "重", "疊": "叠",
        "卷": "卷", "積": "积", "階": "阶", "段": "段", "過": "过", "程": "程",
        "裡": "里", "邊": "边", "際": "际", "內": "内", "容": "容", "終": "终",
        "開": "开", "啟": "启", "閉": "闭", "雜": "杂", "簡": "简", "統": "统",
        "計": "计", "畫": "画", "舉": "举", "例": "例", "麼": "么", "甚": "甚",
        "嗎": "吗", "呢": "呢", "還": "还", "將": "将", "於": "于", "從": "从",
        "來": "来", "去": "去", "買": "买", "賣": "卖", "價": "价", "錢": "钱",
        "號": "号", "稱": "称", "義": "义", "處": "处", "理": "理", "運": "运",
        "輸": "输", "輸": "输", "離": "离", "散": "散", "穩": "稳", "健": "健",
        "設": "设", "置": "置", "據": "据", "捨": "舍", "棄": "弃", "樣": "样",
        "種": "种", "類": "类", "屬": "属", "於": "于", "語": "语", "詞": "词",
        "彙": "汇", "編": "编", "碼": "码", "譯": "译", "讀": "读", "書": "书",
        "筆": "笔", "記": "记", "資": "资", "訊": "讯", "網": "网", "頁": "页",
    }
)

# 正负 / 方向词（成对；命中一侧即认为有极性）
_POS_WORDS = ("正相关", "正数", "正值", "正号", "正向", "上升", "增加", "增大", "提高", "升高", "顺时针", "递增", "上调")
_NEG_WORDS = ("负相关", "负数", "负值", "负号", "反向", "下降", "减少", "减小", "降低", "逆时针", "递减", "下调")

# 否定表达（优先多字短语；单字另做误判过滤）
_NEG_PHRASES = (
    "并非", "不是", "不能", "不会", "没有", "无法", "未曾", "否认", "不再",
    "不够", "不应", "不应该", "不等于", "不支持", "不成立", "不一致", "不相同",
    "不相等", "未", "没", "无", "不",
)
# 含否定字但并非否定的常见词（比较前先剔除）
_NEG_FALSE_FRIENDS = (
    "不同", "不断", "不过", "不仅", "不论", "不少", "不久", "不错", "不妨",
    "未来", "无论", "无线", "非但", "否则", "是否", "非常", "非线", "未知数",
)

_NUM_RE = re.compile(r"[-+]?\d+(?:\.\d+)?%?")
_PAGE_REF_RE = re.compile(r"第\s*(\d+)\s*页")
_TIME_RE = re.compile(r"\d{1,2}:\d{2}(?::\d{2})?")
_SPLIT_RE = re.compile(r"\s+")

_TERM_SIM_THRESHOLD = 0.72  # 高相似但关键术语不同的判定门槛


# ---------------------------------------------------------------------------
# 文本归一化
# ---------------------------------------------------------------------------
def to_simplified(text: str) -> str:
    """轻量繁→简单字映射（不依赖第三方库）。"""
    return (text or "").translate(_TRAD_TO_SIMP)


def normalize_text(text: str) -> str:
    """NFKC + 繁转简 + 连字符归一 + 空白折叠（仅用于比较，不改原文）。"""
    t = unicodedata.normalize("NFKC", text or "")
    t = to_simplified(t)
    t = t.replace("−", "-").replace("–", "-").replace("—", "-").replace("－", "-")
    t = _TIME_RE.sub(" ", t)
    t = _SPLIT_RE.sub(" ", t).strip().lower()
    return t


def _numbers(text: str) -> list[float]:
    """抽取数值（排除“第 N 页”页引用与时间戳）。"""
    cleaned = _PAGE_REF_RE.sub(" ", text or "")
    values: list[float] = []
    for m in _NUM_RE.finditer(cleaned):
        tok = m.group(0).rstrip("%")
        try:
            values.append(float(tok))
        except ValueError:
            continue
    return values


def _page_refs(text: str) -> list[int]:
    return [int(m.group(1)) for m in _PAGE_REF_RE.finditer(text or "")]


def _polarity(text: str) -> tuple[list[str], list[str]]:
    pos = [w for w in _POS_WORDS if w in text]
    neg = [w for w in _NEG_WORDS if w in text]
    return pos, neg


def _negations(text: str) -> list[str]:
    cleaned = text or ""
    for word in _NEG_FALSE_FRIENDS:
        cleaned = cleaned.replace(word, "")
    found: list[str] = []
    for phrase in sorted(_NEG_PHRASES, key=len, reverse=True):
        if phrase in cleaned:
            found.append(phrase)
            cleaned = cleaned.replace(phrase, " ")
    return found


def _multiset_diff(a: list[float], b: list[float]) -> tuple[list[float], list[float]]:
    pool = list(b)
    only_a: list[float] = []
    for x in a:
        if x in pool:
            pool.remove(x)
        else:
            only_a.append(x)
    only_b = pool
    return only_a, only_b


def _fmt_num(x: float) -> str:
    return f"{x:g}"


# ---------------------------------------------------------------------------
# 证据对
# ---------------------------------------------------------------------------
def _get(ev: Any, name: str, default: Any = None) -> Any:
    if isinstance(ev, dict):
        return ev.get(name, default)
    return getattr(ev, name, default)


def _overlap(a: Any, b: Any) -> float:
    try:
        a0, a1 = float(_get(a, "t_start", 0) or 0), float(_get(a, "t_end", 0) or 0)
        b0, b1 = float(_get(b, "t_start", 0) or 0), float(_get(b, "t_end", 0) or 0)
    except (TypeError, ValueError):
        return 0.0
    return min(a1, b1) - max(a0, b0)


def _pair_window(a: Any, b: Any) -> tuple[float, float]:
    a0, a1 = float(_get(a, "t_start", 0) or 0), float(_get(a, "t_end", 0) or 0)
    b0, b1 = float(_get(b, "t_start", 0) or 0), float(_get(b, "t_end", 0) or 0)
    lo, hi = max(a0, b0), min(a1, b1)
    if hi <= lo:
        lo, hi = min(a0, b0), min(a0, b0)
    return lo, hi


def _fused_sides(text: str) -> tuple[str, str]:
    """拆分 CMTEI fused 文本 ``ASR ‖ 第N页·OCR``；无分隔时两侧同文。"""
    if "‖" in (text or ""):
        left, _, right = text.partition("‖")
        right = re.sub(r"^\s*第\s*\d+\s*页\s*[·:：]?\s*", "", right)
        return left.strip(), right.strip()
    return text or "", text or ""


def _evidence_pairs(evidence: Iterable[Any]) -> list[tuple[Any, Any, str, str]]:
    """返回 (asr_like, ocr_like, asr_text, ocr_text) 候选对。

    优先 ASR×OCR；只有缺一种模态时才退回 fused（拆分两侧文本）。
    """
    items = [e for e in (evidence or []) if e is not None]
    asr = [e for e in items if str(_get(e, "modality", "")).lower() == "asr"]
    ocr = [e for e in items if str(_get(e, "modality", "")).lower() == "ocr"]
    fused = [e for e in items if str(_get(e, "modality", "")).lower() == "fused"]

    pairs: list[tuple[Any, Any, str, str]] = []
    for a in asr:
        for o in ocr:
            if _overlap(a, o) > 0:
                pairs.append((a, o, str(_get(a, "text", "") or ""), str(_get(o, "text", "") or "")))
    if pairs:
        return pairs
    for f in fused:
        f_asr, f_ocr = _fused_sides(str(_get(f, "text", "") or ""))
        for o in ocr:
            if _overlap(f, o) > 0:
                pairs.append((f, o, f_asr, str(_get(o, "text", "") or "")))
        for a in asr:
            if _overlap(f, a) > 0:
                pairs.append((f, a, str(_get(a, "text", "") or ""), f_ocr))
    if not pairs:
        # 只剩 fused 节点时：比较 fused 内部 ASR 侧 vs OCR 侧
        for f in fused:
            f_asr, f_ocr = _fused_sides(str(_get(f, "text", "") or ""))
            if f_asr and f_ocr:
                pairs.append((f, f, f_asr, f_ocr))
    return pairs


# ---------------------------------------------------------------------------
# 单对冲突检测
# ---------------------------------------------------------------------------
def _hint_for(
    kind: str,
    asr_text: str,
    ocr_text: str,
    *,
    numbers: tuple[list[float], list[float]] | None = None,
    page_ref: int | None = None,
    page: int | None = None,
    sign_words: tuple[list[str], list[str]] | None = None,
    neg_words: tuple[list[str], list[str]] | None = None,
    term_words: tuple[str, str] | None = None,
) -> str:
    if kind == "数字":
        if page_ref is not None and page is not None:
            return f"讲解提到「第{page_ref}页」，但该片段对齐到第{page}页课件，请核对。"
        nums_a, nums_b = numbers or ([], [])
        a = "、".join(_fmt_num(x) for x in nums_a[:3]) or "—"
        b = "、".join(_fmt_num(x) for x in nums_b[:3]) or "—"
        return f"讲解中的数值「{a}」与课件「{b}」不一致，请以课件与教材核对。"
    if kind == "正负号":
        words_a, words_b = (sign_words or ([], []))
        a = "、".join(words_a[:2]) or "正向"
        b = "、".join(words_b[:2]) or "方向相反"
        return f"讲解的方向/正负表述「{a}」与课件「{b}」相反，请核对正负号与增减方向。"
    if kind == "否定":
        a = "、".join((neg_words or ([], []))[0][:2]) or "肯定"
        b = "、".join((neg_words or ([], []))[1][:2]) or "肯定"
        return f"讲解与课件在肯定/否定上相反（「{a}」vs「{b}」），请核对表述。"
    if kind == "术语":
        a, b = term_words or ("", "")
        return f"讲解与课件关键术语不一致（「{a}」vs「{b}」），请核对术语定义。"
    return "讲解与课件表述不一致，请核对。"


def _make_conflict(
    *,
    kind: str,
    severity: float,
    t_start: float,
    t_end: float,
    page: int | None,
    asr_text: str,
    ocr_text: str,
    hint: str,
) -> dict[str, Any]:
    return {
        "t_start": round(float(t_start), 3),
        "t_end": round(float(t_end), 3),
        "page": page,
        "asr_text": asr_text,
        "ocr_text": ocr_text,
        "kind": kind,
        "severity": round(min(0.99, max(0.05, float(severity))), 3),
        "hint": hint,
    }


def _detect_for_pair(
    asr_text: str,
    ocr_text: str,
    *,
    t_start: float,
    t_end: float,
    page: int | None,
) -> list[dict[str, Any]]:
    na, no = normalize_text(asr_text), normalize_text(ocr_text)
    if not na or not no:
        return []
    conflicts: list[dict[str, Any]] = []
    sim = difflib.SequenceMatcher(None, na, no).ratio()

    # 1) 页码：讲解提到“第 N 页”，但该片段对齐到别的页
    refs = [p for p in _page_refs(na)]
    if refs and page is not None and any(p != int(page) for p in refs):
        bad = next(p for p in refs if p != int(page))
        conflicts.append(
            _make_conflict(
                kind="数字",
                severity=0.6,
                t_start=t_start,
                t_end=t_end,
                page=page,
                asr_text=asr_text,
                ocr_text=ocr_text,
                hint=_hint_for("数字", asr_text, ocr_text, page_ref=bad, page=page),
            )
        )

    # 2) 数字：内容数值不一致（页引用已在上面处理，这里排除）
    nums_a, nums_b = _numbers(na), _numbers(no)
    if nums_a and nums_b:
        only_a, only_b = _multiset_diff(nums_a, nums_b)
        if only_a or only_b:
            # 同绝对值、异号 → 正负号冲突
            sign_pairs: list[tuple[float, float]] = []
            rest_a, rest_b = list(only_a), list(only_b)
            for x in list(rest_a):
                for y in list(rest_b):
                    if abs(abs(x) - abs(y)) < 1e-9 and ((x < 0) != (y < 0)):
                        sign_pairs.append((x, y))
                        rest_a.remove(x)
                        rest_b.remove(y)
                        break
            if sign_pairs:
                conflicts.append(
                    _make_conflict(
                        kind="正负号",
                        severity=0.85,
                        t_start=t_start,
                        t_end=t_end,
                        page=page,
                        asr_text=asr_text,
                        ocr_text=ocr_text,
                        hint=(
                            f"讲解中的符号「{_fmt_num(sign_pairs[0][0])}」与课件"
                            f"「{_fmt_num(sign_pairs[0][1])}」正负相反，请核对正负号。"
                        ),
                    )
                )
            if rest_a or rest_b:
                mismatch = len(rest_a) + len(rest_b)
                ratio = mismatch / max(1, len(nums_a) + len(nums_b))
                severity = 0.55 + 0.45 * min(1.0, ratio)
                if sim >= 0.6:
                    severity += 0.05
                conflicts.append(
                    _make_conflict(
                        kind="数字",
                        severity=severity,
                        t_start=t_start,
                        t_end=t_end,
                        page=page,
                        asr_text=asr_text,
                        ocr_text=ocr_text,
                        hint=_hint_for(
                            "数字",
                            asr_text,
                            ocr_text,
                            numbers=(rest_a, rest_b),
                        ),
                    )
                )

    # 3) 正负 / 方向
    pos_a, neg_a = _polarity(na)
    pos_b, neg_b = _polarity(no)
    if (pos_a and neg_b) or (neg_a and pos_b):
        conflicts.append(
            _make_conflict(
                kind="正负号",
                severity=0.85,
                t_start=t_start,
                t_end=t_end,
                page=page,
                asr_text=asr_text,
                ocr_text=ocr_text,
                hint=_hint_for(
                    "正负号",
                    asr_text,
                    ocr_text,
                    sign_words=(pos_a + neg_a, pos_b + neg_b),
                ),
            )
        )

    # 4) 否定
    neg_asr = _negations(na)
    neg_ocr = _negations(no)
    if bool(neg_asr) != bool(neg_ocr):
        conflicts.append(
            _make_conflict(
                kind="否定",
                severity=0.8,
                t_start=t_start,
                t_end=t_end,
                page=page,
                asr_text=asr_text,
                ocr_text=ocr_text,
                hint=_hint_for(
                    "否定",
                    asr_text,
                    ocr_text,
                    neg_words=(neg_asr or ["（无否定词）"], neg_ocr or ["（无否定词）"]),
                ),
            )
        )

    # 5) 术语：高度相似但关键 token 不同（前面已判出其它冲突则不重复报）
    kinds = {c["kind"] for c in conflicts}
    if not kinds and sim >= _TERM_SIM_THRESHOLD:
        diffs = [
            tag
            for tag in difflib.SequenceMatcher(None, na, no).get_opcodes()
            if tag[0] in ("replace", "delete", "insert")
        ]
        replace_terms = [
            (na[i1:i2], no[j1:j2])
            for tag, i1, i2, j1, j2 in diffs
            if tag == "replace" and i2 - i1 >= 2 and j2 - j1 >= 2
        ]
        if not replace_terms:
            # 允许一侧整段缺省（术语漏写/多写）但另一侧至少 2 字
            replace_terms = [
                (na[i1:i2], no[j1:j2])
                for tag, i1, i2, j1, j2 in diffs
                if i2 - i1 >= 2 or j2 - j1 >= 2
            ]
        if replace_terms:
            ta, tb = replace_terms[0]
            conflicts.append(
                _make_conflict(
                    kind="术语",
                    severity=0.4 + 0.45 * sim,
                    t_start=t_start,
                    t_end=t_end,
                    page=page,
                    asr_text=asr_text,
                    ocr_text=ocr_text,
                    hint=_hint_for(
                        "术语", asr_text, ocr_text, term_words=(ta or "—", tb or "—")
                    ),
                )
            )

    return conflicts


# ---------------------------------------------------------------------------
# 对外入口
# ---------------------------------------------------------------------------
def detect_conflicts(evidence: Iterable[Any] | None) -> list[dict[str, Any]]:
    """检测证据冲突；输入为 EvidenceItem 列表（也兼容 dict / 其它带字段对象）。

    返回按 (severity 降序, t_start 升序) 排序的冲突列表，每条字段：
    t_start / t_end / page / asr_text / ocr_text / kind(数字|正负号|否定|术语)
    / severity(0-1) / hint(中文提示)。空证据或没有冲突时返回 []。
    """
    results: list[dict[str, Any]] = []
    for asr_like, ocr_like, asr_text, ocr_text in _evidence_pairs(evidence):
        page = _get(ocr_like, "page", None)
        if page is None or page == "":
            page = _get(asr_like, "page", None)
        if page is not None:
            try:
                page = int(page)
            except (TypeError, ValueError):
                page = None
        t0, t1 = _pair_window(asr_like, ocr_like)
        results.extend(
            _detect_for_pair(asr_text, ocr_text, t_start=t0, t_end=t1, page=page)
        )

    # 去重：同一时间段 + 类型 + 文本片段，避免 asr/ocr 多节点重复报
    deduped: list[dict[str, Any]] = []
    seen: set[tuple] = set()
    for c in results:
        key = (
            c["kind"],
            round(c["t_start"], 1),
            round(c["t_end"], 1),
            normalize_text(c["asr_text"])[:30],
            normalize_text(c["ocr_text"])[:30],
        )
        if key in seen:
            continue
        seen.add(key)
        deduped.append(c)

    deduped.sort(key=lambda c: (-c["severity"], c["t_start"], c["kind"]))
    return deduped


def conflicts_summary(conflicts: list[dict[str, Any]], *, limit: int = 2) -> str:
    """把冲突列表压成一句中文提示（用于答案追加），无冲突返回空串。"""
    if not conflicts:
        return ""
    hints = [str(c.get("hint", "")).strip() for c in conflicts[: max(1, int(limit))]]
    hints = [h for h in hints if h]
    if not hints:
        return ""
    return "；".join(hints)
