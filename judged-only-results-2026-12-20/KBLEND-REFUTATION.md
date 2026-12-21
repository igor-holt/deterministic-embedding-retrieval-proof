# ELF-6 K-blend run — results (MEASURED, local CPU)

Authorized by Igor Dec 21, 2026 03:47 ET. Pre-registration
`../ELF6-KBLEND-PREREGISTRATION.md` sha256
a40079d210ee86a11e71130d9319497097d41f1e749cf0c2c3aeeaaaf72d25a5
(verified before running, asserted in-script). Same machinery as G0:
split seed 20261220 stratified qid-hash 50/50, retained Gemma-2 fp16
embeddings, full-corpus cosine top-50 candidates, identical-id excluded,
PCA-8, hand nDCG@10 gain 2^g-1, bootstrap 10k seed 20261221,
permutation 10k seed 20261222, seeds [11,23,37,53,71] where stochastic.
Runtime 454 s. No publish/post/spend.

## Baseline gate
NFCorpus full-judged cosine 0.36975 vs expected 0.3684 (diff 0.00135
<= 0.002); FiQA 0.31743 vs 0.3174 (diff 0.00003). Passed, proceeded.
B0 dev/test: NFCorpus 0.3833/0.3560 (n=163/160); FiQA 0.3033/0.3316
(n=325/323) — matches G0 A0 exactly.

## Arms (dev-chosen parameter; test nDCG@10; delta vs B0, boot95, perm p)
| arm | NFCorpus | FiQA |
|---|---|---|
| B1 primary blend | a*=0.025, dev 0.38348, test 0.35548, delta -0.00049 [-0.00187,+0.00059] p=0.503 | a*=0.0, dev 0.30331, test 0.33163, delta 0.0 |
| B1 shuffle ablation | test 0.35546, delta -0.00051 [-0.00212,+0.00093] p=0.526 | delta ~0 (2.8e-18, a*=0) |
| B2 multiplicative | gamma*=0.02, dev 0.38464, test 0.35569, delta -0.00028 [-0.00157,+0.00069] p=0.702 | gamma*=0, delta 0.0 |
| B3 RRF | w_cos*=1.0, delta 0.0 | w_cos*=1.0, delta 0.0 |
| B4 trained theta | eta=0.3 steps=20, a/seed [0.1,0.025,0.125,0.025,0.15], test 0.35626, delta +0.00028 [-0.00381,+0.00361] p=0.894 | skipped (a*=0, per prereg) |

Holm-adjusted B1 permutation p: 1.0 both corpora.
Dev sweeps: FiQA B1 dev nDCG decreases monotonically-ish from a=0
(0.30331 -> 0.25782 at a=0.5); NFCorpus peaks trivially at a=0.025
(+0.00020 over B0 dev) then declines. Full sweeps in results.json.
PCA sensitivity (dev only): DIM16/32 NFCorpus a*=0.025 dev
0.38392/0.38399; FiQA a*=0.0 both. No capacity rescue.

## Geometric diagnostic (dev+test candidates, theta=0)
- logK: NFCorpus mean -0.01248 sd 0.00664; FiQA mean -0.01014 sd 0.00548.
  |delta| mean 0.061/0.057, p95 0.160/0.141 — K is near 1, logK is a
  small-magnitude feature.
- Spearman logK vs cos: 0.231 NFCorpus, 0.195 FiQA — logK largely
  re-expresses cosine proximity.
- logK AUC for relevance: 0.564 NFCorpus, 0.494 FiQA (chance).
- Partial correlation logK-relevance given cos (linear): -0.011
  NFCorpus, -0.052 FiQA — conditional on cosine, logK carries no
  positive relevance signal; on FiQA slightly negative.
- Ranking-error correlation (mean logK of relevant below rank 10 vs
  their count): Pearson 0.106 NFCorpus, 0.005 FiQA. No usable
  error-localization signal.

## Verdict
Primary REFUTATION per pre-registered rule: B1 test CI includes <= 0 on
both corpora (NFCorpus delta negative, FiQA dev chose a=0 outright).
Shuffle ablation matches B1 on NFCorpus (both ~-0.0005), confirming the
tiny dev peak was noise, not K signal. Secondary arms agree: B2/B3
dev-choose ~no-op, B4 delta CI wide around 0. Diagnostic localizes the
failure at the feature level: conditional on cosine, logK has ~zero to
negative relevance correlation in PCA-8 (and dev a*=0 at DIM 16/32 on
FiQA). Per preregistration conclusion: K carries no usable ranking
signal conditional on cosine in this geometry; the operator family is
closed unless a future pre-registration specifies a mechanism the
diagnostic actually supports. This does not touch the validated
determinism/hybrid results (int16 overlay, FiQA fusion, NFCorpus
ensemble), which never depended on K.
