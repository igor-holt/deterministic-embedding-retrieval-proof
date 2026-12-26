#!/usr/bin/env python3
"""ELF bootstrap statistics, LINEAR gain rerun (Gate 0 correction, #dwwl3w).

Igor approved Dec 21, 2026 07:04 ET: rerun bootstrap with headline scoring,
fold into publish-v3. Supersedes results/stats_bootstrap.json, which
recomputed per-query nDCG@10 with exponential gain (2^g-1) while headline
scores are pytrec_eval linear gain. On graded NFCorpus that shifted means and
the Gemma-Qwen diff (+0.00562 exp vs +0.00669 headline); the published CI and
Holm p=0.448 belonged to the exp-gain estimate. Old file kept untouched.

Method identical to the superseded run except gain: per-query nDCG@10 with
LINEAR gain g/log2(rank+2) over top10 grades from per_query.json files, linear
ideal from test qrels; percentile bootstrap 95% CI (B=10000), paired sign-flip
permutation two-sided (P=10000), Wilcoxon signed-rank (scipy), Holm across
family = 8 Gemma-vs-competitor paired tests, seed 20261220.
"""
import json, math, os
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
SEED, B, P = 20261220, 10000, 10000

ARMS = {
    "scifact": ["embeddinggemma-2", "bm25", "qwen3-0.6b", "bge-m3", "exact_embed"],
    "nfcorpus": ["embeddinggemma-2", "bm25", "qwen3-0.6b", "bge-m3", "exact_embed"],
    "fiqa": ["embeddinggemma-2"],
}
# Headline pytrec_eval means (summary_gemma.json / summary_competitor.json)
HEADLINE = {
    ("scifact", "embeddinggemma-2"): 0.8520202907411374,
    ("scifact", "bm25"): 0.5597016150134457,
    ("scifact", "qwen3-0.6b"): 0.7001880700202537,
    ("scifact", "bge-m3"): 0.6423228303527942,
    ("scifact", "exact_embed"): 0.6446369336924269,
    ("nfcorpus", "embeddinggemma-2"): 0.36840369715448695,
    ("nfcorpus", "bm25"): 0.26640357122946823,
    ("nfcorpus", "qwen3-0.6b"): 0.36171329646429556,
    ("nfcorpus", "bge-m3"): 0.3156955647404359,
    ("nfcorpus", "exact_embed"): 0.31621772617553945,
    ("fiqa", "embeddinggemma-2"): 0.31742125729077136,
}
# Hand (linear, retained top10) means from the same summaries: reconstruction
# must match these essentially exactly; gap to pytrec is the known NFCorpus
# identical-text tie-ordering residual (max 0.001016, BM25 zero-score fill).
HAND = {
    ("nfcorpus", "embeddinggemma-2"): 0.36918988147447007,
    ("nfcorpus", "bm25"): 0.26741976978582177,
    ("nfcorpus", "qwen3-0.6b"): 0.3624534730653733,
    ("nfcorpus", "bge-m3"): 0.31662027751774086,
    ("nfcorpus", "exact_embed"): 0.31695010447409866,
}
TOL_HEADLINE = {"scifact": 1e-9, "fiqa": 1e-9, "nfcorpus": 0.0011}

def per_query_path(task, arm):
    if arm == "embeddinggemma-2":
        return os.path.join(HERE, "results/gemma", f"{task}_embeddinggemma-2_per_query.json")
    return os.path.join(HERE, "results/competitor", f"{task}_{arm}_per_query.json")

def load_qrels(task):
    qrels = {}
    path = os.path.join(HERE, "data", task, task, "qrels/test.tsv")
    with open(path) as f:
        next(f)
        for line in f:
            if line.strip():
                q, d, s = line.rstrip("\n").split("\t")[:3]
                qrels.setdefault(q, {})[d] = int(s)
    return qrels

def linear_ndcg(task, arm, qrels):
    """qid -> linear-gain nDCG@10 from retained top10 grades + linear ideal."""
    per = json.load(open(per_query_path(task, arm)))
    out = {}
    for qid, rec in per.items():
        dcg = sum(x["grade"] / math.log2(i + 2) for i, x in enumerate(rec["top10"][:10]))
        ideal = sorted(qrels[qid].values(), reverse=True)[:10]
        idcg = sum(g / math.log2(i + 2) for i, g in enumerate(ideal))
        out[qid] = dcg / idcg if idcg else 0.0
    return out

def boot_ci(rng, vals):
    vals = np.asarray(vals)
    idx = rng.integers(0, len(vals), size=(B, len(vals)))
    means = vals[idx].mean(axis=1)
    return [float(np.percentile(means, 2.5)), float(np.percentile(means, 97.5))]

def perm_p(rng, diff):
    diff = np.asarray(diff)
    obs = abs(diff.mean())
    signs = rng.choice([-1.0, 1.0], size=(P, len(diff)))
    null = np.abs((signs * diff).mean(axis=1))
    return float((np.sum(null >= obs) + 1) / (P + 1))

def holm(pvals):
    m = len(pvals)
    order = np.argsort(pvals)
    adj = np.empty(m)
    running = 0.0
    for rank, i in enumerate(order):
        running = max(running, (m - rank) * pvals[i])
        adj[i] = min(running, 1.0)
    return adj.tolist()

