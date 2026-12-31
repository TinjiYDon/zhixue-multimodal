"""CEQA 系统适配器（B1—B5）。

统一接口：
    system.ensure_ready(clips=..., assets_by_clip=...)   # 不可运行则抛 SkipSystem
    system.run(item, assets) -> dict(
        answer, evidence, abstained, confidence, latency_ms, ...
    )

其中：
- B1/B2/B3：OpenAI 兼容多模态/文本问答适配器；无 API Key 时 ensure_ready 抛
  SkipSystem，runner 在 summary 里记录“未运行及原因”。
- B4_plain_rag：只用字幕块（不含 OCR/页面）做 baseline 子串检索，抽取式作答。
- B5_ecca：构建 TimelineResponse（转写 cues + scenes.json 页面）→
  agent.index_from_timeline → agent.answer_question(method="cmtei",
  answer_mode="ecg" 若后端已支持)。对后端做防御式调用，不修改 backend。

时间/页引用：B4 引用字幕块时间；B5 引用 CMTEI 证据节点；B1—B3 从自由文本里
解析时间区间与页码（系统本身不返回结构化证据）。
"""

from __future__ import annotations

import asyncio
import inspect
import json
import os
import re
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable, Sequence

import numpy as np

from . import metrics, providers, retrieval, prf, page_selector, answer_v2

# ---------------------------------------------------------------------------
# backend 导入（只 import，不改 backend）
# ---------------------------------------------------------------------------
BACKEND_IMPORT_ERROR: str | None = None
try:  # pragma: no cover - 依赖外部 sys.path
    from app.schemas.timeline import TimelineResponse  # noqa: F401
    from app.services import agent as backend_agent
    from app.services import cmtei_index, timeline_store
except Exception as exc:  # 记录原因，B4/B5 在 ensure_ready 时 SKIP
    BACKEND_IMPORT_ERROR = f"{type(exc).__name__}: {exc}"
    backend_agent = None  # type: ignore[assignment]
    cmtei_index = None  # type: ignore[assignment]
    timeline_store = None  # type: ignore[assignment]
    TimelineResponse = None  # type: ignore[assignment]


class SkipSystem(RuntimeError):
    """系统级不可运行（缺 API Key / 缺后端 / 缺数据），runner 记 SKIP。"""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


# ---------------------------------------------------------------------------
# 片段素材解析：转写 JSON + scenes.json
# ---------------------------------------------------------------------------
@dataclass
class ClipAssets:
    clip: str
    segments: list[dict] = field(default_factory=list)
    scenes: list[dict] = field(default_factory=list)
    transcript_source: str | None = None
    scenes_source: str | None = None
    warnings: list[str] = field(default_factory=list)

    @property
    def has_transcript(self) -> bool:
        return bool(self.segments)

    def meta(self) -> dict:
        return {
            "clip": self.clip,
            "n_segments": len(self.segments),
            "n_scenes": len(self.scenes),
            "transcript_source": self.transcript_source,
            "scenes_source": self.scenes_source,
            "warnings": list(self.warnings),
        }


def _as_float(value: Any, default: float = 0.0) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _segments_from_payload(payload: Any) -> list[dict] | None:
    """从各种转写 JSON 结构里取 segments/cues。"""
    if isinstance(payload, list):
        raw = payload
    elif isinstance(payload, dict):
        raw = payload.get("segments")
        if raw is None:
            raw = payload.get("cues")
        if raw is None and isinstance(payload.get("transcript"), dict):
            raw = payload["transcript"].get("segments")
    else:
        return None
    if not isinstance(raw, list):
        return None
    out: list[dict] = []
    for seg in raw:
        if not isinstance(seg, dict):
            continue
        text = str(seg.get("text") or seg.get("content") or "").strip()
        if not text:
            continue
        start = _as_float(seg.get("start", seg.get("t_start", 0.0)))
        end = _as_float(seg.get("end", seg.get("t_end", start)), start)
        if end < start:
            start, end = end, start
        out.append({"start": start, "end": end, "text": text})
    out.sort(key=lambda s: (s["start"], s["end"]))
    return out


def _normalize_scenes(raw: Any) -> list[dict] | None:
    if isinstance(raw, dict) and isinstance(raw.get("slides"), list):
        raw = raw["slides"]
    if not isinstance(raw, list):
        return None
    out: list[dict] = []
    for i, sl in enumerate(raw):
        if not isinstance(sl, dict):
            continue
        page = sl.get("page", i + 1)
        try:
            page = int(page)
        except (TypeError, ValueError):
            page = i + 1
        item = {
            "page": page,
            "t_start": _as_float(sl.get("t_start", 0.0)),
            "title": str(sl.get("title") or f"Slide {page}"),
            "summary": str(sl.get("summary") or ""),
            "bullets": [str(b) for b in (sl.get("bullets") or [])],
            "ocr_text": str(sl.get("ocr_text") or ""),
            "kind": str(sl.get("kind") or "slide"),
            "image_url": sl.get("image_url"),
        }
        if sl.get("t_end") is not None:
            item["t_end"] = _as_float(sl.get("t_end"), item["t_start"])
        out.append(item)
    out.sort(key=lambda s: (s["t_start"], s["page"]))
    return out or None


