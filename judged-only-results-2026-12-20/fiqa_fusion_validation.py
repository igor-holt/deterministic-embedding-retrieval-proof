import os
#!/usr/bin/env python3
"""FiQA dev-tuned fusion validation — executes the locked protocol in
FIQA-FUSION-VALIDATION.md (pre-registered 2026-12-20T18:18Z).

Tunes weighted-RRF w on FiQA dev (500 judged) only, locks it (ties -> closest
to 1.0), applies once to test (648 judged). Sanity gates first; if a gate
fails, exits nonzero and publishes no fusion numbers.

Inputs:
  results/gemma/fiqa_embeddinggemma-2_doc_emb_fp16.npy   (hash-verified)
  results/gemma/fiqa_embeddinggemma-2_query_emb_fp16.npy (test queries)
  results/gemma/fiqa_dev_query_emb_fp16.npy              (dev queries, from
      invariantx/fiqa-dev-query-encode; pull via kernel-output first)
  results/gemma/fiqa_dev_qids.json, results/gemma/summary_fiqa_dev.json
Outputs:
  results/fiqa_fusion_validation.json
  appends "## Results" section to FIQA-FUSION-VALIDATION.md (once; refuses
  to append twice unless --force-append)
"""
import json, math, re, hashlib, sys, os
from collections import Counter, defaultdict
import numpy as np

ROOT = os.environ.get("ELF_JUDGED_RERUN_ROOT",".")
GEMMA_TEST_BASELINE = 0.31742125729077136   # summary_gemma.json pytrec
BM25_TEST_BASELINE = 0.217509               # overlay_experiments primary variant
GATE_TOL = 0.001
GRID = [round(0.50 + 0.05 * i, 2) for i in range(11)]  # 0.50..1.00
K_RRF = 60
BOOT_N, BOOT_SEED = 10000, 42

def fsha(p):
    return hashlib.sha256(open(p, "rb").read()).hexdigest()

def load_fiqa():
    base = f"{ROOT}/data/fiqa/fiqa"
    corpus = []
    for line in open(f"{base}/corpus.jsonl"):
        r = json.loads(line)
        corpus.append((str(r["_id"]), (r.get("title") or "").strip(), (r.get("text") or "").strip()))
    queries = {}
    for line in open(f"{base}/queries.jsonl"):
        r = json.loads(line); queries[str(r["_id"])] = r["text"]
    def qrels(split):
        q = {}
        for line in open(f"{base}/qrels/{split}.tsv").read().splitlines()[1:]:
            if line.strip():
                a, b, c = line.split("\t")[:3]; q.setdefault(a, {})[b] = int(c)
        return q
    dev_q, test_q = qrels("dev"), qrels("test")
    dev_judged = [q for q in queries if q in dev_q]
    test_judged = [q for q in queries if q in test_q]
    return corpus, queries, dev_q, dev_judged, test_q, test_judged

def per_query_ndcg(ranked_per_q, judged, qrels):
    vals = []
    for qid, ranked in zip(judged, ranked_per_q):
        dcg = sum(qrels[qid].get(d, 0) / math.log2(i + 2) for i, d in enumerate(ranked[:10]))
        ideal = sorted(qrels[qid].values(), reverse=True)[:10]
        idcg = sum(g / math.log2(i + 2) for i, g in enumerate(ideal))
        vals.append(dcg / idcg if idcg else 0.0)
    return vals

def rank_from_scores(S, doc_ids, judged, topk=1000):
    out = []
    for qi, qid in enumerate(judged):
        order = np.argsort(-S[qi], kind="stable")
        ranked = [doc_ids[j] for j in order[:topk + 1] if doc_ids[j] != qid][:topk]
        out.append(ranked)
    return out

def gemma_run(Q16, En, doc_ids, judged):
    Q = Q16.astype(np.float32)
    Qn = Q / np.linalg.norm(Q, axis=1, keepdims=True)
    S = Qn @ En.T
    ids = rank_from_scores(S, doc_ids, judged)
    del S
    return ids

