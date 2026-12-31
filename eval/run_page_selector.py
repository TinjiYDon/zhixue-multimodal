# -*- coding: utf-8 -*-
"""Train/evaluate learned page selection on CEQA v0.6 and long course."""
from __future__ import annotations
import json, sys
from pathlib import Path
import numpy as np
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"backend")); sys.path.insert(0,str(ROOT))
from eval.ceqa import page_selector as ps, prf, retrieval, systems, metrics

OUT=ROOT/"eval"/"results"/"page_selector_v1"
def read(p): return [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines() if x.strip()]

def main():
    OUT.mkdir(parents=True,exist_ok=True)
    v06=read(ROOT/"data/ceqa/ceqa_v0_6.jsonl"); long=read(ROOT/"data/ceqa/long/ceqa_long.jsonl")
    res_v=systems.AssetResolver(ROOT)
    res_l=systems.AssetResolver(ROOT,transcripts_dirs=[ROOT/"data/ceqa/long/transcripts"],scenes_path=ROOT/"data/ceqa/long_full/scenes_full_union.json")
    idx={}
    for r in v06:
        if r["clip"] not in idx:
            idx[r["clip"]]=retrieval.HybridIndex(res_v.resolve_clip(r["clip"]),embedder=retrieval.EmbeddingClient(),top_k=50,neighbor=0)
    idx["long_course"]=retrieval.HybridIndex(res_l.resolve_clip("long_course"),embedder=retrieval.EmbeddingClient(),top_k=50,neighbor=0)

    def make(rows):
        X=[]; y=[]; meta=[]
        for r in rows:
            if not r.get("answerable") or not r.get("evidence"): continue
            gold_pages={int(g["page"]) for g in r["evidence"] if g.get("page") is not None}
            if not gold_pages: continue
            base=prf.prf_search(idx[r["clip"]],r["question"],top_k=8,alpha=.8,fuse_page=False)
            top=base[0] if base else {"t_start":0,"t_end":0}
            for c in ps.candidates(idx[r["clip"]],r["question"],top):
                X.append(c["features"]); y.append(1.0 if c["page"] in gold_pages else 0.0); meta.append(r["id"])
        return np.asarray(X,float),np.asarray(y,float),meta

    Xv,yv,_=make([r for r in v06 if r.get("split")=="dev"])
    Xl,yl,_=make([r for r in long if r.get("split")=="dev"])
    mv=ps.PageRanker(lr=0.03,epochs=300,l2=.01).fit(Xv,yv)
    ml=ps.PageRanker(lr=0.03,epochs=300,l2=.01).fit(Xl,yl)
    mv.save(OUT/"model_v06.json"); ml.save(OUT/"model_long.json")
    out={}
    for name,rows,model in [("v06",v06,mv),("long",long,ml)]:
        for split in ["dev","test"]:
            data=[r for r in rows if r.get("split")==split and r.get("answerable") and r.get("evidence")]
            out[f"{name}_{split}_rule"]=ps.evaluate(data,idx[data[0]["clip"]] if name=="v06" and False else (idx[data[0]["clip"]] if False else None),None) if False else None
            # evaluate per clip index
            vals=[]; vals_rule=[]
            for r in data:
                gold={int(g["page"]) for g in r["evidence"] if g.get("page") is not None}
                if not gold: continue
                base=prf.prf_search(idx[r["clip"]],r["question"],top_k=8,alpha=.8,fuse_page=False)
                top=base[0] if base else {"t_start":0,"t_end":0}
                cands=ps.candidates(idx[r["clip"]],r["question"],top)
                if not cands: continue
                chosen=ps.choose(cands,model.score(np.asarray([c["features"] for c in cands])))
                vals.append(1.0 if chosen["page"] in gold else 0.0)
                rule=max(cands,key=lambda c:c["features"][0]+.3*c["features"][2])
                vals_rule.append(1.0 if rule["page"] in gold else 0.0)
            out[f"{name}_{split}"]={"n":len(vals),"learned":round(sum(vals)/len(vals),4),"rule":round(sum(vals_rule)/len(vals_rule),4)}
    (OUT/"metrics.json").write_text(json.dumps(out,ensure_ascii=False,indent=2),encoding="utf-8")
    lines=["# Learned page selector","","| set | n | rule PageAcc | learned PageAcc |","|---|---:|---:|---:|"]
    for k,v in out.items():
        if isinstance(v,dict): lines.append(f"| {k} | {v['n']} | {v['rule']:.3f} | {v['learned']:.3f} |")
    (OUT/"summary.md").write_text("\n".join(lines),encoding="utf-8")
    print("\n".join(lines)); print("saved",OUT)
if __name__=="__main__": main()
