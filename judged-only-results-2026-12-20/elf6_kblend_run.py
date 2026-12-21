#!/usr/bin/env python3
"""ELF-6 K-blend experiment, exactly as pre-registered Dec 21, 2026
(ELF6-KBLEND-PREREGISTRATION.md sha256 a40079d2...; Igor authorized run
Dec 21 2026 03:47 ET, local CPU).

Machinery copied from G0 elf6_ab_run.py (load/split/pca/boot/perm/train
original-arm) so split, candidates, gain (2^g-1), and statistics are
identical. Arms: B0 cosine; B1 primary (1-a)z(cos)+a z(logK), theta=0,
a grid 0..0.50 step .025 dev-tuned tie->smallest; B2 cos*K^gamma;
B3 weighted RRF k=60; B4 (only if B1 dev a>0) theta trained as G0
'original' (phi dirs + iterated tower, eta/steps grid tuned on dev by
B1-blend dev score with a optimized per config at seed 11; per seed theta
frozen, a re-tuned on dev, test seed-averaged); shuffle ablation of B1
(logK permuted within query, seeds [11,23,37,53,71], seed-averaged, at a*).
Geometric diagnostic + PCA DIM 16/32 B1 dev sweep (dev only).
z = per-query standardization over top-50 candidates, population std.
"""
import hashlib, io, json, math, os, time, zipfile
import numpy as np

PHI = (1 + math.sqrt(5)) / 2
TAU, LAM_ISO, LAM_E, TOPK = 0.05, 1.0, 0.01, 50
SEEDS = [11, 23, 37, 53, 71]
SPLIT_SEED, BOOT_SEED, PERM_SEED = 20261220, 20261221, 20261222
HERE = os.path.dirname(os.path.abspath(__file__))
EMB_DIR = "/home/hatch/workspace/judged-rerun-2026-12-20/results/gemma"
CACHE = "/home/hatch/workspace/colab-cudaq-torx-2026-12-20/elf6-ab-run/cache"
PREREG = "/home/hatch/workspace/colab-cudaq-torx-2026-12-20/ELF6-KBLEND-PREREGISTRATION.md"
PREREG_SHA = "a40079d210ee86a11e71130d9319497097d41f1e749cf0c2c3aeeaaaf72d25a5"

def load(name):
    raw = open(os.path.join(CACHE, f"{name}.zip"), "rb").read()
    z = zipfile.ZipFile(io.BytesIO(raw))
    corpus = [json.loads(l) for l in z.read(f"{name}/corpus.jsonl").decode().splitlines() if l.strip()]
    queries = [json.loads(l) for l in z.read(f"{name}/queries.jsonl").decode().splitlines() if l.strip()]
    qrels = {}
    for line in z.read(f"{name}/qrels/test.tsv").decode().splitlines()[1:]:
        q, d, s = line.split("\t"); qrels.setdefault(q, {})[d] = int(s)
    judged = [q for q in queries if q["_id"] in qrels]
    doc_ids = [d["_id"] for d in corpus]
    base = os.path.join(EMB_DIR, f"{name}_embeddinggemma-2")
    D = np.load(base + "_doc_emb_fp16.npy").astype(np.float64)
    Q = np.load(base + "_query_emb_fp16.npy").astype(np.float64)
    assert len(D) == len(doc_ids) and len(Q) == len(judged)
    return doc_ids, judged, qrels, D, Q, hashlib.sha256(raw).hexdigest()

def pca(X, dim):
    mu = X.mean(0); _, S, Vt = np.linalg.svd(X - mu, full_matrices=False)
    comps = Vt[:dim].copy()
    for i in range(dim):
        j = np.argmax(np.abs(comps[i]))
        if comps[i, j] < 0: comps[i] = -comps[i]
    return mu, comps

