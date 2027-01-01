import os, sys, subprocess, json, hashlib, time, zipfile, urllib.request, math, platform
subprocess.run([sys.executable, "-m", "pip", "install", "-q", "-U", "sentence-transformers>=6.1", "pytrec_eval"], check=True)
import numpy as np, pytrec_eval, torch, sentence_transformers, transformers
from importlib.metadata import version as _pkg_version, PackageNotFoundError
try: PYTREC_VERSION = _pkg_version("pytrec_eval")
except PackageNotFoundError: PYTREC_VERSION = getattr(pytrec_eval, "__version__", None)
if not PYTREC_VERSION or PYTREC_VERSION == "unknown":
    raise SystemExit("pytrec_eval version unresolvable — refusing to score (v4 gate: pin + log exact version)")
print("pytrec_eval_version", PYTREC_VERSION, flush=True)
from sentence_transformers import SentenceTransformer

REPO = "google/embeddinggemma-2"
REV = "f9972ac22e696a105c482202646979e33e4b5a1e"
ARM = "embeddinggemma-2"
OUT = "judged_results"; os.makedirs(OUT, exist_ok=True)
BASE = "https://public.ukp.informatik.tu-darmstadt.de/thakur/BEIR/datasets"
sha = lambda b: hashlib.sha256(b).hexdigest()
fsha = lambda p: sha(open(p, "rb").read())
print("versions", {"torch": torch.__version__, "st": sentence_transformers.__version__,
      "transformers": transformers.__version__, "cuda": torch.cuda.is_available(),
      "gpu": torch.cuda.get_device_name(0) if torch.cuda.is_available() else None}, flush=True)

def load(slug):
    zp = f"{slug}.zip"
    if not os.path.exists(zp):
        req = urllib.request.Request(f"{BASE}/{slug}.zip", headers={"User-Agent": "judged-rerun-gemma/1.0"})
        with urllib.request.urlopen(req, timeout=600) as r, open(zp, "wb") as f:
            f.write(r.read())
    meta = {"zip_sha256": fsha(zp), "zip_bytes": os.path.getsize(zp)}
    with zipfile.ZipFile(zp) as z:
        pick = lambda suf: [n for n in z.namelist() if n.endswith(suf)][0]
        raw = {k: z.read(pick(s)) for k, s in
               [("corpus", "corpus.jsonl"), ("queries", "queries.jsonl"), ("qrels", "qrels/test.tsv")]}
    for k, v in raw.items():
        meta[k + "_sha256"] = sha(v)
    corpus = []
    for line in raw["corpus"].decode().splitlines():
        r = json.loads(line)
        corpus.append((str(r["_id"]), (r.get("title") or "").strip(), (r.get("text") or "").strip()))
    queries = {}
    for line in raw["queries"].decode().splitlines():
        r = json.loads(line); queries[str(r["_id"])] = r["text"]
    qrels = {}
    for line in raw["qrels"].decode().splitlines()[1:]:
        if line.strip():
            a, b, c = line.split("\t")[:3]; qrels.setdefault(a, {})[b] = int(c)
    judged = [q for q in queries if q in qrels]
    assert len(set(d for d, _, _ in corpus)) == len(corpus)
    cids = set(d for d, _, _ in corpus)
    assert all(d in cids for v in qrels.values() for d in v)
    meta.update(n_docs=len(corpus), n_queries_file=len(queries), n_judged=len(judged),
                n_qrel_pairs=sum(len(v) for v in qrels.values()),
                grade_hist={str(g): sum(1 for v in qrels.values() for x in v.values() if x == g)
                            for g in sorted(set(x for v in qrels.values() for x in v.values()))},
                docs_with_title=sum(1 for _, t, _ in corpus if t))
    print(slug, meta, flush=True)
    return corpus, queries, qrels, judged, meta

def score(task, corpus, qrels, judged, E, Q, extra):
    doc_ids = [d for d, _, _ in corpus]
    run, per = {}, {}
    self1000 = self10 = ties10 = 0
    trec = f"{OUT}/{task}_{ARM}_run.trec"
    with open(trec, "w") as tf:
        for qi, qid in enumerate(judged):
            s = (E @ Q[qi]).astype(np.float64)
            order = np.argsort(-s, kind="stable")
            ranked = [(doc_ids[j], float(s[j])) for j in order[:1001]]
            self1000 += any(d == qid for d, _ in ranked[:1000])
            self10 += any(d == qid for d, _ in ranked[:10])
            ranked = [x for x in ranked if x[0] != qid][:1000]
            run[qid] = {d: sc for d, sc in ranked}
            for r, (d, sc) in enumerate(ranked, 1):
                tf.write(f"{qid} Q0 {d} {r} {sc:.8f} {ARM}\n")
            if len(ranked) >= 11 and ranked[9][1] == ranked[10][1]:
                ties10 += 1
            per[qid] = {"top10": [{"docid": d, "score": sc, "grade": qrels[qid].get(d, 0)}
                                  for d, sc in ranked[:10]]}
    res = pytrec_eval.RelevanceEvaluator(qrels, {"ndcg_cut.10"}).evaluate(run)
    vals, hand = {}, {}
    for qid in judged:
        vals[qid] = res[qid]["ndcg_cut_10"]
        dcg = sum(x["grade"] / math.log2(i + 2) for i, x in enumerate(per[qid]["top10"]))
        ideal = sorted(qrels[qid].values(), reverse=True)[:10]
        idcg = sum(g / math.log2(i + 2) for i, g in enumerate(ideal))
        hand[qid] = dcg / idcg if idcg else 0.0
        per[qid].update(ndcg_at_10=vals[qid], hand_ndcg_at_10=hand[qid])
    agg = float(np.mean([vals[q] for q in judged]))
    handagg = float(np.mean([hand[q] for q in judged]))
    json.dump(per, open(f"{OUT}/{task}_{ARM}_per_query.json", "w"))
    out = {"arm": ARM, "task": task, "ndcg_at_10_pytrec_eval": agg, "hand_ndcg_at_10": handagg,
           "abs_diff": abs(agg - handagg), "n_judged_queries": len(judged), "n_docs": len(corpus),
           "scorer": "pytrec_eval ndcg_cut.10", "pytrec_eval_version": PYTREC_VERSION,
           "identical_id_excluded": True,
           "self_match_top1000_queries": int(self1000), "self_match_top10_queries": int(self10),
           "tie_at_rank10_boundary_queries": int(ties10),
           "run_file": os.path.basename(trec), "run_sha256": fsha(trec),
           "per_query_sha256": fsha(f"{OUT}/{task}_{ARM}_per_query.json"), **extra}
    print("RESULT", json.dumps(out), flush=True)
    return out

