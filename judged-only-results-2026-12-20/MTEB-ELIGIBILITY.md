# MTEB / BEIR submission eligibility (checked 2026-12-20; PR merged 2026-12-21)

- MTEB results repo (embeddings-benchmark/results): results must be produced with the `mteb`
  reference implementation (`mteb evaluate`) and submitted via `mteb submit-results` /
  ResultCache; non-default model kwargs are saved as experiments and excluded by default.
  Source: https://docs.mteb.org/contributing/submitting_results/
- This package used a custom protocol: judged-queries-only, per-arm truncation caps
  (max_seq_length=1024 applies only to the SentenceTransformer dense arms (EmbeddingGemma-2, Qwen3-Embedding-0.6B, BGE-M3); exact_embed uses its tokenizer max_len=256; BM25 has no token cap), custom prompts. Submitting these numbers to the MTEB leaderboard would be misleading.
  The judged-only numbers themselves remain **not submitted** (non-default experiment).
- BEIR has no central leaderboard submission for third-party model evaluations of this kind;
  BEIR tasks here are the datasets, scored locally with pytrec_eval.
- Qualifying rerun DONE (2026-12-20): `mteb evaluate -m google/embeddinggemma-2`
  with default kwargs, zero deviations, scoped to the two cells missing upstream
  (SciFact 0.85162, NFCorpus 0.3682; mteb 2.28.12; revision folder
  914f7f89142e33e77833254d9c9b90c3cef7303b). FiQA2018 already upstream (0.32334),
  not rerun. Result files in `mteb/` with sha256 in `results.json`.
- Submission PR MERGED: https://github.com/embeddings-benchmark/results/pull/943
  approved and merged 2026-12-21 (Samoed, CI 4/4 green). SciFact 0.85162 /
  NFCorpus 0.3682 are now upstream under
  `results/google__embeddinggemma-2/914f7f89142e33e77833254d9c9b90c3cef7303b/`.
  No specific leaderboard rank is claimed here.
