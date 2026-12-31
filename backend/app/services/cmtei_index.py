"""CMTEI — Cross-Modal Temporal Evidence Index（跨模态时序证据索引）.

新索引：节点 = ASR / OCR(slide) / fused；边 = 对齐分（时间重叠×文本相似）。
新检索：s(n)=λ1·lex + λ2·temp + λ3·xmodal，展开证据链。
"""

from __future__ import annotations

from dataclasses import dataclass, field

from app.schemas.timeline import TimelineCue, TimelineResponse, TimelineSlide
from app.services.aefw import FusionWeights, get_weights
from app.services.alignment import alignment_score, normalized_text_similarity
from app.schemas.transcript import OcrBlock, OcrPageResult, TranscriptSegment


@dataclass
class EvidenceNode:
    node_id: str
    course_id: str
    modality: str  # asr | ocr | fused
    t_start: float
    t_end: float
    page: int | None
    text: str
    links: list[tuple[str, float]] = field(default_factory=list)  # (peer_id, align_score)


@dataclass
class EvidenceHit:
    node: EvidenceNode
    score: float
    lex: float
    temp: float
    xmodal: float
    chain: list[str]


@dataclass
class CMTEIIndex:
    course_id: str
    nodes: dict[str, EvidenceNode] = field(default_factory=dict)
    duration_sec: float = 0.0

    def all_nodes(self) -> list[EvidenceNode]:
        return list(self.nodes.values())


_indexes: dict[str, CMTEIIndex] = {}


def clear_for_tests() -> None:
    _indexes.clear()


def get_index(course_id: str) -> CMTEIIndex | None:
    return _indexes.get(course_id)


def _lex_score(question: str, text: str) -> float:
    q = (question or "").strip()
    t = (text or "").strip()
    if not q or not t:
        return 0.0
    if q in t or t in q:
        return 1.0
    # 词级
    best = 0.0
    for token in q.replace("，", " ").replace("。", " ").split():
        if len(token) < 2:
            continue
        if token in t:
            best = max(best, min(1.0, len(token) / max(len(q), 1)))
    # CJK 子串
    if len(q) >= 2:
        for size in range(min(len(q), 8), 1, -1):
            for i in range(len(q) - size + 1):
                part = q[i : i + size]
                if part in t:
                    best = max(best, size / len(q))
                    break
    # 软相似
    best = max(best, 0.55 * normalized_text_similarity(q, t))
    return min(1.0, best)


def _slide_window(slides: list[TimelineSlide], duration: float, idx: int) -> tuple[float, float]:
    if not slides:
        return 0.0, duration
    start = slides[idx].t_start
    if idx + 1 < len(slides):
        end = slides[idx + 1].t_start
    else:
        end = max(duration, start + 1.0)
    if end <= start:
        end = start + 1.0
    return start, end


def build_from_timeline(timeline: TimelineResponse) -> CMTEIIndex:
    """从 timeline 构建 CMTEI：ASR 节点 + OCR 页节点 + 对齐边 + fused 节点。"""
    course_id = timeline.course_id
    cues = timeline.cues or []
    slides = timeline.slides or []
    duration = float(timeline.duration_sec or 0.0)
    if cues:
        duration = max(duration, max(c.t_end for c in cues))

    idx = CMTEIIndex(course_id=course_id, duration_sec=duration)
    asr_nodes: list[EvidenceNode] = []
    ocr_nodes: list[EvidenceNode] = []

    for i, cue in enumerate(cues):
        nid = f"asr-{i}"
        node = EvidenceNode(
            node_id=nid,
            course_id=course_id,
            modality="asr",
            t_start=cue.t_start,
            t_end=cue.t_end,
            page=None,
            text=cue.text or "",
        )
        idx.nodes[nid] = node
        asr_nodes.append(node)

    for j, slide in enumerate(slides):
        nid = f"ocr-{j}"
        t0, t1 = _slide_window(slides, duration, j)
        node = EvidenceNode(
            node_id=nid,
            course_id=course_id,
            modality="ocr",
            t_start=t0,
            t_end=t1,
            page=slide.page,
            text=slide.title or "",
        )
        idx.nodes[nid] = node
        ocr_nodes.append(node)

    # 跨模态边：用 alignment_score（时间重叠 + 文本相似）
    ocr_pages = [
        OcrPageResult(page=n.page or (i + 1), blocks=[OcrBlock(text=n.text)])
        for i, n in enumerate(ocr_nodes)
    ]
    for a in asr_nodes:
        seg = TranscriptSegment(text=a.text, start=a.t_start, end=a.t_end)
        best_peer: str | None = None
        best_score = -1.0
        for o, page in zip(ocr_nodes, ocr_pages, strict=False):
            score = alignment_score(seg, page, o.t_start, o.t_end)
            if score > 0.05:
                a.links.append((o.node_id, score))
                o.links.append((a.node_id, score))
            if score > best_score:
                best_score = score
                best_peer = o.node_id
        if best_peer and best_score > 0.08:
            o = idx.nodes[best_peer]
            fid = f"fused-{a.node_id}-{o.node_id}"
            fused_text = f"{a.text} ‖ 第{o.page}页·{o.text}".strip(" ‖")
            idx.nodes[fid] = EvidenceNode(
                node_id=fid,
                course_id=course_id,
                modality="fused",
                t_start=a.t_start,
                t_end=a.t_end,
                page=o.page,
                text=fused_text,
                links=[(a.node_id, best_score), (o.node_id, best_score)],
            )

    _indexes[course_id] = idx
    return idx


