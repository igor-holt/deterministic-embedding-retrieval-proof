# Colab run 2026-12-20 — CUDA-Q / TORX / EmbeddingGemma-2

Author: Igor Apollovich Holt (ORCID 0009-0008-8389-1297), Kovach Enterprises LLC.
Standing rule (Igor, Dec 20 2026): all Colab runs are posted to GitHub — notebook + outputs/results + hashes, with protocol disclosure.

## Contents
- `colab_cudaq_torx_probe.ipynb` — probe notebook as staged locally (19 cells; executed copy lives in Google Colab/Drive, outputs summarized below; this file carries no cell outputs)
- `build_notebook.py` — notebook builder
- `FEASIBILITY-AND-DESIGN.md`, `EXECUTION-PLAN.md`, `VERIFICATION-STANDARDS.md` — design, pre-registered execution plan, verification standards
- `SHA256SUMS.txt` — hashes of the above

## Results summary [MEASURED, Colab free T4, Dec 20 2026]
- CUDA-Q Bell state: 00:473 / 11:527 (first run 00:492 / 11:508)
- EmbeddingGemma-2 (`google/embeddinggemma-2`, Google's model; evaluation is ours) SciFact judged-only nDCG@10: **0.8530** on Colab (0.8529838401621971), corroborating Kaggle pinned run **0.8520** (0.8520202907411374, 300 judged queries, pytrec_eval = hand, diff 0.0). DOI: 10.57967/hf/12616
- Doc embeddings (5183, 768), encode 347.2 s, sampled 66.5 W, ~4.45 J/doc [ESTIMATE, not MLPerf-style measurement]
- TORX orthogonality: mean abs off-diag cosine 0.7158324718475342, p95 0.789597749710083, effective rank 167.8801727294922, hash_repeat_equal True
- Sine/cosine identity check max diff 2.7755575615628914e-17

## Protocol disclosure
Judged-queries-only, top-1000 TREC, identical-id excluded, pytrec `ndcg_cut.10` + hand check. `max_seq_length=1024` applies only to SentenceTransformer dense arms; exact_embed max_len=256; BM25 no token cap. Not default-length MTEB; no global-ranking claim. Pre-registered confirmatory gradient test (CUDA-Q sine vs TORX cosine orthogonality) has not yet run — see EXECUTION-PLAN.md gates.
