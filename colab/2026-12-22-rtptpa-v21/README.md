# RTPTPA v2.1 fixed — Colab T4 full run (2026-12-22)

Protocol disclosure: notebook + outputs + hashes posted per standing rule.
Notebook: https://colab.research.google.com/drive/1K8W2lVfmBDZ3nue2jhB1UYZIwCEyxLcw
Files: `rtptpa_colab.ipynb`, `colab_results.json` (full run), `local_reduced_results.json` (local CPU reduced smoke, pop48/gens12), `SHA256SUMS`.

## Measured [Colab T4, JAX 0.11.1, pop256 x gens60, seeds 11/23/37/53/71, wall 2282.8s]
Fitness (held-out reconstruction + variance-floor penalty; higher is better), mean ± sd over 5 seeds, from `colab_results.json` summary:
- evolved: **-1.6233 ± 0.2952**
- G1 (uniform gains): -6.5774 ± 0.1982
- random: -6.3894 ± 0.1925
- shuffled: -5.3831 ± 0.4398
- collapsed centroid: -6.7275 ± 0.2006 (worst arm)
- evolved wins 5/5 seeds vs every control
- thrml IsingEBM used: n=48, ising_m_sq = 0.6372

## Limits
Synthetic structured field only. Retrieval smoke is synthetic judged-like (nDCG@10 saturated at 1.0); **no retrieval/benchmark claim**. ELF-6 power-tower / A6 / pull-lift refutations (2026-12-20/21) stand. TensorNEAT upstream is gone; CPPN substrate is a labelled reimplementation, not tensorneat.
