#!/usr/bin/env python3
"""ELF-6 G0 A/B run (Igor authorized Dec 20 2026 18:53 ET, Colab lane;
local CPU equivalent from retained embeddings, notebook twin alongside).

Arms (all else identical): A0 cosine; A1-original phi-grid + iterated
renormalized beta^w tower; A1-corrected slerp + non-collapsing
w~beta^(layers*s/temp); A3 equal-weight phi-grid control (+A3s slerp
supplementary); A1-hyperneat CPPN per-channel step scale evolved on dev.
Global theta in PCA-8 doc-side offset trained on DEV judged queries only
(supervised target = best relevant in top-50 cosine candidates), eta/T/temp
dev-tuned small grid, frozen, single test eval. Rerank top-50 by
K=prod cos^2(delta/2). Operationalizations not in source are labelled:
crystal_l = dev mean delta softmax(K/tau)[target] for one step along u_l;
spectral_gap_l = u_l^T C u_l / tr(C), C = pooled dev candidate-angle cov.
g_T analytic (FD-checked in-script) equivalent of spec FD definition.
"""
import hashlib, io, json, math, os, time, urllib.request, zipfile
import numpy as np

PHI = (1 + math.sqrt(5)) / 2
TAU, LAM_ISO, LAM_E, TOPK, DIM = 0.05, 1.0, 0.01, 50, 8
C_E = 1.0 / (np.arange(DIM) + 1)
SEEDS = [11, 23, 37, 53, 71]
SPLIT_SEED, BOOT_SEED, PERM_SEED = 20261220, 20261221, 20261222
HERE = os.path.dirname(os.path.abspath(__file__))
EMB_DIR = os.environ.get("ELF6_EMB_DIR",
    "/home/hatch/workspace/judged-rerun-2026-12-20/results/gemma")
CACHE = os.path.join(HERE, "cache"); os.makedirs(CACHE, exist_ok=True)

def load(name):
    cache = os.path.join(CACHE, f"{name}.zip")
    if not os.path.exists(cache):
        raw = urllib.request.urlopen(
            f"https://public.ukp.informatik.tu-darmstadt.de/thakur/BEIR/datasets/{name}.zip",
            timeout=300).read()
        open(cache, "wb").write(raw)
    raw = open(cache, "rb").read(); z = zipfile.ZipFile(io.BytesIO(raw))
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

def pca8(X):
    mu = X.mean(0); _, S, Vt = np.linalg.svd(X - mu, full_matrices=False)
    comps = Vt[:DIM].copy()
    for i in range(DIM):
        j = np.argmax(np.abs(comps[i]))
        if comps[i, j] < 0: comps[i] = -comps[i]
    return mu, comps

def split(judged, qrels):
    """50/50 qid-hash, stratified by relevance-count bucket, seed pinned."""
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
    def __init__(self, name):
        self.name = name
        self.doc_ids, self.judged, self.qrels, D, Q, self.zip_sha = load(name)
        self.cos = Q @ D.T
        mu, comps = pca8(D)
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

    def per_query_ndcg(self, qids, theta=None):
        """theta None -> cosine A0; else rerank top-50 by K(theta)."""
        out = []
        for qid in qids:
            qi = self.qindex[qid]; cand = self.cand[qid]
            if theta is None:
                order = np.argsort(-self.cos[qi][cand])[:10]
            else:
                delta = self.QA[qi][None, :] - (self.DA[cand] + theta[None, :])
                K = np.prod(np.cos(delta / 2) ** 2, axis=1)
                order = np.argsort(-K)[:10]
            rel = self.cand_rel[qid][order]
            dcg = sum((2**g - 1) / np.log2(r + 2) for r, g in enumerate(rel))
            out.append(dcg / self.idcg[qid] if self.idcg[qid] else 0.0)
        return np.array(out)

    def dev_tensors(self, dev_qids):
        qs = [q for q in dev_qids if self.target[q] >= 0]
        QA = np.stack([self.QA[self.qindex[q]] for q in qs])          # (n,8)
        B = np.stack([self.DA[self.cand[q]] for q in qs])             # (n,50,8)
        tgt = np.array([self.target[q] for q in qs])
        return qs, QA, B, tgt

def K_and_p(QA, B, theta):
    delta = QA[:, None, :] - (B + theta[None, None, :])               # (n,50,8)
    K = np.prod(np.cos(delta / 2) ** 2, axis=2)                       # (n,50)
    z = K / TAU; z = z - z.max(axis=1, keepdims=True)
    p = np.exp(z); p /= p.sum(axis=1, keepdims=True)
    return K, p, delta