def split(judged, qrels):
    buckets = {}
    for q in judged:
        nrel = sum(1 for v in qrels[q["_id"]].values() if v > 0)
        b = 0 if nrel <= 1 else 1 if nrel <= 3 else 2 if nrel <= 8 else 3
        h = hashlib.sha256(f"{SPLIT_SEED}:{q['_id']}".encode()).hexdigest()
        buckets.setdefault(b, []).append((h, q["_id"]))
    dev, test = set(), set()
    for b, items in buckets.items():
        items.sort()
        for i, (_, qid) in enumerate(items):
            (dev if i % 2 == 0 else test).add(qid)
    return dev, test

class Corpus:
    def __init__(self, name, dim=8):
        self.name, self.dim = name, dim
        self.doc_ids, self.judged, self.qrels, D, Q, self.zip_sha = load(name)
        self.D, self.Q = D, Q
        self.cos = Q @ D.T
        mu, comps = pca(D, dim)
        self.DA = (D - mu) @ comps.T; self.QA = (Q - mu) @ comps.T
        self.qindex = {q["_id"]: i for i, q in enumerate(self.judged)}
        self.cand, self.target, self.cand_rel = {}, {}, {}
        for qi, q in enumerate(self.judged):
            order = np.argsort(-self.cos[qi])[:TOPK + 1]
            cand = [i for i in order if self.doc_ids[i] != q["_id"]][:TOPK]
            self.cand[q["_id"]] = np.array(cand)
            rel = [(self.qrels[q["_id"]].get(self.doc_ids[i], 0), r)
                   for r, i in enumerate(cand)]
            self.cand_rel[q["_id"]] = np.array([r[0] for r in rel])
            pos = [x for x in rel if x[0] > 0]
            pos.sort(key=lambda x: (-x[0], x[1]))
            self.target[q["_id"]] = pos[0][1] if pos else -1
        self.idcg = {}
        for q in self.judged:
            ideal = sorted(self.qrels[q["_id"]].values(), reverse=True)[:10]
            self.idcg[q["_id"]] = sum((2**g - 1) / np.log2(r + 2)
                                       for r, g in enumerate(ideal))
    def feats(self, qid, theta=None):
        qi = self.qindex[qid]; cand = self.cand[qid]
        cos = self.cos[qi][cand]
        th = np.zeros(self.dim) if theta is None else theta
        delta = self.QA[qi][None, :] - (self.DA[cand] + th[None, :])
        K = np.prod(np.cos(delta / 2) ** 2, axis=1)
        return cos, K, delta
    def pq_from_scores(self, qids, score_fn):
        out = []
        for qid in qids:
            s = score_fn(qid)
            order = np.argsort(-s, kind="stable")[:10]
            rel = self.cand_rel[qid][order]
            dcg = sum((2**g - 1) / np.log2(r + 2) for r, g in enumerate(rel))
            out.append(dcg / self.idcg[qid] if self.idcg[qid] else 0.0)
        return np.array(out)
    def dev_tensors(self, dev_qids):
        qs = [q for q in dev_qids if self.target[q] >= 0]
        QA = np.stack([self.QA[self.qindex[q]] for q in qs])
        B = np.stack([self.DA[self.cand[q]] for q in qs])
        tgt = np.array([self.target[q] for q in qs])
        return qs, QA, B, tgt

def z(x):
    sd = x.std()
    return (x - x.mean()) / sd if sd > 0 else np.zeros_like(x)

def boot_ci(diff, seed=BOOT_SEED, n=10000):
    rng = np.random.default_rng(seed)
    idx = rng.integers(0, len(diff), size=(n, len(diff)))
    means = diff[idx].mean(axis=1)
    return [float(np.percentile(means, 2.5)), float(np.percentile(means, 97.5))]

def perm_p(diff, seed=PERM_SEED, n=10000):
    rng = np.random.default_rng(seed)
    signs = rng.choice([-1, 1], size=(n, len(diff)))
    null = np.abs((signs * diff[None, :]).mean(axis=1))
    return float((np.sum(null >= abs(diff.mean())) + 1) / (n + 1))

# --- G0 theta training, 'original' arm only (copied) ---
def K_and_p(QA, B, theta):
    delta = QA[:, None, :] - (B + theta[None, None, :])
    K = np.prod(np.cos(delta / 2) ** 2, axis=2)
    zz = K / TAU; zz = zz - zz.max(axis=1, keepdims=True)
    p = np.exp(zz); p /= p.sum(axis=1, keepdims=True)
    return K, p, delta