def main():
    try:
        from scipy.stats import wilcoxon
    except ImportError:
        wilcoxon = None
    rng = np.random.default_rng(SEED)
    datasets, scores, gates = {}, {}, []
    for task, arms in ARMS.items():
        qrels = load_qrels(task)
        datasets[task] = {}
        scores[task] = {}
        for arm in arms:
            pq = linear_ndcg(task, arm, qrels)
            scores[task][arm] = pq
            vals = np.array([pq[q] for q in sorted(pq)])
            mean = float(vals.mean())
            headline = HEADLINE[(task, arm)]
            resid = mean - headline
            gate = {"dataset": task, "arm": arm, "linear_mean": mean,
                    "headline_pytrec": headline, "residual": resid,
                    "tolerance": TOL_HEADLINE[task],
                    "pass": bool(abs(resid) <= TOL_HEADLINE[task])}
            if (task, arm) in HAND:
                gate["hand_mean"] = HAND[(task, arm)]
                gate["hand_abs_diff"] = abs(mean - HAND[(task, arm)])
                gate["pass"] = gate["pass"] and gate["hand_abs_diff"] <= 1e-9
            gates.append(gate)
            datasets[task][arm] = {
                "n": int(len(vals)), "mean": mean, "ci95": boot_ci(rng, vals),
                "median": float(np.median(vals)), "sd": float(vals.std(ddof=0)),
            }
            print(task, arm, "n", len(vals), "mean", round(mean, 6),
                  "headline", round(headline, 6), "resid", f"{resid:+.6f}",
                  "gate", "PASS" if gate["pass"] else "FAIL", flush=True)
    if not all(g["pass"] for g in gates):
        raise SystemExit("SANITY GATE FAILED — not writing results, do not fold in")

    paired = []
    for task in ("scifact", "nfcorpus"):
        gemma = scores[task]["embeddinggemma-2"]
        for arm in ARMS[task][1:]:
            other = scores[task][arm]
            qids = sorted(set(gemma) & set(other))
            diff = np.array([gemma[q] - other[q] for q in qids])
            rec = {"dataset": task, "a": "embeddinggemma-2", "b": arm,
                   "n_paired": int(len(qids)), "mean_diff": float(diff.mean()),
                   "diff_ci95": boot_ci(rng, diff), "perm_p": perm_p(rng, diff)}
            if wilcoxon is not None:
                rec["wilcoxon_p"] = float(wilcoxon(diff).pvalue)
            paired.append(rec)
            print(task, "gemma vs", arm, "diff", round(rec["mean_diff"], 6),
                  "CI", [round(x, 6) for x in rec["diff_ci95"]],
                  "perm_p", rec["perm_p"], flush=True)
    for rec, hp in zip(paired, holm([r["perm_p"] for r in paired])):
        rec["holm_p"] = float(hp)

    # Diff gate: NFCorpus Gemma-Qwen must be headline-consistent (~+0.00669)
    nfc = next(r for r in paired if r["dataset"] == "nfcorpus" and r["b"] == "qwen3-0.6b")
    headline_diff = (HEADLINE[("nfcorpus", "embeddinggemma-2")]
                     - HEADLINE[("nfcorpus", "qwen3-0.6b")])
    means_diff = (datasets["nfcorpus"]["embeddinggemma-2"]["mean"]
                  - datasets["nfcorpus"]["qwen3-0.6b"]["mean"])
    assert abs(nfc["mean_diff"] - means_diff) <= 1e-12, "mean_diff != diff of means"
    assert abs(nfc["mean_diff"] - headline_diff) <= 0.0011, "diff not headline-consistent"
    print("NFCorpus gemma-qwen diff", nfc["mean_diff"], "headline diff", headline_diff,
          "CI", nfc["diff_ci95"], "holm_p", nfc["holm_p"], flush=True)

    out = {
        "seed": SEED, "bootstrap_B": B, "permutation_P": P,
        "method": ("per-query nDCG@10 recomputed from top10 grades + test qrels ideal "
                   "with LINEAR gain g/log2(rank+2) = headline pytrec_eval ndcg_cut.10 "
                   "scoring; percentile bootstrap 95% CI; paired sign-flip permutation "
                   "two-sided; Wilcoxon signed-rank scipy if available; Holm across "
                   "family = all Gemma-vs-competitor paired tests (2 datasets x 4 = 8)"),
        "correction_note": ("Gate 0 correction (#dwwl3w), Igor approved rerun route "
                            "2026-12-21: supersedes stats_bootstrap.json, which used "
                            "exponential gain (2^g-1) inconsistent with headline linear "
                            "scoring. NFCorpus Gemma-Qwen diff +0.00562 (exp) -> "
                            f"{nfc['mean_diff']:+.6f} (linear; headline +{headline_diff:.6f}, "
                            "residual = known NFCorpus identical-text tie-ordering diffs). Old file "
                            "retained untouched for provenance; cite this file."),
        "sanity_gates": gates,
        "datasets": datasets,
        "paired_tests": paired,
    }
    path = os.path.join(HERE, "results/stats_bootstrap_linear.json")
    with open(path, "w") as f:
        json.dump(out, f, indent=1)
    print("wrote", path)

if __name__ == "__main__":
    main()
