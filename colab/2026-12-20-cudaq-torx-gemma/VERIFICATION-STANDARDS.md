# Verification standards — ELF / CUDA-Q / TORX (2026-12-20)

Industry-standard falsifiable verification checklist, mapped to current state.
Rule: a claim is only as strong as the weakest unchecked item below it.
Labels: **DONE** / **PARTIAL** / **MISSING**. Every PARTIAL/MISSING carries
the next action and what claim it blocks.

Scope: (a) judged-only retrieval results (EmbeddingGemma-2 SciFact 0.8520,
NFCorpus 0.3684, FiQA 0.3174; competitor arms), (b) CUDA-Q × TORX sine/cosine
orthogonal-symmetry confirmatory test (EXECUTION-PLAN.md), (c) ELF protocol.

## Checklist

### 1. Pre-registration with external timestamp (OSF-style)
- Standard: hypothesis, thresholds, sample, analysis frozen and timestamped
  by a third party (OSF Registries / AsPredicted / Zenodo) BEFORE confirmatory
  data is seen; deviations logged.
- State: **PARTIAL.** Thresholds fixed Dec 20 10:49 AM ET in
  FEASIBILITY-AND-DESIGN.md §5; inputs pinned in
  confirmatory/PINNED-PROTOCOL.md; Crosswalk posts timestamp internally.
  No external registry timestamp. SciFact reuse contamination disclosed.
- Next: register PINNED-PROTOCOL + thresholds on OSF (or Zenodo deposition of
  the frozen protocol) before confirmatory run; hash must match repo copy.
- Blocks: calling the gradient run "confirmatory" to outside audiences.

### 2. Reference-implementation benchmark, default kwargs (MTEB/BEIR)
- Standard: leaderboard-comparable numbers come from the `mteb` reference
  implementation, default model kwargs, submitted via `mteb submit-results`;
  non-default settings are experiments, excluded by default.
- State: **MISSING (correctly withheld).** Our protocol is custom:
  judged-queries-only, max_seq_length=1024 (SentenceTransformer arms only;
  exact_embed 256, BM25 uncapped), custom prompts. Eligibility finding in
  judged-rerun-2026-12-20/publish/MTEB-ELIGIBILITY.md; rerun script staged in
  mteb-rerun/ but not run. BEIR has no central third-party submission.
- Next: run `mteb evaluate -m google/embeddinggemma-2` default kwargs
  (SciFact/NFCorpus/FiQA), dedupe vs existing mteb/results entries, submit
  missing results only.
- Blocks: any "global ranking / beats Nemotron 0.8337" claim — that number is
  SMF Works, different encoder, max_len 8192; gap is descriptive only.

### 3. Standard scorer (pytrec_eval / trec_eval)
- Standard: TREC run files scored by pytrec_eval or the trec_eval binary;
  identical-id exclusion and judged-only handling stated.
- State: **PARTIAL (near done).** pytrec_eval ndcg_cut.10 + independent hand
  scorer on every arm; diffs 0.0 except tie-boundary cases (Gemma NFCorpus
  0.000786; competitor NFCorpus ≤0.001016), explained in summaries. Run files
  + per-query JSON + sha256 retained. trec_eval binary itself not run.
- Next: one trec_eval binary pass over retained run files as a third scorer;
  archive output next to summaries.
- Blocks: nothing material; closes the last scorer-implementation doubt.

### 4. Uncertainty: bootstrap CIs + paired tests
- Standard: per-query bootstrap 95% CIs on every headline score; paired
  permutation or Wilcoxon signed-rank for arm-vs-arm deltas on same queries;
  effect sizes, not just point scores.
- State: **PARTIAL.** Per-query data retained for all arms (enables this
  retroactively, honestly, since analysis choice is standard). Gradient plan
  pre-registers bootstrap 90% CI + 10,000-shuffle permutation. Retrieval
  headline comparisons (0.8520 vs competitor arms) have NO CIs/p-values yet.
- Next: bootstrap CIs + paired permutation for Gemma vs each competitor arm
  per dataset; publish in results package v2.
- Blocks: "significantly better than X" language anywhere.

