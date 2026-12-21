#!/usr/bin/env python3
"""SciFact generic pull-lift confirmatory, prereg sha256 d929ed3a8b2d5529f457db4ca448c3e20aaf1158488d1fa9803a4d262329bb59
Igor approved Dec 21 2026 07:03 ET. Frozen literal eta=1.0 beta=0.1 A_j=1 tau=0 kappa=0 theta=0, top-50, no tuning."""
import importlib.util, json, os, time
import numpy as np
HERE=os.path.dirname(os.path.abspath(__file__))
A6=os.path.join(HERE,"..","elf6-a6-run","elf6_a6_run.py")
spec=importlib.util.spec_from_file_location("a6",A6); a6=importlib.util.module_from_spec(spec); spec.loader.exec_module(a6)
ab=a6.ab
def main():
    t0=time.time()
    c=ab.Corpus("scifact"); c.comps=a6._last['comps']
    base=os.path.join(ab.EMB_DIR,"scifact_embeddinggemma-2")
    c.Qfull=np.load(base+"_query_emb_fp16.npy").astype(np.float64)
    qids=[q["_id"] for q in c.judged]; P=a6.prep(c,qids)
    a0_pq=a6.ndcg_pq(P,P['cos']); a0=float(a0_pq.mean())
    print(f"n_judged={len(qids)} baseline_cosine={a0:.6f} expected=0.8520 diff={a0-0.8520:+.6f}",flush=True)
    assert len(qids)==300
    if abs(a0-0.8520)>0.002:
        json.dump({"verdict":"STOPPED_BASELINE_GATE","baseline":a0,"n":len(qids)},open(os.path.join(HERE,"results.json"),"w"),indent=2)
        raise SystemExit("baseline gate failed")
    F,Bc=a6.pull(P,np.ones(8),np.zeros(8),0.0)
    ident=a6.ndcg_pq(P,a6.score(c,P,'literal',F,Bc,0.0,0.0))
    assert np.array_equal(ident,a0_pq); print("B0 identity exact: PASS",flush=True)
    def arm(variant,eta,beta):
        pq=a6.ndcg_pq(P,a6.score(c,P,variant,F,Bc,eta,beta))
        return pq,{"ndcg":float(pq.mean()),"vs_A0":a6.contrast(pq,a0_pq)}
    pq,primary=arm('literal',1.0,0.1)
    _,exp1=arm('literal',0.1,0.0); _,exp2=arm('blend',0.01,0.1)
    ci=primary["vs_A0"]["boot95"]; verdict="CONFIRMED" if ci[0]>0 else "REFUTED"
    rep={"prereg_sha256":"d929ed3a8b2d5529f457db4ca448c3e20aaf1158488d1fa9803a4d262329bb59",
      "a6_script_sha256":"9c7e3fbca8301afe3eb17dbd71b968d7c8cad0c53bbcf795f88db8d17fe4be76",
      "zip_sha256":c.zip_sha,"n_judged":len(qids),"baseline_cosine":a0,"baseline_expected":0.8520,
      "b0_identity_exact":True,"frozen":{"variant":"literal","eta":1.0,"beta":0.1,"A_j":1,"tau":0,"kappa":0,"theta":0,"topk":50},
      "primary":primary,"per_query_delta":(pq-a0_pq).tolist(),"qids":qids,
      "exploratory_labelled":{"nfc_config_literal_eta0.1_beta0":exp1,"blend_eta0.01_beta0.1":exp2},
      "verdict":verdict,"runtime_s":time.time()-t0}
    try:
        import pytrec_eval; rep["pytrec_eval_available"]=True
    except Exception: rep["pytrec_eval_available"]=False
    json.dump(rep,open(os.path.join(HERE,"results.json"),"w"),indent=2)
    print(json.dumps({k:rep[k] for k in ("baseline_cosine","primary","exploratory_labelled","verdict")},indent=2))
if __name__=="__main__": main()
