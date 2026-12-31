#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""构建「长课程」CEQA 数据集：把 5 讲（p1→p6→p7→p8→p10）拼成一个 ~65 分钟课程。

输入（仓库 R 下，只读）：
    data/ceqa/ceqa_v0_6.jsonl                     原始 240 题（其中 fudan_p* 共 120 题）
    data/ceqa/scenes.json                         原始场景页（page 1—29，仅覆盖各讲前 300s）
    data/ceqa/long/transcripts/lec_pN.json        5 讲完整转写（start/end/text，简体）

输出（仓库 R 下）：
    data/ceqa/long/ceqa_long.jsonl                120 题，clip=long_course，evidence 时间加讲偏移
    data/ceqa/long/transcripts/long_course.json   合并转写（segment 时间加偏移）
    data/ceqa/long/scenes_long.json               合并场景页（t 加偏移，page 保持 1—29 不变）
    data/ceqa/long/long_meta.json                 偏移表 / 时长 / 校验结果（供分析脚本使用）
    data/ceqa/long/README.md                      总时长、题量、偏移表、来源、限制

用法（仓库根目录 R 下）：
    backend\\.venv\\Scripts\\python.exe eval\\build_long.py

设计要点：
- 拼接顺序固定 p1→p6→p7→p8→p10；偏移 = 前序各讲真实时长之和（来自完整转写 JSON 的 duration）。
- evidence 时间 = 讲偏移 + 原时间（原时间都在各讲前 300s 内）；page 不变；split/task_type/id 全部沿用。
- 额外写入 source_lecture / source_clip / source_t_start / source_t_end 便于逐题溯源（dataset 校验允许额外字段）。
- 场景页只覆盖各讲前 300 秒（原始素材限制）；mooc_short/mooc_clip 的 page 1—6 不属于长课程，剔除。
"""

from __future__ import annotations

import json
import sys
from datetime import datetime
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
DATASET_SRC = REPO_ROOT / "data" / "ceqa" / "ceqa_v0_6.jsonl"
SCENES_SRC = REPO_ROOT / "data" / "ceqa" / "scenes.json"
LONG_DIR = REPO_ROOT / "data" / "ceqa" / "long"
TRANSCRIPTS_DIR = LONG_DIR / "transcripts"

# 顺序即长课程顺序
LECTURES: list[tuple[str, str]] = [  # (原 clip, 讲文件)
    ("fudan_p1", "lec_p1"),
    ("fudan_p6", "lec_p6"),
    ("fudan_p7", "lec_p7"),
    ("fudan_p8", "lec_p8"),
    ("fudan_p10", "lec_p10"),
]
LONG_CLIP = "long_course"
TOTAL_DURATION_MIN = 50.0  # 验收下限：长课程 ≥ 50 分钟


def _read_json(path: Path):
    with path.open("r", encoding="utf-8-sig") as f:
        return json.load(f)


def _write_json(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="\n") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2)


def _write_jsonl(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="\n") as f:
        for row in rows:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")


def main() -> int:
    # ---- 1) 读取 5 讲完整转写，拿到真实时长并计算偏移 --------------------
    transcripts: dict[str, dict] = {}
    offsets: dict[str, float] = {}
    durations: dict[str, float] = {}
    cursor = 0.0
    missing: list[str] = []
    for src_clip, lec in LECTURES:
        path = TRANSCRIPTS_DIR / f"{lec}.json"
        if not path.exists():
            missing.append(str(path))
            continue
        data = _read_json(path)
        segs = data.get("segments") or []
        if not segs:
            missing.append(f"{path}（无 segments）")
            continue
        dur = float(data.get("duration") or (max(float(s["end"]) for s in segs)))
        transcripts[src_clip] = data
        durations[src_clip] = dur
        offsets[src_clip] = cursor
        cursor += dur
    if len(transcripts) < 4:
        print(f"[fatal] 只有 {len(transcripts)} 讲可用转写（要求 ≥ 4）：缺少 {missing}", file=sys.stderr)
        return 1
    for path in missing:
        print(f"[warn] 缺少转写，长课程中跳过该讲: {path}", flush=True)

    total_duration = round(cursor, 2)
    if total_duration < TOTAL_DURATION_MIN * 60:
        print(f"[fatal] 长课程总时长 {total_duration:.1f}s < {TOTAL_DURATION_MIN}min", file=sys.stderr)
        return 1

    used = [c for c, _ in LECTURES if c in transcripts]

    # ---- 2) 题目：clip=fudan_p* 的 120 题 -> long_course + 偏移 -------------
    rows: list[dict] = []
    with DATASET_SRC.open("r", encoding="utf-8-sig") as f:
        for line in f:
            text = line.strip()
            if text:
                rows.append(json.loads(text))
    src_rows = [r for r in rows if str(r.get("clip")) in {c for c, _ in LECTURES}]
    if not src_rows:
        print("[fatal] 数据集中没有 fudan_p* 题目", file=sys.stderr)
        return 1

    out_rows: list[dict] = []
    for row in src_rows:
        src_clip = str(row["clip"])
        if src_clip not in offsets:
            continue  # 该讲缺转写，跳过其题目
        off = offsets[src_clip]
        dur = durations[src_clip]
        new = {k: v for k, v in row.items() if k != "evidence"}
        new["clip"] = LONG_CLIP
        new["source_clip"] = src_clip
        new["source_lecture"] = dict(LECTURES).get(src_clip, src_clip)
        evid: list[dict] = []
        for ev in row.get("evidence") or []:
            t0 = float(ev["t_start"])
            t1 = float(ev["t_end"])
            if t0 < -0.01 or t1 > dur + 0.5:
                raise SystemExit(
                    f"[fatal] {row['id']} 证据时间 {t0}-{t1}s 超出 {src_clip} 时长 {dur}s"
                )
            e = dict(ev)
            e["t_start"] = round(t0 + off, 2)
            e["t_end"] = round(t1 + off, 2)
            # page 保持不变（原始 1—29）
            evid.append(e)
        new["evidence"] = evid
        new["source_t_start"] = [round(float(e["t_start"]), 2) for e in row.get("evidence") or []]
        new["source_t_end"] = [round(float(e["t_end"]), 2) for e in row.get("evidence") or []]
        out_rows.append(new)
    out_rows.sort(key=lambda r: str(r["id"]))

    # ---- 3) 合并转写 ------------------------------------------------------
    merged_segments: list[dict] = []
    lec_meta: list[dict] = []
    for src_clip, _ in LECTURES:
        if src_clip not in transcripts:
            continue
        data = transcripts[src_clip]
        off = offsets[src_clip]
        for seg in data["segments"]:
            merged_segments.append(
                {
                    "start": round(float(seg["start"]) + off, 2),
                    "end": round(float(seg["end"]) + off, 2),
                    "text": str(seg["text"]),
                }
            )
        lec_meta.append(
            {
                "source_clip": src_clip,
                "lecture": dict(LECTURES).get(src_clip, src_clip),
                "duration": round(durations[src_clip], 2),
                "offset": round(off, 2),
                "n_segments": len(data["segments"]),
                "transcript_file": f"transcripts/{dict(LECTURES).get(src_clip, src_clip)}.json",
                "backend": data.get("backend"),
            }
        )
    merged_segments.sort(key=lambda s: (s["start"], s["end"]))
    long_transcript = {
        "media": LONG_CLIP,
        "duration": total_duration,
        "language": "zh",
        "backend": "faster-whisper/base/cpu-int8+zhconv-zh-cn（各讲拼接）",
        "segments": merged_segments,
        "lectures": lec_meta,
    }

    # ---- 4) 合并场景页（page 不变，t 加偏移）-------------------------------
    scenes_raw = _read_json(SCENES_SRC)
    if isinstance(scenes_raw, dict):
        scenes_raw = scenes_raw.get("clips") or []
    scenes_out: list[dict] = []
    excluded_pages: list[int] = []
    for sc in scenes_raw:
        src_clip = str(sc.get("clip") or "")
        if src_clip not in offsets:
            excluded_pages.append(int(sc.get("page") or 0))
            continue
        off = offsets[src_clip]
        item = dict(sc)
        item["clip"] = LONG_CLIP
        item["source_clip"] = src_clip
        item["t_start"] = round(float(sc.get("t_start") or 0.0) + off, 2)
        if sc.get("t_end") is not None:
            item["t_end"] = round(float(sc["t_end"]) + off, 2)
        item["source_t_start"] = round(float(sc.get("t_start") or 0.0), 2)
        scenes_out.append(item)
    scenes_out.sort(key=lambda s: (float(s["t_start"]), int(s["page"])))

    # ---- 5) 校验 ----------------------------------------------------------
    problems: list[str] = []
    if len(out_rows) != 120:
        problems.append(f"题量 {len(out_rows)} != 120")
    for r in out_rows:
        if r["clip"] != LONG_CLIP:
            problems.append(f"{r['id']} clip 未改成 {LONG_CLIP}")
        for e in r["evidence"]:
            if not (0.0 <= float(e["t_start"]) <= float(e["t_end"]) <= total_duration):
                problems.append(f"{r['id']} 证据时间越界: {e}")
            if e.get("page") is not None and not (1 <= int(e["page"]) <= 29):
                problems.append(f"{r['id']} page 非法: {e.get('page')}")
    if merged_segments and merged_segments[-1]["end"] > total_duration + 0.5:
        problems.append(f"转写末段 {merged_segments[-1]['end']}s 超过总时长 {total_duration}s")
    pages_long = {int(s["page"]) for s in scenes_out}
    if not pages_long:
        problems.append("scenes_long 为空")
    for r in out_rows:
        for e in r["evidence"]:
            if e.get("page") is not None and int(e["page"]) not in pages_long:
                problems.append(f"{r['id']} 引用 page={e['page']} 但 scenes_long 无此页")
    if problems:
        for p in problems[:20]:
            print(f"[validate][fail] {p}", file=sys.stderr)
        print(f"[fatal] 校验失败 {len(problems)} 项", file=sys.stderr)
        return 1

    # ---- 6) 写盘 ----------------------------------------------------------
    LONG_DIR.mkdir(parents=True, exist_ok=True)
    ceqa_long_path = LONG_DIR / "ceqa_long.jsonl"
    transcript_path = TRANSCRIPTS_DIR / "long_course.json"
    scenes_path = LONG_DIR / "scenes_long.json"
    _write_jsonl(ceqa_long_path, out_rows)
    _write_json(transcript_path, long_transcript)
    _write_json(scenes_path, scenes_out)

    # 统计（写 README / long_meta）
    from collections import Counter

    n_by_lecture = Counter(str(r.get("source_lecture")) for r in out_rows)
    split_dist = Counter(str(r.get("split")) for r in out_rows)
    task_dist = Counter(str(r.get("task_type")) for r in out_rows)
    answerable_dist = Counter("true" if r.get("answerable") else "false" for r in out_rows)
    if len(split_dist) != 2:
        print(f"[warn] split 分布异常: {dict(split_dist)}", flush=True)

    meta = {
        "created_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "long_clip": LONG_CLIP,
        "lecture_order": used,
        "total_duration_sec": total_duration,
        "total_duration_min": round(total_duration / 60.0, 2),
        "n_items": len(out_rows),
        "n_segments": len(merged_segments),
        "n_scenes": len(scenes_out),
        "pages": sorted(pages_long),
        "excluded_pages": sorted(excluded_pages),
        "split": dict(split_dist),
        "task_type": dict(task_dist),
        "answerable": dict(answerable_dist),
        "per_lecture": lec_meta,
        "n_items_by_lecture": dict(n_by_lecture),
        "front_back_boundary_sec": 1500.0,  # 前 25 分钟 / 后 40 分钟
        "note": "evidence 时间 = 讲偏移 + 原时间；page 不变；scene 页仅覆盖各讲前 300s",
    }
    _write_json(LONG_DIR / "long_meta.json", meta)

    # ---- 7) README --------------------------------------------------------
    lines: list[str] = []
    lines.append("# 长课程（long_course）实验数据\n")
    lines.append(
        "由 `eval/build_long.py` 自动生成。把复旦《人工智能导论》"
        "（B 站 BV1M24y1x7mM）的 5 讲按 **p1 → p6 → p7 → p8 → p10** 顺序拼接成"
        f"一条 **{total_duration:.1f} 秒（{total_duration/60.0:.1f} 分钟）** 的长课程，"
        "用于对比「全上下文通用模型」与「检索型 Agent」。\n"
    )
    lines.append("## 基本统计\n")
    lines.append(f"- 总时长：**{total_duration:.2f}s ≈ {total_duration/60.0:.2f} min**（{len(used)} 讲拼接）")
    lines.append(f"- 题目：**{len(out_rows)} 题**（split: {dict(split_dist)}；task_type: {dict(task_dist)}；answerable: {dict(answerable_dist)}）")
    lines.append(f"- 转写 segment：{len(merged_segments)} 条；场景页：{len(scenes_out)} 页（page {min(pages_long)}—{max(pages_long)}，编号沿用原值）")
    lines.append(f"- 生成时间：{meta['created_at']}\n")

    lines.append("## 讲偏移表（拼接顺序）\n")
    lines.append("| # | 原 clip | 来源 | 时长 (s) | 开始偏移 (s) | 结束 (s) | 起始 mm:ss | 题数 |")
    lines.append("|---|---------|------|---------:|-------------:|---------:|-----------:|-----:|")
    for i, lm in enumerate(lec_meta, start=1):
        off = lm["offset"]
        end = off + lm["duration"]
        mm = f"{int(off // 60)}:{off % 60:04.1f}"
        lines.append(
            f"| {i} | `{lm['source_clip']}` | {lm['lecture']}.mp4 | {lm['duration']:.1f} "
            f"| {off:.1f} | {end:.1f} | {mm} | {n_by_lecture.get(lm['lecture'], 0)} |"
        )
    lines.append("")
    lines.append(
        "> 说明：`source_lecture` 字段是**原始讲文件名**（如 `lec_p6`），"
        "`source_clip` 是原 CEQA 片段 clip（如 `fudan_p6`）。\n"
    )

    lines.append("## 文件说明\n")
    lines.append("| 文件 | 内容 |")
    lines.append("|------|------|")
    lines.append(f"| `ceqa_long.jsonl` | {len(out_rows)} 题；`clip=long_course`，`evidence` 时间 = 讲偏移 + 原时间，`page` 不变，`split/id/task_type` 沿用原值；额外字段 `source_clip/source_lecture/source_t_start/source_t_end` 用于溯源 |")
    lines.append(f"| `transcripts/long_course.json` | 合并转写（{len(merged_segments)} 段，start/end 已加偏移）；`lectures` 字段记录各讲时长与偏移 |")
    lines.append(f"| `scenes_long.json` | 合并场景页（{len(scenes_out)} 页，t_start/t_end 已加偏移，page 保持 {min(pages_long)}—{max(pages_long)}） |")
    lines.append("| `long_meta.json` | 机器可读的偏移表 / 统计 / 校验边界（前 25 分钟后 40 分钟 = 1500s 分界） |\n")

    lines.append("## 数据来源\n")
    lines.append("- 视频：B 站 **BV1M24y1x7mM**《人工智能导论》（复旦）分 P：p1/p6/p7/p8/p10，360p（`30016+30216`），ffmpeg 合流。")
    lines.append("- 转写：`faster-whisper base`（CPU int8，zh，VAD），再用 `zhconv` 统一为**简体中文**；输出 `transcripts/lec_pN.json`。")
    lines.append("- 题目：`data/ceqa/ceqa_v0_6.jsonl` 中 `clip` 为 `fudan_p{1,6,7,8,10}` 的全部题目（原证据时间均在各讲前 300 秒内）。")
    lines.append("- 场景页：`data/ceqa/scenes.json` 中属于上述 5 讲的页（page 7—29），t 加偏移、page 不变。\n")

    lines.append("## 限制与注意事项\n")
    lines.append(f"1. **场景页只覆盖各讲前 300 秒**：原始 scenes 由 5 分钟片段生成，拼接后 page {min(pages_long)}—{max(pages_long)} 在每讲 300s 之后没有页面证据；t 在 300s 之后的题主要靠语音证据（B5 的 OCR/页节点在该区间稀疏）。")
    lines.append("2. **mooc 片段未纳入**：原 scenes 的 page 1—6 属于 `mooc_short`/`mooc_clip`（非本长课程），已剔除；因此 `scenes_long.json` 的 page 从 7 开始，编号不变、无重排。")
    lines.append("3. **拼接边界不是真实课堂连续片段**：5 讲之间无过渡；场景页窗口算法按「本页 t_start → 下一页 t_start」计算，跨讲边界处最后一页窗口会被拉长（后端 CMTEI `_slide_window` 行为），仅影响页级证据时间粒度。")
    lines.append("4. **转写为 base 模型**：存在少量识别错误（专有名词/数字），题目 gold 答案以原始标注为准；评测判分为规则判分（归一匹配或 char-F1 ≥ 0.6）。")
    lines.append("5. **单课程（single course）实验**：只有一条长课程，跨课程泛化未验证；题目 split 沿用原 `ceqa_v0_6` 划分。")
    lines.append("6. p8 原始视频仅 269 秒（4.5 分钟），故该讲较短；其余 4 讲为完整讲。\n")

    lines.append("## 复现\n")
    lines.append("```powershell")
    lines.append("cd <repo>")
    lines.append("backend\\.venv\\Scripts\\python.exe eval\\build_long.py")
    lines.append("```")
    lines.append("")
    readme_path = LONG_DIR / "README.md"
    readme_path.write_text("\n".join(lines), encoding="utf-8", newline="\n")

    # ---- 8) 控制台摘要 ----------------------------------------------------
    print(f"[ok] 长课程总时长 {total_duration:.2f}s = {total_duration/60.0:.2f} min（{len(used)} 讲）")
    for lm in lec_meta:
        print(f"  {lm['lecture']:<7} offset={lm['offset']:8.2f}s  dur={lm['duration']:8.2f}s  题数={n_by_lecture.get(lm['lecture'], 0)}")
    print(f"[ok] 题目 {len(out_rows)} 题 | split={dict(split_dist)} | task={dict(task_dist)} | answerable={dict(answerable_dist)}")
    print(f"[ok] 转写 {len(merged_segments)} 段 -> {transcript_path}")
    print(f"[ok] 场景页 {len(scenes_out)} 页 -> {scenes_path}（pages {min(pages_long)}—{max(pages_long)}，剔除 {sorted(excluded_pages)}）")
    print(f"[ok] 数据集 -> {ceqa_long_path}")
    print(f"[ok] meta   -> {LONG_DIR / 'long_meta.json'}")
    print(f"[ok] README -> {readme_path}")
    return 0


if __name__ == "__main__":
    for _stream in (sys.stdout, sys.stderr):
        try:
            _stream.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[attr-defined]
        except Exception:
            pass
    raise SystemExit(main())