class AssetResolver:
    """把 clip 映射到（转写 segments + 场景页 slides），带缓存与来源记录。"""

    def __init__(
        self,
        repo_root: str | Path,
        *,
        transcripts_dirs: Sequence[str | Path] | None = None,
        scenes_path: str | Path | None = None,
        docs_scene_path: str | Path | None = None,
    ) -> None:
        self.repo_root = Path(repo_root)
        dirs: list[Path] = []
        if transcripts_dirs:
            dirs.extend(Path(d) for d in transcripts_dirs if d)
        dirs.append(self.repo_root / "data" / "ceqa" / "transcripts")
        dirs.append(Path.home() / "Documents" / "deepseek-harness" / "default-workspace" / "guochuang" / "exec" / "transcripts")
        env_dir = os.environ.get("CEQA_TRANSCRIPTS_DIR")
        if env_dir:
            dirs.insert(0, Path(env_dir))
        # 去重并保持顺序
        seen: set[str] = set()
        self.transcripts_dirs = []
        for d in dirs:
            key = str(d.resolve())
            if key not in seen:
                seen.add(key)
                self.transcripts_dirs.append(d)
        self.scenes_path = Path(scenes_path) if scenes_path else self.repo_root / "data" / "ceqa" / "scenes.json"
        self.docs_scene_path = (
            Path(docs_scene_path) if docs_scene_path else self.repo_root / "docs" / "video-realtime" / "scene_pages.json"
        )
        self._clip_cache: dict[str, ClipAssets] = {}
        self._scenes_cache: tuple[str, dict[str, list[dict]]] | None = None

    # -- 转写 ---------------------------------------------------------
    def _find_transcript_payload(self, clip: str) -> tuple[Any, str] | None:
        for directory in self.transcripts_dirs:
            candidate = directory / f"{clip}.json"
            if candidate.exists():
                try:
                    with candidate.open("r", encoding="utf-8-sig") as f:
                        payload = json.load(f)
                except Exception:
                    continue
                # 支持一个文件包含多 clip（{"clips": {clip: {...}}}）
                if isinstance(payload, dict) and isinstance(payload.get("clips"), dict):
                    payload = payload["clips"].get(clip)
                    if payload is None:
                        continue
                return payload, str(candidate)
        # 35s 旧转写兜底（docs/video-realtime/asr_result.json）
        legacy = self.repo_root / "docs" / "video-realtime" / "asr_result.json"
        if clip in ("mooc_short", "realtime") and legacy.exists():
            try:
                with legacy.open("r", encoding="utf-8-sig") as f:
                    return json.load(f), str(legacy)
            except Exception:
                return None
        return None

    # -- 场景页 -------------------------------------------------------
    def _load_scenes_map(self) -> dict[str, list[dict]]:
        path = self.scenes_path
        if not path.exists():
            return {}
        stat = path.stat()
        key = f"{path}:{stat.st_mtime_ns}:{stat.st_size}"
        if self._scenes_cache and self._scenes_cache[0] == key:
            return self._scenes_cache[1]
        mapping: dict[str, list[dict]] = {}
        try:
            with path.open("r", encoding="utf-8-sig") as f:
                payload = json.load(f)
        except Exception:
            payload = None
        if isinstance(payload, dict):
            body = payload.get("clips") if isinstance(payload.get("clips"), dict) else payload
            for clip, raw in body.items():
                scenes = _normalize_scenes(raw)
                if scenes:
                    mapping[str(clip)] = scenes
        elif isinstance(payload, list):
            # 兼容带 clip 字段的扁平列表
            grouped: dict[str, list[dict]] = {}
            for sl in payload:
                if isinstance(sl, dict) and sl.get("clip"):
                    grouped.setdefault(str(sl["clip"]), []).append(sl)
            for clip, raw in grouped.items():
                scenes = _normalize_scenes(raw)
                if scenes:
                    mapping[clip] = scenes
        self._scenes_cache = (key, mapping)
        return mapping

    def _scenes_for(self, clip: str) -> tuple[list[dict], str | None]:
        scenes_map = self._load_scenes_map()
        if clip in scenes_map:
            return scenes_map[clip], str(self.scenes_path)
        # docs/video-realtime/scene_pages.json（仅 35s mooc_short 片段）
        if clip in ("mooc_short", "realtime") and self.docs_scene_path.exists():
            try:
                with self.docs_scene_path.open("r", encoding="utf-8-sig") as f:
                    payload = json.load(f)
                scenes = _normalize_scenes(payload)
                if scenes:
                    return scenes, str(self.docs_scene_path)
            except Exception:
                pass
        return [], None

    # -- 对外接口 -----------------------------------------------------
    def resolve_clip(self, clip: str) -> ClipAssets:
        if clip in self._clip_cache:
            return self._clip_cache[clip]
        assets = ClipAssets(clip=clip)
        found = self._find_transcript_payload(clip)
        if found is None:
            assets.warnings.append(f"clip={clip} 未找到转写 JSON（已搜索: {'; '.join(str(d) for d in self.transcripts_dirs)}）")
        else:
            payload, source = found
            segments = _segments_from_payload(payload) or []
            assets.segments = segments
            assets.transcript_source = source
            if not segments:
                assets.warnings.append(f"clip={clip} 转写 {source} 中没有可用 segments")
        scenes, scenes_source = self._scenes_for(clip)
        assets.scenes = scenes
        assets.scenes_source = scenes_source
        if not scenes:
            assets.warnings.append(f"clip={clip} 未找到场景页（B5 将缺失页面/OCR 证据）")
        self._clip_cache[clip] = assets
        return assets

    def resolve(self, item: Any) -> ClipAssets:
        """单题素材：若题内嵌 cues/segments 优先（评测夹具可自包含）。"""
        raw = item.raw if hasattr(item, "raw") else item
        clip = str(raw.get("clip") or "")
        embedded = _segments_from_payload(raw.get("cues") or raw.get("segments") or None)
        base = self.resolve_clip(clip)
        if not embedded:
            return base
        assets = ClipAssets(
            clip=clip,
            segments=embedded,
            scenes=base.scenes,
            transcript_source=f"embedded:{raw.get('id')}",
            scenes_source=base.scenes_source,
            warnings=list(base.warnings),
        )
        return assets

    def audit(self, clips: Iterable[str]) -> dict[str, ClipAssets]:
        return {clip: self.resolve_clip(clip) for clip in sorted(set(clips))}


# ---------------------------------------------------------------------------
# Timeline / 索引构建（每个 clip 一个 course_id）
# ---------------------------------------------------------------------------
_TIMELINE_CACHE: dict[str, dict[str, Any]] = {}


def course_id_for(clip: str) -> str:
    return f"ceqa-{clip}"


def ensure_indexed(assets: ClipAssets):
    """构建 TimelineResponse 并写入 CMTEI 索引；返回 timeline。"""
    if BACKEND_IMPORT_ERROR or backend_agent is None or timeline_store is None or cmtei_index is None:
        raise SkipSystem(f"backend 导入失败: {BACKEND_IMPORT_ERROR}")
    if not assets.segments:
        raise SkipSystem(f"clip={assets.clip} 无转写 segments，无法构建 timeline")
    key = "|".join(
        [
            assets.clip,
            str(len(assets.segments)),
            assets.transcript_source or "",
            str(len(assets.scenes)),
            assets.scenes_source or "",
        ]
    )
    cached = _TIMELINE_CACHE.get(assets.clip)
    if cached and cached.get("key") == key:
        return cached["timeline"]
    course_id = course_id_for(assets.clip)
    timeline = timeline_store.timeline_from_fixture_segments(
        course_id,
        assets.segments,
        slides=assets.scenes,
    )
    if not assets.scenes:
        # timeline_from_fixture_segments 在没有 slides 时会造“自动页”，
        # 该页不是真实画面证据，会污染 PageAcc/ECR，这里显式清空。
        timeline.slides = []
    timeline_store.set_timeline(course_id, timeline)
    backend_agent.index_from_timeline(timeline)
    _TIMELINE_CACHE[assets.clip] = {"key": key, "timeline": timeline}
    return timeline


