# CHANGELOG — v2 (published 2026-12-20)

Published 2026-12-20 on Igor's approval. GitHub commit d133904528c2971b3aafd9b340631a48bff8f034, release v2026-12-20-results-v2, Zenodo v2 DOI 10.5281/zenodo.25468410 (concept 10.5281/zenodo.25460237). Hugging Face commit fa34e74860a2a6a4092079802aa0434dd8845d29; v2 HF DOI 10.57967/hf/12629 (minted in repo Settings; v1 was 10.57967/hf/12616). Final DOI backfill applied 2026-12-20 to README/CITATION/metadata/results/CHANGELOG on GitHub and Hugging Face; published record complete.

## Completed cells added

- exact_embed NFCorpus: `pending (running)` -> **0.31621772617553945** pytrec
  (hand 0.31695010447409866, abs diff 0.0007323782985592109, 6 tie-boundary
  queries, 323 judged / 3,633 docs). Source:
  `results/competitor/summary_competitor.json`; run sha256
  `a36c44f324c439ad64b99668482708adefbbb36eea96b9527098962f1558073b`,
  per-query sha256 `e43cd21d6d3901b3445308c660ff493846e77e0bc833750f7f1588a0e1e03108`
  — both verified against the actual files in `results/competitor/`.
- qwen3-4b FiQA (new table row): **0.5901752714973095** pytrec = hand (diff 0.0,
  648 judged / 57,638 docs). Source: `results/fiqa-fast/summary_fiqa.json`.
  Disclosed protocol deltas exactly as the summary states: dtype **fp16**
  ("fp16 native T4; primary bf16 run retained as reference; disclosed protocol
  delta"), batch 32, max_seq_length=1024, revision
  `5cf2132abc99cad020ac570b19d031efec650f2b`, dim 2560. Run sha256
  `ae8d2ed88e4e4a783d4f3c94cf7711ed6367986b969e2242a2ab91d4228dfc1e`,
  per-query sha256 `1c46789e87711456be9f7b706145d381250813d916cd74923fed78d8af960cfe`
  — both verified against the actual files in `results/fiqa-fast/`.
- qwen3-0.6b FiQA: `pending` -> `— (not run)` (never run in this protocol).
  Same "— (not run)" wording applied to bge-m3/exact_embed/bm25 FiQA and
  qwen3-4b SciFact/NFCorpus. `results.json` `pending` is now `[]` with a
  `not_run` list. No other "pending" wording remains in the package.

## MTEB default-kwargs section added

- README: new section; `MTEB-ELIGIBILITY.md` updated (rerun done, PR open).
- SciFact **0.85162**, NFCorpus **0.3682**; mteb 2.28.12,
  sentence-transformers 6.3.0, transformers 5.20.2, torch 2.11.0+cu130,
  Tesla T4; revision folder `914f7f89142e33e77833254d9c9b90c3cef7303b`;
  zero deviations from default kwargs. FiQA2018 not rerun (already upstream
  0.32334).
- PR https://github.com/embeddings-benchmark/results/pull/943 — open, CI green
  at staging time; **merged 2026-12-21** (Samoed), results now upstream.
- New files: `mteb/SciFact.json` (sha256 `d9567005…ec5`),
  `mteb/NFCorpus.json` (`2b5904b5…9dd9`), `mteb/summary_mteb.json`
  (`db2c8dcf…dd47`) — hashes verified against `summary_mteb.json` and recorded
  in `results.json` under `mteb_default_kwargs`.

## Bootstrap statistics added

- New file `stats_bootstrap.json` (sha256
  `246d5aa9b220479472fdd6cf3272c317476c4b887d30a3447d68432b0098e9a3`), copied
  verbatim from `results/stats_bootstrap.json`; summary block added to
  `results.json` and README.
- SciFact Gemma mean 0.8520 CI95 [0.8187, 0.8837]; vs Qwen3-0.6B diff +0.1518
  CI95 [0.1115, 0.1919], Holm p=0.0008 (significant vs all SciFact competitors).
- NFCorpus Gemma vs Qwen3-0.6B diff +0.0056 CI95 [-0.0089, 0.0202],
  Holm p=0.448 — honest null, stated as not significant.
- FiQA Gemma mean 0.3174 CI95 [0.2911, 0.3439].
- Method disclosed: per-query hand recomputation (NFCorpus bootstrap means
  differ from pytrec headline by the tie-boundary diffs), B=10,000 bootstrap,
  P=10,000 sign-flip permutation, Holm across 8 tests, seed 20261220.

## Disclosures kept exact

- Per-arm caps: max_seq_length=1024 only for the SentenceTransformer dense arms
  (now listing EmbeddingGemma-2, Qwen3-Embedding-0.6B, **Qwen3-Embedding-4B**,
  BGE-M3); exact_embed max_len=256; BM25 no cap. Updated in README,
  CITATION.cff, zenodo-metadata.json, .zenodo.json, results.json.
- NFCorpus hand diffs explained as identical-text tie ordering (40 duplicate-text
  pairs; hand corpus order vs pytrec_eval docid descending; Gemma 0.000786;
  exact_embed 0.000732; others ~0.0007–0.001; BM25 mostly zero-score fill);
  pytrec is headline. [Wording corrected 2026-12-26: earlier 'rank-10 tie-boundary'
  explanation was wrong; headline scores unchanged.]
- Withdrawn B1 v6 FiQA 0.0575 retained. Attribution retained (EmbeddingGemma-2
  is Google's model, Apache-2.0; this is evaluation/protocol work).
- Nemotron-3-Embed-8B 0.8337 retained only as a published full-set reference
  under a different protocol, not a controlled head-to-head or leaderboard claim.

## Metadata / DOI lines

- README, CITATION.cff (version `2026-12-20-v2-staged`), zenodo-metadata.json
  and .zenodo.json (version `2026-12-20-v2`, version-bump note in description):
  v1 DOIs kept (Zenodo 10.5281/zenodo.25460238, concept 10.5281/zenodo.25460237,
  HF 10.57967/hf/12616); v2 DOIs stated as to be minted on publish. None invented.
- `results.json`: `doi` is now an object with v1 DOIs + v2-to-be-minted note;
  `version` field added; 12 result cells (was 10), sorted by task/arm.
- `results.csv`: regenerated from `results.json` (12 rows + header).
- `SHA256SUMS.txt`: regenerated over every file in publish-v2/ except itself
  (now including .zenodo.json, CHANGELOG-v2.md, stats_bootstrap.json, mteb/*;
  v1 sums omitted .zenodo.json).
- Unchanged: `gemma_arm.py`, `competitor_rerun.py` (byte-identical to v1).

## Verification performed at staging

- exact_embed NFCorpus and qwen3-4b FiQA run/per-query sha256 recomputed from
  the artifact files and matched to their summaries (all 4 match).
- MTEB SciFact/NFCorpus/summary sha256 recomputed and matched to
  summary_mteb.json values recorded in results.json.
- stats_bootstrap.json sha256 recomputed after copy; numbers in README/
  results.json read from the file, not from the brief.
- All JSON files in publish-v2/ parse; results.csv rows match results.json
  cells (arm/task/scores/hashes) — checked programmatically.
- grep for "pending": only `"pending": []` in results.json remains.
- Brief-vs-source check: no discrepancies — exact_embed 0.3162177262 (brief
  rounding of 0.31621772617553945), hand diff 0.000732, 6 ties; Qwen3-4B FiQA
  0.5902 (exact 0.5901752714973095) fp16; MTEB 0.85162/0.3682; bootstrap CIs and
  Holm p-values all match source files.

## Remaining publish steps (need Igor's per-item go-ahead)

1. Hugging Face: push publish-v2/ contents to
   igorholt/elf-judged-only-retrieval-results, then mint the new HF version DOI.
2. GitHub: commit publish-v2/ contents into
   igor-holt/deterministic-embedding-retrieval-proof (judged-only-results dir),
   cut a new release (e.g. v2026-12-20-results-v2) so Zenodo archives it and
   mints the v2 version DOI under concept 10.5281/zenodo.25460237.
3. Backfill the minted v2 DOIs into README.md, CITATION.cff,
   zenodo-metadata.json/.zenodo.json, results.json; regenerate SHA256SUMS.txt;
   push the backfill to HF + GitHub.
4. ~~After PR #943 merges upstream, update the MTEB section from "PR open" to
   merged~~ — done 2026-12-21 (PR #943 merged that morning; wording updated
   in place, no new DOI/release).
