"""LLM Agent + RAG — CMTEI 检索为主；保留 baseline 子串供消融。

问答模式：
- legacy（缺省）：保持原有 CMTEI/baseline 话术，旧客户端行为完全不变；
- ecg：校准拒答 + 证据冲突提示（报告 6.7–6.8 节），由请求参数
  ``answer_mode="ecg"`` 或环境变量 ``ZHIXUE_ANSWER_MODE=ecg`` 触发。
"""

from __future__ import annotations

import os
from typing import Any

from app.schemas.ask import EvidenceItem
from app.schemas.timeline import TimelineResponse
from app.services import aefw, abstention, cmtei_index, conflict

# In-memory stub store until PG + pgvector integration (P0-5b).
_course_context: dict[str, list[str]] = {}

ECG_ABSTAIN_PREFIX = "证据不足：课程中未找到足够支撑，最接近的是 "
ECG_NO_NEAREST = "暂无相关片段。"
ECG_LEGACY = "legacy"
ECG_MODE = "ecg"


def set_course_context(course_id: str, chunks: list[str]) -> None:
    _course_context[course_id] = chunks


def clear_for_tests() -> None:
    _course_context.clear()
    cmtei_index.clear_for_tests()
    aefw.clear_for_tests()


def index_from_timeline(timeline: TimelineResponse) -> None:
    """timeline ingest 后同步构建 CMTEI，并保留文本块作 baseline。"""
    cmtei_index.build_from_timeline(timeline)
    chunks = [c.text for c in timeline.cues if c.text]
    for sl in timeline.slides or []:
        parts = [f"[第{sl.page}页·{sl.kind or 'slide'}] {sl.title}"]
        if sl.summary:
            parts.append(sl.summary)
        if sl.bullets:
            parts.append("；".join(sl.bullets))
        if sl.ocr_text:
            parts.append(f"画面OCR：{sl.ocr_text}")
        chunks.append(" ".join(parts))
    set_course_context(timeline.course_id, chunks)


def _match_chunks(chunks: list[str], question: str) -> list[str]:
    return cmtei_index.baseline_substring_search(chunks, question, top_k=3)


def _hits_to_evidence(hits: list[cmtei_index.EvidenceHit]) -> list[EvidenceItem]:
    items: list[EvidenceItem] = []
    for h in hits:
        n = h.node
        items.append(
            EvidenceItem(
                node_id=n.node_id,
                modality=n.modality,
                t_start=n.t_start,
                t_end=n.t_end,
                page=n.page,
                text=n.text,
                score=round(h.score, 4),
                lex=round(h.lex, 4),
                temp=round(h.temp, 4),
                xmodal=round(h.xmodal, 4),
                chain=h.chain,
            )
        )
    return items


# ---------------------------------------------------------------------------
# ECG（校准拒答 + 证据冲突提示）辅助
# ---------------------------------------------------------------------------
def _env_float(name: str, default: float) -> float:
    raw = os.environ.get(name)
    if raw is None or not str(raw).strip():
        return float(default)
    try:
        return float(str(raw).strip())
    except ValueError:
        return float(default)


def _resolve_answer_mode(answer_mode: str | None) -> str:
    """显式参数 > env ZHIXUE_ANSWER_MODE > legacy；未知值按 legacy 兼容处理。"""
    raw = answer_mode
    if raw is None or not str(raw).strip():
        raw = os.environ.get("ZHIXUE_ANSWER_MODE")
    mode = str(raw or ECG_LEGACY).strip().lower()
    return ECG_MODE if mode == ECG_MODE else ECG_LEGACY


def _fmt_span(t_start: float, t_end: float, page: int | None) -> str:
    """格式化证据位置：``12–16s · 第2页``。"""
    where = f"{float(t_start):.0f}–{float(t_end):.0f}s"
    if page is not None:
        where += f" · 第{int(page)}页"
    return where


def _intervals_overlap(a: EvidenceItem, b: EvidenceItem) -> bool:
    return min(a.t_end, b.t_end) > max(a.t_start, b.t_start)


