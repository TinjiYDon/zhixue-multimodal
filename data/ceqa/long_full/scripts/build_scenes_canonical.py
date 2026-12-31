# -*- coding: utf-8 -*-
"""构建 canonical 页号空间（粗页优先去重）+ 页等价映射。

背景（详见 `docs/ceqa/DATA_V0_7.md` 与 `eval/results/audit_v1/audit_report.md` §1）：
`data/ceqa/long_full/scenes_full_union.json` 把两套页号空间拼在一起 ——
粗页 7—29（来自 `long/scenes_long.json`，各讲前 300s，~64s/页，有真实 OCR）
与细页 100—257（来自 `long_full/scenes_full.json`，全片 25s/抽帧，11 页无 OCR）。
两条空间覆盖同一段视频，于是同一张幻灯片在索引里有两份副本，页检索必然在
“命中细页却被判错”上系统性掉分（实测 PageAcc@1 9.1% vs 去重后 36.4%）。

本脚本实现**变体 A：粗页优先去重**
    细页若与任一粗页时间重叠 > 0 → 视为同一幻灯片的重复副本，丢弃细页、保留粗页；
    不重叠的细页保留（覆盖粗页没覆盖的后段）。
产物：
    data/ceqa/long_full/scenes_canonical.json      122 个节点（23 粗 + 99 细），页号唯一、时刻不重叠
    data/ceqa/long_full/page_equivalence.json      细→粗 / 粗→细 等价映射 + 重叠秒数 + 统计 + 自检结果

**这是由时间重叠推导的等价关系，不是人工重标**：它只说明“两页覆盖同一段视频时间”。

用法（仓库根目录）：:

    backend/.venv/Scripts/python.exe data/ceqa/long_full/scripts/build_scenes_canonical.py
    ... --check-probe data/ceqa/long_full/probe_late.jsonl      # 额外核对探针 gold page 是否仍在节点集合内
    ... --validate-only                                         # 只校验已写出的 page_equivalence.json
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
DATA_LONG_FULL = HERE.parent
REPO_ROOT = HERE.parents[2]
UNION = DATA_LONG_FULL / "scenes_full_union.json"
OUT_SCENES = DATA_LONG_FULL / "scenes_canonical.json"
OUT_EQ = DATA_LONG_FULL / "page_equivalence.json"
CST = timezone(timedelta(hours=8))

SCHEMA_VERSION = "1.0"
REQUIRED_EQ_KEYS = {
    "schema_version", "generated_at", "generator", "source", "rule", "spaces",
    "fine_to_coarse", "fine_to_coarse_overlap_sec", "coarse_to_fine",
    "canonical_pages", "removed_fine_pages", "kept_fine_pages", "stats", "checks",
}


def now_iso() -> str:
    return datetime.now(CST).isoformat(timespec="seconds")


def read_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path: Path, obj) -> None:
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


def overlap(a0: float, a1: float, b0: float, b1: float) -> float:
    return max(0.0, min(a1, b1) - max(a0, b0))


def build() -> tuple[list[dict], dict]:
    scenes = read_json(UNION)
    # 用字段判定空间，不依赖 page 数值区间：粗页有 source_clip，细页没有
    coarse = [s for s in scenes if s.get("source_clip")]
    fine = [s for s in scenes if not s.get("source_clip")]
    coarse_pages = sorted(int(s["page"]) for s in coarse)
    fine_pages = sorted(int(s["page"]) for s in fine)

    alias: dict[int, int] = {}
    alias_ov: dict[int, float] = {}
    alias_detail: dict[int, dict] = {}
    kept_fine: list[dict] = []
    for f in fine:
        best_page, best_ov = None, 0.0
        for c in coarse:
            ov = overlap(f["t_start"], f["t_end"], c["t_start"], c["t_end"])
            if ov > best_ov:
                best_page, best_ov = int(c["page"]), ov
        if best_page is not None and best_ov > 0:
            alias[int(f["page"])] = best_page
            alias_ov[int(f["page"])] = best_ov
            alias_detail[int(f["page"])] = {
                "t_start": float(f["t_start"]),
                "t_end": float(f["t_end"]),
                "overlap_sec": round(best_ov, 3),
            }
        else:
            kept_fine.append(f)

    canonical = sorted(list(coarse) + kept_fine, key=lambda s: (float(s["t_start"]), int(s["page"])))
    coarse_to_fine: dict[str, list[int]] = {str(p): [] for p in coarse_pages}
    for fp, cp in sorted(alias.items()):
        coarse_to_fine[str(cp)].append(fp)

    # ---------------- 自检（不靠约定，逐条算出真假）
    pages = [int(s["page"]) for s in canonical]
    spans = [(float(s["t_start"]), float(s["t_end"])) for s in canonical]
    dup_page = sorted({p for p in pages if pages.count(p) > 1})
    exact_dup_time = []
    pair_overlaps = []
    for i in range(len(spans)):
        for j in range(i + 1, len(spans)):
            ov = overlap(spans[i][0], spans[i][1], spans[j][0], spans[j][1])
            if ov > 0:
                pair_overlaps.append(
                    {"a": pages[i], "b": pages[j], "overlap_sec": round(ov, 3)}
                )
            if abs(spans[i][0] - spans[j][0]) < 1e-6 and abs(spans[i][1] - spans[j][1]) < 1e-6:
                exact_dup_time.append((pages[i], pages[j]))
    ordered = all(spans[k][1] <= spans[k + 1][0] + 1e-6 for k in range(len(spans) - 1))
    checks = [
        {"name": "canonical_node_count==122", "pass": len(canonical) == 122, "value": len(canonical)},
        {"name": "coarse_count==23", "pass": len(coarse) == 23, "value": len(coarse)},
        {"name": "fine_kept==99", "pass": len(kept_fine) == 99, "value": len(kept_fine)},
        {"name": "fine_aliased==59", "pass": len(alias) == 59, "value": len(alias)},
        {"name": "input_nodes==181", "pass": len(scenes) == 181, "value": len(scenes)},
        {"name": "page_ids_unique", "pass": not dup_page, "value": dup_page},
        {"name": "no_exact_duplicate_time_span", "pass": not exact_dup_time, "value": exact_dup_time[:5]},
        {"name": "no_two_nodes_overlap_in_time", "pass": not pair_overlaps, "value": pair_overlaps[:8]},
        {"name": "sorted_by_start", "pass": ordered, "value": ordered},
        {
            "name": "every_fine_page_accounted",
            "pass": sorted(list(alias) + [int(s["page"]) for s in kept_fine]) == fine_pages,
            "value": len(fine_pages),
        },
        {
            "name": "alias_target_is_coarse",
            "pass": all(v in set(coarse_pages) for v in alias.values()),
            "value": len(alias),
        },
        {
            "name": "every_alias_overlap_positive",
            "pass": all(v > 0 for v in alias_ov.values()),
            "value": min(alias_ov.values()) if alias_ov else None,
        },
    ]

    stats = {
        "n_input": len(scenes),
        "n_coarse": len(coarse),
        "n_fine": len(fine),
        "n_fine_aliased": len(alias),
        "n_fine_kept": len(kept_fine),
        "n_canonical": len(canonical),
        "reduction_pct": round(100 * (1 - len(canonical) / len(scenes)), 2),
        "coarse_mean_page_sec": round(
            sum(float(s["t_end"]) - float(s["t_start"]) for s in coarse) / len(coarse), 2
        ),
        "fine_mean_page_sec": round(
            sum(float(s["t_end"]) - float(s["t_start"]) for s in fine) / len(fine), 2
        ),
        "canonical_mean_page_sec": round(
            sum(b - a for a, b in spans) / len(spans), 2
        ),
        "alias_overlap_sec_min": round(min(alias_ov.values()), 3) if alias_ov else None,
        "alias_overlap_sec_total": round(sum(alias_ov.values()), 2),
    }
    eq = {
        "schema_version": SCHEMA_VERSION,
        "generated_at": now_iso(),
        "generator": "data/ceqa/long_full/scripts/build_scenes_canonical.py",
        "source": "data/ceqa/long_full/scenes_full_union.json",
        "rule": (
            "fine page (no source_clip field) aliases the coarse page (source_clip present) with the "
            "largest positive time overlap; overlapping fine pages are DROPPED from canonical "
            "(variant A: coarse-first dedup). Derived from time overlap, NOT human re-annotation."
        ),
        "spaces": {
            "coarse": {"pages": coarse_pages, "source": "data/ceqa/long/scenes_long.json", "n": len(coarse)},
            "fine": {"pages": fine_pages, "source": "data/ceqa/long_full/scenes_full.json", "n": len(fine)},
            "canonical": {"pages": pages, "file": "data/ceqa/long_full/scenes_canonical.json", "n": len(canonical)},
        },
        "fine_to_coarse": {str(k): v for k, v in sorted(alias.items())},
        "fine_to_coarse_overlap_sec": {str(k): round(v, 3) for k, v in sorted(alias_ov.items())},
        "fine_to_coarse_detail": {str(k): v for k, v in sorted(alias_detail.items())},
        "coarse_to_fine": {k: sorted(v) for k, v in coarse_to_fine.items()},
        "canonical_pages": pages,
        "removed_fine_pages": sorted(alias),
        "kept_fine_pages": sorted(int(s["page"]) for s in kept_fine),
        "stats": stats,
        "checks": checks,
    }
    return canonical, eq


def validate(eq: dict) -> list[str]:
    """page_equivalence.json 的 schema + 一致性校验，返回错误列表（空 = 通过）。"""
    errors: list[str] = []
    missing = REQUIRED_EQ_KEYS - set(eq)
    if missing:
        errors.append(f"缺少必需字段: {sorted(missing)}")
        return errors
    if eq["schema_version"] != SCHEMA_VERSION:
        errors.append(f"schema_version={eq['schema_version']!r} != {SCHEMA_VERSION!r}")
    f2c = eq["fine_to_coarse"]
    ov = eq["fine_to_coarse_overlap_sec"]
    c2f = eq["coarse_to_fine"]
    coarse_pages = set(eq["spaces"]["coarse"]["pages"])
    fine_pages = set(eq["spaces"]["fine"]["pages"])
    canon_pages = eq["canonical_pages"]
    if not isinstance(f2c, dict) or not isinstance(ov, dict) or not isinstance(c2f, dict):
        errors.append("fine_to_coarse / overlap / coarse_to_fine 必须是对象")
        return errors
    if set(f2c) != set(ov):
        errors.append("fine_to_coarse 与 fine_to_coarse_overlap_sec 的键不一致")
    if not set(f2c) <= set(map(str, fine_pages)):
        errors.append("fine_to_coarse 的键含有非细页号")
    if not set(f2c.values()) <= coarse_pages:
        errors.append("fine_to_coarse 的目标不是粗页号")
    if any(float(v) <= 0 for v in ov.values()):
        errors.append("存在重叠秒数 <= 0 的等价映射")
    # coarse_to_fine 必须与 fine_to_coarse 互逆
    inv: dict[str, list[int]] = {}
    for f, c in f2c.items():
        inv.setdefault(str(c), []).append(int(f))
    inv = {k: sorted(v) for k, v in inv.items()}
    expect = {k: inv.get(k, []) for k in [str(p) for p in sorted(coarse_pages)]}
    if {k: sorted(v) for k, v in c2f.items()} != expect:
        errors.append("coarse_to_fine 与 fine_to_coarse 不互逆")
    if sorted(eq["removed_fine_pages"]) != sorted(int(k) for k in f2c):
        errors.append("removed_fine_pages 与 fine_to_coarse 键不一致")
    if sorted(canon_pages) != sorted(sorted(coarse_pages) + sorted(eq["kept_fine_pages"])):
        errors.append("canonical_pages != 粗页 ∪ 保留细页")
    if not set(eq["kept_fine_pages"]) <= fine_pages:
        errors.append("kept_fine_pages 含非细页号")
    if set(eq["kept_fine_pages"]) & set(map(int, f2c)):
        errors.append("同一细页既被保留又被映射")
    if len(set(canon_pages)) != len(canon_pages):
        errors.append("canonical_pages 有重复")
    st = eq["stats"]
    if st["n_canonical"] != len(canon_pages) or st["n_fine_aliased"] != len(f2c):
        errors.append("stats 与映射表计数不一致")
    if st["n_coarse"] + st["n_fine_kept"] != st["n_canonical"]:
        errors.append("stats: coarse + fine_kept != canonical")
    for chk in eq["checks"]:
        if not chk.get("pass"):
            errors.append(f"自检项未通过: {chk['name']} = {chk.get('value')!r}")
    return errors


def check_probe(eq: dict, probe_path: Path) -> dict:
    """核对 probe_late 的 gold page 是否仍存在于 canonical 节点集合内。"""
    if not probe_path.exists():
        return {"checked": False, "reason": f"missing {probe_path}"}
    rows = [json.loads(l) for l in probe_path.read_text(encoding="utf-8").splitlines() if l.strip()]
    canon = set(eq["canonical_pages"])
    alias = {int(k): v for k, v in eq["fine_to_coarse"].items()}
    missing, aliased, ok = [], [], 0
    for r in rows:
        pages = [e.get("page") for e in (r.get("evidence") or []) if e.get("page") is not None]
        bad = [p for p in pages if int(p) not in canon]
        if not bad:
            ok += 1
        elif all(int(p) in alias for p in bad):
            aliased.append({"id": r.get("id"), "pages": bad, "alias_to": [alias[int(p)] for p in bad]})
        else:
            missing.append({"id": r.get("id"), "pages": bad})
    return {
        "checked": True,
        "file": str(probe_path.relative_to(REPO_ROOT)).replace("\\", "/"),
        "n_items": len(rows),
        "n_gold_pages_all_in_canonical": ok,
        "n_gold_page_aliased": len(aliased),
        "n_gold_page_missing": len(missing),
        "aliased_items": aliased,
        "missing_items": missing,
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="构建 canonical 页号空间（粗页优先去重）与页等价映射")
    ap.add_argument("--union", default=str(UNION))
    ap.add_argument("--out-scenes", default=str(OUT_SCENES))
    ap.add_argument("--out-eq", default=str(OUT_EQ))
    ap.add_argument("--check-probe", default=str(DATA_LONG_FULL / "probe_late.jsonl"))
    ap.add_argument("--validate-only", action="store_true", help="不重建，只校验已写出的 page_equivalence.json")
    ap.add_argument("--strict", action="store_true", help="自检/校验失败时以非 0 退出")
    args = ap.parse_args(argv)

    eq_path = Path(args.out_eq)
    if args.validate_only:
        if not eq_path.exists():
            print(f"[canonical] {eq_path} 不存在")
            return 2
        eq = read_json(eq_path)
        errs = validate(eq)
        for e in errs:
            print(f"[validate] FAIL {e}")
        print(f"[validate] {'PASS' if not errs else 'FAIL'} ({len(errs)} errors)")
        return 1 if (errs and args.strict) else 0

    canonical, eq = build()
    probe = check_probe(eq, Path(args.check_probe))
    eq["probe_late_check"] = probe

    write_json(Path(args.out_scenes), canonical)
    errs = validate(eq)
    write_json(eq_path, eq)

    for chk in eq["checks"]:
        print(f"[check] {'PASS' if chk['pass'] else 'FAIL'} {chk['name']} = {chk['value']!r}")
    print(f"[canonical] {eq['stats']}")
    print(f"[canonical] wrote {Path(args.out_scenes)} ({len(canonical)} nodes)")
    print(f"[canonical] wrote {eq_path}")
    if probe.get("checked"):
        print(
            f"[probe] n={probe['n_items']} 全部命中 canonical={probe['n_gold_pages_all_in_canonical']} "
            f"仅经别名={probe['n_gold_page_aliased']} 丢失={probe['n_gold_page_missing']}"
        )
    for e in errs:
        print(f"[validate] FAIL {e}")
    print(f"[validate] {'PASS' if not errs else 'FAIL'} ({len(errs)} errors)")
    if args.strict and (errs or not all(c["pass"] for c in eq["checks"])):
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
