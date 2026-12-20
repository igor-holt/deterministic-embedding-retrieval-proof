# Colab GPU + CUDA-Q + TORX orthogonality — feasibility & design (2026-12-20)

## Verdict
FEASIBLE as a probe, with honest limits. Colab free T4 (16GB) suffices for CUDA-Q nvidia target + EmbeddingGemma-2 (1.49GB bf16) SciFact. CUDA-Q does NOT optimize/accelerate the classical embedding kernel — it simulates quantum circuits on the same GPU. Its legitimate role here is an independent quantum-kernel/rerank axis, measured against a null. Retrieval score gains, if any, come from Gemma/hybrid/rerank (see OVERLAY-MAP), not CUDA-Q or thermo metrics.

## 1. Colab access route (verify, no spend)
- Muse has no Colab connector/API; route is Igor's Google account in live browser (existing session first, never fresh login/retry rejected credential) OR Igor opens notebook himself. Generic subagent cannot operate browser — parent must delegate browser task if Igor approves.
- Free: T4 when available, dynamic unpublished quota, ≤12h session, ~90min idle disconnect [web search Dec 20, third-party guides; Google publishes no fixed quota]. Paid L4/A100/H100/G4 need compute units — NO spend without Igor per-item go-ahead. Igor's Google AI Pro status/storage-full state may affect CU balance — unknown, verify in Colab resource panel before planning.
- Prior Colab work: Drive notebook https://colab.research.google.com/drive/1YlsdkyVpF8AM4pU5ZJNk8XAgxYf1q-1t ; gist fb0af1cb5ef26f0826921ddd27fb5512 (igor-holt, Gemini Embedding v2 determinism, attributed lmtlssss/speedrunpapi); exact model igor-holt/speedrunpapi proofs/exact-embeddings/ exact_embeddings.ipynb. Local: ~/workspace/gemini-embedding-v2-benchmark/

## 2. CUDA-Q on Colab vs Kaggle proven
- MEASURED Kaggle Dec 20: igorholt/cuda-q-gpu-probe v4, 2xT4, CUDA-Q 0.17.0, pip cuda-quantum-cu13, fresh subprocess after install, Bell 00:493/11:507/1000, nvidia target.
- Colab: same T4 class (CC 7.5 ≥7.0 required), Linux x86_64. Notebook auto-selects cuda-quantum-cu12 vs -cu13 by torch CUDA major — main risk is Colab CUDA/Python version drift vs wheel; fallback qpp-cpu target still validates circuits, labeled CPU not GPU. Statevector memory 2^n*16B: T4 16GB ⇒ ≤29 qubits practical; design uses 8.
- Kaggle remains better for long judged runs (30h/wk predictable, API-driven, already running); Colab value = interactive GPU + L4/A100 option + CUDA-Q juxtaposition, not batch throughput.

## 3. Juxtaposition design — independent axes, measurable, falsifiable
| Axis | Quantity | Falsification |
|---|---|---|
| A Retrieval | nDCG@10 judged-only SciFact/NFCorpus/FiQA, pytrec_eval + hand check, TREC retained | Gemma ≤ BM25/hybrid null ⇒ no gain claim |
| B Determinism | sha256 repeat-encode equality, max abs diff, cosine min | any hash mismatch ⇒ not deterministic on that stack |
| C Thermo (TORX) | sampled mean power W, wall s, J/doc & J/query (ESTIMATED, nvidia-smi sampling), eta vs Landauer kT ln2 per bit erased (DERIVED, label) | J/query not lower at equal nDCG ⇒ no thermo advantage |
| D Orthogonality | mean/p95 |off-diag cosine| of doc Gram, effective rank exp(H(singular spectrum)), isotropy | residual/rank uncorrelated with nDCG across arms ⇒ orthogonality is descriptive, not predictive |
| E CUDA-Q kernel | fidelity kernel K(q,d) 8-qubit angle encoding of PCA-8, alpha sweep rerank top-50 | alpha<1 never beats alpha=1 on train/dev ⇒ quantum kernel adds nothing at this scale (report null) |