def build_bm25(corpus):
    """Exact overlay_experiments.py primary: rankbm25 k1=1.5 b=0.75 robertson_eps."""
    tok = lambda t: re.findall(r"[a-z0-9]+", t.lower())
    doc_toks = [tok((title + " " + text) if title else text) for _, title, text in corpus]
    doc_len = np.array([len(t) for t in doc_toks], dtype=np.float64)
    avgdl = float(doc_len.mean()); N = len(corpus)
    df = Counter(); postings = defaultdict(list)
    for j, toks in enumerate(doc_toks):
        for term, tf in Counter(toks).items():
            df[term] += 1; postings[term].append((j, tf))
    idf = {t: math.log((N - c + 0.5) / (c + 0.5)) for t, c in df.items()}
    eps = 0.25 * float(np.mean(list(idf.values())))
    idf = {t: (v if v >= 0 else eps) for t, v in idf.items()}
    return tok, doc_len, avgdl, N, postings, idf

def bm25_run(bm, queries, judged, doc_ids, k1=1.5, b=0.75, topk=1000):
    tok, doc_len, avgdl, N, postings, idf = bm
    out = []
    for qid in judged:
        scores = np.zeros(N, dtype=np.float64)
        for term in tok(queries[qid]):
            if term not in postings:
                continue
            w = idf[term]
            for j, tf in postings[term]:
                denom = tf + k1 * (1 - b + b * doc_len[j] / avgdl)
                scores[j] += w * (tf * (k1 + 1) / denom)
        order = np.argsort(-scores, kind="stable")
        out.append([doc_ids[j] for j in order[:topk + 1] if doc_ids[j] != qid][:topk])
    return out

def rrf_fuse(gemma_ids, bm_ids, judged, w, k=K_RRF):
    """Exact overlay_experiments.py rrf(): union candidates, identical-id out,
    score desc then docid desc."""
    fused = []
    for qi, qid in enumerate(judged):
        gr = {d: i + 1 for i, d in enumerate(gemma_ids[qi])}
        br = {d: i + 1 for i, d in enumerate(bm_ids[qi])}
        cand = (set(gr) | set(br)); cand.discard(qid)
        scored = []
        for d in cand:
            s = 0.0
            if d in gr: s += w / (k + gr[d])
            if d in br: s += (1 - w) / (k + br[d])
            scored.append((s, d))
        scored.sort(key=lambda x: (x[0], x[1]), reverse=True)
        fused.append([d for _, d in scored[:1000]])
    return fused

def bootstrap_ci(diff_vals):
    diffs = np.array(diff_vals, dtype=np.float64)
    rng = np.random.default_rng(BOOT_SEED)
    idx = rng.integers(0, len(diffs), size=(BOOT_N, len(diffs)))
    means = diffs[idx].mean(axis=1)
    return {"mean_diff": float(diffs.mean()),
            "ci95_low": float(np.percentile(means, 2.5)),
            "ci95_high": float(np.percentile(means, 97.5)),
            "frac_resamples_le_0": float(np.mean(means <= 0)),
            "n_queries": len(diffs), "resamples": BOOT_N, "seed": BOOT_SEED}

