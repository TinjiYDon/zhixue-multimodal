"""真视觉基线 B1V/B3V：均匀关键帧抽取 + 多模态 OpenAI 兼容调用。

设计（对应 task-20）：
- ``extract_frames``：ffmpeg 均匀抽 N 帧（默认 7），宽 640、JPEG q=3，
  文件名 ``frame_01.jpg``…，带时间戳映射；幂等（已有且源视频未变则跳过）。
- ``B1Vision``（key=b1v，问题 + 7 帧图像 + 全转写文本）
  ``B3Vision``（key=b3v，问题 + 7 帧图像，无转写）
  两者输出 dict 与 ``systems`` 现有系统兼容（answer/evidence/abstained/
  confidence/tokens/latency/meta），并额外提供 ``cited_evidence`` 别名。
- 图片以 base64 data URI 通过 ``providers.OpenAICompatibleProvider.chat(images=...)``
  放入 OpenAI 多模态 ``image_url``；纯文本旧调用完全兼容。
- 本模块不修改 systems.py；注册（SYSTEM_NAMES/build_systems）由 Lead 完成。

CLI：
    python eval/ceqa/vision.py frames [--force]        # 预抽 7 个 clip 的帧
    python eval/ceqa/vision.py info                    # 查看帧缓存状态
    python eval/ceqa/vision.py smoke --dataset data/ceqa/ceqa_pilot60_v06.jsonl \
        --limit 5 --out eval/results/vision_smoke       # 冒烟（需要 API env）
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Sequence

# 不向 backend/ 写 .pyc（任务要求不改 backend；只 import）
sys.dont_write_bytecode = True

REPO_ROOT = Path(__file__).resolve().parents[2]
for _p in (str(REPO_ROOT), str(REPO_ROOT / "backend")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from eval.ceqa import dataset, metrics, providers, report, systems  # noqa: E402
from eval.ceqa.systems import (  # noqa: E402
    AssetResolver,
    CeqaSystem,
    ClipAssets,
    SkipSystem,
    _ABSTAIN_PATTERN,
    _format_segments,
    _jsonable,
)

# ---------------------------------------------------------------------------
# 常量与视频路径
# ---------------------------------------------------------------------------
FRAME_COUNT = 7
FRAME_WIDTH = 640
FRAME_QUALITY = 3  # ffmpeg -q:v（2-5 较清晰；3 兼顾体积）
FRAME_CACHE_DIR = REPO_ROOT / "eval" / "cache" / "frames"

WORKSPACE = Path(
    os.environ.get("CEQA_WORKSPACE")
    or (Path.home() / "Documents" / "deepseek-harness" / "default-workspace")
)
VIDEO_DIR = Path(os.environ.get("CEQA_VIDEO_DIR") or (WORKSPACE / "guochuang" / "exec" / "ceqa_src"))

VIDEO_PATHS: dict[str, Path] = {
    "mooc_short": REPO_ROOT / "backend" / "tests" / "fixtures" / "realtime" / "mooc_short.mp4",
    "mooc_clip": REPO_ROOT / "backend" / "tests" / "fixtures" / "realtime" / "mooc_clip.mp4",
    "fudan_p1": VIDEO_DIR / "lec_p1_5min.mp4",
    "fudan_p6": VIDEO_DIR / "lec_p6_5min.mp4",
    "fudan_p7": VIDEO_DIR / "lec_p7_5min.mp4",
    "fudan_p8": VIDEO_DIR / "lec_p8_5min.mp4",
    "fudan_p10": VIDEO_DIR / "lec_p10_5min.mp4",
}

_FFMPEG_FALLBACK = (
    r"C:\Users\lenovo\AppData\Local\Microsoft\WinGet\Packages"
    r"\Gyan.FFmpeg_Microsoft.Winget.Source_8wekyb3d8bbwe"
    r"\ffmpeg-8.1.1-full_build\bin\ffmpeg.exe"
)
_FFPROBE_FALLBACK = str(Path(_FFMPEG_FALLBACK).with_name("ffprobe.exe"))


def _find_tool(name: str, fallback: str = "") -> str:
    found = shutil.which(name)
    if found:
        return found
    if fallback and Path(fallback).exists():
        return fallback
    raise RuntimeError(f"找不到 {name}（请安装 ffmpeg 或设置 PATH）")


def load_api_env(
    path: str | Path | None = None,
    *,
    override_base_url: str | None = None,
    override: bool = False,
) -> dict:
    """从 ``api_env.ps1`` 读取 ``$env:NAME = "value"`` 并写入 os.environ。

    - 不依赖 PowerShell dot-source（PS5.1 在函数作用域会吞变量，且跨进程不持久）；
    - 默认不覆盖已存在的环境变量（显式 env 优先），``override=True`` 时覆盖；
    - 返回值只含“是否设置/变量名”，绝不返回 key 明文。
    """
    env_path = Path(path) if path else (WORKSPACE / "guochuang" / "exec" / "api_env.ps1")
    loaded: list[str] = []
    if env_path.exists():
        import re

        pattern = re.compile(r'^\s*\$env:([A-Za-z_][A-Za-z0-9_]*)\s*=\s*"(.*)"\s*$')
        with env_path.open("r", encoding="utf-8-sig") as f:
            for line in f:
                match = pattern.match(line)
                if not match:
                    continue
                name, value = match.group(1), match.group(2)
                if override or name not in os.environ:
                    os.environ[name] = value
                    loaded.append(name)
    if override_base_url:
        os.environ["ZHIXUE_EVAL_BASE_URL"] = override_base_url
        loaded.append("ZHIXUE_EVAL_BASE_URL")
    return {
        "env_file": str(env_path),
        "env_file_exists": env_path.exists(),
        "set_vars": sorted(set(loaded)),
        "api_key_set": bool(os.environ.get("ZHIXUE_EVAL_API_KEY")),
        "base_url_set": bool(os.environ.get("ZHIXUE_EVAL_BASE_URL")),
        "model": os.environ.get("ZHIXUE_EVAL_MODEL"),
    }


def ffmpeg_bin() -> str:
    return os.environ.get("FFMPEG_BIN") or _find_tool("ffmpeg", _FFMPEG_FALLBACK)


def ffprobe_bin() -> str:
    return os.environ.get("FFPROBE_BIN") or _find_tool("ffprobe", _FFPROBE_FALLBACK)


def _run(cmd: Sequence[str], *, timeout: float = 120.0) -> subprocess.CompletedProcess:
    return subprocess.run(
        list(cmd),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        timeout=timeout,
        check=False,
    )


def probe_duration(video_path: str | Path) -> float:
    """ffprobe 读取视频时长（秒）。"""
    video = Path(video_path)
    if not video.exists():
        raise FileNotFoundError(f"视频不存在: {video}")
    proc = _run(
        [
            ffprobe_bin(),
            "-v",
            "error",
            "-show_entries",
            "format=duration",
            "-of",
            "json",
            str(video),
        ],
        timeout=60,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"ffprobe 失败: {proc.stderr.decode('utf-8', 'replace')[:300]}")
    try:
        data = json.loads(proc.stdout.decode("utf-8", "replace"))
        duration = float(data["format"]["duration"])
    except (json.JSONDecodeError, KeyError, TypeError, ValueError) as exc:
        raise RuntimeError(f"ffprobe 输出无法解析: {proc.stdout[:200]!r}") from exc
    if duration <= 0:
        raise RuntimeError(f"视频时长非法: {duration}")
    return duration


# ---------------------------------------------------------------------------
# 抽帧
# ---------------------------------------------------------------------------
def _clip_out_dir(clip: str, cache_dir: str | Path | None = None) -> Path:
    base = Path(cache_dir) if cache_dir else FRAME_CACHE_DIR
    return base / clip


def _frame_paths(out_dir: Path, n: int, width: int) -> list[Path]:
    return [out_dir / f"frame_{i + 1:02d}.jpg" for i in range(n)]


def frame_meta_path(clip: str, cache_dir: str | Path | None = None) -> Path:
    return _clip_out_dir(clip, cache_dir) / "frames_meta.json"


def load_frames_meta(clip: str, cache_dir: str | Path | None = None) -> dict | None:
    path = frame_meta_path(clip, cache_dir)
    if not path.exists():
        return None
    try:
        with path.open("r", encoding="utf-8-sig") as f:
            return json.load(f)
    except Exception:
        return None


def _meta_is_valid(meta: dict | None, video: Path, n: int, width: int) -> bool:
    if not meta:
        return False
    if int(meta.get("n_frames") or 0) != n:
        return False
    if int(meta.get("width") or 0) != width:
        return False
    if meta.get("source_size") != video.stat().st_size:
        return False
    frames = meta.get("frames") or []
    if len(frames) != n:
        return False
    for frame in frames:
        p = Path(str(frame.get("path") or ""))
        if not p.exists() or p.stat().st_size <= 0:
            return False
    return True


def extract_frames(
    clip: str,
    video_path: str | Path,
    out_dir: str | Path | None = None,
    n: int = FRAME_COUNT,
    *,
    width: int = FRAME_WIDTH,
    quality: int = FRAME_QUALITY,
    force: bool = False,
) -> dict:
    """均匀抽 n 帧（midpoint 采样），返回 meta（含 path/t 映射）。

    - 输出 ``<out_dir>/frame_01.jpg``…，默认 ``eval/cache/frames/<clip>/``；
    - 幂等：meta 存在、帧文件齐全、源视频 size 未变且 ``force=False`` 时直接复用；
    - 时间戳 t_i = duration * (i + 0.5) / n（每帧代表时间段的中点）。
    """
    video = Path(video_path)
    if not video.exists():
        raise FileNotFoundError(f"视频不存在: {video}")
    if n <= 0:
        raise ValueError("n 必须为正整数")
    out = Path(out_dir) if out_dir else _clip_out_dir(clip)
    out.mkdir(parents=True, exist_ok=True)
    meta_file = out / "frames_meta.json"
    cached: dict | None = None
    if meta_file.exists():
        try:
            with meta_file.open("r", encoding="utf-8-sig") as f:
                cached = json.load(f)
        except Exception:
            cached = None
    if not force and _meta_is_valid(cached, video, n, width):
        return cached  # type: ignore[return-value]

    duration = probe_duration(video)
    frames: list[dict] = []
    errors: list[str] = []
    for i in range(n):
        t = duration * (i + 0.5) / n
        path = out / f"frame_{i + 1:02d}.jpg"
        if not force and path.exists() and path.stat().st_size > 0:
            # 帧文件已在，但 meta 缺失/失效：仍按当前位置重建 meta
            pass
        else:
            proc = _run(
                [
                    ffmpeg_bin(),
                    "-y",
                    "-v",
                    "error",
                    "-ss",
                    f"{t:.3f}",
                    "-i",
                    str(video),
                    "-frames:v",
                    "1",
                    "-vf",
                    f"scale={width}:-2",
                    "-q:v",
                    str(quality),
                    str(path),
                ],
                timeout=120,
            )
            if proc.returncode != 0 or not path.exists() or path.stat().st_size <= 0:
                stderr = proc.stderr.decode("utf-8", "replace")[:300]
                errors.append(f"frame_{i + 1:02d} @ {t:.2f}s: {stderr}")
        if path.exists() and path.stat().st_size > 0:
            frames.append(
                {
                    "index": i + 1,
                    "file": path.name,
                    "path": str(path.resolve()),
                    "t": round(t, 3),
                    "t_start": round(duration * i / n, 3),
                    "t_end": round(duration * (i + 1) / n, 3),
                    "bytes": path.stat().st_size,
                }
            )
    if errors and len(frames) < n:
        raise RuntimeError("抽帧失败: " + "; ".join(errors))

    meta = {
        "clip": clip,
        "video": str(video.resolve()),
        "source_size": video.stat().st_size,
        "source_mtime_ns": video.stat().st_mtime_ns,
        "duration_sec": round(duration, 3),
        "n_frames": len(frames),
        "width": width,
        "quality": quality,
        "extractor": "ffmpeg(uniform-midpoint)",
        "extracted_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "frames": frames,
    }
    with meta_file.open("w", encoding="utf-8", newline="\n") as f:
        json.dump(meta, f, ensure_ascii=False, indent=2)
    if errors:
        meta["warnings"] = errors
    return meta


def ensure_frames_for_clips(
    clips: Sequence[str],
    *,
    cache_dir: str | Path | None = None,
    force: bool = False,
) -> dict[str, dict]:
    """确保给定 clips 的帧已抽好；返回 clip→meta。缺视频/抽帧失败抛 SkipSystem。"""
    result: dict[str, dict] = {}
    errors: list[str] = []
    for clip in clips:
        video = VIDEO_PATHS.get(clip)
        if video is None or not Path(video).exists():
            errors.append(f"{clip}: 未配置视频或文件不存在")
            continue
        try:
            result[clip] = extract_frames(clip, video, cache_dir, force=force)
        except Exception as exc:  # noqa: BLE001 - 汇总后统一抛 SkipSystem
            errors.append(f"{clip}: {type(exc).__name__}: {exc}")
    if errors:
        raise SkipSystem("视觉帧准备失败: " + "; ".join(errors))
    return result


def write_global_frames_meta(cache_dir: str | Path | None = None) -> Path:
    """写全局 ``frames_meta.json``（clip → [{path,t}]），方便外部读取。"""
    base = Path(cache_dir) if cache_dir else FRAME_CACHE_DIR
    base.mkdir(parents=True, exist_ok=True)
    mapping: dict[str, list[dict]] = {}
    for clip in VIDEO_PATHS:
        meta = load_frames_meta(clip, base)
        if not meta:
            continue
        mapping[clip] = [
            {"index": fr.get("index"), "path": fr.get("path"), "t": fr.get("t"), "file": fr.get("file")}
            for fr in meta.get("frames") or []
        ]
    out_path = base / "frames_meta.json"
    payload = {
        "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "n_frames": FRAME_COUNT,
        "width": FRAME_WIDTH,
        "clips": mapping,
    }
    with out_path.open("w", encoding="utf-8", newline="\n") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
    return out_path


# ---------------------------------------------------------------------------
# 视觉基线
# ---------------------------------------------------------------------------
_DATA_URI_CACHE: dict[tuple[str, int, int], str] = {}
_IMAGE_BYTES_CACHE: dict[str, int] = {}


def frames_to_data_uris(meta: dict) -> tuple[list[str], int]:
    """读取帧文件 → data URI 列表 + 总字节数（进程内缓存）。"""
    uris: list[str] = []
    total_bytes = 0
    for frame in meta.get("frames") or []:
        path = Path(str(frame.get("path") or ""))
        if not path.exists():
            raise FileNotFoundError(f"帧文件缺失: {path}")
        stat = path.stat()
        key = (str(path), stat.st_size, stat.st_mtime_ns)
        uri = _DATA_URI_CACHE.get(key)
        if uri is None:
            uri = providers.encode_image_data_uri(path)
            _DATA_URI_CACHE[key] = uri
        uris.append(uri)
        total_bytes += stat.st_size
    _IMAGE_BYTES_CACHE[str(meta.get("clip"))] = total_bytes
    return uris, total_bytes


def frame_legend(meta: dict) -> str:
    frames = meta.get("frames") or []
    parts = [f"帧{fr.get('index')}≈{float(fr.get('t') or 0):.1f}s" for fr in frames]
    return "、".join(parts)


_SYSTEM_PROMPT = (
    "你是课堂视频问答助手。请结合给出的关键帧画面（以及可能提供的语音转写）回答问题。"
    "答案不超过40字；如果能定位，请写出时间区间（如 12-16s）和页码；"
    "若材料中没有讲授，请只回答“无法回答”。"
)


class _VisionBaseline(CeqaSystem):
    """B1V/B3V 公共实现：抽帧 → data URI → OpenAI 兼容多模态 chat → 解析引用。"""

    include_transcript = True
    prompt_mode = "b1v"

    def __init__(
        self,
        provider: providers.OpenAICompatibleProvider,
        *,
        n_frames: int = FRAME_COUNT,
        frame_cache_dir: str | Path | None = None,
        max_context_chars: int = 6000,
        max_tokens: int = 256,
        temperature: float = 0.0,
    ) -> None:
        self.provider = provider
        self.n_frames = int(n_frames)
        self.frame_cache_dir = Path(frame_cache_dir) if frame_cache_dir else None
        self.max_context_chars = max_context_chars
        self.max_tokens = max_tokens
        self.temperature = temperature
        self._frames_by_clip: dict[str, dict] = {}

    # -- 生命周期 -----------------------------------------------------
    def ensure_ready(self, *, clips, assets_by_clip) -> None:
        if not self.provider.available():
            raise SkipSystem(self.provider.describe_unavailable())
        self._frames_by_clip = ensure_frames_for_clips(list(clips), cache_dir=self.frame_cache_dir)

    def _frames(self, clip: str) -> dict:
        meta = self._frames_by_clip.get(clip)
        if meta is None:
            meta = load_frames_meta(clip, self.frame_cache_dir)
        if meta is None:
            video = VIDEO_PATHS.get(clip)
            if video is None or not Path(video).exists():
                raise SkipSystem(f"clip={clip} 无可抽帧视频")
            meta = extract_frames(clip, video, self.frame_cache_dir)
            self._frames_by_clip[clip] = meta
        return meta

    # -- prompt --------------------------------------------------------
    def _messages(self, item: Any, assets: ClipAssets, meta: dict) -> list[dict[str, Any]]:
        parts: list[str] = []
        if self.include_transcript:
            transcript = _format_segments(assets.segments or [], max_chars=self.max_context_chars)
            parts.append(f"【语音转写】\n{transcript or '（无转写）'}")
        parts.append(
            "【关键帧】以下 " + str(len(meta.get("frames") or [])) + " 帧图像按时间顺序排列，"
            "对应时间戳依次为：" + frame_legend(meta) + "。请结合画面内容作答。"
        )
        parts.append(f"【问题】{item.question}")
        return [
            {"role": "system", "content": _SYSTEM_PROMPT},
            {"role": "user", "content": "\n\n".join(parts)},
        ]

    # -- 单题 ----------------------------------------------------------
    def run(self, item: Any, assets: ClipAssets) -> dict:
        started = time.perf_counter()
        try:
            meta = self._frames(item.clip)
            uris, image_bytes = frames_to_data_uris(meta)
            messages = self._messages(item, assets, meta)
            resp = self.provider.chat(
                messages,
                temperature=self.temperature,
                max_tokens=self.max_tokens,
                images=uris,
            )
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
                intervals = [
                    {"t_start": 0.0, "t_end": 0.0, "page": p, "text": text[:120]} for p in pages
                ]
            prompt_tokens = int(resp.get("prompt_tokens") or 0)
            completion_tokens = int(resp.get("completion_tokens") or 0)
            cost_cny = float(resp.get("cost_cny") or 0.0)
            return {
                "answer": text,
                "evidence": intervals,
                "cited_evidence": intervals,
                "abstained": abstained,
                "confidence": None,
                "confidence_source": "not_calibrated",
                "latency_ms": round(latency_ms, 3),
                "tokens": {"prompt": prompt_tokens, "completion": completion_tokens},
                "meta": {
                    "system": self.name,
                    "prompt_mode": self.prompt_mode,
                    "model": resp.get("model"),
                    "n_frames": len(uris),
                    "frame_timestamps": [fr.get("t") for fr in meta.get("frames") or []],
                    "image_bytes": image_bytes,
                    "image_data_uri_count": len(uris),
                    "cost_cny": round(cost_cny, 6),
                    "price_per_1k_cny": self.provider.price_per_1k_cny,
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
                "cited_evidence": [],
                "abstained": False,
                "confidence": None,
                "confidence_source": "error",
                "latency_ms": round(latency_ms, 3),
                "tokens": {"prompt": 0, "completion": 0},
                "meta": {"system": self.name, "prompt_mode": self.prompt_mode},
                "error": f"{type(exc).__name__}: {exc}",
            }


class B1Vision(_VisionBaseline):
    """B1V：问题 + 7 帧图像 + 全转写文本（真视觉基线）。"""

    key = "b1v"
    name = "B1_vision_mllm"
    include_transcript = True
    prompt_mode = "b1v"


class B3Vision(_VisionBaseline):
    """B3V：问题 + 7 帧图像（无转写、无 OCR 文本）。"""

    key = "b3v"
    name = "B3_vision_only"
    include_transcript = False
    prompt_mode = "b3v"


# ---------------------------------------------------------------------------
# 冒烟 CLI：跑 pilot60_v06 前 N 条，产出 results.jsonl + summary.md
# ---------------------------------------------------------------------------
def _git_info(repo_root: Path) -> dict:
    info: dict[str, Any] = {"commit": None, "dirty": None}
    try:
        commit = subprocess.run(
            ["git", "-C", str(repo_root), "rev-parse", "HEAD"],
            capture_output=True,
            text=True,
            timeout=10,
        )
        if commit.returncode == 0:
            info["commit"] = commit.stdout.strip()
        status = subprocess.run(
            ["git", "-C", str(repo_root), "status", "--porcelain"],
            capture_output=True,
            text=True,
            timeout=10,
        )
        if status.returncode == 0:
            info["dirty"] = len([ln for ln in status.stdout.splitlines() if ln.strip()])
    except Exception:
        pass
    return info


def _cost_for(tokens: dict, price_per_1k: float) -> dict:
    """记录用 tokens 字典：同时保留 prompt/completion（summary 汇总用）与成本字段。"""
    base = metrics.cost_placeholder(
        int(tokens.get("prompt", 0)),
        int(tokens.get("completion", 0)),
        price_per_1k_cny=price_per_1k,
    )
    return {
        **base,
        "prompt": int(tokens.get("prompt", 0)),
        "completion": int(tokens.get("completion", 0)),
    }


def _score_record(record: dict, judge: Any) -> dict:
    if record.get("error"):
        record.update(
            {
                "answer_match": None,
                "char_f1": None,
                "best_tiou": None,
                "tiou_hit03": None,
                "page_acc1": None,
                "ecr": None,
                "citp": None,
                "correct": None,
            }
        )
        return record
    am = judge.match(record.get("pred_answer"), record.get("gold_answer"))
    record.update(metrics.score_item(record, answer_match_value=am))
    return record


def _smoke_section(records: list[dict], run_meta: dict, *, limit: int, target_n: int) -> str:
    """生成“视觉冒烟与成本估算”附录（追加到自动 summary 后）。"""
    price = float((run_meta.get("config") or {}).get("price_per_1k_cny") or 0.0)
    lines: list[str] = []
    add = lines.append
    add("## 11. 视觉冒烟与 39 题成本估算（B1V/B3V）")
    add("")
    add(f"- 冒烟数据：`{run_meta['dataset']['path']}` 前 {limit} 题；模型 `{run_meta['config'].get('model')}`；7 帧/题（宽 640，JPEG q=3）。")
    add(f"- 单价：¥{price}/1k tokens（`ZHIXUE_EVAL_PRICE_PER_1K_CNY`）；成本 =（prompt+completion）tokens × 单价。")
    add("")
    add("| 系统 | calls | errors | 平均 prompt tok | 平均 completion tok | 平均 tokens/题 | 平均成本/题(元) | P50(ms) | P95(ms) | max(ms) |")
    add("| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |")
    grouped = report.group_by_system(records, run_meta.get("systems_run") or [])
    projection: list[tuple[str, int, float, float | None]] = []
    for key, recs in grouped.items():
        scored = [r for r in recs if not r.get("error")]
        errors = len(recs) - len(scored)
        prompt = [float((r.get("tokens") or {}).get("prompt", 0)) for r in scored]
        completion = [float((r.get("tokens") or {}).get("completion", 0)) for r in scored]
        total_tokens = [p + c for p, c in zip(prompt, completion)]
        costs = [float((r.get("tokens") or {}).get("cost_cny", 0.0) or 0.0) for r in scored]
        lat = metrics.latency_summary([float(r.get("latency_ms") or 0.0) for r in scored])
        n = len(scored) or 1
        avg_prompt = sum(prompt) / n
        avg_completion = sum(completion) / n
        avg_total = sum(total_tokens) / n
        avg_cost = sum(costs) / n if scored else 0.0
        name = scored[0].get("system_name") if scored else key
        add(
            f"| {name} | {len(scored)} | {errors} | {avg_prompt:.0f} | {avg_completion:.0f} | "
            f"{avg_total:.0f} | {avg_cost:.5f} | {_num(lat['p50_ms'])} | {_num(lat['p95_ms'])} | "
            f"{_num(max([float(r.get('latency_ms') or 0.0) for r in scored]) if scored else None)} |"
        )
        projection.append((name, target_n, avg_cost, lat["p95_ms"]))
    add("")
    add(f"### {target_n} 题（test split）预计")
    add("")
    add("| 系统 | 题数 | 预计成本(元) | 预计 P95(ms) | 说明 |")
    add("| --- | ---: | ---: | ---: | --- |")
    total_cost = 0.0
    for name, n, avg_cost, p95 in projection:
        projected = avg_cost * n
        total_cost += projected
        add(f"| {name} | {n} | {projected:.4f} | {_num(p95)} | P95 取冒烟样本最大值（样本少，仅量级参考） |")
    add(f"| **合计（两系统）** | {target_n * max(1, len(projection))} | **{total_cost:.4f}** | — | 按冒烟均值线性外推 |")
    add("")
    add("### 单题记录（冒烟实际调用）")
    add("")
    add("| 系统 | item | task | prompt tok | completion tok | cost(元) | latency(ms) | abstained |")
    add("| --- | --- | --- | ---: | ---: | ---: | ---: | --- |")
    for record in records:
        tokens = record.get("tokens") or {}
        add(
            f"| {record.get('system_name') or record.get('system')} | {record.get('item_id')} | {record.get('task_type')} | "
            f"{int(tokens.get('prompt', 0))} | {int(tokens.get('completion', 0))} | "
            f"{float(tokens.get('cost_cny', 0.0) or 0.0):.6f} | {float(record.get('latency_ms') or 0.0):.1f} | "
            f"{record.get('abstained')} |"
        )
    add("")
    add("> 说明：冒烟样本来自 mooc_short（dev），39 题为 test（mooc_clip + fudan_*），转写长度与画面复杂度不同，成本/P95 仅为量级估算；正式值以 Lead 注册后全量运行结果为准。")
    add("")
    return "\n".join(lines)


def _num(value: float | None, digits: int = 2) -> str:
    return "—" if value is None else f"{value:.{digits}f}"


def _patch_vision_summary(summary: str, *, n_items: int, target_n: int, model: str) -> str:
    """把通用 report 模板的 §0 口径替换为视觉冒烟的真实口径。"""
    note = (
        f"> ⚠️ 本文件是 **B1V/B3V 真视觉冒烟**（前 {n_items} 题，均为 dev/mooc_short）；"
        f"通用模板 §9 的限制条款以 §11 的说明为准。\n"
    )
    summary = summary.replace(
        "# CEQA 评测 summary（自动生成，勿手改）\n",
        "# CEQA 评测 summary（自动生成，勿手改）\n\n" + note,
        1,
    )
    new_section_0 = "\n".join(
        [
            "## 0. 本轮结果口径（必读）",
            "",
            "- **含 MLLM 视觉基线**：`b1v`/`b3v` 使用 `" + model + "` 真视觉输入（每题 7 帧，宽 640 JPEG，image_url data URI）。",
            "- **含 LLM 生成**：答案由多模态模型生成；B4/B5 的离线抽取式模板不在本冒烟中。",
            "- **判分**：规则判分 `rule:v1(norm_match|char_f1>=0.6)`，未启用 LLM judge；同义改写/数字格式差异可能误判。",
            "- **成本为真实 API usage**：按 `ZHIXUE_EVAL_PRICE_PER_1K_CNY` 单价累计，见 §11；不是占位 0。",
            f"- **冒烟范围**：前 {n_items} 题（dev/mooc_short），仅用于验证 API/图片消费/成本量级；正式 {target_n} 题为 test（mooc_clip + fudan_*），待 Lead 注册后全量运行。",
            "- AnsAcc 按“可答题”统计（UQ 不计入）；可答题拒答判错；TQ 判对 = 答案匹配 **或** 引用时间 tIoU@0.3。",
            "",
        ]
    )
    import re

    summary = re.sub(
        r"## 0\. 本轮结果口径（必读）.*?(?=## 1\.)",
        new_section_0 + "\n",
        summary,
        count=1,
        flags=re.S,
    )
    return summary


def run_smoke(args: argparse.Namespace) -> int:
    dataset_path = Path(args.dataset)
    if not dataset_path.is_absolute():
        dataset_path = (Path.cwd() / dataset_path).resolve()
    items, warnings = dataset.load_items(dataset_path)
    if args.limit is not None:
        items = items[: args.limit]
    if not items:
        print("[fatal] 冒烟题目为空", file=sys.stderr)
        return 1
    out_dir = Path(args.out)
    if not out_dir.is_absolute():
        out_dir = (Path.cwd() / out_dir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    systems_requested = [s.strip().lower() for s in str(args.systems).split(",") if s.strip()]
    env_info = load_api_env(getattr(args, "env_file", None), override_base_url=getattr(args, "base_url", None))
    print(f"[smoke] env_file={env_info['env_file']} exists={env_info['env_file_exists']} "
          f"key_set={env_info['api_key_set']} model={env_info['model']}", flush=True)
    resolver = AssetResolver(REPO_ROOT)
    clips = dataset.clip_list(items)
    assets_by_clip = resolver.audit(clips)
    print(
        f"[smoke] dataset={dataset_path} n={len(items)} clips={clips} systems={systems_requested}",
        flush=True,
    )

    provider = providers.OpenAICompatibleProvider()
    if not provider.available():
        print(f"[fatal] {provider.describe_unavailable()}", file=sys.stderr)
        return 1
    judge = providers.build_judge(provider, mode="rule")
    print(
        f"[smoke] model={provider.model} base_url={provider.base_url} price={provider.price_per_1k_cny}/1k "
        f"(key 已加载，未打印)",
        flush=True,
    )

    available: dict[str, CeqaSystem] = {}
    skips: dict[str, dict] = {}
    for key in systems_requested:
        if key == "b1v":
            system: CeqaSystem = B1Vision(provider)
        elif key == "b3v":
            system = B3Vision(provider)
        else:
            print(f"[warn] 未知冒烟系统: {key}", file=sys.stderr)
            continue
        try:
            system.ensure_ready(clips=clips, assets_by_clip=assets_by_clip)
            available[key] = system
        except SkipSystem as exc:
            skips[key] = {"name": system.name, "reason": str(exc.reason), "status": "skipped"}
            print(f"[skip] {key}: {exc.reason}", flush=True)
    if not available:
        print("[fatal] 所有冒烟系统不可运行", file=sys.stderr)
        return 1

    results: list[dict] = []
    run_id = f"vision-smoke-{datetime.now().strftime('%Y%m%d-%H%M%S')}"
    for key, system in available.items():
        print(f"[run] {key} ({system.name}) ...", flush=True)
        for idx, item in enumerate(items, start=1):
            assets = resolver.resolve(item)
            try:
                out = system.run(item, assets)
            except SkipSystem as exc:
                out = {
                    "answer": "",
                    "evidence": [],
                    "abstained": False,
                    "confidence": None,
                    "confidence_source": "skipped",
                    "latency_ms": 0.0,
                    "tokens": {"prompt": 0, "completion": 0},
                    "meta": {},
                    "error": f"SkipItem: {exc.reason}",
                }
            except Exception as exc:  # noqa: BLE001
                out = {
                    "answer": "",
                    "evidence": [],
                    "abstained": False,
                    "confidence": None,
                    "confidence_source": "error",
                    "latency_ms": 0.0,
                    "tokens": {"prompt": 0, "completion": 0},
                    "meta": {},
                    "error": f"{type(exc).__name__}: {exc}",
                }
            tokens = _cost_for(out.get("tokens") or {}, provider.price_per_1k_cny)
            record = {
                "run_id": run_id,
                "system": key,
                "system_name": system.name,
                "item_id": item.id,
                "clip": item.clip,
                "task_type": item.task_type,
                "split": item.split,
                "difficulty": item.raw.get("difficulty"),
                "answerable": item.answerable,
                "verified": item.raw.get("verified"),
                "course_title": item.raw.get("course_title"),
                "question": item.question,
                "gold_answer": item.answer,
                "gold_evidence": _jsonable(item.evidence),
                "pred_answer": out.get("answer") or "",
                "pred_evidence": _jsonable(out.get("evidence") or []),
                "abstained": bool(out.get("abstained")),
                "confidence": out.get("confidence"),
                "confidence_source": out.get("confidence_source"),
                "latency_ms": out.get("latency_ms"),
                "tokens": tokens,
                "meta": _jsonable(out.get("meta") or {}),
                "error": out.get("error"),
            }
            _score_record(record, judge)
            results.append(record)
            status = "ERR" if record.get("error") else ("ABS" if record.get("abstained") else ("OK" if record.get("correct") else "WRONG"))
            print(
                f"  [{idx:>2}/{len(items)}] {item.id} {item.task_type} {status} "
                f"{float(record.get('latency_ms') or 0):8.1f}ms tok={record['tokens']['prompt']}+{record['tokens']['completion']} "
                f"img={record['meta'].get('image_data_uri_count')} cost={record['tokens']['cost_cny']:.5f}",
                flush=True,
            )

    results_path = out_dir / "results.jsonl"
    with results_path.open("w", encoding="utf-8", newline="\n") as f:
        for record in results:
            f.write(json.dumps(record, ensure_ascii=False, default=str) + "\n")

    run_meta: dict[str, Any] = {
        "created_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "run_id": run_id,
        "seed": args.seed,
        "dataset": {
            "path": str(dataset_path),
            "sha256": dataset.file_sha256(dataset_path),
            "n_items": len(items),
            "distribution": dataset.distribution(items),
            "filter": {"limit": args.limit},
            "n_validation_warnings": len(warnings),
        },
        "judge": judge.name,
        "judge_desc": f"归一化包含 或 char-F1 ≥ {getattr(judge, 'f1_threshold', 0.6)}",
        "systems_requested": systems_requested,
        "systems_run": list(available.keys()),
        "skips": skips,
        "clips": {clip: assets_by_clip[clip].meta() for clip in clips},
        "config": {
            "n_frames": FRAME_COUNT,
            "frame_width": FRAME_WIDTH,
            "frame_quality": FRAME_QUALITY,
            "frame_cache_dir": str(FRAME_CACHE_DIR),
            "model": provider.model,
            "price_per_1k_cny": provider.price_per_1k_cny,
            "max_tokens": 256,
            "temperature": 0.0,
            "image_format": "image_url data URI (jpeg/base64)",
        },
        "runtime": {
            "python": sys.version.split()[0],
            "platform": f"{sys.platform}",
            "executable": sys.executable,
        },
        "git": _git_info(REPO_ROOT),
        "env": {
            "ZHIXUE_EVAL_BASE_URL": "<set>" if provider.base_url else None,
            "ZHIXUE_EVAL_MODEL": provider.model or None,
            "ZHIXUE_EVAL_API_KEY": "<set>" if provider.api_key else None,
            "ZHIXUE_EVAL_PRICE_PER_1K_CNY": str(provider.price_per_1k_cny),
            "ZHIXUE_EVAL_TIMEOUT": str(provider.timeout),
        },
        "answer_mode": {},
        "stat": {"bootstrap_resamples": 1000, "alpha": 0.05},
        "results_file": str(results_path),
        "n_records": len(results),
    }
    with (out_dir / "run_meta.json").open("w", encoding="utf-8", newline="\n") as f:
        json.dump(_jsonable(run_meta), f, ensure_ascii=False, indent=2)

    summary = report.build_summary(results, run_meta)
    summary = _patch_vision_summary(
        summary,
        n_items=len(items),
        target_n=args.target_n,
        model=provider.model,
    )
    summary += "\n" + _smoke_section(results, run_meta, limit=len(items), target_n=args.target_n) + "\n"
    summary_path = out_dir / "summary.md"
    with summary_path.open("w", encoding="utf-8", newline="\n") as f:
        f.write(summary)

    print("")
    print(f"[done] results: {results_path}")
    print(f"[done] summary: {summary_path}")
    print(f"[done] meta:    {out_dir / 'run_meta.json'}")
    print(f"[done] usage:   {json.dumps(provider.total_usage, ensure_ascii=False)}")
    return 0


def _cmd_frames(args: argparse.Namespace) -> int:
    clips = list(VIDEO_PATHS.keys())
    for clip in clips:
        video = VIDEO_PATHS[clip]
        status = "exists" if video.exists() else "MISSING"
        print(f"[video] {clip}: {status} {video}", flush=True)
    metas = ensure_frames_for_clips(clips, force=args.force)
    global_meta = write_global_frames_meta()
    print(f"[done] {len(metas)} clips -> {FRAME_CACHE_DIR}")
    print(f"[done] global meta: {global_meta}")
    return 0


def _cmd_info(args: argparse.Namespace) -> int:
    total = 0
    for clip, video in VIDEO_PATHS.items():
        meta = load_frames_meta(clip)
        if meta:
            n = len(meta.get("frames") or [])
            total += n
            print(
                f"[{clip}] {n} frames, duration={meta.get('duration_sec')}s, "
                f"video={'ok' if video.exists() else 'missing'}, meta={frame_meta_path(clip)}"
            )
        else:
            print(f"[{clip}] no frames meta, video={'ok' if video.exists() else 'missing'}")
    global_path = FRAME_CACHE_DIR / "frames_meta.json"
    print(f"[total] {total} frames; global_meta={'ok' if global_path.exists() else 'missing'} {global_path}")
    return 0


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="真视觉基线 B1V/B3V：抽帧 + 多模态冒烟")
    sub = parser.add_subparsers(dest="command", required=True)

    p_frames = sub.add_parser("frames", help="预抽 7 个 clip 的关键帧")
    p_frames.add_argument("--force", action="store_true", help="强制重新抽帧")
    p_frames.set_defaults(func=_cmd_frames)

    p_info = sub.add_parser("info", help="查看帧缓存状态")
    p_info.set_defaults(func=_cmd_info)

    p_smoke = sub.add_parser("smoke", help="用 pilot60_v06 前 N 条冒烟 B1V/B3V")
    p_smoke.add_argument("--dataset", default=str(REPO_ROOT / "data" / "ceqa" / "ceqa_pilot60_v06.jsonl"))
    p_smoke.add_argument("--limit", type=int, default=5)
    p_smoke.add_argument("--out", default=str(REPO_ROOT / "eval" / "results" / "vision_smoke"))
    p_smoke.add_argument("--systems", default="b1v,b3v")
    p_smoke.add_argument("--seed", type=int, default=42)
    p_smoke.add_argument("--target-n", type=int, default=39, help="成本/P95 外推目标题数（test split 题量）")
    p_smoke.add_argument(
        "--env-file",
        default=str(WORKSPACE / "guochuang" / "exec" / "api_env.ps1"),
        help="API env 的 PowerShell 文件（解析 $env:NAME=\"value\"，不依赖 dot-source）",
    )
    p_smoke.add_argument("--base-url", default=None, help="显式覆盖 ZHIXUE_EVAL_BASE_URL（endpoint）")
    p_smoke.set_defaults(func=run_smoke)

    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