Orthogonality claim discipline: axes are juxtaposed, not conflated. A model can win A and lose C; TORX score = Pareto frontier (nDCG, -J/query, determinism pass), no single scalar until Igor sets weights. Tune alpha/weights on train/dev only, test once.

## 4. Staged notebook
colab_cudaq_torx_probe.ipynb (16 cells, syntax-checked, sha256 in report) + build_notebook.py. Cells: GPU check → CUDA-Q install by CUDA major → Bell subprocess → Gemma-2 SciFact judged encode + power sampling → orth/effective-rank → qkernel stub → report template. NOT executed, NOT uploaded. Upload/open in Colab + any paid GPU = Igor go-ahead.

## Next gates
1. Igor: open notebook in Colab free T4 himself, or approve browser task on existing Google session.
2. If Bell/Gemma cells pass, extend to NFCorpus/FiQA + alpha sweep; compare vs Kaggle arms same protocol.
3. No publish/gist update without per-item go-ahead.

## 5. Orthogonal gradient symmetry — pre-registered hypothesis (Igor, Dec 20 10:49 AM ET)

Claim to test, stated falsifiably: **the CUDA-Q fidelity-kernel gradient and the TORX
orthogonality/thermo objective gradient, taken over a shared parameter vector, are
(near-)orthogonal to each other, and their cross-gradient coupling matrix is
(near-)symmetric.** "Orthogonally symmetric" is ambiguous in plain language, so both
readings are operationalized below and BOTH must pass; passing one is reported as such,
not as confirmation of the whole claim.

### Shared parameterization (required for comparability)
Gradients in different parameter spaces cannot be compared. Fix theta in R^8: additive
offsets to the PCA-8 angles, angle_i(x; theta) = PCA8_i(x) + theta_i, evaluated at
theta=0 (and a small grid theta in {-0.1,0,0.1}^8 subsampled, for robustness).
Same theta, same queries, same candidate sets for both objectives.

### Gradient objects
- **CUDA-Q side** g_Q(q) in R^8: gradient of L_Q(theta;q) = -log softmax over top-50
  dense candidates of fidelity kernel K_theta(q,d)=|<psi(q;theta)|psi(d;theta)>|^2
  (8-qubit ry angle encoding, exact statevector, no shots in primary analysis),
  target = judged relevant doc(s). Per-gate derivative by parameter-shift:
  dK/dtheta_j = [K(theta + (pi/2)e_j) - K(theta - (pi/2)e_j)]/2
  (exact for ry generators with eigenvalues +-1/2; where theta_j enters both query and
  doc encodings, shift each occurrence and sum — notebook implements doc-side shift with
  query fixed as primary, both-sides as sensitivity). Analytic check for product ry
  states: K = prod_i cos^2((a_i-b_i)/2); CUDA-Q statevector must match to 1e-6 before
  any gradient is trusted.
- **TORX side** g_T(q) in R^8: gradient of L_T(theta) = orth_residual(theta)
  + lambda_iso * isotropy_penalty(theta) + lambda_E * E_proxy(theta), where
  orth_residual = mean off-diagonal squared cosine of transformed doc Gram,
  isotropy_penalty = variance of per-dimension energy, and E_proxy = sum_i c_i*theta_i^2
  is a PRE-REGISTERED analytic energy proxy (c_i fixed before seeing results).
  Measured J/query is NOT differentiable and is reported alongside, never differentiated;
  claiming a gradient of measured power would be fabrication. Gradient by central
  finite differences (eps=1e-3) with analytic Gram term cross-checked.

### Metrics
1. **Orthogonality:** per-query cos_q = <g_Q,g_T>/(|g_Q||g_T|). Report full distribution
   (mean, median, median |cos|, mean cos^2, 90% CI by bootstrap over queries).
   Random-direction null in R^8: E[cos^2]=1/8=0.125, median |cos|~0.24 — thresholds
   below must BEAT random, not merely look small.
