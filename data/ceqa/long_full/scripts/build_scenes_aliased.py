"""变体 B（消融用）：不删节点，只把细页号重映射到粗页号，保留 25s 时间粒度。

与变体 A（`build_scenes_canonical.py`，删掉重复细页 → 122 节点）构成对照实验：
- A：页号唯一、索引更小、PageAcc 更高，但时间粒度退回 ~64s（tIoU −3.6pp）
- B：保留 181 节点与 25s 粒度、ECR/tIoU 略好，但 PageAcc 略低

结论见 `docs/ceqa/DATA_V0_7.md` §2.4 与 `docs/ceqa/OPTIMIZATION_REPORT_2026-11.md` §1.2。
本脚本只读官方等价映射，产物写回 `data/ceqa/long_full/scenes_aliased.json`。

用法：
    backend\\.venv\\Scripts\\python.exe data\\ceqa\\long_full\\scripts\\build_scenes_aliased.py
"""

from __future__ import annotations

import json
from pathlib import Path

REPO = Path(__file__).resolve().parents[4]
LONG_FULL = REPO / "data" / "ceqa" / "long_full"
SRC = LONG_FULL / "scenes_full_union.json"
EQ = LONG_FULL / "page_equivalence.json"
OUT = LONG_FULL / "scenes_aliased.json"


def main() -> int:
    if not EQ.exists():
        raise SystemExit(f"缺少等价映射：{EQ}（先跑 build_scenes_canonical.py）")
    eq = json.loads(EQ.read_text(encoding="utf-8"))
    fine_to_coarse = eq.get("fine_to_coarse") or {}
    alias = {int(k): int(v) for k, v in fine_to_coarse.items()}

    scenes = json.loads(SRC.read_text(encoding="utf-8"))
    out = []
    for s in scenes:
        t = dict(s)
        p = t.get("page")
        if p in alias:
            t["page_raw"] = p
            t["page"] = alias[p]
        out.append(t)
    out.sort(key=lambda s: (s["t_start"], s["page"]))
    OUT.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"nodes kept={len(out)} (aliased {len(alias)} fine pages onto coarse ids) -> {OUT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
