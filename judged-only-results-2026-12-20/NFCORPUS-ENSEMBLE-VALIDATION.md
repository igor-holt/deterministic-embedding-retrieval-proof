# NFCorpus dev-tuned ensemble validation — pre-registration

Pre-registered 2026-12-21T08:12Z, BEFORE any dev result existed (no dev query
embeddings for either arm had been computed or seen). Igor approved staging
Dec 21, 2026 03:12 ET.

## Background [MEASURED, ENSEMBLE-CV.md]

NFCorpus Gemma-2 + Qwen3-0.6B weighted RRF k=60, repeated 5-fold CV x20
within the 323 judged test queries: held-out 0.385058, +0.015868 over Gemma
alone reconstructed 0.369190 (pytrec official 0.368404; tie residual
disclosed), bootstrap CI [+0.0062, +0.0257], chosen w ~0.475-0.55 stable.
That is a CV diagnostic, not an untouched-test claim. This validation tunes
w on the NFCorpus dev split and applies it once to test.

## Protocol (locked)

- Arms: google/embeddinggemma-2 rev f9972ac22e696a105c482202646979e33e4b5a1e
  (query prompt `task: search result | query: {q}`, bf16, max_seq 1024,
  dim 768) and Qwen/Qwen3-Embedding-0.6B rev
  97b0c614be4d77ee51c0cef4e5f07c00f9eb65b3 (query prefix
  "Instruct: Given a web search query, retrieve relevant passages that answer
  the query\nQuery: ", bf16, max_seq 1024, dim 1024). Same encoding protocol
  as the judged-only rerun arms.
- Dev: 324 judged queries (qrels/dev.tsv, 11,385 pairs), zero qid overlap
  with test (verified locally). Test: 323 judged queries.
- Fusion: weighted RRF k=60, score = w/(60+rank_gemma) + (1-w)/(60+rank_qwen),
  w = Gemma weight, grid 0.00-1.00 step 0.025 (41 points), swept on dev ONLY.
  Tie at best dev mean -> w closest to 1.0 (conservative, Gemma-alone).
- Dev runs built from retained doc embeddings (Gemma doc_emb sha256
  8ab808c6..., Qwen doc_emb sha256 129a5fef..., both verified against arm
  summaries) + newly encoded dev query embeddings; corpus order =
  corpus.jsonl order; identical-id excluded; top-1000 ranks.
- Test runs: retained top-1000 TREC runs for both arms, identical-id
  excluded. Test touched once, at locked w* only.
- Metric: linear-gain nDCG@10, judged-queries-only. (Linear gain matches the
  hand cross-check in the arm summaries; pytrec official numbers disclosed
  alongside where they differ by the tie residual.)
- Uncertainty: paired bootstrap 95% CI of per-query diff (fused - Gemma
  alone), 10,000 resamples, seed 42, on dev and on test.
- Sanity gates (must pass before any fusion number counts): test singles
  reconstructed from retained TREC ranks reproduce Gemma 0.369190 and Qwen
  0.362453 within 1e-4 (fp16/tie tolerance); doc embedding hashes match arm
  summaries; dev embedding hashes match kernel summary; determinism probe
  bit-identical per model. Gate failure -> stop, report, no fusion numbers.

## Decision rule (locked)

Success iff BOTH:
1. dev fused@w* > dev Gemma-alone, AND
2. test fused@w* > 0.369190 (reconstructed Gemma-alone baseline, same
   linear-gain method as the fused score; pytrec official Gemma 0.368404
   disclosed alongside).

## Label

Ensemble/hybrid SYSTEM score (two embedding models + RRF), not a pure
single-embedding-model score. NFCorpus dense-alone numbers stay Gemma
0.368404 pytrec / Qwen 0.361713 pytrec.

## Falsification

If dev-chosen w* lands far from the CV-stable ~0.475-0.55 range, or the test
gain collapses / CI includes large negative values, the CV result was
split-specific and will be reported as such.

## Staging log

- 2026-12-21T08:12Z pre-registered (this file) before dev encoding.
- Slot check: all recent kernels on secondary (invariantx) and primary
  (igorholt) COMPLETE; pushed private to secondary
  invariantx/nfcorpus-dev-query-encode (kernelId 153776623) 08:13Z,
  COMPLETE on check ~08:16Z. Outputs pulled to results/gemma/
  (nfcorpus_dev_{gemma,qwen}_query_emb_fp16.npy, nfcorpus_dev_qids.json,
  summary_nfcorpus_dev.json), hashes verified, validation run same session.

## Results [MEASURED]

Executed per locked protocol. Sanity gates passed (test singles reconstructed
Gemma 0.369190 / Qwen 0.362453, tol 0.0001; doc+dev embedding
hashes verified; determinism probes bit-identical both models).

- Dev (n=324): Gemma-alone 0.356818, Qwen-alone 0.344324,
  locked w* = 0.575 (Gemma weight), dev fused 0.362401.
- Test (n=323, touched once at w*): fused 0.386196 vs Gemma-alone
  reconstructed 0.369190 (pytrec official 0.368404), diff
  +0.017007, paired bootstrap 95% CI
  [+0.007599, +0.026598] (10k, seed 42).
- Decision rule (dev fused > dev Gemma-alone AND test fused > 0.369190):
  **VALIDATION SUCCEEDS**.
- Label: ensemble/hybrid system score, not a pure embedding score.
- Machine-readable: results/nfcorpus_ensemble_validation.json;
  script nfcorpus_ensemble_validation.py.
