# ELF-6 K-blend pre-registration — cosine-preserving scoring (staged Dec 21, 2026)

Status: STAGED, not run. Igor approved staging Dec 21, 2026 03:43 ET, following
external review (8.7/10) of the ELF-6 G0 A/B run. Execution needs Igor's
per-item go-ahead. No publish/submit without his separate tap.

## Why this exists (prior result, MEASURED)
G0 A/B (`elf6-ab-run/README.md`, protocol `ELF6-AB-PROTOCOL.md`): reranking
top-50 by K = prod cos^2(delta/2) in PCA-8 space, with or without trained
theta / tower arbitration / HyperNEAT, was REFUTED on both corpora. Root
cause isolated: K-rerank scoring itself, before any arbitration, dropped test
nDCG@10 cosine 0.3560 -> 0.1890 (NFCorpus) and 0.3316 -> 0.0713 (FiQA);
theta training recovered almost none. Reviewer diagnosis concurred: the open
question is whether K carries any usable signal once it is not allowed to
erase the cosine ranking first. This pre-registration tests exactly that, and
nothing else. It is distinct from the A6 antiderivative-pull benchmark running
in the power-tower lane; do not merge the two protocols.

## Design (identical machinery to G0, deliberately)
- Corpora: NFCorpus + FiQA, BEIR test qrels judged queries, retained Gemma-2
  fp16 embeddings (`judged-rerun-2026-12-20/results/gemma/`), full-corpus
  cosine, top-50 candidates, identical-id excluded.
- Split: same qid-hash seed 20261220, stratified by relevance-count bucket,
  50/50 — NFCorpus dev 163/test 160, FiQA dev 325/test 323. Same split as G0
  so results are directly comparable; dev is the only tuning surface, test
  touched once per arm at frozen parameters.
- Geometry: PCA-8 doc-side as in G0 (sign-pinned components), delta = QA -
  (DA + theta), K = prod cos^2(delta/2), feature = log K.
- Seeds [11,23,37,53,71] where stochastic; bootstrap 10,000 seed 20261221,
  permutation 10,000 seed 20261222, CIs on seed-averaged per-query nDCG@10.
- Baseline gate before any arm counts: cosine full-judged reproduction within
  0.002 of expected (NFCorpus 0.3684, FiQA 0.3174), as in G0.

## Arms
- B0: cosine A0 (reference; test 0.3560 NFCorpus / 0.3316 FiQA in G0 split).
- B1 (PRIMARY): additive blend, theta = 0 (no training — isolates the scoring
  form). Per query over top-50: score = (1-a)*z(cos) + a*z(log K), z =
  per-query standardization over candidates. a grid {0, 0.025, ..., 0.50},
  dev-tuned per corpus, tie -> smallest a (closest to pure cosine), frozen.
- B2 (secondary): multiplicative gate, theta = 0. score = cos * K^gamma,
  gamma grid {0, 0.01, 0.02, 0.05, 0.1, 0.2, 0.5}, dev-tuned, tie -> smallest.
- B3 (secondary): rank fusion, weighted RRF k=60 of cosine rank and K rank
  (theta = 0), w_cos grid {0.50, 0.55, ..., 1.00}, dev-tuned, tie -> largest.
- B4 (secondary, only if B1 dev a > 0 on that corpus): B1 with theta trained
  exactly as G0 (dev-only, same eta/steps grid, target = best relevant in
  top-50), a re-tuned on dev with theta frozen per seed. Tests whether learned
  offset adds anything once scoring is cosine-preserving.
- Ablation control: B1 with log K shuffled across candidates within query
  (seed-pinned). Any B1 gain must vanish under shuffle; if it does not, the
  gain is an artifact of standardization, not K signal.

## Geometric diagnostic (reported regardless of outcome)
Per corpus, on dev+test candidates: distribution of per-dimension delta and
log K; Spearman correlation log K vs cos; log K for relevant (grade>0) vs
non-relevant candidates (means, AUC); correlation of log K with per-query
cosine-ranking error (relevant docs ranked below 10 by cosine). This is the
reviewer's requested localization: if log K is ~uncorrelated with relevance
conditional on cos, the operator family is dead at the feature level, not
just the scoring level.

## Capacity sensitivity (secondary, dev only)
Repeat B1 dev sweep at PCA DIM in {16, 32}. Reported as dev diagnostics only;
test claims remain DIM=8 unless a follow-up pre-registration promotes a DIM.

## Decision rules (fixed before running)
- Primary success: B1 test - B0 bootstrap 95% CI excludes 0 from above on at
  least one corpus, Holm-corrected across the two corpora, AND shuffle
  ablation gain CI includes 0 or is < 1/3 of B1 gain.
- Primary refutation: dev chooses a = 0 on both corpora, OR B1 test CI
  includes <= 0 on both corpora. Conclusion then: K carries no usable
  ranking signal conditional on cosine in PCA-8; operator family closed
  unless geometric diagnostic shows a specific, pre-registerable exception.
- Secondary arms are hypothesis-generating only; no headline claim from
  B2/B3/B4 without a confirmatory pre-registration.
- All numbers labelled [MEASURED] with n, split, and gain function
  (2^g - 1, as in G0 hand nDCG). Negative result reported with same prominence
  as positive.

## Execution notes
Local CPU from retained embeddings is sufficient (G0 ran 248 s); Colab twin
notebook per standing rule if run on Colab, posted to GitHub with outputs +
hashes. SHA256SUMS over script, results, this file. Seats as before:
opencode implements, Codex reviews, Muse verifies; Wolfram symbolic leg
optional (blend monotonicity in a is elementary).