def _xmodal_strength(node: EvidenceNode, index: CMTEIIndex) -> float:
    if node.modality == "fused":
        if not node.links:
            return 0.6
        return min(1.0, sum(s for _, s in node.links) / len(node.links))
    if not node.links:
        return 0.0
    return min(1.0, max(s for _, s in node.links))


def _temp_strength(node: EvidenceNode, seed_times: list[float], duration: float) -> float:
    """相对种子命中时刻的时序邻近度；无种子时用节点自身跨度占比的弱先验。"""
    if not seed_times:
        if duration <= 0:
            return 0.0
        mid = 0.5 * (node.t_start + node.t_end)
        # 弱先验：不主导排序
        return 0.15 * (1.0 - abs(mid / duration - 0.5))
    mid = 0.5 * (node.t_start + node.t_end)
    # 高斯型邻近：σ = 15% duration
    sigma = max(3.0, 0.15 * max(duration, 1.0))
    best = max(pow(2.718281828, -((mid - t) ** 2) / (2 * sigma * sigma)) for t in seed_times)
    return float(min(1.0, best))


def _build_chain(node: EvidenceNode, index: CMTEIIndex) -> list[str]:
    parts = [
        f"[{node.modality}] t={node.t_start:.1f}-{node.t_end:.1f}s"
        + (f" page={node.page}" if node.page is not None else "")
        + f" :: {node.text}"
    ]
    for peer_id, score in sorted(node.links, key=lambda x: -x[1])[:2]:
        peer = index.nodes.get(peer_id)
        if not peer:
            continue
        parts.append(
            f"↔ {peer.modality}(score={score:.2f}) "
            + (f"page={peer.page} " if peer.page is not None else "")
            + peer.text
        )
    return parts


def search(
    course_id: str,
    question: str,
    *,
    top_k: int = 3,
    weights: FusionWeights | None = None,
) -> list[EvidenceHit]:
    index = get_index(course_id)
    if index is None or not index.nodes:
        return []

    w = (weights or get_weights(course_id)).normalized()
    # 第一轮：词法种子
    lex_map = {nid: _lex_score(question, n.text) for nid, n in index.nodes.items()}
    seed_times = [
        0.5 * (n.t_start + n.t_end)
        for nid, n in index.nodes.items()
        if lex_map[nid] >= 0.35
    ]

    hits: list[EvidenceHit] = []
    for nid, node in index.nodes.items():
        lex = lex_map[nid]
        # 邻域扩展：与高 lex 邻居相连则抬升 temp 通道可用的种子
        neighbor_boost = 0.0
        for peer_id, edge_s in node.links:
            if lex_map.get(peer_id, 0.0) >= 0.35:
                neighbor_boost = max(neighbor_boost, 0.5 * edge_s * lex_map[peer_id])
        lex_eff = min(1.0, lex + neighbor_boost)
        temp = _temp_strength(node, seed_times, index.duration_sec)
        xmodal = _xmodal_strength(node, index)
        score = w.lex * lex_eff + w.temp * temp + w.xmodal * xmodal
        if score <= 0.05 and lex_eff <= 0.0:
            continue
        hits.append(
            EvidenceHit(
                node=node,
                score=score,
                lex=lex_eff,
                temp=temp,
                xmodal=xmodal,
                chain=_build_chain(node, index),
            )
        )

    hits.sort(key=lambda h: h.score, reverse=True)
    # 多样性：同一 modality+近似文本去重
    selected: list[EvidenceHit] = []
    seen_text: set[str] = set()
    for h in hits:
        key = f"{h.node.modality}:{h.node.text[:40]}"
        if key in seen_text:
            continue
        seen_text.add(key)
        selected.append(h)
        if len(selected) >= top_k:
            break
    return selected


def baseline_substring_search(chunks: list[str], question: str, *, top_k: int = 3) -> list[str]:
    """旧版子串 RAG，供消融对比。"""
    q = question.strip()
    if not chunks:
        return []
    if not q:
        return chunks[:top_k]
    hits = [c for c in chunks if q in c]
    if hits:
        return hits[:top_k]
    for token in q.split():
        if len(token) < 2:
            continue
        hits = [c for c in chunks if token in c]
        if hits:
            return hits[:top_k]
    if len(q) >= 2:
        for size in range(min(len(q), 8), 1, -1):
            for i in range(len(q) - size + 1):
                part = q[i : i + size]
                hits = [c for c in chunks if part in c]
                if hits:
                    return hits[:top_k]
    return chunks[:top_k]