def g_quantum(QA, B, theta, tgt):
    K, p, delta = K_and_p(QA, B, theta)
    dL_dK = p / TAU
    dL_dK[np.arange(len(tgt)), tgt] -= 1.0 / TAU
    dK_dtheta = K[:, :, None] * np.tan(delta / 2)
    return np.einsum('nk,nkj->j', dL_dK, dK_dtheta) / len(tgt), p

def g_torx(B, theta, rng=None):
    dim = B.shape[2]; c_e = 1.0 / (np.arange(dim) + 1)
    if rng is not None:
        idx = rng.integers(0, B.shape[1], size=B.shape[:2])
        B = np.take_along_axis(B, idx[:, :, None], axis=1)
    X = B + theta[None, None, :]
    norms = np.linalg.norm(X, axis=2, keepdims=True)
    Xn = X / norms
    G = Xn @ Xn.transpose(0, 2, 1)
    n = B.shape[1]
    dXn = (4.0 / (n * (n - 1))) * ((G - np.eye(n)[None]) @ Xn)
    proj = dXn - Xn * np.sum(dXn * Xn, axis=2, keepdims=True)
    dX = proj / norms
    m = np.mean(X ** 2, axis=1)
    dm = 2.0 * (m - m.mean(axis=1, keepdims=True)) / dim
    dX = dX + LAM_ISO * dm[:, None, :] * (2.0 * X / n)
    return dX.sum(axis=1).mean(axis=0) + 2 * LAM_E * c_e * theta

def unit(v):
    n = np.linalg.norm(v); return v / n if n > 0 else v

def phi_dirs(gQ, gT):
    a = unit(-gQ); b = unit(-gT)
    perp = unit(b - np.dot(b, a) * a)
    return [unit(math.cos(p) * a + math.sin(p) * perp)
            for p in (0, math.pi/6, math.pi/3, math.pi/2)]

def tower_original(s, layers=4):
    w = np.array(s, dtype=float)
    for _ in range(layers):
        w = PHI ** w; w = w / w.sum()
    return w

def train_original(corpus, dev_qids, eta, steps, seed):
    qs, QA, B, tgt = corpus.dev_tensors(dev_qids)
    pooled = B.reshape(-1, corpus.dim); C = np.cov(pooled.T); trC = np.trace(C)
    theta = np.zeros(corpus.dim); rng = np.random.default_rng(seed)
    for step in range(steps):
        gQ, p = g_quantum(QA, B, theta, tgt)
        gT = g_torx(B, theta, rng=rng)
        dirs = phi_dirs(gQ, gT)
        base_mass = float(np.mean(p[np.arange(len(tgt)), tgt]))
        crystal, gaps = [], []
        for u in dirs:
            th1 = theta - eta * u * np.linalg.norm(gQ)
            _, p1, _ = K_and_p(QA, B, th1)
            crystal.append(float(np.mean(p1[np.arange(len(tgt)), tgt])) - base_mass)
            gaps.append(float(u @ C @ u / trC))
        s = np.array(crystal) * (1 + np.array(gaps))
        w = tower_original(s)
        layer = int(rng.choice(4, p=w))
        theta = theta - eta * dirs[layer] * np.linalg.norm(gQ)
    return theta

# --- arm score functions ---
def b1_scores(c, qid, a, theta=None, shuffle_rng=None):
    cos, K, _ = c.feats(qid, theta)
    logK = np.log(np.maximum(K, 1e-300))
    if shuffle_rng is not None:
        logK = logK[shuffle_rng.permutation(len(logK))]
    return (1 - a) * z(cos) + a * z(logK)

def ranks_desc(s):
    order = np.argsort(-s, kind="stable")
    r = np.empty(len(s), dtype=float); r[order] = np.arange(1, len(s) + 1)
    return r

