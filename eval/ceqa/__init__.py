"""CEQA（Chinese Classroom Evidence QA）评测实现。

模块：
- dataset   加载/校验 JSONL，按 split/clip/task_type 过滤
- metrics   答案匹配、char-F1、tIoU、PageAcc、ECR、CitP、拒答、ECE、延迟
- stats     McNemar 精确检验、bootstrap 95% CI、Holm–Bonferroni
- providers OfflineTemplateProvider / OpenAICompatibleProvider / Judge
- systems   B1—B5 各系统适配器（防御式调用 backend）
- report    由 results.jsonl 生成 summary.md
"""

from . import dataset, metrics, providers, report, stats, systems  # noqa: F401

__all__ = ["dataset", "metrics", "stats", "providers", "systems", "report"]