2. **Symmetry:** cross-gradient matrix M_ij = E_q[g_Q,i(q) * g_T,j(q)] (8x8).
   Asymmetry A = ||M - M^T||_F / ||M||_F. Also query/doc-swap symmetry: recompute M
   with query and doc roles exchanged; report ||M_qd - M_dq||_F/||M_qd||_F.
   Sign-flip check: cos distribution under theta -> -theta must match (KS statistic
   reported); a sign-asymmetric result indicates an artifact, not symmetry.
3. **Non-triviality floor:** median |g_Q| and |g_T| must exceed 1e-6 and the
   finite-difference noise floor; orthogonality of ~zero vectors is vacuous and
   counts as REFUTED (inconclusive-trivial), not confirmed.

### Nulls
- Permutation: shuffle g_T across queries 10,000x, recompute mean cos^2 and A;
  p = fraction of nulls at least as orthogonal/symmetric as observed.
- Random rotation: apply random orthogonal R to all g_T; same statistics.
- Label shuffle: permute relevance targets for L_Q; gradient structure should degrade.

### Pre-registered thresholds (fixed before execution)
Sample: >=200 judged SciFact train/dev queries (test set untouched until confirmatory
run), top-50 candidates, exact statevector.
CONFIRMED only if ALL hold: (i) mean cos^2 <= 0.0625 (half the random null) with
bootstrap 90% CI entirely below 0.125; (ii) permutation p < 0.01 for orthogonality;
(iii) asymmetry A <= 0.25 and query/doc-swap asymmetry <= 0.25, permutation p < 0.01;
(iv) norm floor passed; (v) sign-flip KS p > 0.05 (no detectable sign asymmetry).
REFUTED if any of: mean cos^2 CI includes/exceeds 0.125, permutation p >= 0.01,
A > 0.25, norm floor failed, or effect present on train but absent on held-out dev.
Anything between = inconclusive, reported as such; thresholds are not moved post hoc.

### Interpretation discipline
Even if confirmed, orthogonal gradients mean the two objectives can be optimized
independently without first-order interference — a useful engineering property.
It does NOT imply quantum advantage, retrieval gain, or thermodynamic advantage;
those remain axes A/C/E verdicts. If refuted, TORX and CUDA-Q objectives interfere
and joint optimization needs explicit weighting (Igor sets weights).

## 6. Fallback branch if §5 refuted — sine vs cosine end-derivative asymmetry (Igor, Dec 20 10:51 AM ET)

Pre-registered SECONDARY analysis. It explains a refutation; it cannot rescue
CONFIRMED, move §5 thresholds, or be reported as confirmation. Trigger: any §5
REFUTED mode. Test set stays untouched; same >=200 judged train/dev queries.

### 6.1 Exact decomposition (analytic, product-ry)
K(q,d) = prod_i cos^2(delta_i/2), delta_i = a_i-b_i (doc-side theta shift: delta_i -> delta_i-theta_i;
NOTE shared theta on BOTH query+doc cancels in delta — both-sides variant is a
known-degenerate sensitivity, not primary).
- log K = sum_i 2 log|cos(delta_i/2)|
- End derivative: dK/ddelta_j = -K * tan(delta_j/2)
  = -(1/2) sin(delta_j) * prod_{i!=j} cos^2(delta_i/2)   [sine term, multiplicatively gated]
- d2K/ddelta_j^2 = -(1/2) cos(delta_j) * prod_{i!=j} cos^2(delta_i/2)  [cosine curvature]
TORX Gram side: orth term ~ mean_{pairs} cos^2(delta) (angle-space surrogate for
Gram cosine-squared; primary L_T remains §5 finite-difference on Y=X+theta):
- d/ddelta cos^2(delta) = -cos(delta) sin(delta) = -(1/2) sin(2 delta)  [sine x cosine, additive over pairs]
Structural asymmetry, stated before data: g_Q sine terms are gated by the product
of all other dimensions' cos^2 (multiplicative coupling, tan singularity as
delta_j -> pi, suppressed when any other delta_i -> pi); g_T terms are additive
pairwise sin(2delta) with no cross-dimension gating and no singularity. Even with
identical delta distributions the gradient fields need not be orthogonal/symmetric.

