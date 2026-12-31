"""交付前的一致性检查：文件存在、行数、JSON 可解析、关键计数与自检。"""
import json
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
ROOT = Path(".")
ok = True


def check(name, cond, detail=""):
    global ok
    print(f"{'PASS' if cond else 'FAIL'}  {name}  {detail}")
    if not cond:
        ok = False


def jl(path):
    p = ROOT / path
    return [json.loads(l) for l in p.read_text(encoding="utf-8").splitlines() if l.strip()]


def js(path):
    return json.loads((ROOT / path).read_text(encoding="utf-8"))


for f in [
    "data/ceqa/ceqa_v0_7.jsonl",
    "data/ceqa/long/ceqa_long_v0_7.jsonl",
    "data/ceqa/splits_v0_7.json",
    "data/ceqa/long_full/scenes_canonical.json",
    "data/ceqa/long_full/page_equivalence.json",
    "data/ceqa/long_full/scripts/build_scenes_canonical.py",
    "data/ceqa/build_v0_7.py",
    "data/ceqa/annotation/second_pass.jsonl",
    "data/ceqa/annotation/build_second_pass.py",
    "data/ceqa/expanded/ceqa_expanded_v2.jsonl",
    "data/ceqa/expanded/ceqa_expanded_v2_report.json",
    "data/ceqa/expanded/build_expanded_v2.py",
    "eval/ceqa/audit_dataset.py",
    "eval/ceqa/agreement.py",
    "eval/results/audit_v1/audit_report.md",
    "eval/results/audit_v1/audit.json",
    "eval/results/audit_v1/manual_verdicts.json",
    "eval/results/audit_v1/agreement.json",
    "docs/ceqa/DATA_V0_7.md",
    "docs/ceqa/ANNOTATION_AGREEMENT.md",
]:
    check(f"exists {f}", (ROOT / f).exists())

short = jl("data/ceqa/ceqa_v0_7.jsonl")
long_ = jl("data/ceqa/long/ceqa_long_v0_7.jsonl")
check("short n=240", len(short) == 240, len(short))
check("long n=120", len(long_) == 120, len(long_))
check("short split unchanged", sum(1 for r in short if r["split"] == "dev") == 83 and sum(1 for r in short if r["split"] == "test") == 157)
check("long split unchanged", sum(1 for r in long_ if r["split"] == "dev") == 53 and sum(1 for r in long_ if r["split"] == "test") == 67)
check("short gold answer untouched", all(r["answer"] for r in short))
check("long gold page all in canonical", all(r["page_in_canonical_index"] for r in long_ if r["page_in_canonical_index"] is not None))
check("long TQ merged time derived", sum(1 for r in long_ if r.get("answer_time_in_merged_sec")) == 30)

canon = js("data/ceqa/long_full/scenes_canonical.json")
eq = js("data/ceqa/long_full/page_equivalence.json")
check("canonical n=122", len(canon) == 122, len(canon))
check("canonical pages unique", len({r["page"] for r in canon}) == 122)
check("eq schema", eq["schema_version"] == "1.0")
check("eq checks all pass", all(c["pass"] for c in eq["checks"]))
check("eq fine_to_coarse n=59", len(eq["fine_to_coarse"]) == 59)
check("probe_late 0 missing", eq["probe_late_check"]["n_gold_page_missing"] == 0)

sp = js("data/ceqa/splits_v0_7.json")
check("splits group dev=173", sp["group_split"]["counts"].get("dev") == 173)
check("splits group test=67", sp["group_split"]["counts"].get("test") == 67)
check("weak label never test", sp["weak_label_policy"]["never_evaluate"] is True)

sec = jl("data/ceqa/annotation/second_pass.jsonl")
check("second_pass n=277", len(sec) == 277, len(sec))
check("second_pass not verified", all(r["verified"] is False for r in sec))
check("second_pass annotator", all(r["annotator"] == "agent_v2" for r in sec))
check("second_pass notes state AI", all("不是人工" in r["notes"] or "AI 二次标注" in r["notes"] for r in sec))
check("second_pass blind", all(r["blind"] is True for r in sec))

exp = jl("data/ceqa/expanded/ceqa_expanded_v2.jsonl")
check("expanded n=47", len(exp) == 47, len(exp))
check("expanded weak_label", all(r["weak_label"] is True for r in exp))
check("expanded split train only", all(r["split"] == "train" for r in exp))
check("expanded no TQ", all(r["task_type"] != "TQ" for r in exp))
check("expanded pages in canonical", all(r["page_in_canonical_index"] for r in exp))

ag = js("eval/results/audit_v1/agreement.json")
check("agreement n=277", ag["summary"]["all"]["n"] == 277)
check("k kappa present", ag["summary"]["all"]["answerability"]["kappa"] is not None)
au = js("eval/results/audit_v1/audit.json")
check("audit manual_check 63", au["manual_check"]["n_items"] == 63)
check("audit unsupported short", abs(au["datasets"]["ceqa_v0_6"]["support_rate"]["unsupported"] - 0.2709677419354839) < 1e-9)
check("audit uq 0 flagged", au["datasets"]["ceqa_v0_6"]["uq_rate"]["flagged"] == 0 and au["datasets"]["ceqa_long"]["uq_rate"]["flagged"] == 0)

print()
print("ALL PASS" if ok else "SOME CHECKS FAILED")
sys.exit(0 if ok else 1)