def _resolve_page(head: EvidenceItem, evidence: list[EvidenceItem]) -> int | None:
    """ASR 节点自身无页码；用时间重叠的 OCR/ fused 证据补出所在页。"""
    if head.page is not None:
        return int(head.page)
    for e in evidence:
        if e is head or e.page is None:
            continue
        if _intervals_overlap(head, e):
            return int(e.page)
    for e in evidence:
        if e is head or e.page is None or not e.text:
            continue
        if e.text in head.text or head.text in e.text:
            return int(e.page)
    return None


def _ecg_abstain_text(nearest: EvidenceItem | None, page: int | None = None) -> str:
    if nearest is None:
        return ECG_ABSTAIN_PREFIX + ECG_NO_NEAREST
    return f"{ECG_ABSTAIN_PREFIX}{nearest.text.strip()}（{_fmt_span(nearest.t_start, nearest.t_end, page)}）"


def _ecg_answer_text(
    evidence: list[EvidenceItem],
    conflicts: list[dict[str, Any]],
) -> str:
    """ECG 模式固定答案格式：结论 + 时间戳/页号 + 原文引用（可追加冲突提示）。"""
    head = evidence[0]
    page = _resolve_page(head, evidence)
    conclusion = head.text.strip().rstrip("。！？；;.，, ")
    where = _fmt_span(head.t_start, head.t_end, page)
    answer = f"结论：{conclusion}（时间 {where}）引用：{head.text.strip()}"
    # 另见只列非 fused 且与主证据时间重叠的补充证据（避免弱相关命中与重复拼接文本）
    others = [
        e
        for e in evidence[1:]
        if e.modality != "fused" and _intervals_overlap(e, head)
    ][:2]
    if others:
        answer += "；另见：" + " / ".join(e.text[:40] for e in others)
    summary = conflict.conflicts_summary(conflicts)
    if summary:
        answer += f"\n提示：讲解与课件不一致 —— {summary}"
    return answer


def _ecg_fill_meta(
    meta: dict[str, Any],
    *,
    abstained: bool,
    reason: str,
    confidence: float,
    sufficiency_value: float,
    conflicts: list[dict[str, Any]],
    calibrator: abstention.Calibrator,
) -> None:
    meta.update(
        {
            "answer_mode": ECG_MODE,
            "abstained": bool(abstained),
            "reason": reason or None,
            "confidence": round(float(confidence), 4),
            "sufficiency": round(float(sufficiency_value), 4),
            "conflicts": list(conflicts),
            "tau_sufficiency": round(calibrator.tau_sufficiency, 4),
            "tau_confidence": round(calibrator.tau_confidence, 4),
        }
    )


def _ecg_no_evidence(
    meta: dict[str, Any],
) -> tuple[str, list[str], list[EvidenceItem], dict[str, Any]]:
    """ECG 模式下没有任何 CMTEI 证据：固定拒答话术（no_evidence）。"""
    cal = abstention.Calibrator.from_env()
    _ecg_fill_meta(
        meta,
        abstained=True,
        reason=abstention.REASON_NO_EVIDENCE,
        confidence=0.0,
        sufficiency_value=0.0,
        conflicts=[],
        calibrator=cal,
    )
    return _ecg_abstain_text(None), [], [], meta


def _ecg_focus(evidence: list[EvidenceItem], k: int = 3) -> list[EvidenceItem]:
    """只对答案主证据（Top-K，默认 3 条）做冲突检测，避免弱相关命中造成误报。"""
    return evidence[: max(1, min(k, len(evidence)))] if evidence else []


def _ecg_reply(
    hits: list[cmtei_index.EvidenceHit],
    evidence: list[EvidenceItem],
    meta: dict[str, Any],
) -> tuple[str, list[str], list[EvidenceItem], dict[str, Any]]:
    """ECG 模式主路径：式(18) 充分性 → 式(19) 校准 → 式(20) 拒答 → 答案/提示。"""
    cal = abstention.Calibrator.from_env()
    n_claims = abstention.estimate_claims(evidence[0].text if evidence else "")
    suff = abstention.sufficiency(hits, n_claims)
    raw_conf = abstention.raw_confidence(hits)
    conf = cal.calibrate(raw_conf)
    focused = _ecg_focus(evidence)
    conflicts = conflict.detect_conflicts(focused)
    abstained, reason = cal.should_abstain(suff, conf, n_evidence=len(hits))

    _ecg_fill_meta(
        meta,
        abstained=abstained,
        reason=reason,
        confidence=conf,
        sufficiency_value=suff,
        conflicts=conflicts,
        calibrator=cal,
    )

    if abstained:
        nearest = evidence[0] if evidence else None
        page = _resolve_page(nearest, evidence) if nearest else None
        return _ecg_abstain_text(nearest, page), ([nearest.text] if nearest else []), evidence, meta

    sources = [e.text for e in evidence]
    return _ecg_answer_text(evidence, conflicts), sources, evidence, meta


