"""CMTEI 混合检索（词法 + 向量）— 供 B5_LLM_HYBRID 使用。

背景：原 CMTEI 的 OCR 节点只存 ``slide.title``（见 backend/app/services/cmtei_index.py），
导致“画面页只有标题、没有摘要/要点/OCR 全文”，跨模态题（CMQ）检索不到页面内容；
且纯词法打分对同义改写不敏感。本模块提供独立的混合索引，**不修改 backend**：

候选节点
- ``asr``：转写每条 segment（t_start/t_end/text）
- ``ocr``：每个场景页，打分文本 = title + summary + bullets + 完整 ocr_text
  （修复“OCR 节点只有标题”的缺陷；同时保留"第N页"字样，利于页号定位）

打分
- 词法分 ``lex``：问题字符 2–4 gram 的 **IDF 加权覆盖率** + 数字/英文 token 命中
  + 最长公共子串（≤10 字）覆盖率补偿（与 CMTEI 的 CJK 子串逻辑同源）
- 向量分 ``cos``：``ZHIXUE_EVAL_BASE_URL + /embeddings``，model=``ZHIXUE_EMBED_MODEL``
  （默认 text-embedding-v3，1024 维），候选/问题向量均 L2 归一后点积
- 融合分：``fused = 0.5*cos + 0.5*lex``（可用 ``fusion_weights`` 覆写）

邻居扩展（top-k 之后）
- ASR 命中段向前后各扩 1 段，拼接为一条证据（时间跨度覆盖整组）
- 场景页证据文本本身已含 bullets / 完整 ocr_text

向量缓存
- 语料：``eval/cache/emb/<clip>.json``，按 ``sha256(model + text)`` 逐条缓存；
  模型名/维度不一致时旧缓存作废。可用 ``ZHIXUE_EMBED_CACHE_DIR`` 覆写目录。
- 问题向量：每进程内按问题缓存一次（同一问题复用，不落盘）。
- **降级**：embedding 不可用/调用失败时整条索引退回纯词法，``embedding_status``
  记为 ``degraded: <原因>``，由 B5LLMHybrid 写入逐题 ``meta``（summary 可追溯）。

对外接口
    idx = HybridIndex(assets)              # assets: systems.ClipAssets（鸭子类型）
    hits = idx.search(question, top_k=8)   # list[dict]，字段与 EvidenceItem 兼容
    idx.stats()                            # embedding 调用次数/缓存命中/node 数

交叉重排（B5_LLM_HYBRID_RR）
- ``LLMReranker``：hybrid 先取 top-20 候选 → LLM 只输出按相关性排序的 JSON 编号数组
  → 取前 8（不足按原序补齐）。API 无 /reranks，故用 chat 做 listwise 重排；
  不可用/网络失败/解析失败一律降级为原顺序，状态写入 ``meta.rerank.status``。

快重排（B5_LLM_HYBRID_FRR）
- ``APIReranker``：DashScope 原生 text-rerank（qwen3-vl-rerank），20 候选一次 API
  ≈1–2.6s；逐候选分数缓存 ``eval/cache/rerank/<sha256(model|query|doc)>.json``，
  命中不调 API；失败降级原序并写 ``meta.rerank.status``。

页证据融合（B5_LLM_HYBRID_FUSED）
- ``HybridIndex.search_fused``：先只在 ASR 节点上取 top-k（避免大量 OCR 页稀释词法分），
  再对每条 ASR 证据在 ``[t_start±window, t_end±window]`` 内选 1 页融合（页文本并入证据），
  未被覆盖的高分页补足到 top_k；统计写入 ``index.last_fused_stats``。
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Sequence
from urllib.parse import urlsplit

import httpx

try:  # numpy 已在 backend/.venv 中；缺失时退回纯 Python 点积
    import numpy as _np
except Exception:  # pragma: no cover - 环境缺 numpy 时仍可运行
    _np = None  # type: ignore[assignment]

from . import metrics, providers

# 默认缓存目录：仓库根/eval/cache/emb（retrieval.py 位于 <repo>/eval/ceqa/）
_DEFAULT_CACHE_DIR = Path(__file__).resolve().parents[2] / "eval" / "cache" / "emb"
_DEFAULT_RERANK_CACHE_DIR = Path(__file__).resolve().parents[2] / "eval" / "cache" / "rerank"

_HASH_VERSION = "sha256-v1"
_BATCH_SIZE = 10  # text-embedding-v3 单请求 input 上限较小，取 10 稳妥
_TOKEN_RE = re.compile(r"[a-z]{2,}|\d+(?:\.\d+)?")

# 问题里高频但区分度低的 2-gram（与 systems._STOP_BIGRAMS 同源的子集，避免循环 import）
_STOP_BIGRAMS = {
    "什么", "如何", "是否", "视频", "课程", "片段", "介绍", "讲解", "老师", "同学",
    "这个", "那个", "其中", "请问", "哪一", "一下", "我们", "他们", "可以", "以及",
    "还是", "因为", "所以", "但是", "如果", "多少", "哪些", "哪个", "哪里", "怎样",
    "是什", "么时", "为什", "的是", "了的", "了吗",
}


def _text_hash(model: str, text: str) -> str:
    return hashlib.sha256(f"{_HASH_VERSION}\x1f{model}\x1f{text}".encode("utf-8")).hexdigest()[:32]


def _normalize(vec: Sequence[float]) -> list[float]:
    norm = math.sqrt(sum(float(x) * float(x) for x in vec))
    if norm <= 1e-12:
        return [0.0] * len(vec)
    return [float(x) / norm for x in vec]


def _cosine(a: Sequence[float], b: Sequence[float]) -> float:
    if _np is not None:
        va = _np.asarray(a, dtype="float32")
        vb = _np.asarray(b, dtype="float32")
        na = float(_np.linalg.norm(va))
        nb = float(_np.linalg.norm(vb))
        if na <= 1e-9 or nb <= 1e-9:
            return 0.0
        return float(_np.dot(va, vb) / (na * nb))
    dot = sum(float(x) * float(y) for x, y in zip(a, b))
    na = math.sqrt(sum(float(x) ** 2 for x in a))
    nb = math.sqrt(sum(float(y) ** 2 for y in b))
    if na <= 1e-9 or nb <= 1e-9:
        return 0.0
    return dot / (na * nb)


def _char_ngrams(text: str, sizes: Sequence[int] = (2, 3, 4)) -> set[str]:
    out: set[str] = set()
    for n in sizes:
        if len(text) < n:
            continue
        for i in range(len(text) - n + 1):
            out.add(text[i : i + n])
    return out


def _longest_substr_ratio(question: str, text: str, *, max_len: int = 10) -> float:
    """问题的最长匹配子串长度 / 问题长度（≤1），O(len(q)*max_len) 次 ``in`` 判断。"""
    if not question or not text:
        return 0.0
    top = min(len(question), max_len)
    for n in range(top, 1, -1):
        for i in range(len(question) - n + 1):
            if question[i : i + n] in text:
                return n / len(question)
    return 0.0


# ---------------------------------------------------------------------------
# Embedding 客户端（语料缓存 + 调用统计 + 失败降级）
# ---------------------------------------------------------------------------
class EmbeddingClient:
    """OpenAI 兼容 /embeddings 的最小客户端；失败返回 None（调用方降级为纯词法）。"""

    def __init__(
        self,
        *,
        base_url: str | None = None,
        api_key: str | None = None,
        model: str | None = None,
        cache_dir: str | Path | None = None,
        timeout: float | None = None,
        batch_size: int | None = None,
    ) -> None:
        self.base_url = (base_url or os.environ.get("ZHIXUE_EVAL_BASE_URL") or "").rstrip("/")
        self.api_key = api_key or os.environ.get("ZHIXUE_EVAL_API_KEY") or ""
        self.model = model or os.environ.get("ZHIXUE_EMBED_MODEL") or ""
        cache_env = cache_dir or os.environ.get("ZHIXUE_EMBED_CACHE_DIR") or _DEFAULT_CACHE_DIR
        self.cache_dir = Path(cache_env)
        try:
            self.timeout = float(timeout if timeout is not None else os.environ.get("ZHIXUE_EMBED_TIMEOUT", "60"))
        except (TypeError, ValueError):
            self.timeout = 60.0
        try:
            self.batch_size = max(1, int(batch_size if batch_size is not None else os.environ.get("ZHIXUE_EMBED_BATCH", _BATCH_SIZE)))
        except (TypeError, ValueError):
            self.batch_size = _BATCH_SIZE
        # 统计（进程内累计；B5LLMHybrid 写入逐题 meta 便于追溯）
        self.calls = 0
        self.prompt_tokens = 0
        self.failures = 0
        self.last_error: str | None = None
        self.corpus_cache_hits = 0
        self.corpus_new_texts = 0
        self.question_calls = 0
        self._question_cache: dict[str, list[float]] = {}

    # -- 可用性 -------------------------------------------------------
    def available(self) -> bool:
        return bool(self.base_url and self.api_key and self.model)

    def describe_unavailable(self) -> str:
        missing = [
            name
            for name, val in (
                ("ZHIXUE_EVAL_BASE_URL", self.base_url),
                ("ZHIXUE_EVAL_API_KEY", self.api_key),
                ("ZHIXUE_EMBED_MODEL", self.model),
            )
            if not val
        ]
        return f"未配置 {', '.join(missing) if missing else 'embedding provider'}"

    # -- 调用 ---------------------------------------------------------
    def embed(self, texts: Sequence[str]) -> list[list[float]] | None:
        """批量取向量；任何失败返回 None（不抛异常，便于整条索引降级）。"""
        if not self.available():
            self.last_error = self.describe_unavailable()
            return None
        texts = [str(t or "") for t in texts]
        if not texts:
            return []
        url = f"{self.base_url}/embeddings"
        headers = {"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"}
        out: list[list[float]] = []
        for start in range(0, len(texts), self.batch_size):
            batch = texts[start : start + self.batch_size]
            vectors = self._embed_batch(url, headers, batch)
            if vectors is None:
                return None
            out.extend(vectors)
        return out

    def _embed_batch(self, url: str, headers: dict[str, str], batch: Sequence[str]) -> list[list[float]] | None:
        payload = {"model": self.model, "input": list(batch)}
        last_exc: Exception | None = None
        for attempt in range(2):
            try:
                self.calls += 1
                resp = httpx.post(url, json=payload, headers=headers, timeout=self.timeout)
                resp.raise_for_status()
                data = resp.json()
                rows = data.get("data") or []
                if len(rows) != len(batch):
                    raise ValueError(f"embeddings 返回条数异常: {len(rows)} != {len(batch)}")
                usage = data.get("usage") or {}
                self.prompt_tokens += int(usage.get("prompt_tokens") or usage.get("total_tokens") or 0)
                vectors: list[list[float] | None] = [None] * len(batch)
                for row in rows:
                    idx = int(row.get("index", 0))
                    emb = row.get("embedding")
                    if not isinstance(emb, list) or not emb:
                        raise ValueError("embeddings 返回空向量")
                    if 0 <= idx < len(batch):
                        vectors[idx] = [float(x) for x in emb]
                if any(v is None for v in vectors):
                    raise ValueError("embeddings 返回 index 缺失")
                return [v for v in vectors if v is not None]
            except Exception as exc:  # 网络/格式/限流
                last_exc = exc
                self.failures += 1
                if attempt == 0:
                    time.sleep(0.5)
        self.last_error = f"{type(last_exc).__name__}: {last_exc}"
        return None

    # -- 语料缓存 -----------------------------------------------------
    def cache_path(self, clip: str) -> Path:
        safe = re.sub(r"[^A-Za-z0-9_.-]+", "_", str(clip or "clip"))
        return self.cache_dir / f"{safe}.json"

    def _load_cache(self, clip: str) -> tuple[dict[str, list[float]], int | None]:
        path = self.cache_path(clip)
        if not path.exists():
            return {}, None
        try:
            with path.open("r", encoding="utf-8") as f:
                payload = json.load(f)
        except Exception:
            return {}, None
        if not isinstance(payload, dict) or payload.get("model") != self.model:
            return {}, None
        entries = payload.get("entries")
        if not isinstance(entries, dict):
            return {}, None
        out: dict[str, list[float]] = {}
        dim = payload.get("dim") if isinstance(payload.get("dim"), int) else None
        for key, vec in entries.items():
            if not isinstance(vec, list) or not vec:
                continue
            if dim is None:
                dim = len(vec)
            if len(vec) != dim:
                continue
            out[str(key)] = [float(x) for x in vec]
        return out, dim

    def _save_cache(self, clip: str, entries: dict[str, list[float]], dim: int | None) -> None:
        if not entries:
            return
        try:
            self.cache_dir.mkdir(parents=True, exist_ok=True)
            path = self.cache_path(clip)
            payload = {
                "model": self.model,
                "dim": dim or (len(next(iter(entries.values()))) if entries else None),
                "hash": _HASH_VERSION,
                "clip": clip,
                "updated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
                "entries": {k: [round(float(x), 5) for x in v] for k, v in entries.items()},
            }
            tmp = path.with_suffix(path.suffix + ".tmp")
            with tmp.open("w", encoding="utf-8", newline="\n") as f:
                json.dump(payload, f, ensure_ascii=False)
            os.replace(tmp, path)
        except Exception as exc:  # 缓存写失败不影响检索
            self.last_error = f"cache_write: {type(exc).__name__}: {exc}"

    def embed_corpus(self, clip: str, texts: Sequence[str]) -> dict[str, list[float]] | None:
        """对 clip 的语料取向量（命中缓存的部分不重复调用）。

        成功返回 ``{text_hash: vector}``；调用失败返回 None（整条索引降级纯词法，
        已成功写入的向量仍留在缓存里供下次复用）。
        """
        if not self.available():
            self.last_error = self.describe_unavailable()
            return None
        cached, dim = self._load_cache(clip)
        hashes = [_text_hash(self.model, t) for t in texts]
        missing: list[tuple[str, str]] = []
        seen: set[str] = set()
        for h, t in zip(hashes, texts):
            if h in cached or h in seen:
                continue
            seen.add(h)
            missing.append((h, t))
        self.corpus_cache_hits += len(texts) - len(missing)
        if missing:
            vectors = self.embed([t for _, t in missing])
            if vectors is None:
                return None
            for (h, _t), vec in zip(missing, vectors):
                cached[h] = vec
                self.corpus_new_texts += 1
            self._save_cache(clip, cached, dim or (len(vectors[0]) if vectors else None))
        return cached

    # -- 问题向量（进程内缓存，每题一次）------------------------------
    def embed_question(self, question: str) -> list[float] | None:
        key = _text_hash(self.model, question)
        if key in self._question_cache:
            return self._question_cache[key]
        vectors = self.embed([question])
        if vectors is None:
            return None
        self.question_calls += 1
        vec = vectors[0]
        self._question_cache[key] = vec
        return vec

    def stats(self) -> dict:
        return {
            "model": self.model or None,
            "available": self.available(),
            "cache_dir": str(self.cache_dir),
            "calls": self.calls,
            "prompt_tokens": self.prompt_tokens,
            "failures": self.failures,
            "last_error": self.last_error,
            "corpus_cache_hits": self.corpus_cache_hits,
            "corpus_new_texts": self.corpus_new_texts,
            "question_calls": self.question_calls,
        }


# ---------------------------------------------------------------------------
# 混合索引
# ---------------------------------------------------------------------------
@dataclass
class _Node:
    node_id: str
    modality: str  # asr | ocr
    t_start: float
    t_end: float
    page: int | None
    text: str  # 打分 + 展示用文本
    seg_index: int | None = None
    grams: set[str] = field(default_factory=set)
    vector: list[float] | None = None


def _dedupe_join(parts: Sequence[str], sep: str = "｜") -> str:
    seen: list[str] = []
    for part in parts:
        text = str(part or "").strip()
        if not text:
            continue
        # 已被前面更长片段包含则跳过（场景页 summary/bullets 常与 ocr_text 重叠）
        if any(text in prev for prev in seen):
            continue
        seen = [prev for prev in seen if prev not in text]
        seen.append(text)
    return sep.join(seen)


class HybridIndex:
    """一个 clip 的混合检索索引（ASR 段 + 场景页）。"""

    def __init__(
        self,
        assets: Any,
        *,
        embedder: EmbeddingClient | None = None,
        top_k: int = 8,
        neighbor: int = 1,
        fusion_weights: tuple[float, float] = (0.5, 0.5),
        cache_dir: str | Path | None = None,
    ) -> None:
        self.clip = str(getattr(assets, "clip", "") or "")
        self.segments: list[dict] = list(getattr(assets, "segments", []) or [])
        self.scenes: list[dict] = list(getattr(assets, "scenes", []) or [])
        self.embedder = embedder or EmbeddingClient(cache_dir=cache_dir)
        self.top_k = int(top_k)
        self.neighbor = max(0, int(neighbor))
        self.fusion_weights = (float(fusion_weights[0]), float(fusion_weights[1]))
        self.nodes: list[_Node] = []
        self.embedding_status = "pending"
        self._vectors_ready = False
        self._idf: dict[str, float] = {}
        self.last_fused_stats: dict = {}
        self._build_nodes()
        self._build_lexical_stats()

    # -- 构建 ---------------------------------------------------------
    def _build_nodes(self) -> None:
        nodes: list[_Node] = []
        for i, seg in enumerate(self.segments):
            text = str(seg.get("text") or "").strip()
            if not text:
                continue
            start = float(seg.get("start", seg.get("t_start", 0.0)) or 0.0)
            end = float(seg.get("end", seg.get("t_end", start)) or start)
            if end < start:
                start, end = end, start
            nodes.append(_Node(f"asr-{i}", "asr", start, end, None, text, seg_index=i))
        # 场景页时间窗：优先 t_end，其次下一场景 t_start，最后用转写末尾
        max_end = max((float(s.get("end", s.get("t_end", 0.0)) or 0.0) for s in self.segments), default=0.0)
        scene_starts: list[float] = [float(sl.get("t_start", 0.0) or 0.0) for sl in self.scenes]
        for j, sl in enumerate(self.scenes):
            page = sl.get("page", j + 1)
            try:
                page = int(page)
            except (TypeError, ValueError):
                page = j + 1
            title = str(sl.get("title") or "").strip()
            summary = str(sl.get("summary") or "").strip()
            bullets = [str(b) for b in (sl.get("bullets") or []) if str(b).strip()]
            ocr = str(sl.get("ocr_text") or "").strip()
            parts = [f"第{page}页"]
            if title:
                parts.append(f"标题：{title}")
            if summary:
                parts.append(f"摘要：{summary}")
            if bullets:
                parts.append("要点：" + "；".join(bullets))
            if ocr:
                parts.append(f"OCR：{ocr}")
            text = _dedupe_join(parts)
            t0 = float(sl.get("t_start", 0.0) or 0.0)
            if sl.get("t_end") is not None:
                t1 = float(sl.get("t_end") or t0)
            elif j + 1 < len(self.scenes):
                t1 = scene_starts[j + 1]
            else:
                t1 = max(max_end, t0 + 1.0)
            if t1 <= t0:
                t1 = t0 + 1.0
            nodes.append(_Node(f"ocr-{page}", "ocr", t0, t1, page, text))
        self.nodes = nodes

    def _build_lexical_stats(self) -> None:
        n = len(self.nodes)
        if n == 0:
            return
        for node in self.nodes:
            node.grams = _char_ngrams(metrics.normalized_text(node.text))
        df: dict[str, int] = {}
        for node in self.nodes:
            for gram in node.grams:
                df[gram] = df.get(gram, 0) + 1
        # 平滑 IDF；训练语料外未见 gram 用最大 IDF（未匹配只进分母，压低分数）
        max_idf = math.log((n + 1) / 1.0) + 1.0
        self._idf = {gram: math.log((n + 1) / (count + 0.5)) for gram, count in df.items()}
        self._max_idf = max_idf

    # -- 向量 ---------------------------------------------------------
    def ensure_vectors(self) -> None:
        if self._vectors_ready:
            return
        self._vectors_ready = True
        if not self.nodes:
            self.embedding_status = "empty_index"
            return
        if not self.embedder.available():
            self.embedding_status = f"degraded: {self.embedder.describe_unavailable()}"
            return
        texts = [node.text for node in self.nodes]
        vectors = self.embedder.embed_corpus(self.clip, texts)
        if vectors is None:
            reason = self.embedder.last_error or "unknown embedding error"
            self.embedding_status = f"degraded: embedding call failed ({reason})"
            return
        missing = 0
        for node in self.nodes:
            vec = vectors.get(_text_hash(self.embedder.model, node.text))
            if vec is None:
                missing += 1
                continue
            node.vector = _normalize(vec)
        if missing:
            self.embedding_status = f"degraded: {missing}/{len(self.nodes)} nodes missing vectors"
            for node in self.nodes:
                node.vector = None
            return
        self.embedding_status = "ok"

    # -- 打分 ---------------------------------------------------------
    def _lexical_score(self, question_norm: str, question_grams: set[str], node: _Node) -> float:
        if not question_norm or not node.grams:
            return 0.0
        matched = question_grams & node.grams
        total_weight = 0.0
        matched_weight = 0.0
        for gram in question_grams:
            weight = self._idf.get(gram, self._max_idf)
            total_weight += weight
            if gram in matched:
                matched_weight += weight
        coverage = matched_weight / total_weight if total_weight > 0 else 0.0
        token_bonus = 0.0
        tokens = _TOKEN_RE.findall(question_norm)
        if tokens:
            token_bonus = sum(1 for tok in tokens if tok in node.text.lower()) / len(tokens)
        substr = _longest_substr_ratio(question_norm, metrics.normalized_text(node.text))
        lex = max(coverage, 0.9 * substr)
        if tokens:
            lex = 0.75 * lex + 0.25 * token_bonus
        return max(0.0, min(1.0, lex))

    # -- 打分 / 证据构建 ---------------------------------------------
    def _score_all(self, question: str) -> list[tuple[float, float, float, "_Node"]]:
        """全部节点的融合分（search / search_fused 共用）；按分数降序返回。"""
        q_norm = metrics.normalized_text(question)
        self.ensure_vectors()
        use_vector = self.embedding_status == "ok"
        q_vec: list[float] | None = None
        if use_vector:
            q_vec = self.embedder.embed_question(question)
            if q_vec is None:
                self.embedding_status = f"degraded: question embedding failed ({self.embedder.last_error})"
                use_vector = False
        q_grams = _char_ngrams(q_norm) - _STOP_BIGRAMS
        w_cos, w_lex = self.fusion_weights
        scored: list[tuple[float, float, float, _Node]] = []
        for node in self.nodes:
            lex = self._lexical_score(q_norm, q_grams, node)
            cos = _cosine(q_vec, node.vector) if (use_vector and q_vec is not None and node.vector is not None) else 0.0
            fused = (w_cos * cos + w_lex * lex) if use_vector else lex
            scored.append((fused, cos, lex, node))
        scored.sort(key=lambda item: item[0], reverse=True)
        return scored

    def _asr_evidence(self, node: "_Node", fused: float, cos: float, lex: float) -> dict:
        """ASR 命中段 ±neighbor 拼接为一条证据（search 的默认行为）。"""
        n_seg = len(self.segments)
        seg_by_index = {
            i: seg for i, seg in enumerate(self.segments) if str(seg.get("text") or "").strip()
        }
        center = int(node.seg_index or 0)
        lo = max(0, center - self.neighbor)
        hi = min(n_seg - 1, center + self.neighbor)
        group = [(i, seg_by_index[i]) for i in range(lo, hi + 1) if i in seg_by_index]
        if not group:
            return self._node_evidence(node, fused, cos, lex)
        t0 = float(group[0][1].get("start", group[0][1].get("t_start", 0.0)) or 0.0)
        t1 = float(group[-1][1].get("end", group[-1][1].get("t_end", t0)) or t0)
        text = " ".join(str(seg.get("text") or "").strip() for _, seg in group)
        return {
            "node_id": node.node_id,
            "modality": "asr",
            "t_start": round(t0, 3),
            "t_end": round(t1, 3),
            "page": None,
            "text": text,
            "score": round(fused, 6),
            "cos": round(cos, 6),
            "lex": round(lex, 6),
            "center_t_start": round(node.t_start, 3),
            "center_t_end": round(node.t_end, 3),
        }

    @staticmethod
    def _node_evidence(node: "_Node", fused: float, cos: float, lex: float) -> dict:
        return {
            "node_id": node.node_id,
            "modality": node.modality,
            "t_start": round(node.t_start, 3),
            "t_end": round(node.t_end, 3),
            "page": node.page,
            "text": node.text,
            "score": round(fused, 6),
            "cos": round(cos, 6),
            "lex": round(lex, 6),
            "center_t_start": round(node.t_start, 3),
            "center_t_end": round(node.t_end, 3),
        }

    def search(self, question: str, top_k: int | None = None) -> list[dict]:
        """混合检索 + 邻居扩展；返回与 EvidenceItem 兼容的 dict 列表。"""
        k = int(top_k or self.top_k)
        if not self.nodes or not question.strip():
            return []
        if not metrics.normalized_text(question):
            return []
        scored = self._score_all(question)

        # 选择：ASR 相邻段会被同一“±1 扩展组”覆盖，去重避免浪费 top-k 名额
        selected: list[tuple[float, float, float, _Node]] = []
        selected_asr: list[int] = []
        selected_pages: set[int] = set()
        for row in scored:
            fused, cos, lex, node = row
            if node.modality == "asr" and node.seg_index is not None:
                if any(abs(node.seg_index - i) <= self.neighbor for i in selected_asr):
                    continue
                selected_asr.append(node.seg_index)
            elif node.modality == "ocr" and node.page is not None:
                if node.page in selected_pages:
                    continue
                selected_pages.add(node.page)
            selected.append(row)
            if len(selected) >= k:
                break

        evidence: list[dict] = []
        for fused, cos, lex, node in selected:
            if node.modality == "asr" and node.seg_index is not None and self.neighbor > 0:
                evidence.append(self._asr_evidence(node, fused, cos, lex))
            else:
                evidence.append(self._node_evidence(node, fused, cos, lex))
        return evidence

    def search_fused(
        self,
        question: str,
        top_k: int | None = None,
        window: float = 15.0,
        page_weight: float = 0.3,
    ) -> list[dict]:
        """页证据时间窗融合：ASR 优先 + [t0±window, t1±window] 内的场景页。

        1) 先只对 ASR 节点按融合分选 top-k（避免大量 OCR 页稀释词法分）；
        2) 每条 ASR 证据在 ``[t_start-window, t_end+window]`` 内按“页融合分 + page_weight×时间邻近度”
           选 1 页，作为该证据的 ``page`` / ``page_text``，并把页文本拼进证据 ``text``；
        3) 未被任何 ASR 证据覆盖的高分页（融合分 ≥ page_weight）补足到 top_k。
        统计写入 ``self.last_fused_stats``（供 B5LLMHybridFused 落 meta）。
        """
        k = int(top_k or self.top_k)
        window = max(0.0, float(window))
        page_weight = float(page_weight)
        stats: dict = {
            "status": "ok",
            "top_k": k,
            "window": window,
            "page_weight": page_weight,
            "fused_pages": 0,
            "uncovered_pages": 0,
            "asr_candidates": 0,
            "page_candidates": 0,
            "overlap_page_hits": 0,
        }
        self.last_fused_stats = stats
        if not self.nodes or not question.strip() or not metrics.normalized_text(question):
            stats["status"] = "empty"
            return []
        scored = self._score_all(question)
        asr_scored = [r for r in scored if r[3].modality == "asr" and r[3].seg_index is not None]
        page_scored = [r for r in scored if r[3].modality == "ocr" and r[3].page is not None]
        stats["asr_candidates"] = len(asr_scored)
        stats["page_candidates"] = len(page_scored)

        # 1) ASR 选择（相邻段去重）
        selected_asr: list[int] = []
        for _fused, _cos, _lex, node in asr_scored:
            if node.seg_index is not None and any(abs(node.seg_index - i) <= self.neighbor for i in selected_asr):
                continue
            selected_asr.append(int(node.seg_index or 0))
            if len(selected_asr) >= k:
                break

        # 2) 构建 ASR 证据并按时间窗融合 1 页/证据
        evidence: list[dict] = []
        used_pages: set[str] = set()
        for fused, cos, lex, node in asr_scored:
            if node.seg_index not in selected_asr:
                continue
            ev = (
                self._asr_evidence(node, fused, cos, lex)
                if self.neighbor > 0
                else self._node_evidence(node, fused, cos, lex)
            )
            t0, t1 = float(ev["t_start"]), float(ev["t_end"])
            best: tuple[float, float, float, _Node, float] | None = None
            best_score = float("-inf")
            for p_fused, p_cos, p_lex, p_node in page_scored:
                if p_node.node_id in used_pages:
                    continue
                overlap = min(t1 + window, p_node.t_end) - max(t0 - window, p_node.t_start)
                if overlap <= 0:
                    continue
                stats["overlap_page_hits"] += 1
                span = max(1e-6, p_node.t_end - p_node.t_start)
                base = min(max(1e-6, t1 - t0), span)
                proximity = min(1.0, overlap / base)
                score = p_fused + page_weight * proximity
                if score > best_score:
                    best_score = score
                    best = (p_fused, p_cos, p_lex, p_node, proximity)
            if best is not None:
                p_fused, p_cos, p_lex, p_node, proximity = best
                used_pages.add(p_node.node_id)
                ev["page"] = p_node.page
                ev["page_text"] = p_node.text
                ev["page_score"] = round(best_score, 6)
                ev["page_proximity"] = round(proximity, 4)
                ev["text"] = f"{ev['text']} ｜ 第{p_node.page}页：{p_node.text}"
                stats["fused_pages"] += 1
            evidence.append(ev)
            if len(evidence) >= k:
                break

        # 3) 未覆盖的高分页补足（通常 ASR 已占满 top_k，此处仅兜底）
        if len(evidence) < k:
            for p_fused, p_cos, p_lex, p_node in page_scored:
                if len(evidence) >= k:
                    break
                if p_node.node_id in used_pages or p_fused < page_weight:
                    continue
                used_pages.add(p_node.node_id)
                evidence.append(self._node_evidence(p_node, p_fused, p_cos, p_lex))
                stats["uncovered_pages"] += 1
        return evidence

    # -- 统计 ---------------------------------------------------------
    def stats(self) -> dict:
        embedder_stats = self.embedder.stats()
        return {
            "clip": self.clip,
            "n_segments": len(self.segments),
            "n_scenes": len(self.scenes),
            "n_nodes": len(self.nodes),
            "embedding_status": self.embedding_status,
            "embedder": embedder_stats,
        }


# ---------------------------------------------------------------------------
# Listwise LLM 重排（交叉重排）
# ---------------------------------------------------------------------------
class LLMReranker:
    """用 LLM 对混合检索候选做 listwise 重排（API 无 /reranks，故走 chat）。

    流程：``HybridIndex.search(top-20)`` → 编号候选 → LLM **只输出按相关性降序的
    JSON 数组** → 取前 ``top_k(8)``（模型给少了按原顺序补齐）。任何失败
    （不可用/网络/解析）都退回原顺序，状态与 token 用量写入返回 meta，
    由 ``systems.B5LLMHybridRR`` 落到逐题记录的 ``meta.rerank``。

    环境变量
    - ``ZHIXUE_RERANK=llm|off``：默认 ``llm``（仅 B5LLMHybridRR 使用；``off`` 直接原序）
    - ``ZHIXUE_RERANK_CANDIDATES``：候选数（默认 20）
    - ``ZHIXUE_RERANK_TOPN``：重排后保留数（默认 8）
    - ``ZHIXUE_RERANK_MAXCHARS``：单个候选文本截断字符数（默认 120）
    """

    _JSON_ARRAY_RE = re.compile(r"\[[-\d,\s]*\]")

    def __init__(
        self,
        provider: providers.OpenAICompatibleProvider | None = None,
        *,
        candidate_k: int | None = None,
        top_k: int = 8,
        max_chars: int | None = None,
    ) -> None:
        self.provider = provider or providers.OpenAICompatibleProvider()
        mode = (os.environ.get("ZHIXUE_RERANK") or "").strip().lower()
        self.mode = mode or "llm"
        self.enabled = self.mode != "off"
        self.candidate_k = max(
            1, int(os.environ.get("ZHIXUE_RERANK_CANDIDATES") or candidate_k or 20)
        )
        self.top_k = max(1, int(os.environ.get("ZHIXUE_RERANK_TOPN") or top_k or 8))
        self.max_chars = max(
            20, int(os.environ.get("ZHIXUE_RERANK_MAXCHARS") or max_chars or 120)
        )
        # 进程内累计统计（B5LLMHybridRR 写入逐题 meta，便于追溯调用次数/失败降级）
        self.calls = 0
        self.prompt_tokens = 0
        self.completion_tokens = 0
        self.failures = 0
        self.parse_failures = 0
        self.fallback_count = 0
        self.reordered_count = 0
        self.last_error: str | None = None

    def available(self) -> bool:
        return self.enabled and self.provider.available()

    def stats(self) -> dict:
        return {
            "mode": self.mode,
            "enabled": self.enabled,
            "candidate_k": self.candidate_k,
            "top_k": self.top_k,
            "model": self.provider.model or None,
            "calls": self.calls,
            "prompt_tokens": self.prompt_tokens,
            "completion_tokens": self.completion_tokens,
            "failures": self.failures,
            "parse_failures": self.parse_failures,
            "fallback_count": self.fallback_count,
            "reordered_count": self.reordered_count,
            "last_error": self.last_error,
        }

    def _candidate_lines(self, candidates: Sequence[dict]) -> list[str]:
        lines: list[str] = []
        for i, cand in enumerate(candidates):
            where = f"{float(cand.get('t_start') or 0):.1f}-{float(cand.get('t_end') or 0):.1f}s"
            if cand.get("page") is not None:
                where += f" 第{cand['page']}页"
            text = str(cand.get("text") or "").replace("\n", " ").strip()
            if len(text) > self.max_chars:
                text = text[: self.max_chars] + "…"
            lines.append(f"[{i}] ({cand.get('modality') or '?'} {where}) {text}")
        return lines

    @classmethod
    def _parse_order(cls, text: str, n_candidates: int) -> list[int] | None:
        """从模型输出解析候选编号顺序；无法解析返回 None（调用方降级原序）。"""
        if not text:
            return None
        m = cls._JSON_ARRAY_RE.search(text)
        try:
            if m:
                data = json.loads(m.group(0))
            else:
                # 兼容“排序：3, 0, 7”这类无方括号输出；至少 2 个数字才视为排序
                nums = re.findall(r"\d+", text)
                data = [int(x) for x in nums] if len(nums) >= 2 else []
        except (ValueError, TypeError):
            return None
        if not isinstance(data, list):
            return None
        order: list[int] = []
        for item in data:
            try:
                idx = int(item)
            except (TypeError, ValueError):
                continue
            if 0 <= idx < n_candidates and idx not in order:
                order.append(idx)
        return order or None

    def rerank(
        self,
        question: str,
        candidates: Sequence[dict],
        *,
        top_k: int | None = None,
    ) -> tuple[list[dict], dict]:
        """返回 ``(重排后的证据列表, meta)``；失败时列表为原顺序前 top_k。"""
        k = max(1, int(top_k or self.top_k))
        cands = list(candidates or [])
        meta: dict[str, Any] = {
            "status": "off",
            "enabled": self.enabled,
            "mode": self.mode,
            "model": self.provider.model or None,
            "candidate_k": len(cands),
            "top_k": k,
            "calls": 0,
            "prompt_tokens": 0,
            "completion_tokens": 0,
            "parsed": 0,
            "fallback": False,
        }
        if not cands:
            meta["status"] = "empty_candidates"
            return [], meta
        if not self.enabled:
            meta["status"] = "off"
            return cands[:k], meta
        if not self.provider.available():
            self.fallback_count += 1
            meta.update({"status": f"unavailable: {self.provider.describe_unavailable()}", "fallback": True})
            return cands[:k], meta

        system = (
            "你是课堂视频问答的检索结果重排器。给定【问题】和带编号的【候选证据】，"
            "请按“能否直接支撑回答该问题”的相关性从高到低排序；"
            f"只输出最相关的最多 {k} 条编号组成的 JSON 数组（例如 [3,0,7]），"
            "不要输出解释或任何其他文字。"
        )
        user = "【问题】" + question + "\n【候选证据】\n" + "\n".join(self._candidate_lines(cands))
        messages = [
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ]
        self.calls += 1
        meta["calls"] = 1
        try:
            resp = self.provider.chat(messages, temperature=0.0, max_tokens=64)
        except Exception as exc:
            self.failures += 1
            self.fallback_count += 1
            self.last_error = f"{type(exc).__name__}: {exc}"
            meta.update({"status": f"error: {type(exc).__name__}", "fallback": True})
            return cands[:k], meta

        text = str(resp.get("text") or "")
        prompt_tokens = int(resp.get("prompt_tokens") or 0)
        completion_tokens = int(resp.get("completion_tokens") or 0)
        self.prompt_tokens += prompt_tokens
        self.completion_tokens += completion_tokens
        meta.update(
            {
                "prompt_tokens": prompt_tokens,
                "completion_tokens": completion_tokens,
                "response": text[:200],
            }
        )

        order = self._parse_order(text, len(cands))
        if order is None:
            self.parse_failures += 1
            self.fallback_count += 1
            meta.update({"status": "parse_failed", "fallback": True})
            return cands[:k], meta

        picked: list[int] = []
        seen: set[int] = set()
        for idx in order:
            if idx in seen:
                continue
            seen.add(idx)
            picked.append(idx)
            if len(picked) >= k:
                break
        for idx in range(len(cands)):
            if len(picked) >= k:
                break
            if idx in seen:
                continue
            seen.add(idx)
            picked.append(idx)
        reranked = [cands[i] for i in picked]
        changed = any(picked[i] != i for i in range(len(picked)))
        if changed:
            self.reordered_count += 1
        meta.update(
            {
                "status": "ok" if len(order) >= k else "ok_padded",
                "model_order": order[:k],
                "parsed": len(order),
                "reordered": changed,
            }
        )
        return reranked, meta


# ---------------------------------------------------------------------------
# DashScope 原生 text-rerank（快重排，带逐候选磁盘缓存）
# ---------------------------------------------------------------------------
class APIReranker:
    """DashScope 原生 text-rerank 客户端（qwen3-vl-rerank）+ 逐候选磁盘缓存。

    接口（原生 path，与 chat 的 /compatible-mode/v1 不同）：:

        POST {scheme}://{host}/api/v1/services/rerank/text-rerank/text-rerank
        body {"model": "qwen3-vl-rerank",
              "input": {"query": q, "documents": [str, ...]},
              "parameters": {"return_documents": False}}
        响应 output.results = [{"index": int, "relevance_score": float}, ...]

    按 ``relevance_score`` 降序取前 top_k；候选数默认 20。

    缓存：``eval/cache/rerank/<sha256(model|query|doc)>.json``，每个候选一条分数，
    命中不调 API（同一问题重跑/重复进程可复用）。失败（不可用/网络/格式）→ 原顺序
    降级，状态写入 ``meta.rerank.status``（ok|ok_partial|off|unavailable|error），
    并统计 calls / cache_hits / input_tokens / latency。
    """

    def __init__(
        self,
        *,
        base_url: str | None = None,
        api_key: str | None = None,
        model: str | None = None,
        cache_dir: str | Path | None = None,
        candidate_k: int | None = None,
        top_k: int = 8,
        timeout: float | None = None,
    ) -> None:
        self.base_url = (base_url or os.environ.get("ZHIXUE_EVAL_BASE_URL") or "").rstrip("/")
        self.api_key = api_key or os.environ.get("ZHIXUE_EVAL_API_KEY") or ""
        self.model = model or os.environ.get("ZHIXUE_RERANK_MODEL") or "qwen3-vl-rerank"
        cache_env = cache_dir or os.environ.get("ZHIXUE_RERANK_CACHE_DIR") or _DEFAULT_RERANK_CACHE_DIR
        self.cache_dir = Path(cache_env)
        mode = (os.environ.get("ZHIXUE_RERANK") or "").strip().lower()
        self.mode = mode or "api"
        self.enabled = self.mode != "off"
        self.candidate_k = max(
            1, int(os.environ.get("ZHIXUE_RERANK_CANDIDATES") or candidate_k or 20)
        )
        self.top_k = max(1, int(os.environ.get("ZHIXUE_RERANK_TOPN") or top_k or 8))
        try:
            self.timeout = float(timeout or os.environ.get("ZHIXUE_RERANK_TIMEOUT") or 30)
        except (TypeError, ValueError):
            self.timeout = 30.0
        self.endpoint_url = self._endpoint(self.base_url)
        # 进程内累计统计
        self.calls = 0
        self.cache_hits = 0
        self.cache_misses = 0
        self.failures = 0
        self.fallback_count = 0
        self.input_tokens = 0
        self.total_tokens = 0
        self.latency_ms_total = 0.0
        self.last_latency_ms = 0.0
        self.last_error: str | None = None

    @staticmethod
    def _endpoint(base_url: str) -> str:
        if not base_url:
            return ""
        parts = urlsplit(base_url)
        if not parts.scheme or not parts.netloc:
            return ""
        return f"{parts.scheme}://{parts.netloc}/api/v1/services/rerank/text-rerank/text-rerank"

    def available(self) -> bool:
        return bool(self.enabled and self.endpoint_url and self.api_key and self.model)

    def describe_unavailable(self) -> str:
        missing = [
            name
            for name, val in (
                ("ZHIXUE_EVAL_BASE_URL", self.endpoint_url),
                ("ZHIXUE_EVAL_API_KEY", self.api_key),
                ("ZHIXUE_RERANK_MODEL", self.model),
            )
            if not val
        ]
        return f"未配置 {', '.join(missing) if missing else 'rerank provider'}"

    def stats(self) -> dict:
        avg = self.latency_ms_total / self.calls if self.calls else 0.0
        return {
            "mode": self.mode,
            "enabled": self.enabled,
            "model": self.model or None,
            "endpoint": self.endpoint_url or None,
            "cache_dir": str(self.cache_dir),
            "calls": self.calls,
            "cache_hits": self.cache_hits,
            "cache_misses": self.cache_misses,
            "failures": self.failures,
            "fallback_count": self.fallback_count,
            "input_tokens": self.input_tokens,
            "total_tokens": self.total_tokens,
            "latency_ms_total": round(self.latency_ms_total, 1),
            "avg_latency_ms": round(avg, 1),
            "last_error": self.last_error,
        }

    # -- 磁盘缓存 -----------------------------------------------------
    def _cache_path(self, query: str, doc: str) -> Path:
        key = hashlib.sha256(f"{self.model}\x1f{query}\x1f{doc}".encode("utf-8")).hexdigest()
        return self.cache_dir / f"{key}.json"

    def _read_cache(self, query: str, doc: str) -> float | None:
        path = self._cache_path(query, doc)
        if not path.exists():
            return None
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            return None
        if not isinstance(data, dict) or data.get("model") != self.model:
            return None
        try:
            return float(data.get("score"))
        except (TypeError, ValueError):
            return None

    def _write_cache(self, query: str, doc: str, score: float) -> None:
        try:
            self.cache_dir.mkdir(parents=True, exist_ok=True)
            payload = {
                "model": self.model,
                "score": round(float(score), 6),
                "query": query[:120],
                "doc": doc[:160],
            }
            self._cache_path(query, doc).write_text(
                json.dumps(payload, ensure_ascii=False), encoding="utf-8"
            )
        except Exception as exc:  # 缓存写失败不影响本次重排
            self.last_error = f"cache_write: {type(exc).__name__}: {exc}"

    # -- 重排 ---------------------------------------------------------
    def _call_api(self, query: str, documents: Sequence[str]) -> tuple[list[dict], int] | None:
        """调用原生 rerank；成功返回 ``(results, input_tokens)``（tokens 为本次调用量）。"""
        payload = {
            "model": self.model,
            "input": {"query": query, "documents": [str(d) for d in documents]},
            "parameters": {"return_documents": False},
        }
        headers = {"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"}
        last_exc: Exception | None = None
        for attempt in range(2):
            try:
                self.calls += 1
                started = time.perf_counter()
                resp = httpx.post(self.endpoint_url, json=payload, headers=headers, timeout=self.timeout)
                self.last_latency_ms = (time.perf_counter() - started) * 1000.0
                self.latency_ms_total += self.last_latency_ms
                resp.raise_for_status()
                data = resp.json()
                usage = data.get("usage") or {}
                tokens = int(usage.get("input_tokens") or usage.get("total_tokens") or 0)
                self.input_tokens += tokens
                self.total_tokens += int(usage.get("total_tokens") or tokens)
                results = (data.get("output") or {}).get("results")
                if not isinstance(results, list) or not results:
                    raise ValueError("rerank 响应缺少 output.results")
                return results, tokens
            except Exception as exc:
                last_exc = exc
                self.failures += 1
                if attempt == 0:
                    time.sleep(0.4)
        self.last_error = f"{type(last_exc).__name__}: {last_exc}"
        return None

    def rerank(
        self,
        question: str,
        candidates: Sequence[dict],
        *,
        top_k: int | None = None,
    ) -> tuple[list[dict], dict]:
        """返回 ``(重排后的证据列表, meta)``；失败时列表为原顺序前 top_k。"""
        k = max(1, int(top_k or self.top_k))
        cands = list(candidates or [])
        meta: dict[str, Any] = {
            "status": "off",
            "enabled": self.enabled,
            "mode": self.mode,
            "model": self.model or None,
            "candidate_k": len(cands),
            "top_k": k,
            "calls": 0,
            "cache_hits": 0,
            "cache_misses": 0,
            "prompt_tokens": 0,
            "completion_tokens": 0,
            "input_tokens": 0,
            "latency_ms": 0.0,
            "fallback": False,
        }
        if not cands:
            meta["status"] = "empty_candidates"
            return [], meta
        if not self.enabled:
            meta["status"] = "off"
            return cands[:k], meta
        if not self.available():
            self.fallback_count += 1
            meta.update({"status": f"unavailable: {self.describe_unavailable()}", "fallback": True})
            return cands[:k], meta

        docs = [str(c.get("text") or "").strip() for c in cands]
        scores: list[float | None] = [None] * len(cands)
        missing: list[int] = []
        for i, doc in enumerate(docs):
            cached = self._read_cache(question, doc)
            if cached is None:
                missing.append(i)
            else:
                scores[i] = cached
                self.cache_hits += 1
        meta["cache_hits"] = len(cands) - len(missing)
        meta["cache_misses"] = len(missing)
        self.cache_misses += len(missing)

        if missing:
            api_out = self._call_api(question, [docs[i] for i in missing])
            if api_out is None:
                self.fallback_count += 1
                meta.update(
                    {
                        "status": f"error: {type(self.last_error).__name__ if self.last_error else 'unknown'}",
                        "calls": 1,
                        "latency_ms": round(self.last_latency_ms, 1),
                        "error": self.last_error,
                        "fallback": True,
                    }
                )
                return cands[:k], meta
            results, call_tokens = api_out
            for row in results:
                try:
                    sub_idx = int(row.get("index", -1))
                    score = float(row.get("relevance_score"))
                except (TypeError, ValueError):
                    continue
                if not (0 <= sub_idx < len(missing)):
                    continue
                doc_idx = missing[sub_idx]
                scores[doc_idx] = score
                self._write_cache(question, docs[doc_idx], score)
            meta.update(
                {
                    "calls": 1,
                    "latency_ms": round(self.last_latency_ms, 1),
                    "input_tokens": call_tokens,
                    "total_tokens": call_tokens,
                    "prompt_tokens": call_tokens,
                    "completion_tokens": 0,
                }
            )

        if all(score is None for score in scores):
            self.fallback_count += 1
            meta.update({"status": "error: no_scores", "fallback": True})
            return cands[:k], meta

        order = sorted(
            range(len(cands)),
            key=lambda i: (-(scores[i] if scores[i] is not None else float("-inf")), i),
        )
        reranked = [cands[i] for i in order[:k]]
        changed = any(order[i] != i for i in range(len(reranked)))
        meta.update(
            {
                "status": "ok" if missing else "ok_cached",
                "order": order[:k],
                "scores": [None if scores[i] is None else round(float(scores[i]), 4) for i in order[:k]],
                "reordered": changed,
            }
        )
        return reranked, meta