def tune(c, dev_q, grid, score_fn, tie="smallest"):
    best = None; sweep = {}
    for g in grid:
        pq = c.pq_from_scores(dev_q, lambda q, g=g: score_fn(q, g))
        m = float(np.mean(pq)); sweep[str(g)] = m
        if best is None or m > best[1] + 1e-12 or (
                abs(m - best[1]) <= 1e-12 and tie == "largest" and g > best[0]):
            best = (g, m)
    return best[0], best[1], sweep

def contrast(pq, pq0):
    d = pq - pq0
    return {"delta": float(np.mean(d)), "boot95": boot_ci(d), "perm_p": perm_p(d)}

def spearman(x, y):
    rx = ranks_desc(-x); ry = ranks_desc(-y)  # ascending ranks via negation trick on desc
    # ranks_desc(-x): largest -x (smallest x) gets rank1 -> ascending rank, ties by position
    return float(np.corrcoef(rx, ry)[0, 1])

def auc(pos, neg):
    # Mann-Whitney with tie correction via average ranks
    x = np.concatenate([pos, neg]); order = np.argsort(x, kind="stable")
    r = np.empty(len(x), dtype=float); r[order] = np.arange(1, len(x) + 1)
    # average tied ranks
    sx = x[order]; i = 0
    rr = r[order].copy()
    while i < len(sx):
        j = i
        while j + 1 < len(sx) and sx[j + 1] == sx[i]: j += 1
        if j > i: rr[i:j+1] = rr[i:j+1].mean()
        i = j + 1
    r[order] = rr
    n1, n0 = len(pos), len(neg)
    return float((r[:n1].sum() - n1 * (n1 + 1) / 2) / (n1 * n0))

def diagnostic(c, all_q):
    cos_all, logK_all, rel_all, delta_all = [], [], [], []
    err_x, err_y = [], []
    for qid in all_q:
        cos, K, delta = c.feats(qid)
        logK = np.log(np.maximum(K, 1e-300))
        rel = c.cand_rel[qid]
        cos_all.append(cos); logK_all.append(logK); rel_all.append(rel)
        delta_all.append(delta)
        below = (np.arange(len(rel)) >= 10) & (rel > 0)
        if below.sum() > 0:
            err_x.append(float(logK[below].mean())); err_y.append(int(below.sum()))
    cos_all = np.concatenate(cos_all); logK_all = np.concatenate(logK_all)
    rel_all = np.concatenate(rel_all); delta_all = np.vstack(delta_all)
    pos, neg = logK_all[rel_all > 0], logK_all[rel_all == 0]
    # partial: residualize logK and relevance on cos (linear), correlate
    A = np.vstack([np.ones_like(cos_all), cos_all]).T
    rl = logK_all - A @ np.linalg.lstsq(A, logK_all, rcond=None)[0]
    ry = (rel_all > 0).astype(float)
    ry = ry - A @ np.linalg.lstsq(A, ry, rcond=None)[0]
    return {
        "n_candidates": int(len(cos_all)), "n_relevant_candidates": int((rel_all > 0).sum()),
        "delta_abs_mean": float(np.abs(delta_all).mean()),
        "delta_abs_p50": float(np.percentile(np.abs(delta_all), 50)),
        "delta_abs_p95": float(np.percentile(np.abs(delta_all), 95)),
        "logK_mean": float(logK_all.mean()), "logK_sd": float(logK_all.std()),
        "logK_p5_p50_p95": [float(np.percentile(logK_all, p)) for p in (5, 50, 95)],
        "spearman_logK_cos": spearman(logK_all, cos_all),
        "pearson_logK_cos": float(np.corrcoef(logK_all, cos_all)[0, 1]),
        "logK_relevant_mean": float(pos.mean()), "logK_nonrelevant_mean": float(neg.mean()),
        "logK_auc_relevant": auc(pos, neg),
        "partial_corr_logK_relevance_given_cos": float(np.corrcoef(rl, ry)[0, 1]),
        "ranking_error_n_queries_with_relevant_below10": len(err_y),
        "ranking_error_corr_meanlogK_below_vs_count": (
            float(np.corrcoef(err_x, err_y)[0, 1]) if len(err_y) > 2 else None),
        "ranking_error_spearman": (spearman(np.array(err_x), np.array(err_y, dtype=float))
                                   if len(err_y) > 2 else None),
    }

