# FiQA dev-tuned fusion validation — pre-registration

Pre-registered 2026-12-20T18:18Z, BEFORE any dev-set result was computed or seen
(no dev query embeddings exist yet; dev BM25 not yet run). Igor approved this
step Dec 20, 2026 13:17 ET. No public flips, no external posts, no spend.

## Why

[MEASURED, OVERLAY-EXPERIMENTS.md] EmbeddingGemma-2 FiQA test nDCG@10 =
0.317421 (648 judged, linear gain). Equal-weight RRF fusion with
punctuation-splitting BM25 hurts (0.312702). A test-swept diagnostic found
w=0.80 (Gemma weight) -> 0.342863 (+0.0254, broad plateau). That weight was
tuned ON TEST and is not a claim. This validation tunes w on the FiQA dev
split only, locks it, and applies it once to test.

## Data

- FiQA BEIR zip sha256 `32c7df99ed21252fdfb2cf3f5673502a8d245ee0c44c4a133570d92ce2b3ad02`
  (17,948,027 bytes; matches summary_gemma.json), local copy in `data/fiqa/`.
- Dev qrels: `data/fiqa/fiqa/qrels/dev.tsv` — 500 judged queries, 1,238 pairs,
  all grade 1, zero qid overlap with test (verified at pre-registration).
- Test qrels: 648 judged queries (as in the Gemma arm).
- Judged-query order convention (both splits): queries.jsonl file order
  filtered to qrels qids — same as gemma_arm.py / overlay_experiments.py.
- Gemma doc embeddings: `results/gemma/fiqa_embeddinggemma-2_doc_emb_fp16.npy`
  sha256 `98fc790de324e7adff788744bf71c3f390b311d0ad62ce64d295db8cd6c8c71b`
  (matches summary doc_emb_sha256). Test query embeddings:
  `fiqa_embeddinggemma-2_query_emb_fp16.npy` sha256
  `5a6229e8d4e131bcd1b8afee1d1e86ea84bd0276e1e02374a79bd7d6bb8bd6f1`.
- Dev query embeddings: to be encoded by private Kaggle kernel
  `invariantx/fiqa-dev-query-encode` (package in `fiqa-dev/`):
  google/embeddinggemma-2 rev `f9972ac22e696a105c482202646979e33e4b5a1e`,
  prompt `task: search result | query: {q}`, bf16, max_seq_length=1024,
  normalize_embeddings=True, fp16 save + qids json recording exact order.

## Protocol (locked)

- Metric: nDCG@10, linear gain, judged-queries-only, identical-id excluded,
  top-1000 runs. Tie-break: score desc, then corpus order (stable argsort) for
  Gemma/BM25 runs; fused ranking score desc, then docid desc (exactly as
  overlay_experiments.py `rrf()`).
- Gemma run: fp16 embeddings -> float32, renormalized rows, cosine via dot.
- BM25: exact reuse of overlay_experiments.py primary variant
  `rankbm25_k1.5_b0.75_robertson_eps`: tokenizer `re.findall(r"[a-z0-9]+",
  text.lower())`, title + " " + text, k1=1.5, b=0.75, Robertson idf
  `log((N-df+0.5)/(df+0.5))` with negative values floored to 0.25 * mean idf.
  No stemming. No variant shopping.
- Fusion: weighted RRF, k=60, score(d) = w/(60+rank_gemma(d)) +
  (1-w)/(60+rank_bm25(d)), ranks 1-based over each top-1000 run, candidate set
  = union of both runs minus identical id.
- Weight grid (dev sweep only): w in {0.50, 0.55, ..., 0.95, 1.00} (11 values).
- Lock rule: w* = argmax dev fused nDCG@10; ties -> w closest to 1.0
  (conservative, least BM25). w=1.00 is in-grid, so "no fusion" can win.
- Test is touched exactly once, at w*, after locking. The full test sweep is
  NOT recomputed or reported as part of this validation (the earlier
  test-swept diagnostic already exists in OVERLAY-EXPERIMENTS.md and stays
  labeled diagnostic).
- Uncertainty: paired per-query bootstrap of test nDCG@10 difference
  (fused@w* minus Gemma-alone), 10,000 resamples over the 648 test queries,
  seed 42, percentile 95% CI. Same bootstrap on dev diff as secondary.

## Sanity gates (must pass before fusion numbers count)

1. Gemma-alone test nDCG@10 from retained embeddings reproduces 0.317421
   within fp16 tolerance (|delta| <= 0.001).
2. BM25-alone test nDCG@10 reproduces 0.217509 within |delta| <= 0.001.
3. Dev query embedding file sha256 matches kernel summary; qids json length
   500 and equals local dev judged order; shape (500, 768).

If a gate fails: stop, report, do not publish fusion numbers.

## Decision rule (locked)

Validation SUCCEEDS iff BOTH:
- dev fused@w* nDCG@10 > dev Gemma-alone nDCG@10, AND
- test fused@w* nDCG@10 > 0.317421 (Gemma-alone test).