def g_quantum(QA, B, theta, tgt):
    K, p, delta = K_and_p(QA, B, theta)
    dL_dK = p / TAU
    dL_dK[np.arange(len(tgt)), tgt] -= 1.0 / TAU
    dK_dtheta = K[:, :, None] * np.tan(delta / 2)
    return np.einsum('nk,nkj->j', dL_dK, dK_dtheta) / len(tgt), p

def torx_loss(B1, theta):
    X = B1 + theta[None, :]; Xn = X / np.linalg.norm(X, axis=1, keepdims=True)
    G = Xn @ Xn.T; n = len(B1)
    orth = float(np.mean(G[~np.eye(n, dtype=bool)] ** 2))
    iso = float(np.var(np.mean(X ** 2, axis=0)))
    return orth + LAM_ISO * iso + LAM_E * float(C_E @ theta ** 2)

def g_torx(B, theta, rng=None):
    """Mean over queries of analytic dL_T/dtheta; optional bootstrap
    resample of candidate rows per query (spec: g_T on resampled sets)."""
    if rng is not None:
        idx = rng.integers(0, B.shape[1], size=B.shape[:2])
        B = np.take_along_axis(B, idx[:, :, None], axis=1)
    X = B + theta[None, None, :]                                      # (n,50,8)
    norms = np.linalg.norm(X, axis=2, keepdims=True)
    Xn = X / norms
    G = Xn @ Xn.transpose(0, 2, 1)                                    # (n,50,50)
    n = B.shape[1]
    # orth = (||G||_F^2 - n)/(n(n-1)); d/dXn = 4/(n(n-1)) * (G - I) Xn
    dXn = (4.0 / (n * (n - 1))) * ((G - np.eye(n)[None]) @ Xn)
    # project through row normalization
    proj = dXn - Xn * np.sum(dXn * Xn, axis=2, keepdims=True)
    dX = proj / norms
    # iso: Var_j(mean_i X_ij^2)
    m = np.mean(X ** 2, axis=1)                                       # (n,8)
    dm = 2.0 * (m - m.mean(axis=1, keepdims=True)) / DIM
    dX = dX + LAM_ISO * dm[:, None, :] * (2.0 * X / n)
    return dX.sum(axis=1).mean(axis=0) + 2 * LAM_E * C_E * theta

def unit(v):
    n = np.linalg.norm(v); return v / n if n > 0 else v

def phi_dirs(gQ, gT):
    a = unit(-gQ); b = unit(-gT)
    perp = unit(b - np.dot(b, a) * a)
    return [unit(math.cos(p) * a + math.sin(p) * perp)
            for p in (0, math.pi/6, math.pi/3, math.pi/2)]

def slerp_dirs(gQ, gT):
    a, b = unit(-gQ), unit(-gT)
    alpha = math.acos(max(-1, min(1, float(np.dot(a, b)))))
    if alpha < 1e-12: return [a.copy() for _ in range(4)]
    return [unit(math.sin((1-t)*alpha)/math.sin(alpha)*a +
                 math.sin(t*alpha)/math.sin(alpha)*b)
            for t in (0, 1/3, 2/3, 1.0)]

def tower_original(s, layers=4):
    w = np.array(s, dtype=float)
    for _ in range(layers):
        w = PHI ** w; w = w / w.sum()
    return w

def tower_corrected(s, temp, layers=4):
    w = PHI ** (layers * np.array(s, dtype=float) / temp)
    return w / w.sum()

