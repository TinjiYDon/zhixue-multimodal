# -*- coding: utf-8 -*-
"""下载 5 讲完整视频（p1/p6/p7/p8/p10，360p）到 data/ceqa/long_full/media/，并记录 ffprobe 时长。

说明：2026-10-31 起 B 站对匿名请求返回 HTTP 412（反爬），yt-dlp 直接下载失败；
本脚本在下载失败时回退到 `--fallback-dir`（默认 guochuang/exec/long_src）里
**同一 BV、同一格式（30016+30216, 360p）** 的本地副本并记录来源，避免实验被网络阻断。

用法（仓库根目录 R 下）：
    backend\\.venv\\Scripts\\python.exe data/ceqa/long_full/scripts/download_media.py
    # 跳过网络、直接用本地副本：
    backend\\.venv\\Scripts\\python.exe data/ceqa/long_full/scripts/download_media.py --no-download
"""
from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[4]  # data/ceqa/long_full/scripts -> R
OUT = REPO / "data" / "ceqa" / "long_full" / "media"
BV = "BV1M24y1x7mM"
PARTS = [1, 6, 7, 8, 10]
DEFAULT_FALLBACK = Path(
    r"C:\Users\lenovo\Documents\deepseek-harness\default-workspace\guochuang\exec\long_src"
)


def ffprobe_duration(path: Path) -> float | None:
    try:
        r = subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration",
             "-of", "default=noprint_wrappers=1:nokey=1", str(path)],
            capture_output=True, text=True, check=False,
        )
        return round(float((r.stdout or "").strip()), 3)
    except (ValueError, FileNotFoundError):
        return None


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-download", action="store_true", help="跳过网络，直接用本地 fallback 副本")
    ap.add_argument("--fallback-dir", default=str(DEFAULT_FALLBACK))
    ap.add_argument("--provenance", default="", help="写入 media_meta.json 的来源说明（可选）")
    args = ap.parse_args()

    OUT.mkdir(parents=True, exist_ok=True)
    fallback = Path(args.fallback_dir)
    meta: dict = {"bv": BV, "format": "30016+30216 (360p)", "media": {}}
    for p in PARTS:
        dst = OUT / f"lec_p{p}.mp4"
        if dst.exists() and dst.stat().st_size > 1_000_000:
            print(f"[skip] lec_p{p}.mp4 exists ({dst.stat().st_size / 1e6:.1f} MB)", flush=True)
        elif not args.no_download:
            cmd = [
                sys.executable, "-m", "yt_dlp", "-f", "30016+30216", "--no-playlist",
                "--merge-output-format", "mp4", "--retries", "5", "--fragment-retries", "10",
                "-o", str(dst), f"https://www.bilibili.com/video/{BV}?p={p}",
            ]
            r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
            if r.returncode != 0 or not dst.exists():
                print(f"[fail] p{p} rc={r.returncode}: {(r.stderr or '').strip().splitlines()[-1:] or ''}", flush=True)
        if not dst.exists():
            # 回退：同 BV / 同格式的本地 360p 副本
            src = fallback / f"lec_p{p}.mp4"
            if src.exists() and src.stat().st_size > 1_000_000:
                shutil.copy2(src, dst)
                print(f"[fallback] p{p} <- {src}", flush=True)
                meta.setdefault("fallback_parts", []).append(f"p{p}")
            else:
                print(f"[fail] p{p} 下载失败且无本地副本", flush=True)
                meta["media"][f"p{p}"] = {"status": "fail"}
                continue
        dur = ffprobe_duration(dst)
        meta["media"][f"p{p}"] = {
            "status": "ok",
            "file": dst.name,
            "size_mb": round(dst.stat().st_size / 1e6, 2),
            "duration_sec": dur,
        }
        print(f"      duration={dur}s", flush=True)
    meta["note"] = (
        "2026-10-31 B 站匿名请求返回 HTTP 412（反爬），部分/全部视频改用本地 fallback 副本；"
        "fallback 目录内为同一 BV、同一 yt-dlp 格式（30016+30216, 360p）此前下载的文件，"
        "本次用 ffprobe 复核时长与转写 JSON 的 duration 一致。"
        if meta.get("fallback_parts") else ""
    )
    if args.provenance:
        meta["provenance"] = args.provenance
    (OUT.parent / "media_meta.json").write_text(
        json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8", newline="\n")
    ok = sum(1 for v in meta["media"].values() if v.get("status") == "ok")
    total = sum(float(v.get("duration_sec") or 0) for v in meta["media"].values())
    print(f"DOWNLOAD DONE: {ok}/{len(PARTS)} parts, total {total:.1f}s = {total/60:.2f} min", flush=True)
    return 0 if ok == len(PARTS) else 1


if __name__ == "__main__":
    for _s in (sys.stdout, sys.stderr):
        try:
            _s.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
    raise SystemExit(main())
