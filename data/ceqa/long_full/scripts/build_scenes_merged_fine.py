"""变体 C（**负结果消融，不采用**）：统一到细页空间 + 把粗页 OCR 合并进细页。

结论：PageAcc 14.5%/16.4%、ECR 0.609，均劣于变体 A（36.4%/40.0%、0.655）。
原因：细页是 25s 抽帧，把 gold 从 64s 的真实幻灯片重派到抽帧页后，"指对页"变成更细更难的目标；
且 17 个细页合并粗页 OCR 后节点文本变长、排序被稀释。
**页粒度更细 ≠ 页命中更高** —— 保留此脚本是为了让这个反直觉结论可复算。

产物（写回 data/ceqa/long_full/ 与临时数据集目录）：
  scenes_merged_fine.json       158 节点（23 粗页合并入细页后删除）
  ceqa_long_finepage.jsonl      把 gold page 按时间重叠重派到细页空间
  page_equivalence_fine.json    粗→细映射与统计

注意：`ceqa_long_finepage.jsonl` 是**消融用的临时题库**，不是正式数据集；
正式题库的页口径以变体 A（`scenes_canonical.json` + `ceqa_long_v0_7.jsonl`）为准。
"""
from __future__ import annotations

import json
from pathlib import Path

REPO = Path(__file__).resolve().parents[4]
LONG_FULL = REPO / "data" / "ceqa" / "long_full"
UNION = LONG_FULL / "scenes_full_union.json"
DS = REPO / "data/ceqa/long/ceqa_long.jsonl"
OUT = LONG_FULL


def ov(a0, a1, b0, b1):
    return max(0.0, min(a1, b1) - max(a0, b0))


scenes = json.loads(UNION.read_text(encoding="utf-8"))
coarse = [s for s in scenes if s.get("source_clip")]
fine = [s for s in scenes if not s.get("source_clip")]

# 粗页 -> 最大重叠细页
coarse_to_fine: dict[int, int] = {}
for c in coarse:
    best, best_ov = None, 0.0
    for f in fine:
        o = ov(c["t_start"], c["t_end"], f["t_start"], f["t_end"])
        if o > best_ov:
            best, best_ov = f["page"], o
    if best is not None and best_ov > 0:
        coarse_to_fine[c["page"]] = best

# 合并：细页吸收粗页文本
fine_by_page = {f["page"]: dict(f) for f in fine}
merged_notes = []
for c in coarse:
    fp = coarse_to_fine.get(c["page"])
    if fp is None:
        continue
    f = fine_by_page[fp]
    c_ocr = (c.get("ocr_text") or "").strip()
    f_ocr = (f.get("ocr_text") or "").strip()
    if len(c_ocr) > len(f_ocr):
        f["ocr_text"] = c_ocr
        merged_notes.append((fp, c["page"], len(c_ocr)))
    # title/summary/bullets：粗页更像"幻灯片标题层"，非空则补
    for k in ("title", "summary"):
        cv = (c.get(k) or "").strip()
        fv = (f.get(k) or "").strip()
        if cv and (not fv or fv.startswith("场景")):
            f[k] = cv
    if c.get("bullets") and not f.get("bullets"):
        f["bullets"] = c["bullets"]
    f["merged_from_coarse_page"] = c["page"]

merged = sorted(fine_by_page.values(), key=lambda s: (s["t_start"], s["page"]))
(OUT / "scenes_merged_fine.json").write_text(json.dumps(merged, ensure_ascii=False, indent=1), encoding="utf-8")

# gold page 重派生：粗 -> 覆盖 gold 时间窗、重叠最大的细页
out_rows = []
n_changed = 0
for line in DS.read_text(encoding="utf-8").splitlines():
    if not line.strip():
        continue
    it = json.loads(line)
    evs = it.get("evidence") or []
    if evs and evs[0].get("page") is not None and evs[0].get("t_start") is not None:
        t0, t1 = float(evs[0]["t_start"]), float(evs[0]["t_end"])
        cands = [(ov(t0, t1, f["t_start"], f["t_end"]), f["page"]) for f in fine]
        cands = [c for c in cands if c[0] > 0]
        if cands:
            cands.sort(reverse=True)
            it["page_coarse"] = evs[0]["page"]
            it["evidence"][0]["page"] = cands[0][1]
            it["page_derivation"] = "from_time_overlap"
            it["page_candidates"] = [p for _, p in cands]
            if cands[0][1] != it["page_coarse"]:
                n_changed += 1
    out_rows.append(it)

(OUT / "ceqa_long_finepage.jsonl").write_text(
    "\n".join(json.dumps(r, ensure_ascii=False) for r in out_rows) + "\n", encoding="utf-8"
)

(OUT / "page_equivalence_fine.json").write_text(
    json.dumps(
        {
            "coarse_to_fine": {str(k): v for k, v in sorted(coarse_to_fine.items())},
            "n_union": len(scenes),
            "n_coarse": len(coarse),
            "n_fine": len(fine),
            "n_merged_nodes": len(merged),
            "n_ocr_enriched": len(merged_notes),
            "n_items_page_rederived": n_changed,
        },
        ensure_ascii=False,
        indent=1,
    ),
    encoding="utf-8",
)

print(f"union={len(scenes)} -> merged_fine={len(merged)} (coarse {len(coarse)} merged into fine)")
print(f"OCR enriched frames: {len(merged_notes)}  sample={merged_notes[:5]}")
print(f"items whose gold page moved coarse->fine: {n_changed}/120")
