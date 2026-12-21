# ELF-6 arm A6 antiderivative-pull benchmark — REFUTED [MEASURED]
Igor proceed Dec 21 2026 03:39 ET. Spec ELF-6-GEMINI-CARBON-SPEC.md s7
(609574ee), audit GEMINI-CARBON-MODULE-AUDIT.md (d252c961). Python from
retained fp16 EmbeddingGemma-2 embeddings (rev f9972ac2 arm), full-corpus
cosine top-50 rerank, judged queries, hand nDCG@10, split seed 20261220
(NFCorpus dev163/test160, FiQA dev325/test323), seeds [11,23,37,53,71],
bootstrap 20261221 / permutation 20261222, 10k each. Runtime 102s local CPU;
Colab notebook twin alongside (needs retained embeddings + A/B script/cache).
Baseline gate: NFCorpus cosine full 0.3698 vs 0.3684, FiQA 0.3174 vs 0.3174.
B0 identity eta=beta=0 asserted exact both variants. A_L range 0.867-1.095.
Operationalizations labelled in script docstring: theta*=0, tau=tanh(-g_T)
dev-bootstrap per seed, literal lift cos(q,d+comps^T eta F)+beta(B_c-1),
blend cos+eta*z(mean F)+beta(B_c-1). Eta/beta/kappa dev-pinned per
variant+ablation (seed 11 grid), frozen, single test. Caveat: per-ablation
dev tuning means full-vs-ablation contrasts include config differences.

## Test nDCG@10 (A0: NFCorpus 0.3560, FiQA 0.3316)
| variant | NFCorpus | vs A0 CI95 | FiQA | vs A0 CI95 | Holm p (FiQA/NFC) |
|---|---|---|---|---|---|
| A6-literal | 0.3566 | +0.0006 [-0.0025,+0.0038] | 0.3515 | +0.0199 [+0.0025,+0.0371] | 0.102 / 1.0 |
| A6-blend | 0.3560 | -0.0000 [-0.0002,+0.0002] | 0.3391 | +0.0074 [-0.0038,+0.0182] | 0.570 / 1.0 |
Dev-pinned: literal NFC eta.1/beta0/k0, FiQA eta1/beta.1/k0; blend NFC
eta0/beta.1/k0 (dev tuning chose near-no-op), FiQA eta.01/beta.1/k1.

## Ablations (full - ablation, test)
Indistinguishable everywhere: literal FiQA vs A_j=1 +0.0020 [-0.0127,+0.0164],
vs tau=0 -0.0008 [-0.0151,+0.0133], vs shuffled A -0.0007 [-0.0043,+0.0028];
NFCorpus all |delta|<=0.0005 CIs include 0. Blend same pattern. Kappa dev=0
in 3/4 primaries; FiQA blend kappa1 vs kappa0 +0.0000 [-0.0004,+0.0005].
Ablations themselves beat A0 on FiQA literal (A_j=1 +0.0179, tau=0 +0.0207,
shuffled +0.0205): the generic sin(delta) residual lift helps FiQA, the
prime-L weights, TORX tau, and phase anchor add nothing measurable.

## Verdict
PRIMARY REFUTED per spec s7: A6-B0 CI includes 0 on NFCorpus both variants
(and FiQA blend); Holm-adjusted FiQA literal p=0.102 not significant.
MECHANISM REFUTED: A6 indistinguishable from A_j=1 and tau=0 ablations.
Notable measured positive: FiQA literal pull lift +0.0199 unadjusted CI
excludes 0 — a generic residual-pull rerank effect, not prime-L/TORX
syntony; any revival is a new pre-registration (e.g. FiQA-only pull-lift
tuning on fresh split), Igor gate. Mode-1 CRY A6b not run (separate arm).
