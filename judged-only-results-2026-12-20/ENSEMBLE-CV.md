# Ensemble experiment #4 — CV diagnostic (2026-12-21)

Overlay-map ranked experiment 4, run locally from retained top-1000 TREC runs.
Zero new encoding, no kernels touched, nothing posted/published.

**Method (pre-specified in `ensemble_cv.py` before running):** weighted RRF
k=60, linear-gain nDCG@10, identical-id excluded, judged-only. Pair weight w
on the stronger arm, grid 0–1 step 0.025; repeated 5-fold CV (20 seeds,
100 folds), w tuned on train folds only, held-out folds scored. Equal-weight
triple (Gemma+Qwen3-0.6B+BGE-M3) fixed, SciFact/NFCorpus only.

**Label: CV diagnostic within judged test queries — NOT an untouched-test or
dev-tuned claim.** A headline claim needs the second arm encoded on the
dev/train split (NFCorpus dev: 324 judged queries; doc embeddings for both
arms are already retained, so only dev query encoding is missing).

## Results [MEASURED]

Singles reconstructed from TREC ranks as sanity gate: FiQA Qwen3-4B 0.590175
and Gemma 0.317421 exact; SciFact Gemma 0.852020 / Qwen3-0.6B 0.700188 /
BGE-M3 0.642323 exact. NFCorpus reconstruction carries the known tie residual
(Gemma 0.369190 vs pytrec 0.368404; Qwen 0.362453 vs 0.361713) — gains below
are internal to the same reconstruction.

- **FiQA (n=648), Qwen3-4B + Gemma: ensemble is dead.** CV chose w=1.0
  (Qwen alone) in 100/100 folds; held-out 0.590175, gain exactly 0.
  Equal-weight pair collapses to 0.441824. Gemma adds nothing Qwen lacks
  on FiQA — consistent with the 0.5902 vs 0.3174 gap.
- **SciFact (n=300), Gemma + Qwen3-0.6B: ensemble is dead.** CV chose w=1.0
  in 98/100 folds (0.975 in 2); held-out 0.851691, gain −0.000329,
  bootstrap 95% CI [−0.000742, −0.000022]. Equal-weight pair 0.779623,
  triple 0.752806. Gemma alone 0.852020 stands.
- **NFCorpus (n=323), Gemma + Qwen3-0.6B: ensemble is real.** CV held-out
  **0.385058**, gain **+0.015868** over Gemma alone (reconstructed
  0.369190), bootstrap 95% CI [+0.006242, +0.025735] excludes zero.
  Chosen w concentrated at 0.475–0.55 (98/100 folds) — near-equal weighting
  of two near-equal arms (0.369 vs 0.362), the classic ensemble regime.
  Equal-weight pair 0.386279; adding BGE-M3 dilutes (triple 0.375304).

## Interpretation

Ensemble value tracks arm parity: where one arm dominates (FiQA, SciFact)
fusion only dilutes; where arms are peers (NFCorpus) it buys ~+0.016.
This closes the stage-vs-hold question from the fusion thread: holding the
FiQA fusion result for an ensemble would have bought nothing on FiQA or
SciFact. The one follow-up worth a dev-tuned validation is NFCorpus
Gemma+Qwen3-0.6B (encode 324 dev queries × 2 arms; doc embeddings retained).

Machine-readable: `results/ensemble_cv.json`. Script: `ensemble_cv.py`.
