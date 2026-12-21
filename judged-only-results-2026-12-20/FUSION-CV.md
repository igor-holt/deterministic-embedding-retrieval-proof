# FiQA fusion weight validation — repeated CV — 2026-12-20

[MEASURED, diagnostic] Repeated 5-fold cross-validation (20 seeds, 100 folds) within the
648 judged FiQA test queries: RRF weight w tuned on train folds only, evaluated held-out.
This is NOT an untouched-test claim, and NOT true dev-tuning — no Gemma embeddings for
FiQA dev queries were retained, so dev-tuning requires encoding dev queries first.
Script: `fusion_cv.py`; machine-readable: `results/fusion_cv.json`.

## FiQA, primary BM25 (rank_bm25 k1=1.5/b=0.75, Robertson-eps idf)
- Gemma alone: 0.317421
- Fixed w=0.80: 0.342863 (gain +0.025442; paired bootstrap 95% CI [+0.0134, +0.0376])
- CV held-out mean: 0.342114 (gain +0.0247 vs held-out Gemma-alone)
- Chosen w across 100 folds: 0.800 in 90 folds, 0.775 in 10 — weight selection is stable,
  held-out gain retains ~97% of the test-tuned diagnostic gain. Not single-point overfit.

## FiQA, Lucene BM25 variant (k1=1.2, Lucene idf) — sensitivity
- Fixed w=0.80: 0.345915 (gain +0.028493; bootstrap 95% CI [+0.0158, +0.0409])
- CV held-out mean: 0.343538 (gain +0.0261); chosen w spread 0.675–0.800 (median ~0.725)
- Fusion gain does not vanish/invert under the stronger BM25 variant; if anything larger.

## NFCorpus, primary BM25 — control
- Gemma alone (retained run): 0.369190; fixed w=0.80 hurts (−0.000689, CI crosses 0)
- CV held-out gain +0.000734, chosen w mostly 0.95 — tuning-noise range, as suspected.

## Interpretation / falsification
FiQA weighted fusion (w≈0.78–0.80 primary) survives held-out query folds and BM25-variant
swap. Remaining falsifier for a headline claim: encode FiQA dev queries with
EmbeddingGemma-2, choose w on dev, apply once to test. If dev-chosen w lands far from
0.78–0.80 or test gain collapses, the CV result was split-specific. SciFact remains
no-fusion (monotonic in w, best w=1.0).
