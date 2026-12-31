# -*- coding: utf-8 -*-
"""CEQA v0.5 数据集自检脚本（只读，不修改数据）。

用法（仓库根目录 R 下）：
    python data/ceqa/validate_draft.py
    python data/ceqa/validate_draft.py --transcripts <转写目录>   # 额外校验 TQ 时间边界

检查项：
1. JSONL 可解析、字段齐全、id 唯一且格式正确
2. task_type / split / difficulty / answerable 枚举合法
3. 答案 ≤ 40 字；UQ 答案固定“课程未讲授”且 evidence 为空；非 UQ evidence 非空
4. evidence 时间落在片段时长内、page 存在于 scenes.json 且与 clip 匹配、page 与 evidence 时间有重叠
5. 同一 clip 只出现在一个 split 中（dev/test 按片段划分）
6. 若给出转写目录：TQ 的 evidence 起止必须能由转写 segment 的 start/end 连续拼接得到
7. pilot60：id 均属于主集、共 60 题、五类任务与 dev/test 比例与主集一致（±1 题取整）
8. 打印类型 / 片段 / split / 难度分布；任何一项失败则以退出码 1 结束
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
REQUIRED = [
    "id", "clip", "course_title", "task_type", "question", "answer", "evidence",
    "answerable", "difficulty", "split", "annotator", "verified", "notes",
]
TYPES = {"FQ", "TQ", "CMQ", "MQ", "UQ"}
SPLITS = {"dev", "test"}
DIFFS = {"easy", "medium", "hard"}
TARGET_RATIO = {"FQ": 0.30, "TQ": 0.25, "CMQ": 0.20, "MQ": 0.10, "UQ": 0.15}
MAX_ANSWER = 40
TOL = 0.02  # 秒，允许的边界误差


def fail(errors: list[str], msg: str) -> None:
    errors.append(msg)


def load_jsonl(path: Path, errors: list[str]) -> list[dict]:
    rows: list[dict] = []
    if not path.exists():
        fail(errors, f"缺少文件：{path}")
        return rows
    for ln, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        line = line.strip()
        if not line:
            continue
        try:
            rows.append(json.loads(line))
        except json.JSONDecodeError as e:
            fail(errors, f"{path.name}:{ln} JSON 解析失败：{e}")
    return rows


def check_item(r: dict, idx: int, pages: dict[int, dict], clip_dur: dict[str, float],
               errors: list[str]) -> None:
    tag = r.get("id", f"row{idx}")
    missing = [k for k in REQUIRED if k not in r]
    if missing:
        fail(errors, f"{tag} 缺字段：{missing}")
        return
    if not r["id"].startswith("ceqa-v") or len(r["id"]) != len("ceqa-v05-0001"):
        fail(errors, f"{tag} id 格式不符合 ceqa-vNN-NNNN")
    elif not re.match(r"^ceqa-v\d{2}-\d{4}$", r["id"]):
        fail(errors, f"{tag} id 格式不符合 ceqa-vNN-NNNN")
    if r["task_type"] not in TYPES:
        fail(errors, f"{tag} task_type 非法：{r['task_type']}")
    if r["split"] not in SPLITS:
        fail(errors, f"{tag} split 非法：{r['split']}")
    if r["difficulty"] not in DIFFS:
        fail(errors, f"{tag} difficulty 非法：{r['difficulty']}")
    if not isinstance(r["answer"], str) or not (1 <= len(r["answer"]) <= MAX_ANSWER):
        fail(errors, f"{tag} 答案长度越界（1—{MAX_ANSWER} 字）：{r['answer']!r}")
    if r["clip"] not in clip_dur:
        fail(errors, f"{tag} clip 未知：{r['clip']}")
    if r["answerable"] != (r["task_type"] != "UQ"):
        fail(errors, f"{tag} answerable 与 task_type 不一致")
    if r["task_type"] == "UQ":
        if r["answer"] != "课程未讲授":
            fail(errors, f"{tag} UQ 答案必须为“课程未讲授”")
        if r["evidence"] != []:
            fail(errors, f"{tag} UQ 的 evidence 必须为空")
        return
    if not r["evidence"]:
        fail(errors, f"{tag} 可答题 evidence 为空")
        return
    dur = clip_dur.get(r["clip"], 0.0)
    for ev in r["evidence"]:
        for k in ("t_start", "t_end", "page"):
            if k not in ev:
                fail(errors, f"{tag} evidence 缺字段 {k}")
                return
        t0, t1, pg = float(ev["t_start"]), float(ev["t_end"]), int(ev["page"])
        if not (0.0 <= t0 < t1 <= dur + TOL):
            fail(errors, f"{tag} evidence 时间非法：{t0}-{t1}（片段时长 {dur}）")
        p = pages.get(pg)
        if p is None:
            fail(errors, f"{tag} page {pg} 不在 scenes.json")
            continue
        if p["clip"] != r["clip"]:
            fail(errors, f"{tag} page {pg} 属于 {p['clip']}，与 clip={r['clip']} 不一致")
        if not (t0 < float(p["t_end"]) + TOL and t1 > float(p["t_start"]) - TOL):
            fail(errors, f"{tag} page {pg} 区间 [{p['t_start']},{p['t_end']}] 与 evidence [{t0},{t1}] 不重叠")


def check_tq_against_transcripts(rows: list[dict], tdir: Path, errors: list[str]) -> None:
    segs: dict[str, list[tuple[float, float]]] = {}
    for clip in {r["clip"] for r in rows if r["task_type"] == "TQ"}:
        # v0.5 片段：<clip>.json；v0.6 复旦片段：<clip>_5min.json
        cand = [tdir / f"{clip}.json", tdir / f"{clip}_5min.json"]
        p = next((x for x in cand if x.exists()), cand[0])
        if not p.exists():
            fail(errors, f"缺少转写 {p}，跳过 TQ 边界校验")
            continue
        data = json.loads(p.read_text(encoding="utf-8"))
        segs[clip] = [(round(float(s["start"]), 2), round(float(s["end"]), 2))
                      for s in data.get("segments", [])]
    for r in rows:
        if r["task_type"] != "TQ" or r["clip"] not in segs:
            continue
        # TQ 只允许 1 条 evidence
        if len(r["evidence"]) != 1:
            fail(errors, f"{r['id']} TQ 应只有 1 条 evidence")
            continue
        t0 = round(float(r["evidence"][0]["t_start"]), 2)
        t1 = round(float(r["evidence"][0]["t_end"]), 2)
        ok = False
        ss = segs[r["clip"]]
        for i in range(len(ss)):
            if abs(ss[i][0] - t0) > TOL:
                continue
            cur = ss[i][1]
            if abs(cur - t1) <= TOL:
                ok = True
                break
            for j in range(i + 1, len(ss)):
                if abs(ss[j][0] - cur) > TOL:
                    break
                cur = ss[j][1]
                if abs(cur - t1) <= TOL:
                    ok = True
                    break
            if ok:
                break
        if not ok:
            fail(errors, f"{r['id']} TQ 时间 [{t0},{t1}] 不能由转写 segment 边界连续拼接得到")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", default=str(HERE), help="数据目录（默认脚本所在目录）")
    ap.add_argument("--transcripts", default="", help="可选：转写目录（校验 TQ 时间边界）")
    ap.add_argument("--main", default="", help="主集文件名；默认优先 ceqa_v0_6.jsonl，其次 ceqa_v0_5.jsonl")
    ap.add_argument("--pilot", default="", help="pilot 文件名；默认优先 ceqa_pilot60_v06.jsonl，其次 ceqa_pilot60.jsonl")
    args = ap.parse_args()
    d = Path(args.dir)
    errors: list[str] = []

    scenes = json.loads((d / "scenes.json").read_text(encoding="utf-8"))
    pages = {int(p["page"]): p for p in scenes}
    # 场景页编号必须全局连续（1..N）
    if sorted(pages) != list(range(1, len(scenes) + 1)):
        fail(errors, f"scenes.json 页号不连续：{sorted(pages)}")
    clip_dur: dict[str, float] = {}
    for p in scenes:
        clip_dur[p["clip"]] = max(clip_dur.get(p["clip"], 0.0), float(p["t_end"]))
    # 片段真实时长（由视频/转写给出）允许比最后一个场景页更长
    clip_dur.update({"mooc_short": 35.02, "mooc_clip": 120.0})

    main_name = args.main or ("ceqa_v0_6.jsonl" if (d / "ceqa_v0_6.jsonl").exists() else "ceqa_v0_5.jsonl")
    pilot_name = args.pilot or ("ceqa_pilot60_v06.jsonl" if (d / "ceqa_pilot60_v06.jsonl").exists() else "ceqa_pilot60.jsonl")
    rows = load_jsonl(d / main_name, errors)
    seen: set[str] = set()
    for i, r in enumerate(rows, 1):
        if r.get("id") in seen:
            fail(errors, f"id 重复：{r.get('id')}")
        seen.add(r.get("id"))
        check_item(r, i, pages, clip_dur, errors)

    # split 按片段划分：同一 clip 只能属于一个 split
    clip_split: dict[str, set[str]] = {}
    for r in rows:
        clip_split.setdefault(r.get("clip", ""), set()).add(r.get("split"))
    for clip, sp in clip_split.items():
        if len(sp) > 1:
            fail(errors, f"片段 {clip} 同时出现在多个 split：{sp}")

    # 题量：v0.5 目标 120、v0.6 目标 240；允许 80—400
    n = len(rows)
    if not (80 <= n <= 400):
        fail(errors, f"题量 {n} 不在允许范围 80—400")

    # 类型占比（按四舍五入到整题比较）
    tc = Counter(r.get("task_type") for r in rows)
    for t, ratio in TARGET_RATIO.items():
        exp = round(n * ratio)
        if abs(tc.get(t, 0) - exp) > max(1, round(n * 0.02)):
            fail(errors, f"类型 {t} 数量 {tc.get(t, 0)} 与目标 {exp}（±2%）偏差过大")

    if args.transcripts:
        check_tq_against_transcripts(rows, Path(args.transcripts), errors)

    # pilot 校验
    pilot = load_jsonl(d / pilot_name, errors)
    main_ids = {r.get("id") for r in rows}
    for p in pilot:
        if p.get("id") not in main_ids:
            fail(errors, f"pilot 中的 {p.get('id')} 不在主集")
    if len(pilot) != 60 and n >= 60:
        fail(errors, f"pilot 应为 60 题，实际 {len(pilot)}")
    if n < 60 and len(pilot) != n:
        fail(errors, f"主集仅 {n} 题时 pilot 应为全量，实际 {len(pilot)}")
    pc = Counter((p.get("split"), p.get("task_type")) for p in pilot)
    main_cross = Counter((r.get("split"), r.get("task_type")) for r in rows)
    for key, c in pc.items():
        exp = len(pilot) * main_cross.get(key, 0) / n if n else 0
        if abs(c - exp) > 1.0:
            fail(errors, f"pilot 分层 {key} 数量 {c} 与按主集比例应得 {exp:.1f} 偏差 >1")

    # ---- 报告
    print("=" * 64)
    print("CEQA 自检报告（%s + %s）" % (main_name, pilot_name))
    print("=" * 64)
    print(f"主集题量：{n}    pilot：{len(pilot)}")
    print("类型分布：", dict(sorted(tc.items())))
    print("  占比：", {t: f"{tc.get(t,0)/n*100:.1f}%" for t in ("FQ", "TQ", "CMQ", "MQ", "UQ")} if n else {})
    print("片段分布：", dict(Counter(r.get("clip") for r in rows)))
    print("split 分布：", dict(Counter(r.get("split") for r in rows)))
    print("难度分布：", dict(Counter(r.get("difficulty") for r in rows)))
    print("pilot 分层：", dict(sorted(Counter((p.get("split"), p.get("task_type")) for p in pilot).items())))
    print("场景页：", [(p["page"], p["clip"], p["t_start"], p["t_end"]) for p in scenes])
    if errors:
        print("\nFAIL：共 %d 个问题" % len(errors))
        for e in errors:
            print("  -", e)
        return 1
    print("\nPASS：全部检查通过")
    return 0


if __name__ == "__main__":
    sys.exit(main())