### 5. Multiple-comparison correction
- Standard: Holm–Bonferroni (or BH-FDR, stated) across the family of tests
  actually run — arms × datasets × sensitivity settings.
- State: **PARTIAL.** Holm pre-registered for the sine/cosine fallback
  analysis. Retrieval family (5 arms × 3 datasets) uncorrected; sensitivity
  sweeps in gradient plan declared non-rescuing, which is the right posture.
- Next: define test families in writing; apply Holm to retrieval paired tests
  (item 4) and gradient sensitivity family.
- Blocks: cherry-picked single-cell claims.

### 6. Held-out untouched test set
- Standard: tune on dev, test once; confirmatory set untouched by exploration.
- State: **PARTIAL.** Gradient: NFCorpus replication untouched, SciFact reuse
  disclosed. Retrieval: BEIR test sets are the benchmark — no tuning on them
  done, but SciFact has now been looked at repeatedly (exploratory Colab,
  Kaggle, overlay experiments), so it is no longer pristine for NEW claims.
- Next: designate one untouched dataset (e.g. a BEIR task not yet run —
  TREC-COVID/ArguAna) as the held-out for any future confirmatory retrieval
  claim; freeze before first look.
- Blocks: confirmatory (vs exploratory) framing of new SciFact-derived claims.

### 7. Contamination / decontamination check
- Standard: check benchmark overlap with model training data where knowable;
  disclose unknowable parts; n-gram overlap analysis for fine-tunes.
- State: **PARTIAL.** Reuse contamination disclosed; withdrawn B1 v6 score
  (0.0575, denominator error) publicly corrected. EmbeddingGemma-2 training
  corpus is Google's — overlap with BEIR cannot be audited by us; not yet
  stated that plainly in the package.
- Next: add explicit "training-data contamination unauditable for hosted/
  third-party weights" disclosure + check Google's model card for BEIR
  decontamination statements; cite whatever it says, verbatim scope.
- Blocks: attributing the full 0.8520 to architecture vs memorization.

### 8. Seed / hardware / dtype / revision disclosure
- Standard: model revision hashes, dataset revisions, seeds, hardware,
  precision (fp16/bf16/fp32), batch, sequence caps, library versions —
  enough to rerun bit-for-bit where determinism is claimed.
- State: **PARTIAL (strong).** Revisions pinned+asserted (Gemma f9972ac2,
  Qwen3-4B 5cf2132a), prompts recorded, per-arm truncation corrected Dec 20,
  fp16-vs-bf16 FiQA-fast delta disclosed, T4 hardware, hashes of runs/
  embeddings, determinism probe bit-identical. Gaps: library version pins not
  uniformly recorded per kernel; seeds where sampling exists (permutation,
  bootstrap) not yet fixed in writing.
- Next: environment manifest (pip freeze) per kernel in package v2; fix and
  record all RNG seeds in pinned protocol before confirmatory run.
- Blocks: exact-reproduction claim by a third party.

### 9. Energy measurement (MLPerf-style)
- Standard: MLPerf Power rules — calibrated power analyzer or validated
  telemetry (NVML), idle subtraction, measurement window aligned to workload,
  repetitions, J/query and J/doc with variance.
- State: **PARTIAL (estimate only).** ~4.45 J/doc from sampled mean power
  66.5 W on Colab T4, labeled ESTIMATED. No idle baseline, no repetitions,
  no calibrated meter. TORX thermal claims rest on this.
- Next: NVML-sampled rerun with idle subtraction + ≥3 repetitions on Kaggle
  T4; report mean±sd J/doc and J/query; keep ESTIMATED label until then.
- Blocks: any quantitative energy-advantage claim.

### 10. Artifact evaluation (ACM badges)
- Standard: Artifacts Available / Functional / Reusable; Results Reproduced
  (independent) / Replicated (new implementation).
- State: **PARTIAL.** Available: GitHub repo + HF dataset public, DOI minted.
  Functional: scripts present (rerun.py, gemma_arm.py, gradient_confirmatory.py)
  but no clean-room run-through by a non-author. Reusable: protocol docs +
  hashes, but environment manifest incomplete (item 8). Reproduced: NO.
- Next: second agent/human runs package from README alone on fresh kernel;
  log every friction point; fix README until it passes unaided.
