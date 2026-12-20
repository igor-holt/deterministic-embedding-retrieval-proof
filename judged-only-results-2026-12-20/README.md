---
license: cc-by-4.0
language: en
tags: [retrieval, beir, scifact, nfcorpus, fiqa, ndcg, embeddinggemma, deterministic-embedding, elf]
pretty_name: ELF Judged-Only Retrieval Results 2026-12-20
---

# ELF Judged-Only Retrieval Results (2026-12-20)

**Author:** Igor Apollovich Holt (ORCID [0009-0008-8389-1297](https://orcid.org/0009-0008-8389-1297)), Kovach Enterprises LLC
**DOI:** pending Zenodo deposition (this README will be updated with the DOI when minted)

## Headline result

EmbeddingGemma-2 (`google/embeddinggemma-2`, revision `f9972ac22e696a105c482202646979e33e4b5a1e`)
SciFact judged-only **nDCG@10 = 0.8520** (300 judged queries, pytrec_eval = hand check, diff 0.0),
corroborated by an independent Colab run at 0.8530. Published global full-set reference:
Nemotron-3-Embed-8B SciFact 0.8337 (protocol differs — see disclosure below; this is not a
default-length MTEB leaderboard claim).

**Attribution:** EmbeddingGemma-2 is Google's model (Apache-2.0). This package is Igor Apollovich
Holt's evaluation, protocol, and determinism work — not a claim of model authorship. Qwen3-Embedding
and BGE-M3 belong to their respective authors; exact_embed is a fixed-point reimplementation of
all-MiniLM-L6-v2.

## Results (nDCG@10, pytrec_eval headline)

| Arm | SciFact (300 judged) | NFCorpus (323 judged) | FiQA (648 judged) |
|---|---|---|---|
| embeddinggemma-2 | **0.8520** | **0.3684** | 0.3174 |
| qwen3-0.6b | 0.7002 | 0.3617 | pending |
| exact_embed | 0.6446 | pending (running) | — |
| bge-m3 | 0.6423 | 0.3157 | — |
| bm25 | 0.5597 | 0.2664 | — |

Full precision, hashes, and per-arm metadata: `results.json` / `results.csv`.
Qwen3-4B FiQA arm still running at packaging; marked pending, not estimated.

## Protocol disclosure (mandatory reading)

- Judged-queries-only scoring; top-1000 TREC runs retained; identical-id self-matches excluded.
- Scorer: `pytrec_eval ndcg_cut.10` plus an independent hand linear cross-check.
  SciFact/FiQA diff 0.0; NFCorpus diff ~0.001 from score ties at the rank-10 boundary
  (pytrec value is the headline).
- **max_seq_length=1024 truncated protocol** for all dense arms — NOT default-length MTEB.
  EmbeddingGemma-2 supports 8192; prompts: query `task: search result | query: {q}`,
  doc `title: {title|none} | text: {text}`, bf16, 768-dim, batch 64.
- Determinism probe (Gemma arm): same 8 texts encoded twice, bit-identical,
  max abs diff 0.0, sha256 `56d1d25f…d42`.
- **Withdrawn:** an earlier B1 v6 FiQA figure of 0.0575 is withdrawn as nDCG@10
  (it averaged 6,648 qids including 6,000 unjudged zeros; only 648 are judged). Do not cite it.

## Reproduction

`gemma_arm.py` (EmbeddingGemma-2 arm) and `competitor_rerun.py` (BM25 / Qwen3-0.6B / BGE-M3 /
exact_embed arms) are the exact Kaggle kernel scripts. Run hashes (run-file and per-query
sha256) are in `results.json` for verification against reruns.

## Benchmark submission status

MTEB results-repo submission requires evaluation via the `mteb` reference implementation with
default model kwargs; this package's max_seq_length=1024 judged-only protocol is a non-default
experiment, so it is **not** submitted to the MTEB leaderboard as-is (that would be misleading).
Qualifying route: rerun via `mteb evaluate` with default kwargs and `mteb submit-results`.
See `MTEB-ELIGIBILITY.md`.

## Citation

Holt, I. A. (2026). *ELF Judged-Only Retrieval Results (2026-12-20).* Kovach Enterprises LLC.
ORCID 0009-0008-8389-1297. DOI pending.