t_start = time.time()
model = SentenceTransformer(REPO, revision=REV, model_kwargs={"torch_dtype": torch.bfloat16})
model.max_seq_length = 1024
prompts = getattr(model, "prompts", None)
print("model_prompts", prompts, "max_seq_length", model.max_seq_length,
      "dim", model.get_sentence_embedding_dimension(), flush=True)

# determinism probe: same texts twice, bf16 GPU
probe = ["task: search result | query: deterministic embedding probe"] * 4 + \
        [f"title: none | text: probe document {i}" for i in range(4)]
p1 = model.encode(probe, batch_size=8, normalize_embeddings=True, convert_to_numpy=True)
p2 = model.encode(probe, batch_size=8, normalize_embeddings=True, convert_to_numpy=True)
probe_info = {"n": len(probe), "bit_identical_repeat": bool(np.array_equal(p1, p2)),
              "max_abs_diff": float(np.max(np.abs(p1 - p2))),
              "sha256_pass1": sha(p1.tobytes()), "sha256_pass2": sha(p2.tobytes())}
print("PROBE", json.dumps(probe_info), flush=True)

results = []
for task, slug, batch in [("scifact", "scifact", 64), ("nfcorpus", "nfcorpus", 64), ("fiqa", "fiqa", 64)]:
    corpus, queries, qrels, judged, meta = load(slug)
    t0 = time.time()
    doc_texts = [f"title: {title if title else 'none'} | text: {text}" for _, title, text in corpus]
    tok = model.tokenizer
    trunc = sum(1 for t in doc_texts[:10000]
                if len(tok(t, add_special_tokens=True)["input_ids"]) > 1024)
    print(task, "encoding", len(doc_texts), "docs batch", batch, flush=True)
    chunks = []
    for i in range(0, len(doc_texts), 4096):
        chunks.append(model.encode(doc_texts[i:i+4096], batch_size=batch, normalize_embeddings=True,
                                   convert_to_numpy=True, show_progress_bar=False).astype(np.float32))
        print(task, "docs", min(i + 4096, len(doc_texts)), "/", len(doc_texts),
              round(time.time() - t0, 1), flush=True)
        np.save(f"{OUT}/{task}_{ARM}_doc_emb_partial.npy", np.vstack(chunks).astype(np.float16))
    E = np.vstack(chunks); E /= np.linalg.norm(E, axis=1, keepdims=True)
    Q = model.encode([f"task: search result | query: {queries[q]}" for q in judged],
                     batch_size=batch, normalize_embeddings=True, convert_to_numpy=True,
                     show_progress_bar=False).astype(np.float32)
    Q /= np.linalg.norm(Q, axis=1, keepdims=True)
    assert np.isfinite(E).all() and np.isfinite(Q).all(), "non-finite embeddings"
    np.save(f"{OUT}/{task}_{ARM}_doc_emb_fp16.npy", E.astype(np.float16))
    np.save(f"{OUT}/{task}_{ARM}_query_emb_fp16.npy", Q.astype(np.float16))
    extra = {"repo": REPO, "revision": REV, "license": "apache-2.0", "batch": batch,
             "max_seq_length": 1024,
             "truncation_disclosure": "max_seq_length=1024 truncated protocol matching judged rerun arms; model supports 8192, not default-length MTEB",
             "docs_over_1024_tokens_first10000": int(trunc),
             "doc_format": "title: {title|none} | text: {text}",
             "query_format": "task: search result | query: {query}",
             "dtype": "bf16", "dim": int(E.shape[1]),
             "sentence_transformers": sentence_transformers.__version__,
             "transformers": transformers.__version__, "torch": torch.__version__,
             "encode_seconds": round(time.time() - t0, 1),
             "doc_emb_sha256": fsha(f"{OUT}/{task}_{ARM}_doc_emb_fp16.npy"),
             "dataset": meta}
    results.append(score(task, corpus, qrels, judged, E, Q, extra))
    summary = {"mode": "gemma", "python": platform.python_version(), "numpy": np.__version__,
               "protocol": "judged-queries-only; top-1000 TREC retained; identical-id excluded; pytrec_eval ndcg_cut.10; max_seq_length=1024",
               "determinism_probe": probe_info, "results": results,
               "elapsed_seconds": round(time.time() - t_start, 1)}
    json.dump(summary, open(f"{OUT}/summary_gemma.json", "w"), indent=2)
    print("SUMMARY_SO_FAR", json.dumps([(r["task"], r["ndcg_at_10_pytrec_eval"]) for r in results]), flush=True)
    del E, Q, chunks
print("DONE", json.dumps(summary, indent=2), flush=True)
