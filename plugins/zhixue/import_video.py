"""Convert one user-supplied video to a local Zhixue course."""
import argparse
import json
import math
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from urllib.parse import urlsplit


def progress(stage, **data):
    print(json.dumps({"stage": stage, **data}, ensure_ascii=False), flush=True)


def media_command(program, *args):
    command = [program, "-v", "error"]
    if program == "ffmpeg":
        command.append("-nostdin")
    try:
        return subprocess.check_output([*command, *args], stderr=subprocess.PIPE)
    except subprocess.CalledProcessError as error:
        detail = error.stderr.decode("utf-8", "replace").strip().splitlines()
        raise ValueError(f"{program} 无法处理视频：{detail[-1] if detail else '请检查文件是否完整'}") from error


def download(url, directory):
    from yt_dlp import YoutubeDL
    options = {"outtmpl": str(directory / "video.%(ext)s"), "noplaylist": True,
               "format": "bv*[height<=1080]+ba/b[height<=1080]/best",
               "quiet": True, "no_warnings": True, "socket_timeout": 30,
               "match_filter": lambda info, *, incomplete=False: "live stream" if info.get("is_live") else None}
    with YoutubeDL(options) as ydl:
        info = ydl.extract_info(url, download=True)
    if not info or info.get("_type") in {"playlist", "multi_video"}:
        raise ValueError("请提供单个视频的链接")
    files = [p for p in directory.glob("video.*") if p.is_file() and p.suffix not in {".part", ".ytdl"}]
    if len(files) != 1:
        raise ValueError("未取得完整视频，请提供可下载的视频链接或本地文件")
    return files[0], info.get("title")


def convert(args):
    if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
        raise ValueError("找不到 FFmpeg 或 FFprobe，请安装后加入 PATH")
    with tempfile.TemporaryDirectory(dir=args.output) as tmp:
        tmp = Path(tmp)
        if urlsplit(args.source).scheme in {"http", "https"}:
            progress("正在下载视频")
            video, title = download(args.source, tmp)
        else:
            video = Path(args.source).resolve(strict=True)
            if not video.is_file():
                raise ValueError("请选择视频文件")
            title = video.stem
        progress("正在读取媒体信息")
        local = ["-protocol_whitelist", "file,pipe"]
        metadata = json.loads(media_command("ffprobe", *local, "-show_format", "-show_streams", "-of", "json", str(video)))
        streams = metadata["streams"]
        if not any(s["codec_type"] == "video" and not s.get("disposition", {}).get("attached_pic") for s in streams):
            raise ValueError("文件中没有视频轨道")
        duration = float(metadata["format"]["duration"])
        if not math.isfinite(duration) or duration <= 0:
            raise ValueError("无法确定视频时长")
        cues = []
        if any(s["codec_type"] == "audio" for s in streams):
            progress("正在转写音轨")
            from faster_whisper import WhisperModel
            wav = tmp / "audio.wav"
            media_command("ffmpeg", *local, "-i", str(video), "-vn", "-ac", "1", "-ar", "16000", str(wav))
            model_name = os.environ.get("ZHIXUE_WHISPER_MODEL", "tiny")
            try:
                model = WhisperModel(model_name, device="cpu", compute_type="int8", local_files_only=True)
            except (OSError, ValueError):
                model = WhisperModel(model_name, device="cpu", compute_type="int8")
            segments, _ = model.transcribe(str(wav), beam_size=1, vad_filter=True)
            cues = [{"t_start": s.start, "t_end": s.end, "text": s.text.strip()} for s in segments if s.text.strip()]
        progress("正在提取课堂画面")
        count = min(120, max(1, math.ceil(duration / 15)))
        slides = []
        for i in range(count):
            progress("正在提取课堂画面", progress={"frames_done": i, "frames_total": count})
            start, end = duration * i / count, duration * (i + 1) / count
            image = f"frame-{i + 1:03}.jpg"
            media_command("ffmpeg", *local, "-ss", str(start), "-i", str(video), "-frames:v", "1",
                          "-vf", "scale=min(1280\\,iw):-2", "-q:v", "3", str(args.output / image))
            if not (args.output / image).is_file():
                continue
            text = " ".join(c["text"] for c in cues if c["t_end"] > start and c["t_start"] < end)
            slides.append({"page": len(slides)+1, "t_start": start, "t_end": end, "image": image,
                           "title": f"视频画面 {i+1}", "summary": text[:250]})
        if not slides:
            raise ValueError("未能解码视频画面")
        if not args.skip_video:
            progress("正在保存可回看的视频")
            picture = next(stream for stream in streams
                           if stream["codec_type"] == "video" and not stream.get("disposition", {}).get("attached_pic"))
            soundtrack = next((stream for stream in streams if stream["codec_type"] == "audio"), None)
            video_codec = ["-c:v", "copy"] if picture["codec_name"] == "h264" and picture.get("pix_fmt") in ("yuv420p", "yuvj420p") else [
                "-c:v", "libx264", "-preset", "veryfast", "-crf", "23", "-pix_fmt", "yuv420p",
                "-vf", "scale=trunc(iw/2)*2:trunc(ih/2)*2"
            ]
            audio_codec = ["-c:a", "copy"] if soundtrack and soundtrack["codec_name"] == "aac" else ["-c:a", "aac"]
            mappings = ["-map", f"0:{picture['index']}"]
            if soundtrack:
                mappings.extend(["-map", f"0:{soundtrack['index']}"])
            media_command("ffmpeg", *local, "-i", str(video), *mappings, *video_codec, *audio_codec,
                          "-movflags", "+faststart", str(args.output / "lecture.mp4"))
        course = {"id": args.id, "title": args.title or title or "导入课程", "duration_sec": duration,
                  "cues": cues, "slides": slides}
        if not args.skip_video:
            course["video"] = "lecture.mp4"
        (args.output / "course.json").write_text(json.dumps(course, ensure_ascii=False), encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--id", required=True)
    parser.add_argument("--title")
    parser.add_argument("--skip-video", action="store_true")
    try:
        convert(parser.parse_args())
    except ModuleNotFoundError as error:
        sys.exit(f"缺少 Python 依赖 {error.name}，请运行 setup.ps1 或选用媒体处理环境")
    except (ValueError, OSError) as error:
        sys.exit(str(error))