def train(corpus, dev_qids, arm, eta, steps, temp, seed, channel_scale=None):
    qs, QA, B, tgt = corpus.dev_tensors(dev_qids)
    pooled = B.reshape(-1, DIM); C = np.cov(pooled.T); trC = np.trace(C)
    theta = np.zeros(DIM); rng = np.random.default_rng(seed)
    ratios, chosen = [], []
    for step in range(steps):
        gQ, p = g_quantum(QA, B, theta, tgt)
        gT = g_torx(B, theta, rng=rng if arm != 'A3det' else None)
        dirs = slerp_dirs(gQ, gT) if arm in ('corrected', 'hyperneat', 'A3s') \
            else phi_dirs(gQ, gT)
        base_mass = float(np.mean(p[np.arange(len(tgt)), tgt]))
        crystal, gaps = [], []
        for u in dirs:
            th1 = theta - eta * u * np.linalg.norm(gQ)
            _, p1, _ = K_and_p(QA, B, th1)
            crystal.append(float(np.mean(p1[np.arange(len(tgt)), tgt])) - base_mass)
            gaps.append(float(u @ C @ u / trC))
        s = np.array(crystal) * (1 + np.array(gaps))
        if arm == 'original': w = tower_original(s)
        elif arm in ('corrected', 'hyperneat'): w = tower_corrected(s, temp)
        else: w = np.full(4, 0.25)
        ratios.append(float(w.max() / w.min()))
        layer = int(rng.choice(4, p=w)); chosen.append(layer)
        step_vec = eta * dirs[layer] * np.linalg.norm(gQ)
        if channel_scale is not None: step_vec = step_vec * channel_scale
        theta = theta - step_vec
    return theta, {"weight_ratio_mean": float(np.mean(ratios)),
                   "weight_ratio_max": float(np.max(ratios)),
                   "layers_chosen": chosen, "theta_norm": float(np.linalg.norm(theta)),
                   "theta": theta.tolist()}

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

# --- HyperNEAT CPPN: genome -> per-channel step scale, evolved on dev ---
def cppn_scale(genome):
    # genome: W1 (6x3) b1(6) W2(6) b2 ; inputs (j/7*2-1, sin, cos)
    W1 = genome[:18].reshape(6, 3); b1 = genome[18:24]
    W2 = genome[24:30]; b2 = genome[30]
    x = np.array([[j/7*2-1, math.sin(2*math.pi*j/8), math.cos(2*math.pi*j/8)]
                  for j in range(DIM)])
    h = np.sin(x @ W1.T + b1)
    return np.exp(0.5 * np.tanh(h @ W2 + b2))

def evolve_cppn(corpus, dev_qids, eta, steps, temp, seed=11):
    rng = np.random.default_rng(20261223)
    pop = [np.zeros(31)] + [rng.normal(0, 0.7, 31) for _ in range(23)]
    def fitness(g):
        theta, _ = train(corpus, dev_qids, 'hyperneat', eta, steps, temp,
                         seed, channel_scale=cppn_scale(g))
        return float(np.mean(corpus.per_query_ndcg(dev_qids, theta)))
    scored = sorted(((fitness(g), g) for g in pop), key=lambda x: -x[0])
    for gen in range(10):
        parents = [g for _, g in scored[:6]]
        children = parents + [p + rng.normal(0, 0.35, 31)
                              for p in parents for _ in range(3)]
        scored = sorted(((fitness(g), g) for g in children), key=lambda x: -x[0])
    return scored[0][1], scored[0][0]

