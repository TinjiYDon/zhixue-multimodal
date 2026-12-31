# -*- coding: utf-8 -*-
"""Retrain the learned reranker with 459 weak-labeled auto expansions.

Human test sets are untouched. The auto rows are training-only weak supervision
(`annotator=auto_weak`, `verified=false`); do not report them as human double annotation.
"""
from __future__ import annotations
import json, sys
from pathlib import Path
import numpy as np
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"backend")); sys.path.insert(0,str(ROOT))
from eval.ceqa import learned_reranker as lr, retrieval, systems

OUT=ROOT/"eval"/"results"/"ltr_expanded_v1"
def read(p): return [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines() if x.strip()]

def main():
    OUT.mkdir(parents=True,exist_ok=True)
    v06=read(ROOT/"data/ceqa/ceqa_v0_6.jsonl"); long=read(ROOT/"data/ceqa/long/ceqa_long.jsonl")
    auto=read(ROOT/"data/ceqa/expanded/ceqa_expanded_auto.jsonl")
    rv=systems.AssetResolver(ROOT)
    rl=systems.AssetResolver(ROOT,transcripts_dirs=[ROOT/"data/ceqa/long/transcripts"],scenes_path=ROOT/"data/ceqa/long_full/scenes_full_union.json")
    idx={}
    for r in v06:
        if r["clip"] not in idx:
            idx[r["clip"]]=retrieval.HybridIndex(rv.resolve_clip(r["clip"]),embedder=retrieval.EmbeddingClient(),top_k=50,neighbor=0)
    idx["long_course"]=retrieval.HybridIndex(rl.resolve_clip("long_course"),embedder=retrieval.EmbeddingClient(),top_k=50,neighbor=0)
    def prep(rows, max_asr=350):
        out=[]
        for r in rows:
            gold=r.get("evidence") or []
            if not r.get("answerable",True) or not gold: continue
            pool=lr.candidate_pool(idx[r["clip"]],r["question"],max_asr=max_asr)
            out.append({"id":r["id"],"clip":r["clip"],"task_type":r.get("task_type"),"question":r["question"],"gold":gold,
                        "pool":pool,"X":np.asarray([c.features for c in pool],float),
                        "y":np.asarray([1 if lr._match(c.ev,gold) else 0 for c in pool],float),
                        "baseline":idx[r["clip"]].search(r["question"],top_k=8)})
        return out
    vdev=prep([r for r in v06 if r.get("split")=="dev"],200)
    vtest=prep([r for r in v06 if r.get("split")=="test"],200)
    ldev=prep([r for r in long if r.get("split")=="dev"],350)
    ltest=prep([r for r in long if r.get("split")=="test"],350)
    atrain=prep(auto,350)
    train=vdev+ldev+atrain
    print("n",len(vdev),len(vtest),len(ldev),len(ltest),len(atrain),flush=True)
    X=np.vstack([q["X"] for q in train]); y=np.concatenate([q["y"] for q in train])
    groups=[]
    for g,q in enumerate(train): groups.extend([g]*len(q["y"]))
    model=lr.PairwiseRanker(lr=.02,epochs=300,l2=.05,neg_per_pos=8,seed=42,freeze_base=True).fit(X,y,groups)
    model.save(OUT/"model.json")
    def ev(data):
        recs=[]
        for q in data:
            pred=lr.select_topk(q["pool"],model.score(q["X"]),8)
            recs.append({"baseline":lr.retrieval_metrics(q["baseline"],q["gold"]),"ltr":lr.retrieval_metrics(pred,q["gold"])})
        return {"n":len(recs),"baseline":lr.aggregate([r["baseline"] for r in recs]),"ltr":lr.aggregate([r["ltr"] for r in recs])}
    res={"train_v06_dev":len(vdev),"train_long_dev":len(ldev),"train_auto":len(atrain),"v06_test":ev(vtest),"long_test":ev(ltest)}
    (OUT/"metrics.json").write_text(json.dumps(res,ensure_ascii=False,indent=2),encoding="utf-8")
    lines=["# LTR retrained with weak auto expansion","",f"- train: v0.6 dev {len(vdev)} + long dev {len(ldev)} + auto weak {len(atrain)}","- test: human test only; auto data never in test","",
           "| set | system | Hit@8 | ECR | tIoU@0.3 | PageAcc@1 |","|---|---|---:|---:|---:|---:|"]
    for split in ["v06_test","long_test"]:
        for key,label in [("baseline","fixed search"),("ltr","LTR+auto")]:
            m=res[split][key]
            lines.append(f"| {split} | {label} | {m['hit8']:.3f} | {m['ecr']:.3f} | {m['tiou_hit']:.3f} | {m['pageacc']:.3f} |")
    lines += ["","Caveat: auto labels are weak supervision, not human double annotation.",""]
    (OUT/"summary.md").write_text("\n".join(lines),encoding="utf-8")
    print("\n".join(lines)); print("saved",OUT)
if __name__=="__main__": main()
