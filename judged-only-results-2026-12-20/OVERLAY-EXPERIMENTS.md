# Overlay experiments 2/3 + MRL — EmbeddingGemma-2 judged-only — 2026-12-20

Local run on this Linux box from the retained embeddings/TREC runs of the completed
secondary kernel `invariantx/judged-only-rerun-embeddinggemma-2`. No Kaggle kernels
touched, no public flips, no external posts, no spend.
Script: `overlay_experiments.py` (this directory). Machine-readable results:
`results/overlay_experiments.json`. Every number below is [MEASURED] under the
judged-queries-only protocol (identical-id excluded, top-1000) unless labeled diagnostic.

## Inputs and hash verification [MEASURED]

Embeddings pulled via the secondary Kaggle connector into `results/gemma/`
(doc + query, fp16, all three tasks — FiQA doc emb 88,532,096 B pulled fine, not skipped).
BEIR zips downloaded from the UKP BEIR URL into `data/<task>.zip`, extracted to
`data/<task>/<task>/` (corpus/queries/qrels test split used).

| task | doc_emb sha256 vs summary | zip sha256 vs summary | query_emb sha256 (no summary hash) |
|---|---|---|---|
| scifact (n=300 judged, 5,183 docs) | `3dd79b38…fc34661` MATCH | `536e1444…8e0165` MATCH | `1a723e2c…afc96` |
| nfcorpus (n=323 judged, 3,633 docs) | `8ab808c6…7ab7be5` MATCH | `efe5be03…5671b0b` MATCH | `1a4b4db4…fe2e69` |
| fiqa (n=648 judged, 57,638 docs) | `98fc790d…c71b` MATCH | `32c7df99…3ad02` MATCH | `5a6229e8…8bd6f1` |

Full hashes are in `results/gemma/summary_gemma.json` (doc_emb/zip) and the run log;
query-emb full hashes: scifact `1a723e2ce78f9bd0768c680e5c8b77408c30f361cc2b45c16f6ff7a4c37afc96`,
nfcorpus `1a4b4db47243e4534fdb48b802a79934f8676f421206845f4274ade8f1fe2e69`,
fiqa `5a6229e8d4e131bcd1b8afee1d1e86ea84bd0276e1e02374a79bd7d6bb8bd6f1`.

## Scoring convention: linear gain [MEASURED]

pytrec_eval is not installed locally, so nDCG@10 was implemented both ways and checked
against the summary's pytrec_eval numbers on the float baseline. SciFact/FiQA qrels are
all grade 1 (gains identical); NFCorpus (grades 1/2) discriminates:

- NFCorpus float baseline (fp16→float32, renormalized, stable corpus-order tie-break):
  linear gain 0.369313, 2^rel−1 gain 0.370074, summary pytrec_eval 0.368404.
- With trec_eval-style tie-break (score desc, docid desc): linear 0.368526 (Δ +0.000123
  vs pytrec), still far closer than exp gain. Conclusion: pytrec_eval `ndcg_cut.10` here
  is linear-gain; residual is fp16 storage + tie handling (summary notes 5 NFCorpus
  queries tied at the rank-10 boundary). **Linear gain used consistently below.**
  Tie-break for all local rankings: score desc, then corpus order (stable argsort, same
  as `gemma_arm.py`), except RRF fusion (score desc, docid desc, deterministic).

## Alignment gate: float baseline reproduction [MEASURED]