async def answer_question(
    course_id: str,
    question: str,
    *,
    method: str | None = None,
    answer_mode: str | None = None,
) -> tuple[str, list[str], list[EvidenceItem], dict[str, Any]]:
    """返回 (answer, sources, evidence, meta)。

    method: cmtei | baseline；默认读环境 ZHIXUE_RETRIEVAL，缺省 cmtei。
    answer_mode: legacy | ecg；默认读环境 ZHIXUE_ANSWER_MODE，缺省 legacy。
    """
    mode = (method or os.environ.get("ZHIXUE_RETRIEVAL") or "cmtei").strip().lower()
    ecg_mode = _resolve_answer_mode(answer_mode)
    if ecg_mode == ECG_MODE:
        # ECG 依赖 CMTEI 证据链，忽略 baseline 消融开关
        mode = "cmtei"
    weights = aefw.get_weights(course_id)
    meta: dict[str, Any] = {
        "retrieval": mode,
        "fusion_weights": weights.as_dict(),
    }

    if mode == "baseline":
        chunks = _course_context.get(course_id, [])
        if not chunks:
            return (
                f"课程 {course_id} 暂无索引内容，请等待转写与对齐完成后再提问。",
                [],
                [],
                meta,
            )
        hits_text = _match_chunks(chunks, question)
        answer = "（baseline 子串）根据课程内容：" + " ".join(hits_text[:3])
        return answer, hits_text[:3], [], meta

    # CMTEI (+ AEFW 权重)
    index = cmtei_index.get_index(course_id)
    if index is None or not index.nodes:
        # 兼容：仅有旧 context 时降级 baseline
        chunks = _course_context.get(course_id, [])
        if not chunks:
            if ecg_mode == ECG_MODE:
                return _ecg_no_evidence(meta)
            return (
                f"课程 {course_id} 暂无索引内容，请等待转写与对齐完成后再提问。",
                [],
                [],
                meta,
            )
        if ecg_mode == ECG_MODE:
            meta["retrieval"] = "baseline_fallback"
            return _ecg_no_evidence(meta)
        hits_text = _match_chunks(chunks, question)
        meta["retrieval"] = "baseline_fallback"
        answer = "（RAG 占位/降级）根据课程内容：" + " ".join(hits_text[:3])
        return answer, hits_text[:3], [], meta

    top_k = 3 if ecg_mode != ECG_MODE else int(max(1, _env_float("ZHIXUE_ECG_TOP_K", 5)))
    hits = cmtei_index.search(course_id, question, top_k=top_k, weights=weights)
    evidence = _hits_to_evidence(hits)
    sources = [e.text for e in evidence]
    if not evidence:
        if ecg_mode == ECG_MODE:
            return _ecg_no_evidence(meta)
        return (
            f"课程 {course_id} 未检索到高置信证据，请换个问法或检查 timeline 是否已入库。",
            [],
            [],
            meta,
        )

    # 正反馈：用 Top-1 通道强度微调 AEFW（可关）
    if os.environ.get("ZHIXUE_AEFW_ONLINE", "1") not in ("0", "false", "False"):
        top = hits[0]
        aefw.update_from_feedback(
            course_id,
            lex_signal=top.lex,
            temp_signal=top.temp,
            xmodal_signal=top.xmodal,
        )
        meta["fusion_weights_after"] = aefw.get_weights(course_id).as_dict()

    if ecg_mode == ECG_MODE:
        return _ecg_reply(hits, evidence, meta)

    head = evidence[0]
    where = f"{head.t_start:.0f}–{head.t_end:.0f}s"
    if head.page is not None:
        where += f" · 第{head.page}页"
    answer = f"（CMTEI）在 {where} 相关内容：{head.text}"
    if len(evidence) > 1:
        answer += "；另见：" + " / ".join(e.text[:40] for e in evidence[1:])
    return answer, sources, evidence, meta
