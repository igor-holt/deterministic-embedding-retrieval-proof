import os,sys,subprocess,json,hashlib,time,zipfile,io,urllib.request,math,platform
MODE="competitor"
subprocess.run([sys.executable,"-m","pip","install","-q","pytrec_eval","rank_bm25"],check=True)
import numpy as np, pytrec_eval
from importlib.metadata import version as _pkg_version, PackageNotFoundError
try: PYTREC_VERSION=_pkg_version("pytrec_eval")
except PackageNotFoundError: PYTREC_VERSION=getattr(pytrec_eval,"__version__",None)
if not PYTREC_VERSION or PYTREC_VERSION=="unknown":
    raise SystemExit("pytrec_eval version unresolvable — refusing to score (v4 gate: pin + log exact version)")
print("pytrec_eval_version",PYTREC_VERSION,flush=True)
OUT="judged_results"; os.makedirs(OUT,exist_ok=True)
def sha(b): return hashlib.sha256(b).hexdigest()
def fsha(p): return sha(open(p,'rb').read())
BASE="https://public.ukp.informatik.tu-darmstadt.de/thakur/BEIR/datasets"
def load(slug):
    zp=f"{slug}.zip"
    if not os.path.exists(zp):
        req=urllib.request.Request(f"{BASE}/{slug}.zip",headers={"User-Agent":"judged-rerun/1.0"})
        with urllib.request.urlopen(req,timeout=600) as r,open(zp,'wb') as f: f.write(r.read())
    meta={"zip_sha256":fsha(zp),"zip_bytes":os.path.getsize(zp)}
    with zipfile.ZipFile(zp) as z:
        def mem(s): return [n for n in z.namelist() if n.endswith(s)][0]
        raw={}
        for key,suf in [("corpus","corpus.jsonl"),("queries","queries.jsonl"),("qrels","qrels/test.tsv")]:
            raw[key]=z.read(mem(suf)); meta[key+"_sha256"]=sha(raw[key])
    corpus=[]; 
    for line in raw["corpus"].decode().splitlines():
        r=json.loads(line); corpus.append((str(r["_id"]),(r.get("title","")+" "+r.get("text","")).strip()))
    queries={}
    for line in raw["queries"].decode().splitlines():
        r=json.loads(line); queries[str(r["_id"])]=r["text"]
    qrels={}
    for line in raw["qrels"].decode().splitlines()[1:]:
        if not line.strip(): continue
        a,b,c=line.split("\t")[:3]; qrels.setdefault(a,{})[b]=int(c)
    judged=[q for q in queries if q in qrels]
    assert len(set(d for d,_ in corpus))==len(corpus)
    assert all(q in queries for q in qrels)
    cids=set(d for d,_ in corpus); assert all(d in cids for v in qrels.values() for d in v)
    meta.update(n_docs=len(corpus),n_queries_file=len(queries),n_judged=len(judged),
      n_qrel_pairs=sum(len(v) for v in qrels.values()),
      grade_hist={str(g):sum(1 for v in qrels.values() for x in v.values() if x==g) for g in sorted(set(x for v in qrels.values() for x in v.values()))},
      empty_docs=sum(1 for _,t in corpus if not t))
    print(slug,meta,flush=True)
    return corpus,queries,qrels,judged,meta

