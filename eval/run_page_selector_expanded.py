# -*- coding: utf-8 -*-
"""Retrain the learned page selector with weak auto expansion; test on human test sets."""
from __future__ import annotations
import json, sys
from pathlib import Path
import numpy as np
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"backend")); sys.path.insert(0,str(ROOT))
from eval.ceqa import page_selector as ps, prf, retrieval, systems
OUT=ROOT/"eval"/"results"/"page_selector_expanded_v1"
def read(p): return [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines() if x.strip()]

def main():
    OUT.mkdir(parents=True,exist_ok=True)
    v06=read(ROOT/"data/ceqa/ceqa_v0_6.jsonl"); long=read(ROOT/"data/ceqa/long/ceqa_long.jsonl"); auto=read(ROOT/"data/ceqa/expanded/ceqa_expanded_auto.jsonl")
    rv=systems.AssetResolver(ROOT); rl=systems.AssetResolver(ROOT,transcripts_dirs=[ROOT/"data/ceqa/long/transcripts"],scenes_path=ROOT/"data/ceqa/long_full/scenes_full_union.json")
    idx={}
    for r in v06:
        if r["clip"] not in idx: idx[r["clip"]]=retrieval.HybridIndex(rv.resolve_clip(r["clip"]),embedder=retrieval.EmbeddingClient(),top_k=50,neighbor=0)
    idx["long_course"]=retrieval.HybridIndex(rl.resolve_clip("long_course"),embedder=retrieval.EmbeddingClient(),top_k=50,neighbor=0)
    def rows_for(rows):
        X=[];y=[]
        for r in rows:
            gold={int(g["page"]) for g in r.get("evidence") or [] if g.get("page") is not None}
            if not gold: continue
            base=prf.prf_search(idx[r["clip"]],r["question"],top_k=8,alpha=.8,fuse_page=False)
            top=base[0] if base else {"t_start":0,"t_end":0}
            for c in ps.candidates(idx[r["clip"]],r["question"],top):
                X.append(c["features"]); y.append(1.0 if c["page"] in gold else 0.0)
        return np.asarray(X,float),np.asarray(y,float)
    Xv,yv=rows_for([r for r in v06 if r.get("split")=="dev"]+auto)
    model=ps.PageRanker(lr=.03,epochs=400,l2=.01).fit(Xv,yv); model.save(OUT/"model_all.json")
    out={}
    for name,rows in [("v06",v06),("long",long)]:
        for split in ["dev","test"]:
            data=[r for r in rows if r.get("split")==split and r.get("answerable") and r.get("evidence")]
            vals=[]; rule=[]
            for r in data:
                gold={int(g["page"]) for g in r["evidence"] if g.get("page") is not None}
                if not gold: continue
                base=prf.prf_search(idx[r["clip"]],r["question"],top_k=8,alpha=.8,fuse_page=False)
                top=base[0] if base else {"t_start":0,"t_end":0}
                cands=ps.candidates(idx[r["clip"]],r["question"],top)
                if not cands: continue
                chosen=ps.choose(cands,model.score(np.asarray([c["features"] for c in cands])))
                vals.append(1.0 if chosen["page"] in gold else 0.0)
                rbest=max(cands,key=lambda c:c["features"][0]+.3*c["features"][2])
                rule.append(1.0 if rbest["page"] in gold else 0.0)
            out[f"{name}_{split}"]={"n":len(vals),"rule":round(sum(rule)/max(1,len(rule)),4),"learned_auto":round(sum(vals)/max(1,len(vals)),4)}
    (OUT/"metrics.json").write_text(json.dumps(out,ensure_ascii=False,indent=2),encoding="utf-8")
    lines=["# Page selector retrained with weak auto expansion","","| set | n | rule | learned (auto train) |","|---|---:|---:|---:|"]
    for k,v in out.items(): lines.append(f"| {k} | {v['n']} | {v['rule']:.3f} | {v['learned_auto']:.3f} |")
    lines+=["","Caveat: auto labels are weak supervision, not human double annotation.",""]
    (OUT/"summary.md").write_text("\n".join(lines),encoding="utf-8"); print("\n".join(lines)); print("saved",OUT)
if __name__=="__main__": main()