# ---------------------------------------------------------------------------
# 通用工具
# ---------------------------------------------------------------------------
def _jsonable(value: Any) -> Any:
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    if isinstance(value, dict):
        return {str(k): _jsonable(v) for k, v in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [_jsonable(v) for v in value]
    if hasattr(value, "model_dump"):
        try:
            return _jsonable(value.model_dump())
        except Exception:
            pass
    if hasattr(value, "dict"):
        try:
            return _jsonable(value.dict())
        except Exception:
            pass
    return str(value)


def _evidence_to_dicts(items: Any) -> list[dict]:
    out: list[dict] = []
    for ev in items or []:
        data = _jsonable(ev)
        if isinstance(data, dict):
            out.append(data)
    return out


_STOP_BIGRAMS = {
    "什么", "如何", "是否", "视频", "课程", "片段", "介绍", "讲解", "老师", "同学",
    "这个", "那个", "其中", "请问", "哪一", "一下", "我们", "他们", "可以", "以及",
    "还是", "因为", "所以", "但是", "如果", "多少", "哪些", "哪个", "哪里", "怎样",
}


def _content_bigrams(text: str) -> set[str]:
    s = metrics.normalized_text(text)
    return {s[i : i + 2] for i in range(len(s) - 1)} - _STOP_BIGRAMS


def _lexical_hit_ratio(question: str, chunks: Sequence[str]) -> float:
    """问题内容 bigram 被字幕块覆盖的比例（B4 的“是否有依据”启发式）。"""
    qb = _content_bigrams(question)
    if not qb or not chunks:
        return 0.0
    grams: set[str] = set()
    for chunk in chunks:
        s = metrics.normalized_text(chunk)
        grams.update(s[i : i + 2] for i in range(len(s) - 1))
    matched = qb & grams
    return len(matched) / len(qb)


class CeqaSystem:
    key = ""
    name = ""
    needs_assets = True

    def ensure_ready(self, *, clips: Sequence[str], assets_by_clip: dict[str, ClipAssets]) -> None:
        return None

    def run(self, item: Any, assets: ClipAssets) -> dict:
        raise NotImplementedError


# ---------------------------------------------------------------------------
# B4：普通字幕 RAG（baseline_substring_search，不含 OCR）
# ---------------------------------------------------------------------------
class B4PlainRAG(CeqaSystem):
    key = "b4"
    name = "B4_plain_rag"

    def __init__(self, provider: providers.OfflineTemplateProvider | None = None, *, top_k: int = 8, cite_top_k: int = 3) -> None:
        self.provider = provider or providers.OfflineTemplateProvider()
        self.top_k = top_k
        self.cite_top_k = cite_top_k

    def ensure_ready(self, *, clips, assets_by_clip) -> None:
        if BACKEND_IMPORT_ERROR or cmtei_index is None:
            raise SkipSystem(f"backend 导入失败: {BACKEND_IMPORT_ERROR}")
        if not any(assets_by_clip[c].has_transcript for c in clips):
            raise SkipSystem("所有 clip 均无转写 segments（B4 无字幕可检索）")

    def run(self, item: Any, assets: ClipAssets) -> dict:
        started = time.perf_counter()
        try:
            timeline = ensure_indexed(assets)
            cues = timeline.cues or []
            chunks = [c.text for c in cues if c.text]
            cue_time: dict[str, tuple[float, float]] = {}
            for c in cues:
                if c.text and c.text not in cue_time:
                    cue_time[c.text] = (float(c.t_start), float(c.t_end))
            question = item.question
            hits = cmtei_index.baseline_substring_search(chunks, question, top_k=self.top_k)
            ratio = _lexical_hit_ratio(question, chunks)
            abstained = ratio < 0.2 or not hits
            cited: list[dict] = []
            if not abstained:
                for text in hits[: self.cite_top_k]:
                    t0, t1 = cue_time.get(text, (0.0, 0.0))
                    cited.append(
                        {
                            "t_start": t0,
                            "t_end": t1,
                            "page": None,
                            "text": text,
                            "score": round(ratio, 4),
                        }
                    )
                answer = self.provider.generate(question, [c["text"] for c in cited])
                confidence = round(min(0.85, 0.45 + 0.4 * ratio), 4)
            else:
                answer = "无法确定：课程片段中未提及。"
                confidence = 0.1
            latency_ms = (time.perf_counter() - started) * 1000.0
            return {
                "answer": answer,
                "evidence": cited,
                "abstained": bool(abstained),
                "confidence": confidence,
                "confidence_source": "b4_lexical_heuristic",
                "latency_ms": round(latency_ms, 3),
                "tokens": {"prompt": 0, "completion": 0},
                "meta": {
                    "system": self.name,
                    "top_k": self.top_k,
                    "lexical_hit_ratio": round(ratio, 4),
                    "n_chunks": len(chunks),
                    "n_cited": len(cited),
                },
                "error": None,
            }
        except SkipSystem:
            raise
        except Exception as exc:  # 单题失败不拖垮整个 run
            latency_ms = (time.perf_counter() - started) * 1000.0
            return {
                "answer": "",
                "evidence": [],
                "abstained": False,
                "confidence": None,
                "confidence_source": "error",
                "latency_ms": round(latency_ms, 3),
                "tokens": {"prompt": 0, "completion": 0},
                "meta": {"system": self.name},
                "error": f"{type(exc).__name__}: {exc}",
            }


# ---------------------------------------------------------------------------
# B5：ECCA（CMTEI + ECG 校准拒答，防御式调用后端）
# ---------------------------------------------------------------------------
class B5ECCA(CeqaSystem):
    key = "b5"
    name = "B5_ecca"

    def __init__(
        self,
        provider: providers.OfflineTemplateProvider | None = None,
        *,
        answer_mode: str | None = None,
    ) -> None:
        """answer_mode=None 自动（后端支持则 ecg）；"legacy" 强制中期 CMTEI 作答。"""
        self.provider = provider or providers.OfflineTemplateProvider()
        self.requested_answer_mode = (answer_mode or "").strip().lower() or None
        if self.requested_answer_mode == "legacy":
            self.name = "B5_legacy_cmtei"
        self.supports_answer_mode = False
        self.supports_ecg = False
        self.ecg_probe = "backend unavailable"
        if backend_agent is not None:
            try:
                params = inspect.signature(backend_agent.answer_question).parameters
                self.supports_answer_mode = "answer_mode" in params
                self.supports_ecg = self.supports_answer_mode
                if not self.supports_answer_mode:
                    self.ecg_probe = "answer_mode 参数不存在（ecg-backend 尚未合入）"
                elif self.requested_answer_mode == "legacy":
                    self.ecg_probe = "answer_mode=legacy（强制中期 CMTEI 作答，不使用校准拒答）"
                else:
                    self.ecg_probe = "answer_mode supported"
            except (TypeError, ValueError) as exc:
                self.ecg_probe = f"inspect.signature 失败: {exc}"

    @property
    def effective_mode(self) -> str:
        if not self.supports_answer_mode:
            return "legacy"
        if self.requested_answer_mode == "legacy":
            return "legacy"
        if self.requested_answer_mode == "ecg":
            return "ecg"
        return "ecg"  # 自动：后端支持则用 ECG

    def ensure_ready(self, *, clips, assets_by_clip) -> None:
        if BACKEND_IMPORT_ERROR or backend_agent is None:
            raise SkipSystem(f"backend 导入失败: {BACKEND_IMPORT_ERROR}")
        if not any(assets_by_clip[c].has_transcript for c in clips):
            raise SkipSystem("所有 clip 均无转写 segments（B5 无法构建 timeline）")

    def _call_agent(self, course_id: str, question: str, kwargs: dict):
        fn = backend_agent.answer_question
        if inspect.iscoroutinefunction(fn):
            return asyncio.run(fn(course_id, question, **kwargs))
        return fn(course_id, question, **kwargs)

    def run(self, item: Any, assets: ClipAssets) -> dict:
        started = time.perf_counter()
        try:
            ensure_indexed(assets)
            course_id = course_id_for(assets.clip)
            mode = self.effective_mode
            kwargs: dict[str, Any] = {"method": "cmtei"}
            if self.supports_answer_mode:
                kwargs["answer_mode"] = mode
            answer, sources, evidence, meta = self._call_agent(course_id, item.question, kwargs)
            latency_ms = (time.perf_counter() - started) * 1000.0
            evidence_dicts = _evidence_to_dicts(evidence)
            meta_dict = _jsonable(meta) if isinstance(meta, dict) else {}
            meta_dict = dict(meta_dict) if isinstance(meta_dict, dict) else {}
            meta_dict["backend_answer_mode"] = mode
            meta_dict["ecg_probe"] = self.ecg_probe
            meta_dict["n_evidence"] = len(evidence_dicts)

            if mode == "ecg" and "abstained" in meta_dict:
                abstained = bool(meta_dict.get("abstained"))
                confidence_source = "backend_meta"
            else:
                # legacy 后端没有 ECG 字段：fallback 规则 = 无证据即拒答
                abstained = len(evidence_dicts) == 0
                confidence_source = "fallback:no_evidence"
            confidence = meta_dict.get("confidence")
            if confidence is None:
                top_score = 0.0
                if evidence_dicts:
                    try:
                        top_score = float(evidence_dicts[0].get("score") or 0.0)
                    except (TypeError, ValueError):
                        top_score = 0.0
                confidence = round(min(1.0, max(0.0, top_score)), 4) if evidence_dicts else 0.05
                confidence_source += "+heuristic_top_score"
            try:
                confidence = min(1.0, max(0.0, float(confidence)))
            except (TypeError, ValueError):
                confidence = None
            if not str(answer or "").strip():
                answer = self.provider.generate(item.question, [e.get("text", "") for e in evidence_dicts])
            meta_dict["variant"] = self.name
            return {
                "answer": str(answer or ""),
                "evidence": evidence_dicts,
                "abstained": bool(abstained),
                "confidence": confidence,
                "confidence_source": confidence_source,
                "latency_ms": round(latency_ms, 3),
                "tokens": {"prompt": 0, "completion": 0},
                "meta": meta_dict,
                "error": None,
            }
        except SkipSystem:
            raise
        except Exception as exc:
            latency_ms = (time.perf_counter() - started) * 1000.0
            return {
                "answer": "",
                "evidence": [],
                "abstained": False,
                "confidence": None,
                "confidence_source": "error",
                "latency_ms": round(latency_ms, 3),
                "tokens": {"prompt": 0, "completion": 0},
                "meta": {"system": self.name, "ecg_probe": self.ecg_probe},
                "error": f"{type(exc).__name__}: {exc}",
            }


# ---------------------------------------------------------------------------
# B5_LLM：CMTEI 检索 + 通用大模型作答（同生成器对照，用于分离“检索”与“生成”）
# ---------------------------------------------------------------------------
class B5LLM(CeqaSystem):
    key = "b5_llm"
    name = "B5_llm_cmtei"

    def __init__(self, provider: providers.OpenAICompatibleProvider, *, top_k: int = 12) -> None:
        self.provider = provider
        self.top_k = top_k

    def ensure_ready(self, *, clips, assets_by_clip) -> None:
        if not self.provider.available():
            raise SkipSystem(self.provider.describe_unavailable())
        if BACKEND_IMPORT_ERROR or backend_agent is None:
            raise SkipSystem(f"backend 导入失败: {BACKEND_IMPORT_ERROR}")
        if not any(assets_by_clip[c].has_transcript for c in clips):
            raise SkipSystem("所有 clip 均无转写 segments（B5_LLM 无法构建 timeline）")

    def _call_agent(self, course_id: str, question: str, kwargs: dict):
        fn = backend_agent.answer_question
        if inspect.iscoroutinefunction(fn):
            return asyncio.run(fn(course_id, question, **kwargs))
        return fn(course_id, question, **kwargs)

    def run(self, item: Any, assets: ClipAssets) -> dict:
        started = time.perf_counter()
        try:
            ensure_indexed(assets)
            course_id = course_id_for(assets.clip)
            # 直接取 CMTEI Top-K（默认 12，比 agent 的 top-3 更宽），避免“证据太少→LLM 直接拒答”
            hits = cmtei_index.search(course_id, item.question, top_k=self.top_k) if cmtei_index else []
            evidence_dicts = [
                {
                    "node_id": h.node.node_id,
                    "modality": h.node.modality,
                    "t_start": h.node.t_start,
                    "t_end": h.node.t_end,
                    "page": h.node.page,
                    "text": h.node.text,
                    "score": round(float(h.score), 4),
                }
                for h in hits
            ]
            if not evidence_dicts:
                kwargs: dict[str, Any] = {"method": "cmtei"}
                try:
                    params = inspect.signature(backend_agent.answer_question).parameters
                    if "answer_mode" in params:
                        kwargs["answer_mode"] = "legacy"
                except (TypeError, ValueError):
                    pass
                _answer, _sources, evidence, _meta = self._call_agent(course_id, item.question, kwargs)
                evidence_dicts = _evidence_to_dicts(evidence)

            lines = []
            for e in evidence_dicts[: self.top_k]:
                where = f"{float(e.get('t_start') or 0):.1f}-{float(e.get('t_end') or 0):.1f}s"
                if e.get("page") is not None:
                    where += f" 第{e['page']}页"
                lines.append(f"[{where}] {e.get('text') or ''}")
            ctx = "\n".join(lines) if lines else "（未检索到证据）"
            head = (
                "你是课堂视频问答助手。只能依据【证据】回答，答案不超过40字；"
                "能定位时在末尾写出时间区间（如 12-16s）和页码；证据不足以回答时只回答“无法回答”。"
            )
            user = f"【证据】\n{ctx}\n\n【问题】{item.question}"
            messages = [{"role": "system", "content": head}, {"role": "user", "content": user}]
            resp = self.provider.chat(messages, temperature=0.0, max_tokens=256)
            latency_ms = (time.perf_counter() - started) * 1000.0
            text = str(resp.get("text") or "")
            abstained = bool(_ABSTAIN_PATTERN.search(text)) or not text.strip()
            intervals = metrics.extract_intervals_from_text(text)
            pages = metrics.extract_pages_from_text(text)
            for i, iv in enumerate(intervals):
                iv["text"] = text[:120]
                if i < len(pages):
                    iv["page"] = pages[i]
            if not intervals and pages:
                intervals = [{"t_start": 0.0, "t_end": 0.0, "page": p, "text": text[:120]} for p in pages]
            # 与 B1 口径一致：若模型没写时间，引用检索到的 Top-1 证据，便于 ECR/CitP 计算
            if not intervals and evidence_dicts and not abstained:
                top = evidence_dicts[0]
                intervals = [{
                    "t_start": top.get("t_start", 0.0),
                    "t_end": top.get("t_end", 0.0),
                    "page": top.get("page"),
                    "text": str(top.get("text") or "")[:120],
                }]
            return {
                "answer": text,
                "evidence": intervals,
                "abstained": abstained,
                "confidence": None,
                "confidence_source": "not_calibrated",
                "latency_ms": round(latency_ms, 3),
                "tokens": {
                    "prompt": int(resp.get("prompt_tokens") or 0),
                    "completion": int(resp.get("completion_tokens") or 0),
                },
                "meta": {
                    "system": self.name,
                    "variant": "cmtei+llm",
                    "model": resp.get("model"),
                    "n_retrieved": len(evidence_dicts),
                    "raw_model_response": text,
                },
                "error": None,
            }
        except SkipSystem:
            raise
        except Exception as exc:
            latency_ms = (time.perf_counter() - started) * 1000.0
            return {
                "answer": "",
                "evidence": [],
                "abstained": False,
                "confidence": None,
                "confidence_source": "error",
                "latency_ms": round(latency_ms, 3),
                "tokens": {"prompt": 0, "completion": 0},
                "meta": {"system": self.name},
                "error": f"{type(exc).__name__}: {exc}",
            }


# ---------------------------------------------------------------------------
# B5_LLM_HYBRID：混合检索（词法+向量） + 通用大模型作答
#   与 B5_LLM 同 prompt / 同解析 / 同生成模型，只把检索器从 CMTEI 换成
#   retrieval.HybridIndex（候选含完整 OCR 文本；融合分 0.5*cos+0.5*lex；
#   top-8 + 邻居扩展）。用于隔离“检索升级”对 ECR/AnsAcc 的贡献。
# ---------------------------------------------------------------------------
class B5LLMHybrid(CeqaSystem):
    key = "b5_llm_hybrid"
    name = "B5_llm_hybrid"

    def __init__(
        self,
        provider: providers.OpenAICompatibleProvider,
        *,
        top_k: int = 8,
        embedder: retrieval.EmbeddingClient | None = None,
    ) -> None:
        self.provider = provider
        self.top_k = int(os.environ.get('ZHIXUE_HYBRID_TOPK') or top_k)
        self.neighbor = int(os.environ.get('ZHIXUE_HYBRID_NEIGHBOR') or 1)
        self.embedder = embedder or retrieval.EmbeddingClient()
        self._indexes: dict[str, retrieval.HybridIndex] = {}

    def ensure_ready(self, *, clips, assets_by_clip) -> None:
        if not self.provider.available():
            raise SkipSystem(self.provider.describe_unavailable())
        if not any(assets_by_clip[c].has_transcript or assets_by_clip[c].scenes for c in clips):
            raise SkipSystem("所有 clip 均无转写/场景页（B5_LLM_HYBRID 无可检索语料）")

    def _index_for(self, assets: ClipAssets) -> retrieval.HybridIndex:
        key = "|".join(
            [
                assets.clip,
                str(len(assets.segments)),
                assets.transcript_source or "",
                str(len(assets.scenes)),
                assets.scenes_source or "",
            ]
        )
        index = self._indexes.get(key)
        if index is None:
            index = retrieval.HybridIndex(assets, embedder=self.embedder, top_k=self.top_k, neighbor=self.neighbor)
            self._indexes[key] = index
        return index

    def _retrieve(self, index: retrieval.HybridIndex, question: str) -> list[dict]:
        """检索钩子：默认 hybrid top-k；B5_LLM_HYBRID_RR 覆写为 top-20 + listwise 重排。"""
        return index.search(question, top_k=self.top_k)

    def _retrieval_meta(self) -> dict:
        """检索相关 meta 钩子（默认空）；RR 变体追加 rerank 状态/用量。"""
        return {}

    def run(self, item: Any, assets: ClipAssets) -> dict:
        started = time.perf_counter()
        try:
            index = self._index_for(assets)
            hits = self._retrieve(index, item.question)
            evidence_dicts = [
                {
                    "node_id": h.get("node_id"),
                    "modality": h.get("modality"),
                    "t_start": h.get("t_start"),
                    "t_end": h.get("t_end"),
                    "page": h.get("page"),
                    "text": h.get("text"),
                    "score": h.get("score"),
                }
                for h in hits
            ]
            lines = []
            for e in evidence_dicts[: self.top_k]:
                where = f"{float(e.get('t_start') or 0):.1f}-{float(e.get('t_end') or 0):.1f}s"
                if e.get("page") is not None:
                    where += f" 第{e['page']}页"
                lines.append(f"[{where}] {e.get('text') or ''}")
            ctx = "\n".join(lines) if lines else "（未检索到证据）"
            head = (
                "你是课堂视频问答助手。只能依据【证据】回答，答案不超过40字；"
                "能定位时在末尾写出时间区间（如 12-16s）和页码；证据不足以回答时只回答“无法回答”。"
            )
            user = f"【证据】\n{ctx}\n\n【问题】{item.question}"
            messages = [{"role": "system", "content": head}, {"role": "user", "content": user}]
            resp = self.provider.chat(messages, temperature=0.0, max_tokens=256)
            latency_ms = (time.perf_counter() - started) * 1000.0
            text = str(resp.get("text") or "")
            abstained = bool(_ABSTAIN_PATTERN.search(text)) or not text.strip()
            intervals = metrics.extract_intervals_from_text(text)
            pages = metrics.extract_pages_from_text(text)
            for i, iv in enumerate(intervals):
                iv["text"] = text[:120]
                if i < len(pages):
                    iv["page"] = pages[i]
            if not intervals and pages:
                intervals = [{"t_start": 0.0, "t_end": 0.0, "page": p, "text": text[:120]} for p in pages]
            # 与 B5_LLM/B1 口径一致：模型没写时间时引用检索 Top-1 证据，便于 ECR/CitP 计算
            if not intervals and evidence_dicts and not abstained:
                top = evidence_dicts[0]
                intervals = [{
                    "t_start": top.get("t_start", 0.0),
                    "t_end": top.get("t_end", 0.0),
                    "page": top.get("page"),
                    "text": str(top.get("text") or "")[:120],
                }]
            embedder_stats = self.embedder.stats()
            return {
                "answer": text,
                "evidence": intervals,
                "abstained": abstained,
                "confidence": None,
                "confidence_source": "not_calibrated",
                "latency_ms": round(latency_ms, 3),
                "tokens": {
                    "prompt": int(resp.get("prompt_tokens") or 0),
                    "completion": int(resp.get("completion_tokens") or 0),
                },
                "meta": {
                    "system": self.name,
                    "variant": "hybrid+llm",
                    "model": resp.get("model"),
                    "n_retrieved": len(evidence_dicts),
                    "top_k": self.top_k,
                    "fusion": "0.5*cos+0.5*lex",
                    "embedding_status": index.embedding_status,
                    "embedding": {
                        "model": embedder_stats.get("model"),
                        "calls_total": embedder_stats.get("calls"),
                        "prompt_tokens_total": embedder_stats.get("prompt_tokens"),
                        "corpus_new_texts": embedder_stats.get("corpus_new_texts"),
                        "corpus_cache_hits": embedder_stats.get("corpus_cache_hits"),
                        "question_embeddings": embedder_stats.get("question_calls"),
                        "failures": embedder_stats.get("failures"),
                        "cache_dir": embedder_stats.get("cache_dir"),
                    },
                    "retrieved": [
                        {
                            "node_id": e.get("node_id"),
                            "modality": e.get("modality"),
                            "t_start": e.get("t_start"),
                            "t_end": e.get("t_end"),
                            "page": e.get("page"),
                            "score": e.get("score"),
                        }
                        for e in evidence_dicts
                    ],
                    **self._retrieval_meta(),
                    "raw_model_response": text,
                },
                "error": None,
            }
        except SkipSystem:
            raise
        except Exception as exc:
            latency_ms = (time.perf_counter() - started) * 1000.0
            return {
                "answer": "",
                "evidence": [],
                "abstained": False,
                "confidence": None,
                "confidence_source": "error",
                "latency_ms": round(latency_ms, 3),
                "tokens": {"prompt": 0, "completion": 0},
                "meta": {"system": self.name},
                "error": f"{type(exc).__name__}: {exc}",
            }


# ---------------------------------------------------------------------------
# B5_LLM_HYBRID_RR：hybrid top-20 -> LLM listwise 重排 -> top-8 -> 同一 LLM 作答
#   与 B5_LLM_HYBRID 同 prompt / 同解析 / 同生成模型，仅检索多一步重排；
#   用于隔离“交叉重排”相对纯 hybrid 的增益（重排失败自动降级为原序）。
# ---------------------------------------------------------------------------
class B5LLMHybridRR(B5LLMHybrid):
    key = "b5_llm_hybrid_rr"
    name = "B5_llm_hybrid_rr"

    def __init__(
        self,
        provider: providers.OpenAICompatibleProvider,
        *,
        top_k: int = 8,
        embedder: retrieval.EmbeddingClient | None = None,
        reranker: retrieval.LLMReranker | None = None,
    ) -> None:
        super().__init__(provider, top_k=top_k, embedder=embedder)
        self.reranker = reranker or retrieval.LLMReranker(provider)
        self._last_rerank: dict = {}

    def ensure_ready(self, *, clips, assets_by_clip) -> None:
        super().ensure_ready(clips=clips, assets_by_clip=assets_by_clip)
        if self.reranker.enabled and not self.reranker.provider.available():
            raise SkipSystem(f"rerank provider 不可用: {self.reranker.provider.describe_unavailable()}")

    def _retrieve(self, index: retrieval.HybridIndex, question: str) -> list[dict]:
        candidates = index.search(question, top_k=self.reranker.candidate_k)
        reranked, meta = self.reranker.rerank(question, candidates, top_k=self.top_k)
        self._last_rerank = meta
        return reranked

    def _retrieval_meta(self) -> dict:
        meta = dict(self._last_rerank or {"status": "not_called"})
        meta["cumulative"] = {
            key: value
            for key, value in self.reranker.stats().items()
            if key not in ("last_error",)
        }
        return {
            "rerank": meta,
            "rerank_candidates": self.reranker.candidate_k,
            "variant": "hybrid+llm+rerank",
        }

    def run(self, item: Any, assets: ClipAssets) -> dict:
        self._last_rerank = {}
        out = super().run(item, assets)
        # rerank 的 token 合并进 tokens，使 run_ceqa 的成本列包含重排调用
        if not out.get("error"):
            meta = out.get("meta") if isinstance(out.get("meta"), dict) else {}
            rmeta = meta.get("rerank") or {}
            tokens = out.get("tokens") or {}
            out["tokens"] = {
                "prompt": int(tokens.get("prompt", 0) or 0) + int(rmeta.get("prompt_tokens", 0) or 0),
                "completion": int(tokens.get("completion", 0) or 0) + int(rmeta.get("completion_tokens", 0) or 0),
            }
        return out


# ---------------------------------------------------------------------------
# B5_LLM_HYBRID_FRR：hybrid top-20 -> DashScope 原生 text-rerank（快）-> top-8 -> 同一 LLM
#   与 B5_LLM_HYBRID_RR 仅重排器不同（APIReranker + 磁盘分数缓存），用于压 P95；
#   失败同样按原序降级，重排 token 计入该题 tokens。
# ---------------------------------------------------------------------------
class B5LLMHybridFRR(B5LLMHybridRR):
    key = "b5_llm_hybrid_frr"
    name = "B5_llm_hybrid_frr"

    def __init__(
        self,
        provider: providers.OpenAICompatibleProvider,
        *,
        top_k: int = 8,
        embedder: retrieval.EmbeddingClient | None = None,
        reranker: retrieval.APIReranker | None = None,
    ) -> None:
        super().__init__(
            provider,
            top_k=top_k,
            embedder=embedder,
            reranker=reranker or retrieval.APIReranker(),
        )

    def ensure_ready(self, *, clips, assets_by_clip) -> None:
        B5LLMHybrid.ensure_ready(self, clips=clips, assets_by_clip=assets_by_clip)
        if self.reranker.enabled and not self.reranker.available():
            raise SkipSystem(f"rerank 不可用: {self.reranker.describe_unavailable()}")


# ---------------------------------------------------------------------------
# B5_LLM_HYBRID_FUSED：hybrid.search_fused（ASR 优先 + 时间窗 ±15s 页融合）-> 同一 LLM
#   与 B5_LLM_HYBRID 同 prompt / 同解析，仅检索多一步页融合；用于长课/后段探针。
# ---------------------------------------------------------------------------
class B5LLMHybridFused(B5LLMHybrid):
    key = "b5_llm_hybrid_fused"
    name = "B5_llm_hybrid_fused"

    def __init__(
        self,
        provider: providers.OpenAICompatibleProvider,
        *,
        top_k: int = 8,
        embedder: retrieval.EmbeddingClient | None = None,
        window: float | None = None,
        page_weight: float | None = None,
    ) -> None:
        super().__init__(provider, top_k=top_k, embedder=embedder)
        try:
            self.window = float(os.environ.get("ZHIXUE_FUSE_WINDOW") or window or 15.0)
        except (TypeError, ValueError):
            self.window = 15.0
        try:
            self.page_weight = float(os.environ.get("ZHIXUE_FUSE_PAGE_WEIGHT") or page_weight or 0.3)
        except (TypeError, ValueError):
            self.page_weight = 0.3
        self._last_fused: dict = {}

    def _retrieve(self, index: retrieval.HybridIndex, question: str) -> list[dict]:
        hits = index.search_fused(
            question,
            top_k=self.top_k,
            window=self.window,
            page_weight=self.page_weight,
        )
        self._last_fused = dict(getattr(index, "last_fused_stats", {}) or {})
        return hits

    def _retrieval_meta(self) -> dict:
        return {
            "fused": dict(self._last_fused or {"status": "not_called"}),
            "fusion_window": self.window,
            "page_weight": self.page_weight,
            "variant": "hybrid+llm+fused",
        }


# ---------------------------------------------------------------------------
# B1—B3：通用大模型基线（无 API Key 时 SKIP）
# ---------------------------------------------------------------------------
_ABSTAIN_PATTERN = re.compile(r"无法回答|无法确定|未提及|没有讲|未涉及|不知道|无法判断|课程未讲授|未讲到")


def _format_segments(segments: Sequence[dict], *, max_chars: int) -> str:
    lines: list[str] = []
    used = 0
    for seg in segments:
        line = f"[{seg['start']:.1f}-{seg['end']:.1f}s] {seg['text']}"
        if used + len(line) > max_chars:
            break
        lines.append(line)
        used += len(line) + 1
    return "\n".join(lines)


def _format_scenes(scenes: Sequence[dict], *, max_chars: int) -> str:
    lines: list[str] = []
    used = 0
    for sl in scenes:
        parts = [f"[第{sl['page']}页 @{sl['t_start']:.1f}s] {sl['title']}"]
        if sl.get("ocr_text"):
            parts.append(f"OCR: {sl['ocr_text']}")
        if sl.get("summary"):
            parts.append(f"摘要: {sl['summary']}")
        line = " | ".join(parts)
        if used + len(line) > max_chars:
            break
        lines.append(line)
        used += len(line) + 1
    return "\n".join(lines)


class OpenAIBaseline(CeqaSystem):
    """B1/B2/B3 通用模型基线；当前无 API Key 时整系统 SKIP。"""

    def __init__(
        self,
        key: str,
        name: str,
        provider: providers.OpenAICompatibleProvider,
        *,
        prompt_mode: str,
        max_context_chars: int = 6000,
    ) -> None:
        self.key = key
        self.name = name
        self.provider = provider
        self.prompt_mode = prompt_mode  # b1: 转写+画面页; b2: 仅转写; b3: 仅画面页
        self.max_context_chars = max_context_chars

    def ensure_ready(self, *, clips, assets_by_clip) -> None:
        if not self.provider.available():
            raise SkipSystem(self.provider.describe_unavailable())

    def _messages(self, item: Any, assets: ClipAssets) -> list[dict[str, str]]:
        head = (
            "你是课堂视频问答助手。请依据给定材料回答问题，答案不超过40字；"
            "如果能定位，请写出时间区间（如 12-16s）和页码；若材料中没有讲授，请回答“无法回答”。"
        )
        parts: list[str] = []
        if self.prompt_mode in ("b1", "b2"):
            transcript = _format_segments(assets.segments, max_chars=self.max_context_chars)
            parts.append(f"【语音转写】\n{transcript or '（无）'}")
        if self.prompt_mode in ("b1", "b3"):
            scenes = _format_scenes(assets.scenes, max_chars=self.max_context_chars)
            parts.append(f"【关键画面页】\n{scenes or '（无）'}")
        parts.append(f"【问题】{item.question}")
        return [
            {"role": "system", "content": head},
            {"role": "user", "content": "\n\n".join(parts)},
        ]

    def run(self, item: Any, assets: ClipAssets) -> dict:
        started = time.perf_counter()
        try:
            resp = self.provider.chat(self._messages(item, assets), temperature=0.0, max_tokens=256)
            latency_ms = (time.perf_counter() - started) * 1000.0
            text = str(resp.get("text") or "")
            abstained = bool(_ABSTAIN_PATTERN.search(text)) or not text.strip()
            intervals = metrics.extract_intervals_from_text(text)
            pages = metrics.extract_pages_from_text(text)
            for i, iv in enumerate(intervals):
                iv["text"] = text[:120]
                if i < len(pages):
                    iv["page"] = pages[i]
            if not intervals and pages:
                intervals = [{"t_start": 0.0, "t_end": 0.0, "page": p, "text": text[:120]} for p in pages]
            meta = {
                "system": self.name,
                "prompt_mode": self.prompt_mode,
                "model": resp.get("model"),
                "raw_model_response": text,
            }
            return {
                "answer": text,
                "evidence": intervals,
                "abstained": abstained,
                "confidence": None,
                "confidence_source": "not_calibrated",
                "latency_ms": round(latency_ms, 3),
                "tokens": {
                    "prompt": int(resp.get("prompt_tokens") or 0),
                    "completion": int(resp.get("completion_tokens") or 0),
                },
                "meta": meta,
                "error": None,
            }
        except SkipSystem:
            raise
        except Exception as exc:
            latency_ms = (time.perf_counter() - started) * 1000.0
            return {
                "answer": "",
                "evidence": [],
                "abstained": False,
                "confidence": None,
                "confidence_source": "error",
                "latency_ms": round(latency_ms, 3),
                "tokens": {"prompt": 0, "completion": 0},
                "meta": {"system": self.name},
                "error": f"{type(exc).__name__}: {exc}",
            }


# ---------------------------------------------------------------------------
# B5_PRF：离线证据型检索（PRF + 页融合，不调用大模型）
#   用于无 API Key 的可复现检索评测：cached embeddings 的 PRF 查询扩展 +
#   ASR 证据的时间窗页融合。答案只是抽取式拼接，不能用它评价生成质量。
# ---------------------------------------------------------------------------
class B5PRF(CeqaSystem):
    key = "b5_prf"
    name = "B5_prf_fusion"

    def __init__(self, *, top_k: int = 8, alpha: float = 0.8, page_margin: float = 0.5,
                 page_mode: str = "hybrid") -> None:
        self.top_k = int(top_k)
        self.alpha = float(alpha)
        self.page_margin = float(page_margin)
        self.page_mode = str(page_mode)
        self._indexes: dict[str, retrieval.HybridIndex] = {}
        self._page_models: dict[str, Any] = {}

    def ensure_ready(self, *, clips, assets_by_clip) -> None:
        if not any(assets_by_clip[c].has_transcript or assets_by_clip[c].scenes for c in clips):
            raise SkipSystem("所有 clip 均无转写/场景页（B5_PRF 无可检索语料）")

    def _index_for(self, assets: ClipAssets) -> retrieval.HybridIndex:
        key = "|".join([assets.clip, str(len(assets.segments)), assets.transcript_source or "",
                        str(len(assets.scenes)), assets.scenes_source or ""])
        if key not in self._indexes:
            self._indexes[key] = retrieval.HybridIndex(
                assets, embedder=retrieval.EmbeddingClient(), top_k=50, neighbor=0)
        return self._indexes[key]

    def _page_model(self, clip: str):
        """Lazy-load the learned page selector; None means fall back to the rule."""
        if clip in self._page_models:
            return self._page_models[clip]
        name = "model_long.json" if str(clip).startswith("long") else "model_v06.json"
        path = Path(__file__).resolve().parents[2] / "eval" / "results" / "page_selector_v1" / name
        model = None
        if path.exists():
            try:
                model = page_selector.PageRanker.load(path)
            except Exception:
                model = None
        self._page_models[clip] = model
        return model

    def _learned_page(self, index: retrieval.HybridIndex, question: str, evidence: list[dict], model) -> bool:
        if model is None or not evidence:
            return False
        # hybrid: override only explicit page-intent questions; full: always learn.
        if self.page_mode != "full" and not page_selector._qintent(question)[0]:
            return False
        top = evidence[0]
        cands = page_selector.candidates(index, question, top)
        if not cands:
            return False
        scores = model.score(np.asarray([c["features"] for c in cands], dtype=float))
        order = np.argsort(-scores)
        margin = float(scores[order[0]] - scores[order[1]]) if len(order) > 1 else 1.0
        if margin < self.page_margin:
            return False
        chosen = cands[int(order[0])]
        if chosen["page"] is None:
            return False
        top["page"] = int(chosen["page"])
        top["page_text"] = chosen["ev"].get("text")
        top["text"] = f"{top.get('text') or ''} ｜ 第{chosen['page']}页：{chosen['ev'].get('text') or ''}"
        return True

    def _make_answer(self, item: Any, evidence: list[dict], assets: ClipAssets) -> str:
        """答案生成钩子：默认保持历史行为（top-2 证据各截 80 字拼接）。"""
        return "；".join(str(e.get("text") or "")[:80] for e in evidence[:2]).strip()

    def run(self, item: Any, assets: ClipAssets) -> dict:
        started = time.perf_counter()
        try:
            index = self._index_for(assets)
            evidence = prf.prf_search(
                index, item.question, top_k=self.top_k, alpha=self.alpha, fuse_page=False)
            model = self._page_model(assets.clip)
            learned = self._learned_page(index, item.question, evidence, model)
            if not learned:
                evidence = prf.prf_search(
                    index, item.question, top_k=self.top_k, alpha=self.alpha, fuse_page=True)
            text = self._make_answer(item, evidence, assets)
            if not evidence:
                text = "无法回答"
            return {
                "answer": text,
                "evidence": evidence,
                "abstained": not bool(evidence),
                "confidence": None,
                "confidence_source": "prf_lexical",
                "latency_ms": round((time.perf_counter() - started) * 1000.0, 3),
                "tokens": {"prompt": 0, "completion": 0},
                "meta": {"system": self.name, "variant": "prf+learned_page" if learned else "prf+rule_page",
                         "alpha": self.alpha, "n_retrieved": len(evidence)},
                "error": None,
            }
        except Exception as exc:
            return {
                "answer": "", "evidence": [], "abstained": False, "confidence": None,
                "confidence_source": "error",
                "latency_ms": round((time.perf_counter() - started) * 1000.0, 3),
                "tokens": {"prompt": 0, "completion": 0},
                "meta": {"system": self.name}, "error": f"{type(exc).__name__}: {exc}",
            }


class B5PRFLearned(B5PRF):
    """Full learned page selection (higher PageAcc, slightly lower ECR)."""
    key = "b5_prf_learned"
    name = "B5_prf_learned_page"

    def __init__(self, *, top_k: int = 8, alpha: float = 0.8) -> None:
        super().__init__(top_k=top_k, alpha=alpha, page_margin=0.5, page_mode="full")


class B5PRFAns(B5PRF):
    """抽取式短答案（answer_v2）：检索同 B5PRF，只把答案生成换成真正的片段抽取。

    动机：历史答案是把 top-2 证据各截 80 字拼接（长度中位数 160），
    而 gold 答案中位长度 7—19 字；因此答案分低主要不是检索问题。
    IDF 语料只用本 clip 的转写/场景文本，不涉及任何测试集标签。
    """

    key = "b5_prf_ans"
    name = "B5_prf_ans_extract"

    def __init__(self, *, top_k: int = 8, alpha: float = 0.8, page_mode: str = "hybrid") -> None:
        super().__init__(top_k=top_k, alpha=alpha, page_mode=page_mode)
        self._idf: dict[str, Any] = {}

    def _idf_for(self, assets: ClipAssets):
        key = "|".join([assets.clip, str(len(assets.segments)), str(len(assets.scenes))])
        if key not in self._idf:
            docs: list[str] = []
            docs.extend(str(s.get("text") or "") for s in assets.segments)
            for sc in assets.scenes or []:
                docs.append(
                    " ".join(
                        [str(sc.get("title") or ""), str(sc.get("summary") or "")]
                        + [str(b) for b in (sc.get("bullets") or [])]
                        + [str(sc.get("ocr_text") or "")]
                    )
                )
            self._idf[key] = answer_v2.IdfCorpus(docs)
        return self._idf[key]

    def _make_answer(self, item: Any, evidence: list[dict], assets: ClipAssets) -> str:
        try:
            res = answer_v2.extract_answer(
                getattr(item, "question", "") or "",
                getattr(item, "task_type", "") or "",
                evidence,
                self._idf_for(assets),
            )
            ans = str(res.get("answer") or "").strip()
            return ans or "无法回答"
        except Exception:
            return super()._make_answer(item, evidence, assets)


# ---------------------------------------------------------------------------
# 注册表
# ---------------------------------------------------------------------------
SYSTEM_NAMES = {
    "b1": "B1_video_mllm",
    "b2": "B2_subtitle_llm",
    "b3": "B3_ocr_llm",
    "b4": "B4_plain_rag",
    "b5": "B5_ecca",
    "b5_legacy": "B5_legacy_cmtei",
    "b5_llm": "B5_llm_cmtei",
    "b5_llm_hybrid": "B5_llm_hybrid",
    "b5_llm_hybrid_rr": "B5_llm_hybrid_rr",
    "b5_llm_hybrid_frr": "B5_llm_hybrid_frr",
    "b5_llm_hybrid_fused": "B5_llm_hybrid_fused",
    "b5_prf": "B5_prf_fusion",
    "b5_prf_learned": "B5_prf_learned_page",
    "b5_prf_ans": "B5_prf_ans_extract",
    "b1v": "B1_vision_mllm",
    "b3v": "B3_vision_only",
}


def build_systems(
    keys: Sequence[str],
    *,
    llm_provider: providers.OpenAICompatibleProvider | None = None,
    offline_provider: providers.OfflineTemplateProvider | None = None,
    max_context_chars: int = 6000,
) -> dict[str, CeqaSystem]:
    """按 CLI 键构造系统实例（保持输入顺序）。"""
    offline = offline_provider or providers.OfflineTemplateProvider()
    llm = llm_provider or providers.OpenAICompatibleProvider()
    out: dict[str, CeqaSystem] = {}
    for raw_key in keys:
        key = str(raw_key).strip().lower()
        if not key:
            continue
        if key == "b1":
            out[key] = OpenAIBaseline(key, SYSTEM_NAMES[key], llm, prompt_mode="b1", max_context_chars=max_context_chars)
        elif key == "b2":
            out[key] = OpenAIBaseline(key, SYSTEM_NAMES[key], llm, prompt_mode="b2", max_context_chars=max_context_chars)
        elif key == "b3":
            out[key] = OpenAIBaseline(key, SYSTEM_NAMES[key], llm, prompt_mode="b3", max_context_chars=max_context_chars)
        elif key == "b4":
            out[key] = B4PlainRAG(offline)
        elif key == "b5":
            out[key] = B5ECCA(offline)
        elif key == "b5_legacy":
            out[key] = B5ECCA(offline, answer_mode="legacy")
        elif key == "b5_llm":
            out[key] = B5LLM(llm)
        elif key == "b5_llm_hybrid":
            out[key] = B5LLMHybrid(llm)
        elif key == "b5_llm_hybrid_rr":
            out[key] = B5LLMHybridRR(llm)
        elif key == "b5_llm_hybrid_frr":
            out[key] = B5LLMHybridFRR(llm)
        elif key == "b5_llm_hybrid_fused":
            out[key] = B5LLMHybridFused(llm)
        elif key == "b5_prf":
            out[key] = B5PRF()
        elif key == "b5_prf_learned":
            out[key] = B5PRFLearned()
        elif key == "b5_prf_ans":
            out[key] = B5PRFAns()
        elif key == "b5_prf_ans_learned":
            out[key] = B5PRFAns(page_mode="full")
        elif key in ("b1v", "b3v"):
            from . import vision  # lazy import to avoid cycle
            cls = vision.B1Vision if key == "b1v" else vision.B3Vision
            out[key] = cls(llm, max_context_chars=max_context_chars)
        else:
            raise ValueError(f"未知系统: {key!r}（可选 b1,b2,b3,b4,b5,b5_legacy,b5_llm,b5_llm_hybrid,b5_llm_hybrid_rr,b5_llm_hybrid_frr,b5_llm_hybrid_fused,b5_prf,b5_prf_learned,b1v,b3v）")
    return out