def score_and_save(arm,task,corpus,qrels,judged,scores_fn,extra):
    # scores_fn(qid)->np array over corpus
    doc_ids=[d for d,_ in corpus]; idx={d:i for i,d in enumerate(doc_ids)}
    run={}; per={}; self1000=self10=ties10=0; t0=time.time()
    trec_path=f"{OUT}/{task}_{arm}_run.trec"
    with open(trec_path,'w') as tf:
        for qi,qid in enumerate(judged):
            s=np.asarray(scores_fn(qid),dtype=np.float64)
            order=np.argsort(-s,kind="stable")
            ranked=[(doc_ids[j],float(s[j])) for j in order[:1001]]
            if any(d==qid for d,_ in ranked[:1000]): self1000+=1
            if any(d==qid for d,_ in ranked[:10]): self10+=1
            ranked=[x for x in ranked if x[0]!=qid][:1000]
            run[qid]={d:sc for d,sc in ranked}
            for r,(d,sc) in enumerate(ranked,1): tf.write(f"{qid} Q0 {d} {r} {sc:.8f} {arm}\n")
            if len(ranked)>=11 and ranked[9][1]==ranked[10][1]: ties10+=1
            per[qid]={"top10":[{"docid":d,"score":sc,"grade":qrels[qid].get(d,0)} for d,sc in ranked[:10]]}
            if qi%100==0: print(arm,task,qi,"/",len(judged),round(time.time()-t0,1),flush=True)
    ev=pytrec_eval.RelevanceEvaluator(qrels,{"ndcg_cut.10"})
    res=ev.evaluate(run)
    vals={q:res[q]["ndcg_cut_10"] for q in judged}
    # hand linear-gain cross-check
    hand={}
    for qid in judged:
        top=per[qid]["top10"]; dcg=sum(x["grade"]/math.log2(i+2) for i,x in enumerate(top))
        ideal=sorted(qrels[qid].values(),reverse=True)[:10]; idcg=sum(g/math.log2(i+2) for i,g in enumerate(ideal))
        hand[qid]=dcg/idcg if idcg else 0.0
        per[qid].update(ndcg_at_10=vals[qid],hand_ndcg_at_10=hand[qid])
    agg=float(np.mean([vals[q] for q in judged])); handagg=float(np.mean([hand[q] for q in judged]))
    out={"arm":arm,"task":task,"ndcg_at_10_pytrec_eval":agg,"hand_ndcg_at_10":handagg,
      "abs_diff":abs(agg-handagg),"n_judged_queries":len(judged),"n_docs":len(corpus),
      "scorer":"pytrec_eval ndcg_cut.10","pytrec_eval_version":PYTREC_VERSION,
      "identical_id_excluded":True,"self_match_top1000_queries":self1000,"self_match_top10_queries":self10,
      "tie_at_rank10_boundary_queries":ties10,"run_file":os.path.basename(trec_path),
      "run_sha256":fsha(trec_path),"seconds_scoring":round(time.time()-t0,1),**extra}
    json.dump(per,open(f"{OUT}/{task}_{arm}_per_query.json",'w'))
    out["per_query_sha256"]=fsha(f"{OUT}/{task}_{arm}_per_query.json")
    print("RESULT",json.dumps(out),flush=True)
    return out

def st_model(repo):
    import torch
    from sentence_transformers import SentenceTransformer
    from huggingface_hub import HfApi
    rev=HfApi().model_info(repo).sha
    m=SentenceTransformer(repo,revision=rev,model_kwargs={"torch_dtype":torch.bfloat16})
    m.max_seq_length=1024
    return m,rev
QWEN_PREFIX="Instruct: Given a web search query, retrieve relevant passages that answer the query\nQuery: "
def dense_arm(arm,repo,task,corpus,queries,qrels,judged,batch,prefix=""):
    import torch, sentence_transformers, transformers
    t0=time.time(); m,rev=st_model(repo)
    docs=[t for _,t in corpus]
    # truncation count via tokenizer
    tok=m.tokenizer; trunc=sum(1 for t in docs if len(tok(t,add_special_tokens=True)["input_ids"])>1024) if len(docs)<10000 else -1
    print(arm,task,"encoding docs",len(docs),"batch",batch,"rev",rev,flush=True)
    E=[]
    chunk=2048
    for i in range(0,len(docs),chunk):
        E.append(m.encode(docs[i:i+chunk],batch_size=batch,normalize_embeddings=True,convert_to_numpy=True,show_progress_bar=False).astype(np.float32))
        print(arm,task,"docs",min(i+chunk,len(docs)),"/",len(docs),round(time.time()-t0,1),flush=True)
        np.save(f"{OUT}/{task}_{arm}_doc_emb_partial.npy",np.vstack(E).astype(np.float16))
    E=np.vstack(E); E/=np.linalg.norm(E,axis=1,keepdims=True)
    Q=m.encode([prefix+queries[q] for q in judged],batch_size=batch,normalize_embeddings=True,convert_to_numpy=True,show_progress_bar=False).astype(np.float32)
    Q/=np.linalg.norm(Q,axis=1,keepdims=True)
    np.save(f"{OUT}/{task}_{arm}_doc_emb_fp16.npy",E.astype(np.float16))
    np.save(f"{OUT}/{task}_{arm}_query_emb_fp16.npy",Q.astype(np.float16))
    qidx={q:i for i,q in enumerate(judged)}
    extra={"repo":repo,"revision":rev,"batch":batch,"max_seq_length":1024,
      "truncation_disclosure":"max_seq_length=1024 truncated protocol (model default may differ); not default-length MTEB",
      "docs_over_1024_tokens":trunc,"query_prefix":prefix,"dtype":"bf16","dim":int(E.shape[1]),
      "sentence_transformers":sentence_transformers.__version__,"transformers":transformers.__version__,
      "torch":torch.__version__,"encode_seconds":round(time.time()-t0,1),
      "doc_emb_sha256":fsha(f"{OUT}/{task}_{arm}_doc_emb_fp16.npy")}
    r=score_and_save(arm,task,corpus,qrels,judged,lambda qid: E@Q[qidx[qid]],extra)
    del m,E,Q
    import gc; gc.collect(); torch.cuda.empty_cache()
    return r