- Blocks: "reproducible" as an established property (vs design goal).

### 11. Model / dataset cards
- Standard: HF model card (intended use, limits, training data, eval) and
  dataset card (provenance, splits, judged counts, license) for every artifact.
- State: **PARTIAL.** HF dataset card published with author/ORCID, protocol,
  limits, withdrawn-score note. No model card needed for Google's weights
  (link theirs); exact_embed/ELF artifacts lack cards; BEIR dataset cards
  linked, not summarized with judged counts in-package.
- Next: exact_embed card (architecture, 256 cap, determinism scope);
  per-dataset provenance table (source, revision, judged n) in package v2.
- Blocks: reuse by third parties without misreading scope.

### 12. DOI versioning + ORCID linkage
- Standard: versioned DOIs (concept DOI + version DOI), metadata with ORCID,
  corrections mint new versions, never silent edits.
- State: **PARTIAL.** HF DOI 10.57967/hf/12616 minted; snapshot predates
  Dec 20 protocol-scope correction — disclosed in README, new version DOI
  planned after pending arms. Zenodo via GitHub release staged
  (CITATION.cff + .zenodo.json committed), held on GitHub Mobile approval.
  ORCID auto-add (DataCite) not yet confirmed.
- Next: complete Zenodo toggle + release; confirm ORCID work appears;
  mint HF v2 DOI with corrected package; cross-link DOIs as related identifiers.
- Blocks: citable-version stability for the corrected numbers.

### 13. Independent replication (second agent / human)
- Standard: someone who did not write the code reruns from artifacts alone,
  or reimplements from the spec; discrepancies published.
- State: **PARTIAL.** Codex audited numbers/protocol and caught real errors
  (truncation scope, NFCorpus diff, Nemotron comparability) — audit, not
  replication. ChatGPT formalism + Wolfram symbolic gate tasked. No full
  independent rerun of any arm yet.
- Next: assign one full arm (Gemma SciFact) to a second seat from package
  alone; pre-agree tolerance (exact hash or |ΔnDCG| bound) before run.
- Blocks: Results Reproduced badge; strongest credibility signal available.

### 14. Negative-result reporting
- Standard: refuted/inconclusive outcomes published with same prominence;
  withdrawn numbers corrected in place with reasons.
- State: **DONE (so far).** FiQA weakness (0.3174) in headline package and
  video; B1 v6 0.0575 withdrawn with denominator explanation; gradient
  REFUTED/INCONCLUSIVE verdicts pre-registered as publishable; MTEB
  non-submission explained rather than hidden.
- Next: keep the rule when gradient verdict lands — post verdict either way
  within 24h of run completion.
- Blocks: nothing; this is the credibility asset. Protect it.

## Ranked gaps (fix in this order)
1. **MTEB default-kwargs rerun** (item 2) — only route to a leaderboard-
   comparable number; until then no global-ranking claim.
2. **Bootstrap CIs + paired tests + Holm** (items 4–5) — cheap, data already
   retained; converts point scores into defensible comparisons.
3. **OSF/Zenodo pre-registration timestamp** (item 1) — must precede
   confirmatory gradient run or "confirmatory" is unenforceable.
4. **Independent replication arm** (items 10, 13) — strongest external
   credibility; also stress-tests README/environment manifest (item 8).
5. **Zenodo release + ORCID + HF v2 DOI** (item 12) — citable corrected
   snapshot; mostly waiting on one approval tap.
6. **Energy measurement upgrade** (item 9) — required before any TORX
   quantitative thermal claim.
7. **Held-out untouched dataset designation** (item 6) — freeze before next
   confirmatory retrieval claim.
8. **Contamination disclosure completion** (item 7) + trec_eval third scorer
   (item 3) + exact_embed card (item 11) — small, bundle into package v2.

## Claim discipline until gaps close
- Allowed: "EmbeddingGemma-2, judged-only SciFact protocol as disclosed,
  nDCG@10 0.8520, pytrec/hand-verified, DOI 10.57967/hf/12616."
- Not allowed: global ranking, beats-Nemotron head-to-head, significant
  superiority, energy advantage, reproduced/reproducible-as-established,
  confirmatory gradient verdict before items 1+13 gates clear.
