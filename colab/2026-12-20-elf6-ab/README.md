# ELF-6 G0 A/B run — results (MEASURED, local CPU equivalent)

Authorized by Igor Dec 20, 2026 18:53 ET (Colab lane; local CPU from retained
fp16 embeddings executed, Colab notebook twin `elf6_ab_colab.ipynb` with
embedded outputs). Protocol `ELF6-AB-PROTOCOL.md` sha256 a590604b…; spec
`ELF-6-GEMINI-CARBON-SPEC.md` §2–4. Runtime 248 s. Hand nDCG@10
(pytrec_eval not installed locally). g_T analytic vs spec FD max diff
2.9e-11 (asserted in-script).

## Baseline reproduction gate
NFCorpus cosine full judged 0.36975 vs expected 0.3684 (Δ0.0014 ≤ 0.002,
fp16 retained embeddings); FiQA 0.31743 vs 0.3174 (Δ0.00003). Proceeded.

## Design as run
Split qid-hash seed 20261220 stratified by relevance-count bucket:
NFCorpus dev 163/test 160; FiQA dev 325/test 323. Global θ∈R⁸ PCA-8
doc-side, trained on dev only (target = best relevant in top-50 cosine
candidates), η/steps/temp dev grid (η∈{.01,.03,.1,.3}, steps∈{5,10,20},
temp∈{.0003,.001,.003,.01,.03} corrected only), frozen, single test eval,
seeds [11,23,37,53,71], rerank top-50 by K=∏cos²(δ/2). Labelled
operationalizations: crystal_l = dev Δ mean softmax(K/τ)[target] one step
along u_l; spectral_gap_l = u_lᵀCu_l/tr(C); HyperNEAT CPPN per-channel step
scale exp(0.5·tanh(·)), pop 24 × 10 gens evolved on dev, frozen.
Bootstrap 10,000 seed 20261221; permutation 10,000 seed 20261222; CIs on
seed-averaged per-query nDCG.

## Test nDCG@10 (mean±sd over 5 seeds)
| arm | NFCorpus (A0 test 0.3560) | FiQA (A0 test 0.3316) |
|---|---|---|
| A1-original | 0.1875±0.0005 | 0.0653±0.0012 |
| A1-corrected | 0.1865±0.0015 | 0.0804±0.0004 |
| A3 equal-weight (φ) | 0.1875±0.0005 | 0.0653±0.0012 |
| A3s equal-weight (slerp, suppl.) | 0.1863±0.0015 | 0.0652±0.0012 |
| A1-hyperneat | 0.1875±0.0009 | 0.1669±0.0004 |
| K(θ=0) diagnostic (no θ) | 0.1890 | 0.0713 |

Dev A0: NFCorpus 0.3833, FiQA 0.3033. Tuned: original/A3 η=0.01, 5 steps
(grid low edge — tuning pushes toward no-op); corrected NFCorpus η=0.03,
FiQA η=0.1, temp=0.0003 (grid low edge), 5 steps.

## Contrasts (Δ, bootstrap 95% CI, permutation p)
- Original − A3: **0.0000 exactly, both corpora** (identical per-seed
  trajectories; tower weight max/min ratio 1.000 in situ). Prediction
  original ≈ A3 CONFIRMED in strongest form.
- Corrected − A3: NFCorpus −0.0010 [−0.0038, +0.0015] p=0.476;
  FiQA +0.0152 [−0.0057, +0.0365] p=0.164. Neither excludes 0.
  Corrected weight ratio: NFCorpus 1.113, FiQA 408.7 (temp at grid edge →
  near-deterministic layer choice on FiQA).
- HyperNEAT − A3: NFCorpus +0.00003 [−0.0051, +0.0048] p=0.989;
  FiQA +0.1016 [+0.0728, +0.1319] p<0.0001 — real within K-rerank scoring,
  still 0.165 below A0.
- Every arm − A0: large negative, CI excludes 0, p<0.0001 both corpora
  (original −0.1685/−0.2663; corrected −0.1695/−0.2512;
  hyperneat −0.1685/−0.1647).

## Verdict
Primary (A1 − B0 CI excludes 0 each corpus): **REFUTED both corpora, both
operators.** Root cause measured: K-rerank scoring itself, before any
arbitration, drops test nDCG from cosine 0.3560→0.1890 (NFCorpus) and
0.3316→0.0713 (FiQA); θ training recovers almost none of it (HyperNEAT
FiQA recovers ~40% of the gap). G0 operator question answered as far as
this design can: original tower collapses to equal weights exactly;
corrected operator is distinguishable (FiQA) but not significantly better
than equal-weight, and neither lifts retrieval. Any revival needs a
scoring function that doesn't destroy the cosine ranking first (e.g.
K as additive rerank feature blended with cosine, dev-pinned) — new
pre-registration, Igor gate.

## Files / hashes
See SHA256SUMS. `elf6_ab_run.py`, `results.json` (per-seed, CIs, tuned
configs, genomes, zip hashes), `run.log`, `elf6_ab_colab.ipynb`,
`cache/{nfcorpus,fiqa}.zip` (BEIR downloads). Nothing posted/published;
parent posts to Crosswalk.
