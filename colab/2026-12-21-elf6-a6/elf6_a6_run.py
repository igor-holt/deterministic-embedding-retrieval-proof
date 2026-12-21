#!/usr/bin/env python3
"""ELF-6 arm A6 antiderivative-pull benchmark (Igor proceed Dec 21 2026 03:39 ET).
Spec ELF-6-GEMINI-CARBON-SPEC.md s7 + audit GEMINI-CARBON-MODULE-AUDIT.md.
Python from retained embeddings (precondition route), full-corpus cosine
candidates top-50 rerank, judged queries, hand nDCG@10.
Operator: PCA-8, delta=q-(d+theta*)-alpha, theta*=0 (equilibrium; labelled
operationalization, isolates pull from A1 theta training),
A_j=8*l_j/sum l, l_j=(1-chi4(p_j)p_j^-phi)^-1, alpha_j=kappa*atan(chi4 p^-phi),
F_j=A_j sin(delta_j)+tau_j(1-cos(delta_j)), B_c=1-(1/16)sum_j[A_j(1-cos delta_j)
+tau_j(delta_j-sin delta_j)], tau=tanh(-g_T), g_T analytic TORX gradient
(A/B script, FD-checked there) at theta=0 over dev candidates; per-seed
bootstrap resample of dev queries for g_T (stochastic leg).
Variants: A6-literal score=cos(q, d+comps^T(eta*F_c))+beta*(B_c-1) [lift
operationalization of ScoreMultimodalSyntonyPullLift, theta*=0];
A6-blend score=cos+eta*z_q(mean_j F_cj)+beta*(B_c-1) [cosine-preserving,
motivated by G0 A/B K-rerank collapse]. B0 identity eta=beta=0 asserted exact.
Ablations A_j=1, tau=0, shuffled A_j (per-seed perm), kappa=0 vs dev kappa.
Dev-pin eta/beta/kappa per variant+ablation (seed 11), freeze, single test.
"""
import hashlib, importlib.util, itertools, json, math, os, time
import numpy as np
HERE=os.path.dirname(os.path.abspath(__file__))
AB=os.path.join(HERE,"..","elf6-ab-run","elf6_ab_run.py")
spec=importlib.util.spec_from_file_location("ab",AB); ab=importlib.util.module_from_spec(spec); spec.loader.exec_module(ab)
# point cache at A/B cache (BEIR zips already there)
ab.CACHE=os.path.join(HERE,"..","elf6-ab-run","cache")
PHI=(1+math.sqrt(5))/2; PRIMES=np.array([2,3,5,7,11,13,17,19],float)
CHI4=np.array([0,-1,1,-1,-1,1,1,-1],float)
ELL=1.0/(1.0-CHI4*PRIMES**(-PHI)); A_L=8*ELL/ELL.sum()
ALPHA0=np.arctan(CHI4*PRIMES**(-PHI))
SEEDS=[11,23,37,53,71]
assert 0.86<A_L.min() and A_L.max()<1.10, A_L

_last={}
def fast_pca8(X):
    mu=X.mean(0); C=np.cov((X-mu).T); w,V=np.linalg.eigh(C)
    comps=V[:,-8:][:,::-1].T.copy()
    for i in range(8):
        j=np.argmax(np.abs(comps[i]))
        if comps[i,j]<0: comps[i]=-comps[i]
    _last['comps']=comps; return mu,comps
ab.pca8=fast_pca8  # covariance eigendecomp, same PCA-8/sign convention, avoids 57k x 768 SVD
def prep(c,qids):
    qi=[c.qindex[q] for q in qids]
    cand=np.stack([c.cand[q] for q in qids])               # n,50
    cos=np.stack([c.cos[c.qindex[q]][c.cand[q]] for q in qids])
    rel=np.stack([c.cand_rel[q] for q in qids]); idcg=np.array([c.idcg[q] for q in qids])
    delta=c.QA[qi][:,None,:]-c.DA[cand]                    # n,50,8 theta*=0
    Dfull=None
    return dict(qids=qids,qi=qi,cand=cand,cos=cos,rel=rel,idcg=idcg,delta=delta)
