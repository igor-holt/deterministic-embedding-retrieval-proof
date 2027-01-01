import os
#!/usr/bin/env python3
"""NFCorpus dev-tuned ensemble validation — executes the locked protocol in
NFCORPUS-ENSEMBLE-VALIDATION.md (pre-registered 2026-12-21T08:12Z).

Weighted RRF k=60, w = Gemma weight, grid 0.00-1.00 step 0.025 swept on dev
(324 judged) only, tie -> w closest to 1.0; test (323 judged) touched once at
locked w*. Linear-gain nDCG@10, judged-only, identical-id excluded, top-1000.
Decision rule: success iff dev fused@w* > dev Gemma-alone AND test fused@w*
> 0.369190 (reconstructed Gemma baseline; pytrec official 0.368404 disclosed).
Ensemble/hybrid system score, not a pure embedding score.
Sanity gates first; gate failure -> stop, no fusion numbers.
"""
import json, math, hashlib, os, sys
import numpy as np

ROOT = os.environ.get("ELF_JUDGED_RERUN_ROOT",".")
WS = [round(0.025 * i, 3) for i in range(41)]
GEMMA_TEST_BASELINE = 0.369190   # reconstructed linear-gain (hand 0.36918988147447007)
QWEN_TEST_RECON = 0.362453       # reconstructed linear-gain (hand 0.3624534730653733)
GATE_TOL = 1e-4
fsha = lambda p: hashlib.sha256(open(p, "rb").read()).hexdigest()

def load_qrels(split):
    qrels = {}
    for line in open(f"{ROOT}/data/nfcorpus/nfcorpus/qrels/{split}.tsv").read().splitlines()[1:]:
        if line.strip():
            a, b, c = line.split("\t")[:3]; qrels.setdefault(a, {})[b] = int(c)
    return qrels

def load_run(path, judged_set):
    ranks = {q: {} for q in judged_set}
    for line in open(path):
        p = line.split()
        if p[0] in ranks:
            ranks[p[0]][p[2]] = int(p[3])
    return ranks

def ranks_from_embeddings(doc_emb_path, query_emb, judged, doc_ids):
    E = np.load(doc_emb_path).astype(np.float32)
    E /= np.linalg.norm(E, axis=1, keepdims=True)
    Q = query_emb.astype(np.float32)
    Q /= np.linalg.norm(Q, axis=1, keepdims=True)
    assert E.shape[0] == len(doc_ids) and Q.shape[0] == len(judged)
    ranks = {}
    for qi, qid in enumerate(judged):
        s = (E @ Q[qi]).astype(np.float64)
        order = np.argsort(-s, kind="stable")
        r, rank = {}, 0
        for di in order:
            if doc_ids[di] == qid:
                continue
            rank += 1
            r[doc_ids[di]] = rank
            if rank >= 1000:
                break
        ranks[qid] = r
    return ranks

def ndcg_matrix(rank_lists, judged, qrels):
    """Rows = WS (w on first arm), cols = queries. Linear-gain nDCG@10."""
    M = np.zeros((len(WS), len(judged)))
    for qi, qid in enumerate(judged):
        cand = set()
        for rl in rank_lists:
            cand |= set(rl[qid])
        cand.discard(qid)
        docs = list(cand)
        contrib = np.zeros((len(rank_lists), len(docs)))
        for ci, rl in enumerate(rank_lists):
            r = rl[qid]
            for di, d in enumerate(docs):
                if d in r:
                    contrib[ci, di] = 1.0 / (60 + r[d])
        grades = np.array([qrels[qid].get(d, 0) for d in docs], dtype=float)
        ideal = sorted(qrels[qid].values(), reverse=True)[:10]
        idcg = sum(x / math.log2(i + 2) for i, x in enumerate(ideal))
        for wi, w in enumerate(WS):
            s = np.array([w, 1 - w]) @ contrib
            top = np.argsort(-s, kind="stable")[:10]
            dcg = sum(grades[j] / math.log2(i + 2) for i, j in enumerate(top))
            M[wi, qi] = dcg / idcg if idcg else 0.0
    return M

def boot(diff):
    rng = np.random.default_rng(42); n = len(diff)
    b = np.array([diff[rng.integers(0, n, n)].mean() for _ in range(10000)])
    return {"mean_diff": float(diff.mean()), "ci95_low": float(np.percentile(b, 2.5)),
            "ci95_high": float(np.percentile(b, 97.5)),
            "frac_resamples_le_0": float((b <= 0).mean()),
            "n_queries": n, "resamples": 10000, "seed": 42}

