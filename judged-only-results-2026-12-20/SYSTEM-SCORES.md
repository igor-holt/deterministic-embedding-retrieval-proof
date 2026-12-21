# System scores (v3, 2026-12-21)

> **HYBRID/ENSEMBLE SYSTEM scores. NOT pure embedding scores. NOT MTEB model
> scores.** Dense-alone scores are unchanged from v2 (`results.json` table).
> Machine-readable: `results-system.json`.

## FiQA hybrid fusion — EmbeddingGemma-2 + BM25, weighted RRF k=60 [MEASURED]

Pre-registered 2026-12-20T18:18Z (`FIQA-FUSION-VALIDATION.md`); weight tuned on
FiQA dev only (n=500 judged), locked, applied once to test (n=648 judged).
Linear-gain nDCG@10, judged-only, identical-id excluded, top-1000.

- Locked w* (Gemma weight) = **0.75**; dev fused 0.373155 vs dev Gemma-alone 0.348712
  (dev diff bootstrap 95% CI [+0.008923, +0.039561]).
- Test fused@w* = **0.338350** vs Gemma-alone 0.317421, diff **+0.020929**,
  paired bootstrap 95% CI **[+0.007508, +0.034502]** (10,000 resamples, seed 42;
  fraction <= 0: 0.0007). BM25-alone test 0.217509.
- Verdict vs pre-registered rule: VALIDATION SUCCEEDS.
- Limits: dev is sparse (500 queries, 1,238 pairs); max_seq_length=1024 truncated
  protocol, bf16/fp16 storage as in the Gemma arm; one locked application, no
  re-tuning after test. Earlier test-swept w=0.80 figure (0.342863) remains a
  diagnostic only — do not cite as the validated score.

## NFCorpus ensemble — EmbeddingGemma-2 + Qwen3-Embedding-0.6B, weighted RRF k=60 [MEASURED]

Pre-registered 2026-12-21T08:12Z (`NFCORPUS-ENSEMBLE-VALIDATION.md`); weight tuned
on NFCorpus dev only (n=324 judged), locked, applied once to test (n=323 judged).
Linear-gain nDCG@10, judged-only, identical-id excluded, top-1000.

- Locked w* (Gemma weight) = **0.575**; dev fused 0.362401 vs dev Gemma-alone 0.356818.
- **Disclosure — dev gain is weak:** dev diff +0.005583, bootstrap 95% CI
  **[-0.003850, +0.015238] includes 0** (fraction <= 0: 0.1283). Dev served only
  to lock w*; the dev gain is not significant and must not be cited as such.
- Test fused@w* = **0.386196** vs Gemma-alone reconstructed 0.369190
  (pytrec official 0.368404; tie residual disclosed), diff **+0.017007** vs the
  reconstructed baseline, paired bootstrap 95% CI **[+0.007599, +0.026598]**
  (10,000 resamples, seed 42; fraction <= 0: 0.0002). Qwen-alone reconstructed
  0.362453 (pytrec 0.361713).
- Verdict vs pre-registered rule: VALIDATION SUCCEEDS.
- Limits: fused/diff are internal to the reconstructed linear-gain method;
  dense-alone headline remains pytrec Gemma 0.3684. CV diagnostic
  (`ENSEMBLE-CV.md`, held-out 0.385058) is background, not the headline.

## K-blend negative result [MEASURED — REFUTATION]

Cosine-preserving logK blend in PCA-8 geometry (`KBLEND-REFUTATION.md`,
pre-registration `ELF6-KBLEND-PREREGISTRATION.md`, gain 2^g-1, 50/50 split of
judged test queries — different protocol, do not cross-compare):

- FiQA: dev chose a* = **0** outright (no blend); test delta 0.0.
- NFCorpus: a* = 0.025 on dev (+0.00020, trivial); test delta **-0.000493**,
  bootstrap 95% CI [-0.001867, +0.000585] includes 0; shuffle ablation
  delta -0.000514 — indistinguishable from B1, i.e. the dev peak was noise.
- logK partial correlation with relevance given cosine: **-0.011 NFCorpus,
  -0.052 FiQA**; logK AUC 0.564 / 0.494 (FiQA at chance). Holm B1 perm p = 1.0 both.
- Conclusion per pre-registration: K carries no usable ranking signal
  conditional on cosine in PCA-8 geometry; operator family closed unless a
  future pre-registration specifies a mechanism the diagnostic supports.
  This does not touch the validated determinism/hybrid results above.