def ndcg_pq(P,scores):
    order=np.argsort(-scores,axis=1)[:,:10]
    rel=np.take_along_axis(P['rel'],order,axis=1)
    dcg=np.sum((2.0**rel-1)/np.log2(np.arange(10)+2),axis=1)
    return np.where(P['idcg']>0,dcg/np.maximum(P['idcg'],1e-12),0.0)
def pull(P,A,tau,kappa):
    d=P['delta']-kappa*ALPHA0[None,None,:]
    F=A[None,None,:]*np.sin(d)+tau[None,None,:]*(1-np.cos(d))
    Bc=1-(1/16)*np.sum(A[None,None,:]*(1-np.cos(d))+tau[None,None,:]*(d-np.sin(d)),axis=2)
    return F,Bc
def score(c,P,variant,F,Bc,eta,beta):
    if variant=='literal':
        # lift: d' = d + comps^T (eta F); cos(q,d') unnormalized q,d unit-ish retained
        # need comps: stored on corpus
        # cos(q,d+comps^T(eta F)) = cos + eta*(comps q).F  (exact algebra)
        Qp=c.Qfull[P['qi']]@c.comps.T                      # n,8
        return P['cos']+eta*np.einsum('nj,nkj->nk',Qp,F)+beta*(Bc-1)
    else:
        ps=F.mean(axis=2); z=(ps-ps.mean(1,keepdims=True))/(ps.std(1,keepdims=True)+1e-12)
        return P['cos']+eta*z+beta*(Bc-1)
def holm(pvals):
    m=len(pvals); order=np.argsort(pvals); adj=np.empty(m); run=0
    for i,idx in enumerate(order):
        run=max(run,(m-i)*pvals[idx]); adj[idx]=min(1,run)
    return adj.tolist()
def contrast(pq,base):
    d=pq-base; return {"delta":float(d.mean()),"boot95":ab.boot_ci(d),"perm_p":ab.perm_p(d)}

