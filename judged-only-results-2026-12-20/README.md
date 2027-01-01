---
license: cc-by-4.0
language: en
tags: [retrieval, beir, scifact, nfcorpus, fiqa, ndcg, embeddinggemma, deterministic-embedding, elf]
pretty_name: ELF Judged-Only Retrieval Results 2026-12-20 (v3.1, 2026-12-21)
---

# ELF Judged-Only Retrieval Results (2026-12-20) — v3.1 (2026-12-21)

> **v3 (2026-12-21):** adds two
> dev-locked HYBRID/ENSEMBLE SYSTEM scores (FiQA fusion, NFCorpus ensemble —
> not pure embedding / not MTEB model scores; dense-alone scores unchanged)
> and the K-blend negative result. See `SYSTEM-SCORES.md`,
> `results-system.json`, `CHANGELOG-v3.md`. v3 Hugging Face DOI
> 10.57967/hf/12655; v3 Zenodo DOI 10.5281/zenodo.25491174
> (concept DOI 10.5281/zenodo.25460237).
>
> **v3.1 (2026-12-21 GitHub release):** metadata-correction only — MTEB PR #943
> approved and merged wording, related Hugging Face DOI v3 10.57967/hf/12655;
> no results changed. The v3.1 release did not mint a separate Zenodo version;
> the v3 Zenodo record (10.5281/zenodo.25491174) metadata was corrected by
> owner edit 2026-12-23. See `CHANGELOG-v3.md`.

## v3 additions

- **FiQA hybrid system** (EmbeddingGemma-2 + BM25, weighted RRF k=60, dev-locked
  w\*=0.75): test nDCG@10 **0.338350** vs Gemma-alone 0.317421 (+0.020929,
  bootstrap 95% CI [+0.007508, +0.034502], n=648 judged). System score, not a
  pure-embedding score. `FIQA-FUSION-VALIDATION.md`.
- **NFCorpus ensemble system** (EmbeddingGemma-2 + Qwen3-Embedding-0.6B, weighted
  RRF k=60, dev-locked w\*=0.575): test nDCG@10 **0.386196** vs Gemma-alone
  reconstructed 0.369190 (pytrec official 0.368404), +0.017007, CI
  [+0.007599, +0.026598], n=323 judged. Dev gain weak (CI includes 0) —
  disclosed in `SYSTEM-SCORES.md`. `NFCORPUS-ENSEMBLE-VALIDATION.md`.
- **K-blend negative result:** cosine-preserving logK blend (PCA-8) refuted —
  FiQA dev a\*=0; NFCorpus test delta -0.000493 (CI includes 0), shuffle
  indistinguishable; logK partial corr given cosine -0.011 / -0.052.
  `KBLEND-REFUTATION.md`.

## v2 (published) content below

> **v2 (published 2026-12-20):** adds the two completed cells
> (exact_embed NFCorpus, Qwen3-4B FiQA), the MTEB default-kwargs rerun, and bootstrap
> statistics. See `CHANGELOG-v2.md`.

