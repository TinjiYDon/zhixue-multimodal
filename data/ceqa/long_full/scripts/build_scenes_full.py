# -*- coding: utf-8 -*-
"""全片场景页（页证据）构建：每 25s 抽 1 帧 + RapidOCR，生成 scenes_full.json / scenes_full_union.json。

- 输入：data/ceqa/long_full/media/lec_pN.mp4（完整 5 讲）
        data/ceqa/long/transcripts/lec_pN.json（完整转写，提供讲时长/偏移与 ASR 摘要素材）
        data/ceqa/long/scenes_long.json（原有 23 页，仅覆盖各讲前 300s）
- 输出：data/ceqa/long_full/scenes_full.json        新增全片页（page 从 100 起，连续编号）
        data/ceqa/long_full/scenes_full_union.json  原 23 页（page 7—29）+ 新增全片页（100+）
        data/ceqa/long_full/scenes_full_meta.json   覆盖率/页数/OCR 统计
- 复用 backend/app/services/scene_digest.py 的 OCR 噪声过滤（filter_content_ocr）与
  标题/摘要/要点生成（make_title / make_summary / extractive_bullets）。

用法（仓库根目录 R 下）：
    backend\\.venv\\Scripts\\python.exe data/ceqa/long_full/scripts/build_scenes_full.py [--every-sec 25] [--frames-dir <dir>]
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[4]
BACKEND = REPO / "backend"
for p in (str(REPO), str(BACKEND)):
    if p not in sys.path:
        sys.path.insert(0, p)

from app.services import scene_digest as sd  # noqa: E402

LECTURES = [("fudan_p1", "lec_p1"), ("fudan_p6", "lec_p6"), ("fudan_p7", "lec_p7"),
            ("fudan_p8", "lec_p8"), ("fudan_p10", "lec_p10")]
LECTURE_ORDER = ["lec_p1", "lec_p6", "lec_p7", "lec_p8", "lec_p10"]
LONG_CLIP = "long_course"
NEW_PAGE_START = 100

DEFAULT_FRAMES_DIR = Path(
    r"C:\Users\lenovo\Documents\deepseek-harness\default-workspace\guochuang\exec\long_full_frames"
)


def _read_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def _write_json(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")


def _load_lectures() -> tuple[dict[str, dict], dict[str, float], dict[str, float], float]:
    tdir = REPO / "data" / "ceqa" / "long" / "transcripts"
    transcripts: dict[str, dict] = {}
    offsets: dict[str, float] = {}
    durations: dict[str, float] = {}
    cursor = 0.0
    for lec in LECTURE_ORDER:
        data = _read_json(tdir / f"{lec}.json")
        dur = float(data["duration"])
        transcripts[lec] = data
        durations[lec] = dur
        offsets[lec] = round(cursor, 2)
        cursor += dur
    return transcripts, offsets, durations, round(cursor, 2)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--every-sec", type=float, default=25.0)
    ap.add_argument("--frames-dir", default=str(DEFAULT_FRAMES_DIR))
    ap.add_argument("--max-frames", type=int, default=10000)
    args = ap.parse_args()

    media_dir = REPO / "data" / "ceqa" / "long_full" / "media"
    frames_root = Path(args.frames_dir)
    transcripts, offsets, durations, total_duration = _load_lectures()
    print(f"[data] 5 讲总时长 {total_duration:.2f}s = {total_duration/60:.2f} min", flush=True)

    from rapidocr_onnxruntime import RapidOCR
    engine = RapidOCR()

    new_pages: list[dict] = []
    next_page = NEW_PAGE_START
    ocr_stats = {"frames": 0, "frames_with_text": 0, "chars": 0}
    for lec in LECTURE_ORDER:
        video = media_dir / f"{lec}.mp4"
        if not video.exists():
            print(f"[fatal] 缺少视频 {video}", file=sys.stderr)
            return 1
        off = offsets[lec]
        dur = durations[lec]
        segs = transcripts[lec]["segments"]
        frames = sd.extract_keyframes(video, frames_root / lec, every_sec=args.every_sec, max_frames=args.max_frames)
        if not frames:
            print(f"[fatal] {lec} 抽帧失败", file=sys.stderr)
            return 1
        print(f"[frames] {lec}: {len(frames)} 帧（每 {args.every_sec:g}s），局部 0—{dur:.0f}s", flush=True)
        for i, (ts, fpath) in enumerate(frames):
            local_end = frames[i + 1][0] if i + 1 < len(frames) else dur
            # 直接用单例 engine，避免每帧重建 RapidOCR（scene_digest.ocr_image 每次都会新建引擎）
            result, _ = engine(str(fpath))
            raw_lines = []
            if result:
                for _box, text, _score in result:
                    t = sd._clean(str(text))
                    if t:
                        raw_lines.append(t)
            ocr_lines = sd.filter_content_ocr(raw_lines)
            chunk = "。".join(
                str(s.get("text", "")).strip()
                for s in segs
                if ts - 1 <= float(s.get("start", 0)) < local_end + 1 and str(s.get("text", "")).strip()
            )
            bullets = sd.extractive_bullets(chunk, ocr_lines)
            ocr_text = " / ".join(ocr_lines[:6])
            page_no = next_page
            new_pages.append({
                "page": page_no,
                "clip": LONG_CLIP,
                "t_start": round(off + ts, 2),
                "t_end": round(off + local_end, 2),
                "title": sd.make_title(ocr_lines, bullets, page_no),
                "summary": sd.make_summary(bullets, ocr_text),
                "bullets": bullets,
                "ocr_text": ocr_text,
                "kind": "scene",
                "lecture": lec,
                "source_t": round(ts, 2),      # 讲内局部时间
                "image": str(fpath.name),
            })
            next_page += 1
            ocr_stats["frames"] += 1
            if ocr_lines:
                ocr_stats["frames_with_text"] += 1
            ocr_stats["chars"] += sum(len(x) for x in ocr_lines)

    # 跨页重复水印降权（复用 scene_digest 的内部实现）；用 ScenePage 对象走一遍再转回 dict
    pages_obj = [
        sd.ScenePage(
            page=int(p["page"]), t_start=float(p["t_start"]), t_end=float(p["t_end"]),
            title=p["title"], summary=p["summary"], bullets=list(p["bullets"]),
            ocr_text=p["ocr_text"], image_path=p["image"], kind=p["kind"],
        )
        for p in new_pages
    ]
    filtered = sd._drop_cross_page_watermarks(pages_obj)  # noqa: SLF001
    by_no = {p.page: p for p in filtered}
    out_pages: list[dict] = []
    for p in new_pages:
        f = by_no.get(int(p["page"]))
        if f is not None:
            p["title"] = f.title
            p["summary"] = f.summary
            p["bullets"] = f.bullets
            p["ocr_text"] = f.ocr_text
        out_pages.append(p)

    # 校验：页号连续、时间合法
    pages_no = [int(p["page"]) for p in out_pages]
    assert pages_no == list(range(NEW_PAGE_START, NEW_PAGE_START + len(pages_no))), "全片页号不连续"
    for p in out_pages:
        assert 0.0 <= float(p["t_start"]) < float(p["t_end"]) <= total_duration + 0.5, f"页时间越界: {p}"
    covered = sum(float(p["t_end"]) - float(p["t_start"]) for p in out_pages)

    scenes_full_path = REPO / "data" / "ceqa" / "long_full" / "scenes_full.json"
    _write_json(scenes_full_path, out_pages)

    # union：原 23 页（page 7—29，来自 scenes_long）+ 新增全片页
    old_pages = _read_json(REPO / "data" / "ceqa" / "long" / "scenes_long.json")
    old_cov = sum(float(p["t_end"]) - float(p["t_start"]) for p in old_pages)
    union = sorted(list(old_pages) + out_pages, key=lambda p: (float(p["t_start"]), int(p["page"])))
    assert len({int(p["page"]) for p in union}) == len(union), "union 页号冲突"
    union_path = REPO / "data" / "ceqa" / "long_full" / "scenes_full_union.json"
    _write_json(union_path, union)

    meta = {
        "long_clip": LONG_CLIP,
        "every_sec": args.every_sec,
        "total_duration_sec": total_duration,
        "new_pages": {
            "n_pages": len(out_pages),
            "page_range": [NEW_PAGE_START, NEW_PAGE_START + len(out_pages) - 1],
            "covered_sec": round(covered, 2),
            "coverage_ratio": round(covered / total_duration, 4),
            "avg_sec_per_page": round(covered / len(out_pages), 2),
            "files": [scenes_full_path.name, union_path.name],
        },
        "old_pages": {
            "n_pages": len(old_pages),
            "page_range": [min(int(p["page"]) for p in old_pages), max(int(p["page"]) for p in old_pages)],
            "covered_sec": round(old_cov, 2),
            "coverage_ratio": round(old_cov / total_duration, 4),
        },
        "coverage_gain": {
            "pages": f"{len(old_pages)} → {len(old_pages) + len(out_pages)}",
            "covered_sec": f"{old_cov:.0f} → {covered:.0f}",
            "ratio": f"{old_cov/total_duration*100:.1f}% → {covered/total_duration*100:.1f}%",
        },
        "per_lecture": {},
        "ocr_stats": ocr_stats,
        "note": "page 1—29 为原 5min 片段注解页（保留编号）；page 100+ 为全片每 25s 抽帧 OCR 页；页内 bullets/summary 复用 scene_digest 的 ASR+OCR 抽取式概括",
    }
    for lec in LECTURE_ORDER:
        ps = [p for p in out_pages if p["lecture"] == lec]
        meta["per_lecture"][lec] = {
            "n_pages": len(ps), "offset": offsets[lec], "duration": durations[lec],
            "t_range": [ps[0]["t_start"], ps[-1]["t_end"]],
        }
    _write_json(REPO / "data" / "ceqa" / "long_full" / "scenes_full_meta.json", meta)

    with_ocr = sum(1 for p in out_pages if p["ocr_text"])
    print(f"[ok] 新增全片页 {len(out_pages)} 页（page {NEW_PAGE_START}—{NEW_PAGE_START+len(out_pages)-1}），"
          f"覆盖 {covered:.0f}s / {total_duration:.0f}s = {covered/total_duration*100:.1f}%，"
          f"平均 {covered/len(out_pages):.1f}s/页，含 OCR 文字页 {with_ocr}/{len(out_pages)}")
    print(f"[ok] 原页 {len(old_pages)} 页（page 7—29）覆盖 {old_cov:.0f}s = {old_cov/total_duration*100:.1f}%")
    print(f"[ok] {scenes_full_path}")
    print(f"[ok] {union_path}")
    print(f"[ok] {REPO / 'data' / 'ceqa' / 'long_full' / 'scenes_full_meta.json'}")
    return 0


if __name__ == "__main__":
    for _s in (sys.stdout, sys.stderr):
        try:
            _s.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
    raise SystemExit(main())
