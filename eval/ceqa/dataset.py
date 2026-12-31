"""CEQA v0.5 JSONL 数据加载与校验。

每题字段（与 R/data/ceqa/README.md 对齐，允许额外字段）：
    id, clip, course_title, task_type(FQ|TQ|CMQ|MQ|UQ), question, answer,
    evidence[{t_start,t_end,page?}], answerable(bool), difficulty,
    split(dev|test), annotator, verified, notes

校验策略：
- 硬错误（抛 DatasetValidationError）：JSON 不可解析、id 缺失/重复、
  question/answer 缺失、task_type/split 非法、时间区间非法、UQ 带 evidence
- 软警告（收集后返回）：非 UQ 但 evidence 为空、answerable 与 task_type 不一致、
  verified=False（草案数据）等
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable, Sequence

TASK_TYPES = ("FQ", "TQ", "CMQ", "MQ", "UQ")
SPLITS = ("dev", "test")
DIFFICULTIES = ("easy", "medium", "hard")


class DatasetValidationError(ValueError):
    """数据集硬校验失败（信息含题号与字段）。"""


@dataclass
class CeqaItem:
    raw: dict
    warnings: list[str] = field(default_factory=list)

    # 便捷访问
    @property
    def id(self) -> str:
        return str(self.raw.get("id", ""))

    @property
    def clip(self) -> str:
        return str(self.raw.get("clip", ""))

    @property
    def task_type(self) -> str:
        return str(self.raw.get("task_type", ""))

    @property
    def split(self) -> str:
        return str(self.raw.get("split", ""))

    @property
    def question(self) -> str:
        return str(self.raw.get("question", ""))

    @property
    def answer(self) -> str:
        return str(self.raw.get("answer", ""))

    @property
    def evidence(self) -> list[dict]:
        return list(self.raw.get("evidence") or [])

    @property
    def answerable(self) -> bool:
        return bool(self.raw.get("answerable", self.task_type != "UQ"))

    def to_dict(self) -> dict:
        return dict(self.raw)


def _read_jsonl(path: Path) -> list[dict]:
    rows: list[dict] = []
    with path.open("r", encoding="utf-8-sig") as f:
        for lineno, line in enumerate(f, start=1):
            text = line.strip()
            if not text:
                continue
            try:
                obj = json.loads(text)
            except json.JSONDecodeError as exc:
                raise DatasetValidationError(f"{path.name}:{lineno} JSON 解析失败: {exc}") from exc
            if not isinstance(obj, dict):
                raise DatasetValidationError(f"{path.name}:{lineno} 每行必须是 JSON 对象")
            rows.append(obj)
    return rows


def validate_item(raw: dict, *, index: int = 0) -> CeqaItem:
    """校验单题；返回 CeqaItem（warnings 记录软问题）。"""
    where = f"第 {index + 1} 题(id={raw.get('id')!r})"
    item = CeqaItem(raw=raw)

    item_id = str(raw.get("id") or "").strip()
    if not item_id:
        raise DatasetValidationError(f"{where}: 缺少 id")
    clip = str(raw.get("clip") or "").strip()
    if not clip:
        raise DatasetValidationError(f"{where}: 缺少 clip")
    task_type = str(raw.get("task_type") or "").strip().upper()
    if task_type not in TASK_TYPES:
        raise DatasetValidationError(f"{where}: task_type={task_type!r} 不在 {TASK_TYPES}")
    split = str(raw.get("split") or "").strip().lower()
    if split not in SPLITS:
        raise DatasetValidationError(f"{where}: split={split!r} 不在 {SPLITS}")
    question = str(raw.get("question") or "").strip()
    if not question:
        raise DatasetValidationError(f"{where}: 缺少 question")
    answer = str(raw.get("answer") or "").strip()
    if not answer:
        raise DatasetValidationError(f"{where}: 缺少 answer")

    evidence = raw.get("evidence") or []
    if not isinstance(evidence, list):
        raise DatasetValidationError(f"{where}: evidence 必须是列表")
    for j, ev in enumerate(evidence):
        if not isinstance(ev, dict):
            raise DatasetValidationError(f"{where}: evidence[{j}] 必须是对象")
        try:
            t0 = float(ev.get("t_start"))
            t1 = float(ev.get("t_end"))
        except (TypeError, ValueError) as exc:
            raise DatasetValidationError(f"{where}: evidence[{j}] t_start/t_end 非数值") from exc
        if t0 < 0 or t1 < 0:
            raise DatasetValidationError(f"{where}: evidence[{j}] 时间为负 ({t0}, {t1})")
        if t1 < t0:
            raise DatasetValidationError(f"{where}: evidence[{j}] t_end < t_start ({t0}, {t1})")
        page = ev.get("page")
        if page is not None:
            try:
                if int(page) < 1:
                    raise ValueError
            except (TypeError, ValueError) as exc:
                raise DatasetValidationError(f"{where}: evidence[{j}] page 非法: {page!r}") from exc

    if task_type == "UQ":
        if evidence:
            raise DatasetValidationError(f"{where}: UQ 题不允许带 evidence")
        if raw.get("answerable") not in (False, 0, "false", "False"):
            if raw.get("answerable") is not None:
                raise DatasetValidationError(f"{where}: UQ 题 answerable 必须为 false")
            raw["answerable"] = False
            item.warnings.append(f"{item_id}: UQ 未显式写 answerable=false，已按 UQ 补为 false")
    else:
        if raw.get("answerable") is False:
            item.warnings.append(f"{item_id}: 非 UQ 题 answerable=false（将不计入 AnsAcc，仅计入误拒率）")
        if not evidence:
            item.warnings.append(f"{item_id}: 非 UQ 题 evidence 为空（ECR/CitP/tIoU 不参与统计）")

    difficulty = str(raw.get("difficulty") or "").strip().lower()
    if difficulty and difficulty not in DIFFICULTIES:
        item.warnings.append(f"{item_id}: difficulty={difficulty!r} 非标准值，保留原值")
    if raw.get("verified") is False:
        item.warnings.append(f"{item_id}: verified=false（草案数据，引用时需注明）")
    course_title = raw.get("course_title")
    if not course_title:
        item.warnings.append(f"{item_id}: 缺少 course_title（非必需）")
    return item


def load_items(
    path: str | Path,
    *,
    split: str | None = None,
    clips: Sequence[str] | None = None,
    task_types: Sequence[str] | None = None,
) -> tuple[list[CeqaItem], list[str]]:
    """加载并校验 JSONL，支持按 split/clip/task_type 过滤。

    返回 (items, warnings)。硬错误抛 DatasetValidationError。
    """
    path = Path(path)
    if not path.exists():
        raise FileNotFoundError(f"数据集不存在: {path}")
    rows = _read_jsonl(path)
    if not rows:
        raise DatasetValidationError(f"{path} 为空")
    items: list[CeqaItem] = []
    warnings: list[str] = []
    seen: dict[str, int] = {}
    for i, raw in enumerate(rows):
        item = validate_item(raw, index=i)
        if item.id in seen:
            raise DatasetValidationError(f"id 重复: {item.id!r}（第 {seen[item.id] + 1} 与第 {i + 1} 行）")
        seen[item.id] = i
        items.append(item)
        warnings.extend(item.warnings)

    if split and split != "all":
        items = [it for it in items if it.split == split]
    if clips:
        wanted = {c.strip() for c in clips if c and c.strip()}
        items = [it for it in items if it.clip in wanted]
    if task_types:
        wanted_t = {t.strip().upper() for t in task_types if t and t.strip()}
        items = [it for it in items if it.task_type in wanted_t]
    # 稳定顺序：按 id 排序，保证 --limit 与配对检验可复现
    items.sort(key=lambda it: it.id)
    return items, warnings


def filter_items(
    items: Iterable[CeqaItem],
    *,
    split: str | None = None,
    clips: Sequence[str] | None = None,
    task_types: Sequence[str] | None = None,
    limit: int | None = None,
) -> list[CeqaItem]:
    out = list(items)
    if split and split != "all":
        out = [it for it in out if it.split == split]
    if clips:
        wanted = {c.strip() for c in clips if c and c.strip()}
        out = [it for it in out if it.clip in wanted]
    if task_types:
        wanted_t = {t.strip().upper() for t in task_types if t and t.strip()}
        out = [it for it in out if it.task_type in wanted_t]
    if limit is not None:
        if limit <= 0:
            raise ValueError("limit 必须为正整数")
        out = out[:limit]
    return out


def file_sha256(path: str | Path, *, max_bytes: int | None = None) -> str:
    h = hashlib.sha256()
    with Path(path).open("rb") as f:
        read = 0
        while True:
            chunk = f.read(1 << 20)
            if not chunk:
                break
            h.update(chunk)
            read += len(chunk)
            if max_bytes is not None and read >= max_bytes:
                break
    return h.hexdigest()


def distribution(items: Sequence[CeqaItem]) -> dict:
    """题量分布（task_type / split / clip / answerable），用于 summary 的数据指纹。"""
    out: dict[str, dict[str, int]] = {"task_type": {}, "split": {}, "clip": {}, "answerable": {}}
    for it in items:
        out["task_type"][it.task_type] = out["task_type"].get(it.task_type, 0) + 1
        out["split"][it.split] = out["split"].get(it.split, 0) + 1
        out["clip"][it.clip] = out["clip"].get(it.clip, 0) + 1
        key = "true" if it.answerable else "false"
        out["answerable"][key] = out["answerable"].get(key, 0) + 1
    return out


def clip_list(items: Sequence[CeqaItem]) -> list[str]:
    return sorted({it.clip for it in items})
