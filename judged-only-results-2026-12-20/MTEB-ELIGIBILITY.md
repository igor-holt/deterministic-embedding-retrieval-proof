# MTEB / BEIR submission eligibility (checked 2026-12-20)

- MTEB results repo (embeddings-benchmark/results): results must be produced with the `mteb`
  reference implementation (`mteb evaluate`) and submitted via `mteb submit-results` /
  ResultCache; non-default model kwargs are saved as experiments and excluded by default.
  Source: https://docs.mteb.org/contributing/submitting_results/
- This package used a custom protocol: judged-queries-only, per-arm truncation caps
  (max_seq_length=1024 applies only to the SentenceTransformer dense arms (EmbeddingGemma-2, Qwen3-Embedding-0.6B, BGE-M3); exact_embed uses its tokenizer max_len=256; BM25 has no token cap), custom prompts. Submitting these numbers to the MTEB leaderboard would be misleading.
  **Not submitted.**
- BEIR has no central leaderboard submission for third-party model evaluations of this kind;
  BEIR tasks here are the datasets, scored locally with pytrec_eval.
- Qualifying rerun: install `mteb[github]`, run `mteb evaluate -m google/embeddinggemma-2`
  (default kwargs, full task set or SciFact/NFCorpus/FiQA subset as supported), then
  `mteb submit-results --create-pr`. Note embeddinggemma already appears in mteb/results
  search results, so check for existing google/embeddinggemma-2 results before duplicating;
  only missing results are submitted by the tool.