results=[]
if MODE=="fiqa":
    corpus,queries,qrels,judged,meta=load("fiqa")
    assert len(corpus)==57638 and len(queries)==6648 and len(judged)==648
    r=dense_arm("qwen3-4b","Qwen/Qwen3-Embedding-4B","fiqa",corpus,queries,qrels,judged,batch=8,prefix=QWEN_PREFIX)
    r["dataset"]=meta; results.append(r)
else:
    for task,slug in [("scifact","scifact"),("nfcorpus","nfcorpus")]:
        corpus,queries,qrels,judged,meta=load(slug)
        # BM25
        from rank_bm25 import BM25Okapi
        import importlib.metadata as md
        bm=BM25Okapi([t.lower().split() for _,t in corpus])
        r=score_and_save("bm25",task,corpus,qrels,judged,lambda qid,bm=bm: bm.get_scores(queries[qid].lower().split()),
            {"implementation":"rank_bm25 BM25Okapi defaults","rank_bm25_version":md.version("rank-bm25"),"tokenization":"lowercase whitespace split"})
        r["dataset"]=meta; results.append(r)
        for arm,repo,prefix in [("qwen3-0.6b","Qwen/Qwen3-Embedding-0.6B",QWEN_PREFIX),("bge-m3","BAAI/bge-m3","")]:
            r=dense_arm(arm,repo,task,corpus,queries,qrels,judged,batch=32,prefix=prefix); r["dataset"]=meta; results.append(r)
        # exact_embed pinned
        if not os.path.isdir("work/speedrunpapi"):
            subprocess.run(["git","clone","https://github.com/igor-holt/speedrunpapi.git","work/speedrunpapi"],check=True)
            subprocess.run(["git","-C","work/speedrunpapi","checkout","8479566cfd3b008f927184d32ac9b6a98deec3a5"],check=True)
        os.environ["EXACT_EMBED_CACHE"]=os.path.abspath("work/model-cache"); os.makedirs("work/model-cache",exist_ok=True)
        sys.path.insert(0,os.path.abspath("work/speedrunpapi/proofs/exact-embeddings"))
        import exact_embed as X
        t0=time.time()
        E=X.embed(X.Exact(X.load_params()),X.tokenizer(),[t for _,t in corpus],32).astype(np.float64)
        Q=X.embed(X.Exact(X.load_params()),X.tokenizer(),[queries[q] for q in judged],32).astype(np.float64)
        En=E/np.linalg.norm(E,axis=1,keepdims=True); Qn=Q/np.linalg.norm(Q,axis=1,keepdims=True)
        np.save(f"{OUT}/{task}_exact_embed_doc_emb_fp16.npy",En.astype(np.float16))
        qidx={q:i for i,q in enumerate(judged)}
        r=score_and_save("exact_embed",task,corpus,qrels,judged,lambda qid: En@Qn[qidx[qid]],
          {"speedrunpapi_commit":"8479566cfd3b008f927184d32ac9b6a98deec3a5","model_repo":X.PINS["model"]["repo"],
           "model_revision":X.PINS["model"]["revision"],"encode_seconds":round(time.time()-t0,1),
           "doc_emb_sha256":fsha(f"{OUT}/{task}_exact_embed_doc_emb_fp16.npy")})
        r["dataset"]=meta; results.append(r)

summary={"mode":MODE,"python":platform.python_version(),"numpy":np.__version__,
 "protocol":"judged-queries-only primary rerun; top-1000 TREC retained; identical-id excluded; pytrec_eval ndcg_cut.10",
 "results":results}
json.dump(summary,open(f"{OUT}/summary_{MODE}.json",'w'),indent=2)
print("SUMMARY",json.dumps(summary,indent=2),flush=True)