# ---- provenance / hash gates ----
dev_summary_path = f"{ROOT}/results/gemma/summary_nfcorpus_dev.json"
for p in [dev_summary_path,
          f"{ROOT}/results/gemma/nfcorpus_dev_gemma_query_emb_fp16.npy",
          f"{ROOT}/results/gemma/nfcorpus_dev_qwen_query_emb_fp16.npy",
          f"{ROOT}/results/gemma/nfcorpus_dev_qids.json"]:
    if not os.path.exists(p):
        sys.exit(f"MISSING dev artifact (kernel not pulled yet?): {p}")
dev_summary = json.load(open(dev_summary_path))
gates = {}
expected_doc = {"gemma": ("results/gemma/nfcorpus_embeddinggemma-2_doc_emb_fp16.npy",
                          "8ab808c6d16dadef0a3958b2106180491dad110a5bcf5af9669ace97a7ab7be5"),
                "qwen": ("results/competitor/nfcorpus_qwen3-0.6b_doc_emb_fp16.npy",
                         "129a5fef20553d6dc7877fcbadc6168403a8c0820d0676d4c005ca7cf1c94e83")}
for arm, (rel, want) in expected_doc.items():
    got = fsha(f"{ROOT}/{rel}")
    gates[f"{arm}_doc_emb_sha256"] = got
    assert got == want, f"{arm} doc emb hash mismatch {got} != {want}"
for arm in ["gemma", "qwen"]:
    emb = f"{ROOT}/results/gemma/nfcorpus_dev_{arm}_query_emb_fp16.npy"
    got = fsha(emb)
    gates[f"{arm}_dev_emb_sha256"] = got
    assert got == dev_summary["arms"][arm]["emb_sha256"], f"{arm} dev emb hash mismatch"
    probe = dev_summary["arms"][arm]["determinism_probe"]
    gates[f"{arm}_dev_probe"] = probe
    assert probe["bit_identical_repeat"], f"{arm} determinism probe not bit-identical"
qids = json.load(open(f"{ROOT}/results/gemma/nfcorpus_dev_qids.json"))
assert fsha(f"{ROOT}/results/gemma/nfcorpus_dev_qids.json") == dev_summary["qids_sha256"]
assert len(qids) == 324 and dev_summary["n_dev_judged"] == 324
assert dev_summary["zip_sha256"] == "efe5be03f8c5b86a5870102d0599d227c8c6e2484328e68c6522560385671b0b"

# ---- test singles sanity gates (retained TREC ranks) ----
test_qrels = load_qrels("test")
test_judged = sorted(test_qrels, key=lambda q: (len(q), q))
test_runs = [load_run(f"{ROOT}/results/gemma/nfcorpus_embeddinggemma-2_run.trec", set(test_qrels)),
             load_run(f"{ROOT}/results/competitor/nfcorpus_qwen3-0.6b_run.trec", set(test_qrels))]
test_judged = [q for q in test_judged if test_runs[0][q] and test_runs[1][q]]
assert len(test_judged) == 323, len(test_judged)
Mt = ndcg_matrix(test_runs, test_judged, test_qrels)
gemma_test = float(Mt[WS.index(1.0)].mean()); qwen_test = float(Mt[WS.index(0.0)].mean())
gates["gemma_test_reconstructed"] = gemma_test
gates["qwen_test_reconstructed"] = qwen_test
assert abs(gemma_test - GEMMA_TEST_BASELINE) <= GATE_TOL, \
    f"Gemma test gate fail: {gemma_test} vs {GEMMA_TEST_BASELINE} (tol {GATE_TOL})"
assert abs(qwen_test - QWEN_TEST_RECON) <= GATE_TOL, \
    f"Qwen test gate fail: {qwen_test} vs {QWEN_TEST_RECON} (tol {GATE_TOL})"
print("gates passed: gemma_test", gemma_test, "qwen_test", qwen_test, flush=True)