### 6.2 Asymmetry sources to isolate (each with metric + null)
1. Phase offset: fit per-dimension delta distribution shift phi_j minimizing
   asymmetry A(theta+phi); metric A_reduction = 1-A_min/A_0. Null: phi from
   permuted dimensions. Phase-explained only if A_reduction > null 99th pct.
2. Amplitude: per-dimension gradient RMS ratio r_j = RMS(g_Q,j)/RMS(g_T,j);
   metric dispersion CV(r). Null: dimension-label permutation. Amplitude
   rescaling (pre-registered: divide each g_Q,j by r_j) recomputes A/cos^2 —
   descriptive only.
3. Higher harmonics: sweep theta_j over 64-point grid [-pi,pi], others fixed at 0,
   record g_Q,j(theta_j), g_T,j(theta_j); FFT power by harmonic k=1..8.
   cos^2=(1+cos delta)/2, so product K generates integer-combination frequencies;
   pairwise cos^2 generates only k<=2 in the swept coordinate (surrogate).
   Metrics: harmonic power fraction H>=3, H2/H1, sine-vs-cosine phase of k=1
   (atan2 of FFT coeffs). Null: phase-scrambled sweep (same power spectrum).
4. Tan-tail / gating: fraction of |g_Q| mass from |delta_j|>2pi/3 (tan tail) and
   from pairs with prod_{i!=j}cos^2 < 0.01 (gating suppression). Null: delta
   reshuffled across dimensions preserving marginals.
5. Sign/swap: §5 sign-flip KS and query/doc-swap asymmetry recomputed per
   dimension; localize which j drives A (leave-one-dimension-out A_j).

### 6.3 Decision tree from refutation mode
- Norm floor failed -> trivial-gradient branch: report which side vanished,
  delta distribution vs pi (gating suppression §6.2.4); NO asymmetry claim.
- Orthogonality failed, symmetry passed -> interference is structured:
  run 6.2.1 phase, then 6.2.2 amplitude; if neither beats null, harmonics 6.2.3.
- Symmetry failed, orthogonality passed -> coupling is directional:
  leave-one-dimension-out A_j + query/doc-swap per dimension; then phase fit.
- Both failed -> full 6.2.1-6.2.5 in order, Holm correction across the five
  source tests; report ranked contributions, not a single cause unless one
  survives correction and others do not.
- Sign-flip failed -> artifact hunt first: encoding sign convention, PCA sign
  flips, candidate-set asymmetry; asymmetry analysis halted until resolved.
- Train-only effect -> distribution shift in delta between splits (KS per
  dimension); no structural claim.

### 6.4 Reporting discipline
Secondary/descriptive unless a source test beats its null at Holm-corrected
p<0.01 AND replicates on held-out dev. A confirmed source (e.g. phase offset)
licenses a NEW pre-registered confirmatory run with corrected encoding — it
does not retroactively confirm §5. Sine/cosine language in reports must name
the exact term (end derivative -K tan(delta/2) vs Gram -(1/2)sin(2delta)),
never bare "sine vs cosine asymmetry" as if it were a measured quantity.

## Bug fix Dec 20, 2026 (cell 8 KeyError)
Root cause: qrels `query-id` ints vs queries `_id` str keys in `qmap[q]`. Fix in `build_notebook.py` (source) + rebuilt notebook: judged ids coerced `str(x)` at load (cell 7), `qmap={str(k):v ...}` and lookup `qmap[str(q)]` with explicit missing-id assert (cell 8). Doc embeddings + `judged.json` now saved immediately after doc encode, before query encode, so a query-side failure cannot lose the doc pass. Verified: notebook JSON parses, 19 cells, all non-magic code cells compile, int/str lookup simulation passes. Notebook sha256 `cae94c4f6515dc6199972a669c8c9ba61c46e10cd7e6ee48435baeaa8829a877`; build script sha256 `131245ddc9055bb7c75db95dde647cbaec63d1ca54e72b480952236c48d05ad4`. Ready for browser rerun (re-upload; free T4). Not published.