**Author:** Igor Apollovich Holt (ORCID [0009-0008-8389-1297](https://orcid.org/0009-0008-8389-1297)), Kovach Enterprises LLC
[![DOI](https://zenodo.org/badge/DOI/10.5281/zenodo.25491174.svg)](https://doi.org/10.5281/zenodo.25491174)

**Zenodo DOI (v3):** [10.5281/zenodo.25491174](https://doi.org/10.5281/zenodo.25491174) (concept DOI [10.5281/zenodo.25460237](https://doi.org/10.5281/zenodo.25460237); v2 DOI 10.5281/zenodo.25468410; v1 DOI 10.5281/zenodo.25460238; GitHub release [v2026-12-21-results-v3](https://github.com/igor-holt/deterministic-embedding-retrieval-proof/releases/tag/v2026-12-21-results-v3), published 2026-12-21)  
**Hugging Face DOI (v3):** [10.57967/hf/12655](https://doi.org/10.57967/hf/12655) (v2 DOI 10.57967/hf/12629; v1 snapshot DOI 10.57967/hf/12616 predates the 2026-12-20 protocol-scope correction below; v2 adds the completed arms)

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
| qwen3-0.6b | 0.7002 | 0.3617 | — (not run) |
| exact_embed | 0.6446 | 0.3162 | — (not run) |
| bge-m3 | 0.6423 | 0.3157 | — (not run) |
| bm25 (whitespace tokenizer) | 0.5597 | 0.2664 | — (not run) |
| qwen3-4b | — (not run) | — (not run) | **0.5902** |

Full precision, hashes, and per-arm metadata: `results.json` / `results.csv`.
Qwen3-4B FiQA (0.5901752714973095, 648 judged, hand diff 0.0) ran fp16 (native T4;
batch 32, max_seq_length=1024) — a disclosed protocol delta vs the primary bf16 arm,
which is retained as reference; see `results.json`. exact_embed NFCorpus
(0.31621772617553945, hand 0.31695010447409866, diff 0.000732; identical-text tie ordering, see Protocol disclosure).
Cells marked "— (not run)" were never run in this protocol; they are not estimates.

## Protocol disclosure (mandatory reading)

- Judged-queries-only scoring; top-1000 TREC runs retained; identical-id self-matches excluded.
- Scorer: `pytrec_eval ndcg_cut.10` plus an independent hand linear cross-check.
  EmbeddingGemma-2: SciFact diff 0.0, FiQA diff 0.0, NFCorpus diff 0.000786 (not zero).
  NFCorpus holds 40 pairs of documents with identical text, which get equal scores but usually different relevance grades. The hand scorer keeps tied documents in corpus order; pytrec_eval orders them by document ID, descending. The pytrec value is the headline. Other NFCorpus arms differ by 0.0007-0.0010 for the same reason, except BM25,
  where two queries with too few matching documents (zero-score fill) make up most of the gap.
- **Truncation caps are per-arm, not uniform:** max_seq_length=1024 applies only to the SentenceTransformer dense arms (EmbeddingGemma-2, Qwen3-Embedding-0.6B, Qwen3-Embedding-4B, BGE-M3); exact_embed uses its tokenizer max_len=256; BM25 has no token cap. NOT default-length MTEB.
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

## MTEB default-kwargs rerun (v2 addition)

Separate from the judged-only protocol above, EmbeddingGemma-2 was evaluated with the
`mteb` reference implementation and **default model kwargs, zero deviations** (no revision
pin, no max_seq_length/prompt/batch overrides; mteb default batch_size=32; mteb 2.28.12,
sentence-transformers 6.3.0, Tesla T4; mteb-resolved revision folder
`914f7f89142e33e77833254d9c9b90c3cef7303b`):

- SciFact nDCG@10 **0.85162**; NFCorpus nDCG@10 **0.3682** (files in `mteb/`, sha256 in
  `results.json`).
- FiQA2018 was not rerun: it is already upstream at nDCG@10 0.32334.
- Submitted as https://github.com/embeddings-benchmark/results/pull/943 — approved and
  **merged 2026-12-21** (Samoed, CI 4/4 green); SciFact 0.85162 / NFCorpus 0.3682 are
  now upstream in `embeddings-benchmark/results` under
  `results/google__embeddinggemma-2/914f7f89142e33e77833254d9c9b90c3cef7303b/`.
- The judged-only numbers in the table above remain a non-default experiment and are
  not themselves MTEB-submittable. See `MTEB-ELIGIBILITY.md`.

## Bootstrap statistics (v2 addition; linear-gain correction in v3)

`stats_bootstrap_linear.json` (sha256 `4cd41428…0aa7`, script
`stats_bootstrap_linear.py`): per-query nDCG@10 recomputed from top-10 grades +
qrels ideal with LINEAR gain g/log2(rank+2) — the headline pytrec_eval
scoring — percentile bootstrap 95% CI (B=10,000), paired sign-flip permutation
(P=10,000), Holm across the 8 Gemma-vs-competitor tests, seed 20261220.
NFCorpus means differ from the pytrec headline only by the identical-text
tie-ordering residuals (<=0.001016; Gemma 0.369190 reconstructed vs 0.368404 pytrec).

Correction (#dwwl3w, Igor approved rerun route 2026-12-21): the v2 file
`stats_bootstrap.json` (retained untouched for provenance) used exponential
gain (2^g-1), inconsistent with headline linear scoring; its NFCorpus
Gemma-vs-Qwen3-0.6B diff +0.0056, CI95 [-0.0089, 0.0202], Holm p=0.448
belonged to that exp-gain estimate and are superseded by the linear rerun
below. No conclusion changed.

- SciFact EmbeddingGemma-2 mean 0.8520, CI95 [0.8184, 0.8838]; vs Qwen3-0.6B
  diff +0.1518, CI95 [0.1125, 0.1926], Holm p=0.0008 — significant vs all SciFact
  competitors.
- NFCorpus EmbeddingGemma-2 vs Qwen3-0.6B diff +0.0067 (headline +0.00669),
  CI95 [-0.0074, 0.0209], Holm p=0.359 — **not significant (honest null)**.
- FiQA EmbeddingGemma-2 mean 0.3174, CI95 [0.2904, 0.3442].

## Correction (2026-12-20, flagged by Codex #non0by)

An earlier version of this README claimed max_seq_length=1024 for all dense arms. That was
false: max_seq_length=1024 applies only to the SentenceTransformer dense arms (EmbeddingGemma-2, Qwen3-Embedding-0.6B, Qwen3-Embedding-4B, BGE-M3); exact_embed uses its tokenizer max_len=256; BM25 has no token cap. It also implied a zero hand-check diff generally; the EmbeddingGemma-2
NFCorpus hand diff is 0.000786 (SciFact and FiQA are 0.0). The HF DOI 10.57967/hf/12616 snapshot
predates this correction; v2 (HF DOI 10.57967/hf/12629) adds the completed arms.
No scores changed.

## Citation

Holt, I. A. (2026). *ELF Judged-Only Retrieval Results (2026-12-20).* Kovach Enterprises LLC.
ORCID 0009-0008-8389-1297. v3 Zenodo DOI: 10.5281/zenodo.25491174 (concept DOI: 10.5281/zenodo.25460237; v2: 10.5281/zenodo.25468410; v1: 10.5281/zenodo.25460238). v3 Hugging Face DOI: 10.57967/hf/12655 (v2: 10.57967/hf/12629; v1: 10.57967/hf/12616).


## v4 staging notes (2026-12-26, unpublished)

- Headline BM25 rows use lowercase **whitespace** tokenization. Fixed punctuation-splitting tokenizer BM25 (OVERLAY-EXPERIMENTS.md, measured): SciFact 0.652285, NFCorpus 0.306707, FiQA 0.217509. Gemma-vs-fixed-BM25 bootstrap: see `bootstrap_v4.json`.
- FiQA side-by-side: Qwen3-4B fp16 alone **0.590175** vs Gemma+BM25 dev-locked hybrid system **0.338350** (different arms/protocol deltas disclosed above); paired bootstrap in `bootstrap_v4.json`.
- Cache validity: cached scores reuse only under config-complete keys (model revision, dtype, batch, seq cap, top_k, tokenizer, scorer, judged set); partial coverage is never an aggregate (MTEB 2.28.16 top_k/group-coverage lesson).
- Raw TREC/per-query/embedding artifacts: inventoried with SHA-256 in `RAW-ARTIFACT-MANIFEST.json` (local staging; publication pending owner approval).
- Scorer version disclosure: v3/v3.1 runs recorded `pytrec_eval_version: "unknown"` (the module exposes no `__version__` and the distribution version was not captured); that historical version cannot be retroactively pinned. The hand linear-gain cross-check in `results.json` bounds scorer drift. v4 rerun gate (2027-01-01): `competitor_rerun.py` and `gemma_arm.py` now resolve the exact distribution version via `importlib.metadata`, log it, stamp it into every result row, and refuse to score if it is unresolvable.