# ---- dev sweep (dev only) ----
dev_qrels = load_qrels("dev")
assert set(qids) == set(dev_qrels) and not (set(qids) & set(test_qrels))
doc_ids = [str(json.loads(l)["_id"]) for l in open(f"{ROOT}/data/nfcorpus/nfcorpus/corpus.jsonl")]
dev_runs = [
    ranks_from_embeddings(f"{ROOT}/results/gemma/nfcorpus_embeddinggemma-2_doc_emb_fp16.npy",
                          np.load(f"{ROOT}/results/gemma/nfcorpus_dev_gemma_query_emb_fp16.npy"),
                          qids, doc_ids),
    ranks_from_embeddings(f"{ROOT}/results/competitor/nfcorpus_qwen3-0.6b_doc_emb_fp16.npy",
                          np.load(f"{ROOT}/results/gemma/nfcorpus_dev_qwen_query_emb_fp16.npy"),
                          qids, doc_ids),
]
Md = ndcg_matrix(dev_runs, qids, dev_qrels)
dev_means = Md.mean(axis=1)
best = dev_means.max()
# tie -> w closest to 1.0 (conservative)
w_star = max(w for w, m in zip(WS, dev_means) if m == best)
wi = WS.index(w_star)
dev_gemma = float(Md[WS.index(1.0)].mean()); dev_qwen = float(Md[WS.index(0.0)].mean())
dev_fused = float(dev_means[wi])
print("dev gemma", dev_gemma, "qwen", dev_qwen, "w*", w_star, "fused", dev_fused, flush=True)

# ---- test applied once at locked w* ----
test_fused = float(Mt[wi].mean())
result = {
    "protocol": "NFCORPUS-ENSEMBLE-VALIDATION.md pre-registered 2026-12-21T08:12Z; "
                "weighted RRF k=60, w=Gemma weight, grid 0.00-1.00 step 0.025 dev-only, "
                "tie->closest to 1.0; linear-gain nDCG@10; judged-only; identical-id "
                "excluded; top-1000; ensemble/hybrid system score",
    "gates": gates,
    "dev": {"n_judged": 324, "gemma_alone": dev_gemma, "qwen_alone": dev_qwen,
            "sweep_w_gemma": {f"{w:.3f}": float(m) for w, m in zip(WS, dev_means)},
            "fused_at_w_star": dev_fused,
            "bootstrap_diff_vs_gemma": boot(Md[wi] - Md[WS.index(1.0)])},
    "w_star_locked": w_star,
    "test": {"n_judged": 323, "gemma_alone_reconstructed": gemma_test,
             "gemma_alone_pytrec_official": 0.36840369715448695,
             "qwen_alone_reconstructed": qwen_test,
             "qwen_alone_pytrec_official": 0.36171329646429556,
             "fused_at_w_star": test_fused,
             "diff_vs_gemma_reconstructed": test_fused - gemma_test,
             "bootstrap_diff_vs_gemma": boot(Mt[wi] - Mt[WS.index(1.0)])},
    "decision_rule": "success iff dev fused@w* > dev gemma-alone AND test fused@w* > 0.369190",
}
result["validation_success"] = bool(dev_fused > dev_gemma and test_fused > GEMMA_TEST_BASELINE)
out_path = f"{ROOT}/results/nfcorpus_ensemble_validation.json"
json.dump(result, open(out_path, "w"), indent=2)
print(json.dumps(result, indent=2))

md_path = f"{ROOT}/NFCORPUS-ENSEMBLE-VALIDATION.md"
md = open(md_path).read()
if "## Results" in md:
    sys.exit("Results already appended to MD; refusing double-append (JSON written).")
b = result["test"]["bootstrap_diff_vs_gemma"]
md += f"""
## Results [MEASURED]

Executed per locked protocol. Sanity gates passed (test singles reconstructed
Gemma {gemma_test:.6f} / Qwen {qwen_test:.6f}, tol {GATE_TOL}; doc+dev embedding
hashes verified; determinism probes bit-identical both models).

- Dev (n=324): Gemma-alone {dev_gemma:.6f}, Qwen-alone {dev_qwen:.6f},
  locked w* = {w_star:.3f} (Gemma weight), dev fused {dev_fused:.6f}.
- Test (n=323, touched once at w*): fused {test_fused:.6f} vs Gemma-alone
  reconstructed {gemma_test:.6f} (pytrec official 0.368404), diff
  {test_fused - gemma_test:+.6f}, paired bootstrap 95% CI
  [{b['ci95_low']:+.6f}, {b['ci95_high']:+.6f}] (10k, seed 42).
- Decision rule (dev fused > dev Gemma-alone AND test fused > 0.369190):
  **{'VALIDATION SUCCEEDS' if result['validation_success'] else 'VALIDATION FAILS'}**.
- Label: ensemble/hybrid system score, not a pure embedding score.
- Machine-readable: results/nfcorpus_ensemble_validation.json;
  script nfcorpus_ensemble_validation.py.
"""
open(md_path, "w").write(md)
print("appended Results to", md_path)