Query embeddings are in judged-query order (queries-file order ∩ qrels), docs in corpus
order, per `gemma_arm.py`. Reproducing the baseline from pulled fp16 embeddings
(converted to float32 and renormalized, matching the arm's pre-save normalization):

| task | reproduced nDCG@10 | summary pytrec | Δ |
|---|---|---|---|
| scifact (n=300) | 0.852020 | 0.852020 | 0.0 exact |
| nfcorpus (n=323) | 0.369313 | 0.368404 | +0.000909 (fp16/ties; +0.000123 with trec tie-break) |
| fiqa (n=648) | 0.317421 | 0.317421 | 0.0 exact |

Alignment verified; experiments proceeded. Note: raw fp16 vectors *without*
renormalization score worse on SciFact (0.850790, Δ −0.001230) — renormalization after
fp16 storage matters, and all overlays below start from the renormalized vectors.
Caveat: the original pre-save float32 vectors are not retained, so quantization/MRL
deltas are measured against the renormalized-fp16 float baseline, not the kernel's
in-memory float32.

## Experiment A — int16 quantization overlay (ranked #3) [MEASURED]

Method: `q = clamp(round_half_even(x · 2^15), −32768, 32767)` (np.rint) on doc+query
vectors; exact integer dot products with int64 accumulation; judged-only, identical-id
excluded, top-1000. No component clamped on any task (max |component| ≤ 0.401, so the
int16 range is only ~40% utilized at this scale). Determinism: full quantization+scoring
run twice per task; sha256 of the canonical scoring output
(`qid Q0 docid rank int_score` lines, top-1000) identical both runs.

| task | float baseline | int16 nDCG@10 | Δ vs float | scoring-output sha256 (×2 identical) |
|---|---|---|---|---|
| scifact (n=300) | 0.852020 | 0.852020 | 0.000000 | `774a9ab383e5596aeea195acb104f48ce616384992708767dd8eb213a4311f0c` |
| nfcorpus (n=323) | 0.369313 | 0.369190 | −0.000123 | `3bd005ecef27db00e790cf688d4ef119e34e80f332096d007141eb2c493f4c93` |
| fiqa (n=648) | 0.317421 | 0.317450 | +0.000029 | `d19013894752d1192522bd894e49830e4ed92e00dad59e400bf2fbc718bbea21` |

Interpretation: the exact_embed output layer is effectively free — |Δ| ≤ 0.00013 on all
three tasks, and scoring/storage becomes bit-deterministic given the vectors. It does
not make *encoding* deterministic across machines (overlay point 2's known limit).

## Experiment B — MRL truncation 768→512/256/128 [MEASURED]

Method: truncate doc+query vectors to the first d dims, renormalize, float dot.

| task | 768 | 512 (Δ) | 256 (Δ) | 128 (Δ) |
|---|---|---|---|---|
| scifact (n=300) | 0.852020 | 0.850437 (−0.001583) | 0.838873 (−0.013148) | 0.795147 (−0.056874) |
| nfcorpus (n=323) | 0.369313 | 0.369466 (+0.000153) | 0.350827 (−0.018485) | 0.303217 (−0.066096) |
| fiqa (n=648) | 0.317421 | 0.315910 (−0.001511) | 0.297563 (−0.019858) | 0.238463 (−0.078958) |

Interpretation: 512 is a nearly free storage/latency lever (−0.0016 worst case);
256 already costs 0.013–0.020 and 128 is severe (−0.057…−0.079). Under this protocol
MRL below 512 is not a free lever for this model, whatever the model card implies.

## Experiment C — fixed BM25 + hybrid RRF (ranked #2) [MEASURED]

BM25 method: title+text concatenated once, punctuation-splitting tokenization
(lowercase, regex `[a-z0-9]+`), no stemming, no stopword removal, judged-only,
identical-id excluded, top-1000. Primary variant (chosen before seeing results, used
for RRF): rank_bm25 defaults k1=1.5, b=0.75, Robertson idf with ε=0.25·avg-idf floor
for negative idfs. Three other standard variants reported for sensitivity — not
cherry-picked into the fusion.

| task | BM25 primary | BM25 lucene k1=1.2 | BM25 k1=1.5 lucene-idf | BM25 k1=1.2 robertson |
|---|---|---|---|---|
| scifact (n=300) | 0.652285 | 0.662213 | 0.664390 | 0.654854 |
| nfcorpus (n=323) | 0.306707 | 0.306489 | 0.310288 | 0.304628 |
| fiqa (n=648) | 0.217509 | 0.237196 | 0.233734 | 0.222542 |

The Codex audit figure reproduces: SciFact BM25 0.652285 vs Codex ~0.6519 (Δ +0.0004,
parameter-variant noise) and vs our broken-tokenizer 0.5597 (+0.0926). The tokenizer
was the bug. Note BM25 variant choice moves FiQA by ~0.02 — the primary variant is the
weakest on FiQA, so the FiQA fusion below is, if anything, understated.

RRF fusion: k=60, candidate union of retained Gemma TREC top-1000 and BM25-primary
top-1000, `score = w/(60+rank_gemma) + (1−w)/(60+rank_bm25)`. Gemma-alone below is the
retained TREC run scored linear-gain in file rank order (NFCorpus 0.369190; pytrec
tie-break value 0.368404). Weight sweep w ∈ {0, 0.05, …, 1} is a **test-set-tuned
diagnostic only — not a headline claim**; proper tuning needs train/dev.

| task | BM25 alone | Gemma alone | RRF equal (w=0.50) | best diagnostic w (test-tuned) |
|---|---|---|---|---|
| scifact (n=300) | 0.652285 | 0.852020 | 0.754439 (−0.097582) | w=1.00 → 0.852020 (no gain; sweep monotonic in w) |
| nfcorpus (n=323) | 0.306707 | 0.369190 | 0.351280 (−0.017910) | w=0.95 → 0.372357 (+0.003167) |
| fiqa (n=648) | 0.217509 | 0.317421 | 0.312702 (−0.004719) | w=0.80 → 0.342863 (+0.025442) |

Full sweep in `results/overlay_experiments.json`.

## Honest interpretation

- **Hybrid does not exceed Gemma alone at equal weight on any task** — it hurts
  everywhere, badly on SciFact (−0.098), because BM25 is far weaker there and RRF
  equal-weight over-trusts it. The overlay map's "lexical+dense routinely beats either
  alone" does not hold at w=0.5 when the dense model is this strong relative to BM25.
- **Global SciFact bar:** Gemma alone 0.852020 already exceeds the 0.8337
  Nemotron-3-Embed-8B bar by +0.018320 [MEASURED, our judged-only protocol]. Equal-weight
  hybrid (0.754439) falls *below* the bar; no swept weight beats Gemma alone on SciFact.
  Hybrid is not the route past the bar on SciFact — the base arm already is.
- **FiQA is the one place fusion shows real headroom:** diagnostic +0.0254 at w=0.80,
  with a broad plateau (w=0.70–0.90 all ≥0.3325). That shape is less likely to be pure
  test-set noise than a single-point spike, but it is still test-tuned until reproduced
  with the weight chosen on FiQA dev/train and applied once to test. NFCorpus diagnostic
  gain (+0.0032 at w=0.95) is within plausible tuning noise.
- **Quantization is a free determinism win** (|Δ| ≤ 0.00013, bit-identical rescoring);
  **MRL-512 is a nearly free compression win**; MRL-256/128 are not free here.
- Deviation from overlay map #2 as written: no stemming/title-weighting was applied
  (task specified punctuation-splitting, title+text) and alpha was swept on test as a
  labeled diagnostic, not tuned on train/dev. Both remain open refinements.

## Falsification / next checks

1. Re-run `python3 overlay_experiments.py` — all numbers and int16 hashes must reproduce
   exactly (deterministic given the hash-verified inputs above).
2. Tune RRF w on FiQA dev (and NFCorpus dev / SciFact train), apply once to test: if
   FiQA w≈0.8 does not hold out-of-sample, the +0.0254 diagnostic is test-set overfit.
3. RRF with the Lucene-idf BM25 variant (FiQA BM25 0.2372 vs primary 0.2175) and with
   stemming/title-weighting: if fusion gains vanish or invert, variant choice was load-bearing.
4. int16/MRL deltas re-measured from original float32 vectors (requires re-encode) would
   falsify the fp16-renormalization caveat if deltas move materially.
5. Cross-encoder rerank (ranked #5) and ensemble (ranked #4) remain the untested score
   levers; nothing here bears on them.
