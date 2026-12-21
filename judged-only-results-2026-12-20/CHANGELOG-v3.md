# CHANGELOG — v3.1 (2026-12-21)

Metadata-correction release only; **no results changed**. Igor approved
2026-12-21. The v3 Zenodo record (10.5281/zenodo.25491174) archived the
pre-correction root `.zenodo.json`: its description said MTEB PR
embeddings-benchmark/results#943 was still open (pre-merge wording) and its related
Hugging Face DOI was v2 10.57967/hf/12629. v3.1 corrects the archived
metadata: PR #943 approved and merged 2026-12-21 (SciFact 0.85162 /
NFCorpus 0.3682 upstream), related HF DOI v3 10.57967/hf/12655, v3
Zenodo DOI cited. Version bumped to `2026-12-21-v3.1` in root +
package `.zenodo.json`/`CITATION.cff`/`zenodo-metadata.json`/README;
SHA256SUMS regenerated. Dense-alone and hybrid/ensemble system scores
unchanged from v3.

# CHANGELOG — v3 (2026-12-21)

Published to GitHub 2026-12-21 at the author's explicit go-ahead (Gate 1);
Hugging Face snapshot and Zenodo/ORCID verification follow as separate gates.
v3 archives under concept DOI 10.5281/zenodo.25460237; DOIs cited below are v2.

## Added vs v2

- `SYSTEM-SCORES.md` + `results-system.json`: two dev-locked, pre-registered
  HYBRID/ENSEMBLE SYSTEM scores (not pure embedding, not MTEB model scores):
  FiQA Gemma+BM25 fusion 0.338350 (w*=0.75, +0.020929, CI [+0.007508,+0.034502])
  and NFCorpus Gemma+Qwen3-0.6B ensemble 0.386196 (w*=0.575, +0.017007 vs
  reconstructed baseline, CI [+0.007599,+0.026598]; weak dev gain CI includes 0,
  disclosed).
- Validation records copied verbatim: `FIQA-FUSION-VALIDATION.md`,
  `NFCORPUS-ENSEMBLE-VALIDATION.md`, `fiqa_fusion_validation.json`,
  `nfcorpus_ensemble_validation.json`, scripts `fiqa_fusion_validation.py`,
  `nfcorpus_ensemble_validation.py`. Diagnostic background: `OVERLAY-EXPERIMENTS.md`,
  `FUSION-CV.md`, `ENSEMBLE-CV.md` (CV/test-swept numbers labeled diagnostic).
- K-blend negative result: `KBLEND-REFUTATION.md` (run README verbatim),
  `ELF6-KBLEND-PREREGISTRATION.md`, `elf6_kblend_results.json`,
  `elf6_kblend_run.py`.
- Gate 0 stats correction (#dwwl3w; Igor approved rerun route 2026-12-21):
  `stats_bootstrap_linear.json` + `stats_bootstrap_linear.py` added. The v2
  `stats_bootstrap.json` used exponential gain (2^g-1) inconsistent with
  headline pytrec linear scoring; linear rerun (same seed/B/P/method) gives
  NFCorpus Gemma-vs-Qwen3-0.6B diff +0.006736 (headline +0.006690), CI95
  [-0.007365, +0.020927], Holm p=0.359 (was +0.005622, [-0.008931, +0.020152],
  p=0.448). Honest null unchanged; no paired-test conclusion changed (7 of 8
  significant, Holm p=0.0008). README/results.json/Zenodo descriptions updated
  to cite the linear file; exp-gain file retained untouched for provenance.
- README: v3 banner + system-scores/refutation sections; v2 content retained.
- CITATION.cff / zenodo-metadata.json / .zenodo.json: version set to
  `2026-12-21-v3`; authorship and license
  (CC-BY-4.0 package; EmbeddingGemma-2 Apache-2.0 attribution) preserved exactly
  from v2; v2 DOIs retained and labeled as v2 — no v3 DOI invented.
- `results.json`: version metadata updated to v3 + pointer to
  `results-system.json`; result cells unchanged (verified equal to v2).
- `SHA256SUMS.txt`: regenerated over every file except itself; verified with
  `sha256sum -c` at staging.

## Unchanged from v2

Dense-alone result cells, `results.csv`, `mteb/*`, `stats_bootstrap.json`
(exp-gain, retained untouched, superseded by the linear rerun above),
`gemma_arm.py`, `competitor_rerun.py`, `MTEB-ELIGIBILITY.md`, `CHANGELOG-v2.md`.