def main():
    dev_emb_path = f"{ROOT}/results/gemma/fiqa_dev_query_emb_fp16.npy"
    dev_qids_path = f"{ROOT}/results/gemma/fiqa_dev_qids.json"
    dev_summary_path = f"{ROOT}/results/gemma/summary_fiqa_dev.json"
    for p in [dev_emb_path, dev_qids_path, dev_summary_path]:
        if not os.path.exists(p):
            print(f"MISSING {p}\nPull from kernel first, e.g.:\n"
                  f"  python3 ~/workspace/custom-connectors/custom.kaggle-secondary/bin/client.py "
                  f"kernel-output invariantx/fiqa-dev-query-encode "
                  f"--file judged_results/{os.path.basename(p)} --out {p}", flush=True)
            return 2

    corpus, queries, dev_q, dev_judged, test_q, test_judged = load_fiqa()
    doc_ids = [d for d, _, _ in corpus]
    assert len(dev_judged) == 500 and len(test_judged) == 648
    assert not (set(dev_judged) & set(test_judged))

    # gate 3: dev emb provenance
    dev_summary = json.load(open(dev_summary_path))
    qids = json.load(open(dev_qids_path))
    assert qids == dev_judged, "dev qids order != local dev judged order"
    assert fsha(dev_emb_path) == dev_summary["emb_sha256"], "dev emb sha256 != kernel summary"
    assert fsha(dev_qids_path) == dev_summary["qids_sha256"], "dev qids sha256 != kernel summary"
    assert dev_summary["zip_sha256"] == "32c7df99ed21252fdfb2cf3f5673502a8d245ee0c44c4a133570d92ce2b3ad02"
    Qdev16 = np.load(dev_emb_path)
    assert Qdev16.shape == (500, 768), Qdev16.shape
    print("gate3 dev provenance OK; probe", dev_summary["determinism_probe"], flush=True)

    E16 = np.load(f"{ROOT}/results/gemma/fiqa_embeddinggemma-2_doc_emb_fp16.npy")
    Qtest16 = np.load(f"{ROOT}/results/gemma/fiqa_embeddinggemma-2_query_emb_fp16.npy")
    assert E16.shape == (len(corpus), 768) and Qtest16.shape == (648, 768)
    E = E16.astype(np.float32)
    En = E / np.linalg.norm(E, axis=1, keepdims=True)
    del E, E16

    # Gemma runs
    gemma_test_ids = gemma_run(Qtest16, En, doc_ids, test_judged)
    gemma_dev_ids = gemma_run(Qdev16, En, doc_ids, dev_judged)
    del En
    g_test_pq = per_query_ndcg(gemma_test_ids, test_judged, test_q)
    g_dev_pq = per_query_ndcg(gemma_dev_ids, dev_judged, dev_q)
    g_test, g_dev = float(np.mean(g_test_pq)), float(np.mean(g_dev_pq))
    print(f"gemma test {g_test:.6f} (baseline {GEMMA_TEST_BASELINE:.6f}) dev {g_dev:.6f}", flush=True)
    assert abs(g_test - GEMMA_TEST_BASELINE) <= GATE_TOL, "gate1 FAIL: gemma test reproduction"

    # BM25 runs
    bm = build_bm25(corpus)
    bm_test_ids = bm25_run(bm, queries, test_judged, doc_ids)
    bm_dev_ids = bm25_run(bm, queries, dev_judged, doc_ids)
    b_test_pq = per_query_ndcg(bm_test_ids, test_judged, test_q)
    b_dev_pq = per_query_ndcg(bm_dev_ids, dev_judged, dev_q)
    b_test, b_dev = float(np.mean(b_test_pq)), float(np.mean(b_dev_pq))
    print(f"bm25 test {b_test:.6f} (baseline {BM25_TEST_BASELINE:.6f}) dev {b_dev:.6f}", flush=True)
    assert abs(b_test - BM25_TEST_BASELINE) <= GATE_TOL, "gate2 FAIL: bm25 test reproduction"

    # dev sweep ONLY, lock w* (ties -> closest to 1.0)
    dev_sweep = {}
    dev_fused_pq = {}
    for w in GRID:
        pq = per_query_ndcg(rrf_fuse(gemma_dev_ids, bm_dev_ids, dev_judged, w), dev_judged, dev_q)
        dev_fused_pq[w] = pq
        dev_sweep[w] = float(np.mean(pq))
        print(f"dev w={w:.2f} fused {dev_sweep[w]:.6f}", flush=True)
    best = max(dev_sweep.values())
    w_star = max(w for w in GRID if dev_sweep[w] == best)  # tie -> closest to 1.0
    print(f"LOCKED w*={w_star:.2f} dev fused {dev_sweep[w_star]:.6f} vs dev gemma {g_dev:.6f}", flush=True)

    # test touched once, at w*
    fused_test_pq = per_query_ndcg(rrf_fuse(gemma_test_ids, bm_test_ids, test_judged, w_star),
                                   test_judged, test_q)
    f_test = float(np.mean(fused_test_pq))
    test_boot = bootstrap_ci([f - g for f, g in zip(fused_test_pq, g_test_pq)])
    dev_boot = bootstrap_ci([f - g for f, g in zip(dev_fused_pq[w_star], g_dev_pq)])
    success = bool(dev_sweep[w_star] > g_dev and f_test > GEMMA_TEST_BASELINE)
    print(f"test fused@w* {f_test:.6f} vs gemma {GEMMA_TEST_BASELINE:.6f} "
          f"diff {f_test - GEMMA_TEST_BASELINE:+.6f} CI [{test_boot['ci95_low']:+.6f}, "
          f"{test_boot['ci95_high']:+.6f}] success={success}", flush=True)

    out = {
        "protocol": "FIQA-FUSION-VALIDATION.md pre-registered 2026-12-20T18:18Z; "
                    "linear-gain nDCG@10; judged-only; identical-id excluded; top-1000; "
                    "weighted RRF k=60; BM25 rankbm25 k1=1.5 b=0.75 robertson_eps, "
                    "punctuation-splitting tokenizer, title+text",
        "gates": {"gemma_test_reproduced": g_test, "gemma_test_baseline": GEMMA_TEST_BASELINE,
                  "bm25_test_reproduced": b_test, "bm25_test_baseline": BM25_TEST_BASELINE,
                  "dev_emb_sha256": fsha(dev_emb_path), "dev_probe": dev_summary["determinism_probe"]},
        "dev": {"n_judged": 500, "gemma_alone": g_dev, "bm25_alone": b_dev,
                "sweep_w_gemma": {f"{w:.2f}": dev_sweep[w] for w in GRID},
                "fused_at_w_star": dev_sweep[w_star], "bootstrap_diff": dev_boot},
        "w_star_locked": w_star,
        "test": {"n_judged": 648, "gemma_alone_baseline": GEMMA_TEST_BASELINE,
                 "gemma_alone_reproduced": g_test, "bm25_alone": b_test,
                 "fused_at_w_star": f_test,
                 "diff_vs_baseline": f_test - GEMMA_TEST_BASELINE,
                 "bootstrap_diff_vs_gemma_reproduced": test_boot},
        "decision_rule": "success iff dev fused@w* > dev gemma-alone AND test fused@w* > 0.317421",
        "validation_success": success,
    }
    json.dump(out, open(f"{ROOT}/results/fiqa_fusion_validation.json", "w"), indent=2)
    print(json.dumps(out, indent=2), flush=True)

    md_path = f"{ROOT}/FIQA-FUSION-VALIDATION.md"
    md = open(md_path).read()
    if "## Results" in md and "--force-append" not in sys.argv:
        print("MD already has Results section; not appending (use --force-append)", flush=True)
        return 0
    section = f"""
## Results

[MEASURED] Executed per locked protocol; machine-readable:
`results/fiqa_fusion_validation.json`.

- Sanity gates: Gemma test reproduced {g_test:.6f} (baseline 0.317421);
  BM25 test reproduced {b_test:.6f} (baseline 0.217509); dev embedding
  sha256 `{fsha(dev_emb_path)}` matches kernel summary, qids order verified,
  determinism probe bit-identical: {dev_summary['determinism_probe']['bit_identical_repeat']}.
- Dev (n=500): Gemma-alone {g_dev:.6f}, BM25-alone {b_dev:.6f}.
  Sweep w:Gemma-weight -> dev fused: """ + \
        ", ".join(f"{w:.2f}->{dev_sweep[w]:.6f}" for w in GRID) + f""".
- **Locked w\\* = {w_star:.2f}** (dev fused {dev_sweep[w_star]:.6f} vs dev
  Gemma-alone {g_dev:.6f}; dev diff bootstrap 95% CI
  [{dev_boot['ci95_low']:+.6f}, {dev_boot['ci95_high']:+.6f}]).
- Test (n=648, touched once at w\\*): fused {f_test:.6f} vs Gemma-alone
  0.317421, diff {f_test - GEMMA_TEST_BASELINE:+.6f}; paired per-query
  bootstrap 95% CI [{test_boot['ci95_low']:+.6f}, {test_boot['ci95_high']:+.6f}]
  (10,000 resamples, seed 42; fraction of resamples <= 0:
  {test_boot['frac_resamples_le_0']:.4f}).
- **Verdict vs pre-registered rule: {'VALIDATION SUCCEEDS' if success else 'VALIDATION FAILS'}**
  (requires dev fused > dev Gemma-alone AND test fused > 0.317421).
  Hybrid system score, not a pure-embedding score.
"""
    with open(md_path, "a") as f:
        f.write(section)
    print("appended Results to", md_path, flush=True)
    return 0

if __name__ == "__main__":
    sys.exit(main())