def main():
    t0=time.time(); report={"spec":"ELF-6 s7 sha256 609574ee","seeds":SEEDS,
      "A_L":A_L.tolist(),"alpha_deg_kappa1":np.degrees(ALPHA0).tolist(),"corpora":{}}
    primaries=[]  # (corpus,variant,p)
    for name,expect in [("nfcorpus",0.3684),("fiqa",0.3174)]:
        c=ab.Corpus(name)
        # recover comps/full embeddings (Corpus kept DA/QA only)
        zip_sha=c.zip_sha; c.comps=_last['comps']
        base=os.path.join(ab.EMB_DIR,f"{name}_embeddinggemma-2")
        c.Dfull=np.load(base+"_doc_emb_fp16.npy").astype(np.float64)
        c.Qfull=np.load(base+"_query_emb_fp16.npy").astype(np.float64)
        all_q=[q["_id"] for q in c.judged]
        dev_set,test_set=ab.split(c.judged,c.qrels)
        dev_q=[q for q in all_q if q in dev_set]; test_q=[q for q in all_q if q in test_set]
        Pd,Pt,Pa=prep(c,dev_q),prep(c,test_q),prep(c,all_q)
        a0_all=float(ndcg_pq(Pa,Pa['cos']).mean()); a0_dev_pq=ndcg_pq(Pd,Pd['cos']); a0_test_pq=ndcg_pq(Pt,Pt['cos'])
        assert abs(a0_all-expect)<=0.002,(name,a0_all)
        # B0 identity exact both variants
        F,Bc=pull(Pt,A_L,np.zeros(8),0.0)
        for v in ('literal','blend'):
            assert np.array_equal(ndcg_pq(Pt,score(c,Pt,v,F,Bc,0.0,0.0)),a0_test_pq),v
        # tau per seed: bootstrap dev queries, g_T at theta=0
        qs,QA,B,tgt=c.dev_tensors(dev_q)
        taus={}
        for seed in SEEDS:
            rng=np.random.default_rng(seed)
            idx=rng.integers(0,len(B),size=len(B))
            gT=ab.g_torx(B[idx],np.zeros(8))
            taus[seed]=np.tanh(-gT)
        tau11=taus[11]
        entry={"zip_sha256":zip_sha,"n_judged":len(all_q),"n_dev":len(dev_q),"n_test":len(test_q),
          "A0_full_repro":a0_all,"A0_expected":expect,"A0_dev":float(a0_dev_pq.mean()),
          "A0_test":float(a0_test_pq.mean()),"tau_seed11":tau11.tolist(),
          "tau_absmax_per_seed":[float(np.abs(taus[s]).max()) for s in SEEDS],"variants":{}}
        grids={'literal':[0,0.03,0.1,0.3,1.0,3.0],'blend':[0,0.003,0.01,0.03,0.1,0.3]}
        abl_defs={'full':lambda seed:(A_L,taus[seed]),
                  'Aeq1':lambda seed:(np.ones(8),taus[seed]),
                  'tau0':lambda seed:(A_L,np.zeros(8)),
                  'shuffledA':lambda seed:(A_L[np.random.default_rng(1000+seed).permutation(8)],taus[seed])}
        for variant in ('literal','blend'):
            vent={"ablations":{}}
            for abl,fn in abl_defs.items():
                A,tau=fn(11); best=None
                for eta,beta,kappa in itertools.product(grids[variant],[0,0.01,0.1],[0.0,1.0]):
                    Fd,Bd=pull(Pd,A,tau,kappa)
                    dev=float(ndcg_pq(Pd,score(c,Pd,variant,Fd,Bd,eta,beta)).mean())
                    if best is None or dev>best[0]: best=(dev,eta,beta,kappa)
                dev,eta,beta,kappa=best
                per_seed,pqs=[],[]
                for seed in SEEDS:
                    A_s,tau_s=fn(seed); Ft,Bt=pull(Pt,A_s,tau_s,kappa)
                    pq=ndcg_pq(Pt,score(c,Pt,variant,Ft,Bt,eta,beta)); pqs.append(pq); per_seed.append(float(pq.mean()))
                pq_mean=np.mean(pqs,axis=0)
                vent["ablations"][abl]={"dev_ndcg_seed11":dev,"eta":eta,"beta":beta,"kappa":kappa,
                  "test_ndcg_per_seed":per_seed,"test_ndcg_mean":float(np.mean(per_seed)),
                  "test_ndcg_sd":float(np.std(per_seed)),"vs_A0":contrast(pq_mean,a0_test_pq),"_pq":pq_mean}
            full=vent["ablations"]['full']
            for abl in abl_defs:
                if abl!='full':
                    vent["ablations"][abl]["vs_full"]=contrast(vent["ablations"][abl]["_pq"],full["_pq"])
                    vent["ablations"][abl]["full_vs_abl"]=contrast(full["_pq"],vent["ablations"][abl]["_pq"])
            # kappa=0 vs dev kappa (full, frozen eta/beta)
            eta,beta,kappa=full["eta"],full["beta"],full["kappa"]
            pqs=[]
            for seed in SEEDS:
                Ft,Bt=pull(Pt,A_L,taus[seed],0.0); pqs.append(ndcg_pq(Pt,score(c,Pt,variant,Ft,Bt,eta,beta)))
            pq_k0=np.mean(pqs,axis=0)
            vent["kappa0_vs_devkappa"]={"dev_kappa":kappa,"test_ndcg_kappa0":float(pq_k0.mean()),
              "full_vs_kappa0":contrast(full["_pq"],pq_k0)}
            for abl in abl_defs: del vent["ablations"][abl]["_pq"]
            entry["variants"][variant]=vent
            primaries.append((name,variant,full["vs_A0"]["perm_p"],full["vs_A0"]["boot95"]))
            print(name,variant,"full test",round(full["test_ndcg_mean"],4),
                  "vsA0",round(full["vs_A0"]["delta"],4),[round(x,4) for x in full["vs_A0"]["boot95"]],
                  "eta/beta/kappa",eta,beta,kappa,flush=True)
        report["corpora"][name]=entry
    adj=holm([p for _,_,p,_ in primaries])
    report["primary_family"]=[{"corpus":n,"variant":v,"perm_p":p,"holm_p":a,"boot95":ci}
                              for (n,v,p,ci),a in zip(primaries,adj)]
    report["runtime_s"]=time.time()-t0
    json.dump(report,open(os.path.join(HERE,"results.json"),"w"),indent=2)
    print(json.dumps(report["primary_family"],indent=2)); print("runtime",report["runtime_s"])
if __name__=="__main__": main()