def main():
    t0 = time.time()
    sha = hashlib.sha256(open(PREREG, "rb").read()).hexdigest()
    assert sha == PREREG_SHA, f"prereg hash mismatch {sha}"
    report = {"prereg_sha256": sha, "seeds": SEEDS, "split_seed": SPLIT_SEED,
              "gain": "2^g-1", "corpora": {}}
    a_grid = [round(0.025 * i, 3) for i in range(21)]
    for name, expect in [("nfcorpus", 0.3684), ("fiqa", 0.3174)]:
        c = Corpus(name, dim=8)
        all_q = [q["_id"] for q in c.judged]
        dev_set, test_set = split(c.judged, c.qrels)
        dev_q = [q for q in all_q if q in dev_set]
        test_q = [q for q in all_q if q in test_set]
        pq0_all = c.pq_from_scores(all_q, lambda q: c.feats(q)[0])
        a0_all = float(np.mean(pq0_all))
        entry = {"zip_sha256": c.zip_sha, "n_judged": len(all_q),
                 "n_dev": len(dev_q), "n_test": len(test_q),
                 "B0_full_repro": a0_all, "B0_expected": expect,
                 "repro_diff": abs(a0_all - expect)}
        assert entry["repro_diff"] <= 0.002, entry
        pq0_dev = c.pq_from_scores(dev_q, lambda q: c.feats(q)[0])
        pq0_test = c.pq_from_scores(test_q, lambda q: c.feats(q)[0])
        entry["B0_dev"] = float(np.mean(pq0_dev)); entry["B0_test"] = float(np.mean(pq0_test))
        arms = {}
        # B1 primary
        a_star, b1_dev, sweep = tune(c, dev_q, a_grid, lambda q, a: b1_scores(c, q, a))
        pq_b1_test = c.pq_from_scores(test_q, lambda q: b1_scores(c, q, a_star))
        arms["B1"] = {"a_star": a_star, "dev_ndcg": b1_dev, "dev_sweep": sweep,
                      "test_ndcg": float(np.mean(pq_b1_test)),
                      "vs_B0_test": contrast(pq_b1_test, pq0_test)}
        # shuffle ablation at a_star, seed-averaged
        pq_shuf_seeds = []
        for seed in SEEDS:
            rng = np.random.default_rng(seed)
            pq_shuf_seeds.append(c.pq_from_scores(
                test_q, lambda q: b1_scores(c, q, a_star, shuffle_rng=rng)))
        pq_shuf = np.mean(pq_shuf_seeds, axis=0)
        arms["B1_shuffle"] = {"test_ndcg": float(np.mean(pq_shuf)),
                              "test_per_seed": [float(np.mean(p)) for p in pq_shuf_seeds],
                              "vs_B0_test": contrast(pq_shuf, pq0_test)}
        # B2 multiplicative
        gammas = [0, 0.01, 0.02, 0.05, 0.1, 0.2, 0.5]
        def b2(q, g):
            cos, K, _ = c.feats(q); return cos * np.maximum(K, 1e-300) ** g
        g_star, b2_dev, sweep2 = tune(c, dev_q, gammas, b2)
        pq_b2 = c.pq_from_scores(test_q, lambda q: b2(q, g_star))
        arms["B2"] = {"gamma_star": g_star, "dev_ndcg": b2_dev, "dev_sweep": sweep2,
                      "test_ndcg": float(np.mean(pq_b2)),
                      "vs_B0_test": contrast(pq_b2, pq0_test)}
        # B3 RRF
        ws = [round(0.50 + 0.05 * i, 2) for i in range(11)]
        def b3(q, w):
            cos, K, _ = c.feats(q)
            return w / (60 + ranks_desc(cos)) + (1 - w) / (60 + ranks_desc(K))
        w_star, b3_dev, sweep3 = tune(c, dev_q, ws, b3, tie="largest")
        pq_b3 = c.pq_from_scores(test_q, lambda q: b3(q, w_star))
        arms["B3"] = {"w_cos_star": w_star, "dev_ndcg": b3_dev, "dev_sweep": sweep3,
                      "test_ndcg": float(np.mean(pq_b3)),
                      "vs_B0_test": contrast(pq_b3, pq0_test)}
        # B4 only if a_star > 0
        if a_star > 0:
            best = None
            for eta in (0.01, 0.03, 0.1, 0.3):
                for steps in (5, 10, 20):
                    th = train_original(c, dev_q, eta, steps, 11)
                    a_c, dev_c, _ = tune(c, dev_q, a_grid,
                                         lambda q, a, th=th: b1_scores(c, q, a, theta=th))
                    if best is None or dev_c > best[0]:
                        best = (dev_c, eta, steps, a_c)
            _, eta_star, steps_star, _ = best
            pq_seeds, a_per_seed, dev_per_seed = [], [], []
            for seed in SEEDS:
                th = train_original(c, dev_q, eta_star, steps_star, seed)
                a_s, dev_s, _ = tune(c, dev_q, a_grid,
                                     lambda q, a, th=th: b1_scores(c, q, a, theta=th))
                a_per_seed.append(a_s); dev_per_seed.append(dev_s)
                pq_seeds.append(c.pq_from_scores(
                    test_q, lambda q, th=th, a_s=a_s: b1_scores(c, q, a_s, theta=th)))
            pq_b4 = np.mean(pq_seeds, axis=0)
            arms["B4"] = {"eta_star": eta_star, "steps_star": steps_star,
                          "a_per_seed": a_per_seed, "dev_per_seed": dev_per_seed,
                          "test_ndcg": float(np.mean(pq_b4)),
                          "test_per_seed": [float(np.mean(p)) for p in pq_seeds],
                          "vs_B0_test": contrast(pq_b4, pq0_test)}
        else:
            arms["B4"] = {"skipped": "B1 dev a_star == 0"}
        entry["arms"] = arms
        entry["diagnostic"] = diagnostic(c, all_q)
        # DIM sensitivity, dev only
        sens = {}
        for dim in (16, 32):
            cd = Corpus(name, dim=dim)
            a_d, dev_d, sweep_d = tune(cd, dev_q, a_grid, lambda q, a: b1_scores(cd, q, a))
            sens[str(dim)] = {"a_star_dev": a_d, "dev_ndcg": dev_d, "dev_sweep": sweep_d}
        entry["dim_sensitivity_dev_only"] = sens
        report["corpora"][name] = entry
        print(name, "gate", round(a0_all, 5), "B0 dev/test",
              round(entry["B0_dev"], 4), round(entry["B0_test"], 4),
              "a*", a_star, "B1 test", round(arms["B1"]["test_ndcg"], 4),
              "delta", round(arms["B1"]["vs_B0_test"]["delta"], 5),
              "CI", [round(x, 5) for x in arms["B1"]["vs_B0_test"]["boot95"]],
              "p", round(arms["B1"]["vs_B0_test"]["perm_p"], 4),
              "shuffle delta", round(arms["B1_shuffle"]["vs_B0_test"]["delta"], 5),
              "gamma*", g_star, "w*", w_star, flush=True)
    # Holm across two corpora on B1 perm p
    ps = sorted((report["corpora"][n]["arms"]["B1"]["vs_B0_test"]["perm_p"], n)
                for n in report["corpora"])
    holm = {}
    for i, (p, n) in enumerate(ps):
        holm[n] = min(1.0, p * (len(ps) - i))
    # enforce monotonicity
    ordered = [n for _, n in ps]
    for i in range(1, len(ordered)):
        holm[ordered[i]] = max(holm[ordered[i]], holm[ordered[i-1]])
    report["holm_B1_perm_p"] = holm
    report["runtime_s"] = time.time() - t0
    with open(os.path.join(HERE, "results.json"), "w") as f:
        json.dump(report, f, indent=2)
    print("holm", holm, "runtime", round(report["runtime_s"], 1))

if __name__ == "__main__":
    main()