Report regardless of outcome: w*, dev Gemma/BM25/fused, test Gemma/BM25/fused@w*,
test diff + bootstrap 95% CI, verdict vs this rule. A CI including 0 does not
override the rule but must be stated plainly next to any success claim; the
result is a system (hybrid) score, never a pure-embedding score.

## Falsification / limits

- If dev picks w*=1.00 or dev fused <= dev Gemma-alone, the +0.0254 test
  diagnostic is treated as test-set overfitting noise and the FiQA fusion
  route closes.
- Dev is 500 queries / 1,238 pairs (sparse, ~2.5 qrels/query); w* estimate is
  coarse. One locked application only — no re-tuning after seeing test.
- max_seq_length=1024 truncated protocol, bf16, fp16 storage: same disclosed
  deltas as the Gemma arm; not a default-length MTEB number.

## Staging log

(appended as work proceeds; pre-registration above is unedited after 18:18Z)

- 2026-12-20T18:18Z pre-registration written (sha256 at write:
  `cce0048642446a44b574225687e349fb4aa089e515265d724e595f8747009d37`),
  before any dev result existed.
- Kernel package staged: `fiqa-dev/fiqa_dev_encode.py` (sha256
  `1625c1b0ee86300d46ac2be519178d5585180e74e9b543c9e65241dc044f0819`) +
  `fiqa-dev/kernel-metadata.json` (id `invariantx/fiqa-dev-query-encode`,
  private, NvidiaTeslaT4, internet). Script compile-checked.
- Local validation script staged: `fiqa_fusion_validation.py` (gates, dev
  sweep, lock, single test application, bootstrap, JSON + this file's
  Results section).
- Push attempt 2026-12-20 ~18:24Z: secondary account had
  `invariantx/judged-only-rerun-fiqa-fast` RUNNING and
  `invariantx/cuda-q-torx-gradient-confirmatory` queued (status `{}`).
  Kaggle rejected the push: "Maximum batch GPU session count of 2 reached."
  Kernel NOT pushed; nothing else touched. Primary igorholt not used.
- Pickup (when a secondary GPU slot frees):
  1. `python3 ~/workspace/custom-connectors/custom.kaggle-secondary/bin/client.py push-kernel ~/workspace/judged-rerun-2026-12-20/fiqa-dev`
  2. `python3 ~/workspace/custom-connectors/custom.kaggle-secondary/bin/client.py kernel-status invariantx/fiqa-dev-query-encode` (wait for COMPLETE; logs on ERROR via `kernel-logs`)
  3. Pull outputs:
     `python3 ~/workspace/custom-connectors/custom.kaggle-secondary/bin/client.py kernel-output invariantx/fiqa-dev-query-encode --file judged_results/fiqa_dev_query_emb_fp16.npy --out ~/workspace/judged-rerun-2026-12-20/results/gemma/fiqa_dev_query_emb_fp16.npy`
     (same for `fiqa_dev_qids.json` and `summary_fiqa_dev.json` into `results/gemma/`)
  4. `python3 ~/workspace/judged-rerun-2026-12-20/fiqa_fusion_validation.py`
     — verifies hashes/gates, sweeps dev, locks w*, applies once to test,
     writes `results/fiqa_fusion_validation.json`, appends Results below.
- Local sanity gates pre-verified 2026-12-20 ~18:26Z (before dev embeddings
  exist): Gemma-alone test from retained embeddings = 0.31742125729077136
  (exact), BM25-alone test = 0.21750918169781622 (matches 0.217509).
  BM25 dev+test top-1000 runs computed and cached:
  `results/fiqa_bm25_dev_run.json`, `results/fiqa_bm25_test_run.json`
  (validation script recomputes deterministically; cache is for inspection).

## Results

[MEASURED] Executed per locked protocol; machine-readable:
`results/fiqa_fusion_validation.json`.

- Sanity gates: Gemma test reproduced 0.317421 (baseline 0.317421);
  BM25 test reproduced 0.217509 (baseline 0.217509); dev embedding
  sha256 `40665b443c4cdbe74e786d1ae817885af3dbc68927fb8e12554735f39626b845` matches kernel summary, qids order verified,
  determinism probe bit-identical: True.
- Dev (n=500): Gemma-alone 0.348712, BM25-alone 0.228766.
  Sweep w:Gemma-weight -> dev fused: 0.50->0.341551, 0.55->0.352962, 0.60->0.360287, 0.65->0.363414, 0.70->0.369898, 0.75->0.373155, 0.80->0.369897, 0.85->0.372158, 0.90->0.370477, 0.95->0.360657, 1.00->0.348712.
- **Locked w\* = 0.75** (dev fused 0.373155 vs dev
  Gemma-alone 0.348712; dev diff bootstrap 95% CI
  [+0.008923, +0.039561]).
- Test (n=648, touched once at w\*): fused 0.338350 vs Gemma-alone
  0.317421, diff +0.020929; paired per-query
  bootstrap 95% CI [+0.007508, +0.034502]
  (10,000 resamples, seed 42; fraction of resamples <= 0:
  0.0007).
- **Verdict vs pre-registered rule: VALIDATION SUCCEEDS**
  (requires dev fused > dev Gemma-alone AND test fused > 0.317421).
  Hybrid system score, not a pure-embedding score.