def main():
    t0 = time.time(); report = {"protocol": "ELF6-AB-PROTOCOL.md a590604b",
        "seeds": SEEDS, "split_seed": SPLIT_SEED, "corpora": {}}
    # FD check analytic g_T vs spec FD definition, one synthetic set
    rng = np.random.default_rng(0); B1 = rng.normal(0, 0.3, (50, DIM))
    th = rng.normal(0, 0.05, DIM); ga = g_torx(B1[None], th)
    gf = np.array([(torx_loss(B1, th + 1e-6*np.eye(DIM)[j]) -
                    torx_loss(B1, th - 1e-6*np.eye(DIM)[j])) / 2e-6
                   for j in range(DIM)])
    report["gT_analytic_vs_FD_max_abs"] = float(np.max(np.abs(ga - gf)))
    assert report["gT_analytic_vs_FD_max_abs"] < 1e-6, ga - gf

    for name, expect in [("nfcorpus", 0.3684), ("fiqa", 0.3174)]:
        c = Corpus(name)
        all_q = [q["_id"] for q in c.judged]
        a0_all = float(np.mean(c.per_query_ndcg(all_q)))
        dev_set, test_set = split(c.judged, c.qrels)
        dev_q = [q for q in all_q if q in dev_set]
        test_q = [q for q in all_q if q in test_set]
        entry = {"zip_sha256": c.zip_sha, "n_judged": len(all_q),
                 "n_dev": len(dev_q), "n_test": len(test_q),
                 "A0_full_repro": a0_all, "A0_expected": expect,
                 "repro_diff": abs(a0_all - expect)}
        assert entry["repro_diff"] <= 0.002, entry
        entry["A0_dev"] = float(np.mean(c.per_query_ndcg(dev_q)))
        entry["A0_test"] = float(np.mean(c.per_query_ndcg(test_q)))
        entry["K_theta0_dev_diag"] = float(np.mean(c.per_query_ndcg(dev_q, np.zeros(DIM))))
        entry["K_theta0_test_diag"] = float(np.mean(c.per_query_ndcg(test_q, np.zeros(DIM))))
        a0_test_pq = c.per_query_ndcg(test_q)

        # dev tuning: eta x steps for original/corrected/A3 (seed 11);
        # temperature for corrected. Small grid, dev only.
        grid = [(eta, st) for eta in (0.01, 0.03, 0.1, 0.3) for st in (5, 10, 20)]
        tuned = {}
        for arm in ("original", "corrected", "A3", "A3s"):
            best = None
            temps = (0.0003, 0.001, 0.003, 0.01, 0.03) if arm == "corrected" else (None,)
            for eta, st in grid:
                for temp in temps:
                    theta, diag = train(c, dev_q, arm, eta, st, temp or 1.0, 11)
                    dev = float(np.mean(c.per_query_ndcg(dev_q, theta)))
                    if best is None or dev > best[0]:
                        best = (dev, eta, st, temp)
            tuned[arm] = {"dev_ndcg_seed11": best[0], "eta": best[1],
                          "steps": best[2], "temp": best[3]}
        entry["tuned"] = tuned

        # hyperneat evolved on dev at corrected eta/steps/temp
        genome, hn_dev = evolve_cppn(c, dev_q, tuned["corrected"]["eta"],
                                     tuned["corrected"]["steps"],
                                     tuned["corrected"]["temp"])
        entry["hyperneat"] = {"dev_fitness": hn_dev,
                              "channel_scale": cppn_scale(genome).tolist(),
                              "genome": genome.tolist()}

        arms = {}
        for arm in ("original", "corrected", "A3", "A3s", "hyperneat"):
            cfg = tuned["corrected"] if arm == "hyperneat" else tuned[arm]
            per_seed, pq_seeds, diags = [], [], []
            for seed in SEEDS:
                theta, diag = train(c, dev_q, arm, cfg["eta"], cfg["steps"],
                                    cfg["temp"] or 1.0, seed,
                                    channel_scale=cppn_scale(genome)
                                    if arm == "hyperneat" else None)
                pq = c.per_query_ndcg(test_q, theta)
                pq_seeds.append(pq); per_seed.append(float(np.mean(pq)))
                diags.append({k: diag[k] for k in
                              ("weight_ratio_mean", "weight_ratio_max", "theta_norm")})
            pq_mean = np.mean(pq_seeds, axis=0)
            arms[arm] = {
                "test_ndcg_per_seed": per_seed,
                "test_ndcg_mean": float(np.mean(per_seed)),
                "test_ndcg_sd": float(np.std(per_seed)),
                "dev_ndcg_tuned_seed11": cfg["dev_ndcg_seed11"] if arm != "hyperneat" else hn_dev,
                "diag_per_seed": diags,
                "vs_A0": {"delta": float(np.mean(pq_mean - a0_test_pq)),
                          "boot95": boot_ci(pq_mean - a0_test_pq),
                          "perm_p": perm_p(pq_mean - a0_test_pq)},
                "_pq_mean": pq_mean}
        for arm in arms:
            if arm != "A3":
                d = arms[arm]["_pq_mean"] - arms["A3"]["_pq_mean"]
                arms[arm]["vs_A3"] = {"delta": float(np.mean(d)),
                                      "boot95": boot_ci(d), "perm_p": perm_p(d)}
        for arm in arms:
            del arms[arm]["_pq_mean"]
        entry["arms"] = arms
        report["corpora"][name] = entry
        print(name, json.dumps({k: entry[k] for k in
              ("A0_full_repro", "A0_dev", "A0_test", "K_theta0_test_diag")}))
        for arm, a in arms.items():
            print(f"  {arm}: test {a['test_ndcg_mean']:.4f}±{a['test_ndcg_sd']:.4f} "
                  f"vsA0 {a['vs_A0']['delta']:+.4f} CI{a['vs_A0']['boot95']} "
                  f"wratio {np.mean([d['weight_ratio_mean'] for d in a['diag_per_seed']]):.3f}")
    report["runtime_s"] = time.time() - t0
    with open(os.path.join(HERE, "results.json"), "w") as f:
        json.dump(report, f, indent=2)
    print("runtime", report["runtime_s"])

if __name__ == "__main__":
    main()
