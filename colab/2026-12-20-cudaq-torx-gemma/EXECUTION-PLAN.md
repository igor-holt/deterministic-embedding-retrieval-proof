# Execution + analysis plan — sine/cosine orthogonal symmetry × CUDA-Q × TORX
# Deterministic embedding, predictable retrieval (2026-12-20)

Sources: FEASIBILITY-AND-DESIGN.md §5–§6 (pre-registration), Colab probe results
Dec 20 (Bell 00:473/11:527; Gemma SciFact 0.8530 Colab / 0.8520 Kaggle pinned;
TORX orth residual 0.7158, effective rank 167.9, hash-repeat True, ~4.45 J/doc est;
sine/cosine identity max diff 2.78e-17), confirmatory/PINNED-PROTOCOL.md +
gradient_confirmatory.py (pinned inputs, built Dec 20).

## 1. Hypothesis — plain terms
Two different "forces" act on the same 8 knobs (theta, offsets to PCA-8 angles):
the quantum-kernel force (CUDA-Q fidelity kernel pulling relevant docs up) and
the thermal/orthogonality force (TORX: spread embeddings apart, keep energy low).
Claim: these forces push at right angles to each other (orthogonal — neither
helps nor fights the other), and their interaction pattern is symmetric.
If true: we can tune retrieval quality and thermal/orthogonality independently,
with predictable, reproducible (deterministic) outcomes. If false: they
interfere, and joint tuning needs explicit trade-off weights.

Antiderivative framing (why sine/cosine): the kernel is built from cos^2(delta/2);
its derivative (rate of change) is a sine term gated by all other dimensions,
-K*tan(delta_j/2) = -(1/2)sin(delta_j)*prod_{i!=j}cos^2(delta_i/2), while the
TORX Gram derivative is -(1/2)sin(2delta), additive, ungated. Integrating back
(antiderivative) recovers cos^2 structure on both sides — the question is
whether the derivative fields, not just the potentials, are orthogonal/symmetric.

## 2. Hypothesis — math terms
theta in R^8, doc-side offset only (both-sides cancels in delta — degenerate).
K(q,d;theta) = prod_i cos^2((a_i - (b_i+theta_i))/2), a=PCA8(q), b=PCA8(d).
L_Q = -log softmax(K/tau)[target], tau=0.05 pinned.
g_Q = grad L_Q (analytic dK/dtheta_j = K*tan(delta_j/2); parameter-shift check).
L_T(theta;q) = mean off-diag cos^2 of row-normalized (PCA8(candidates)+theta)
  + lambda_iso*Var_i(mean_d x_di^2) + lambda_E*sum_i c_i theta_i^2,
  lambda_iso=1.0, lambda_E=0.01, c_i=1/(i+1) pinned. g_T by central FD eps=1e-3.
Measured J/query is reported alongside, NEVER differentiated (not differentiable;
claiming its gradient would be fabrication).

## 3. Pre-registered thresholds (fixed Dec 20 10:49 AM ET, do not move)
Sample >=200 judged queries, top-50 candidates, exact statevector.
CONFIRMED only if ALL: mean cos^2(g_Q,g_T) <= 0.0625 (half random null 0.125)
with bootstrap 90% CI entirely < 0.125; permutation p<0.01 (10,000 shuffles);
asymmetry A=||M-M^T||_F/||M||_F <= 0.25 and query/doc-swap <= 0.25, perm p<0.01;
norm floor median |g| > 1e-6 both sides; sign-flip KS p>0.05.
REFUTED if: CI reaches 0.125, p>=0.01, A>0.25, norm floor failed, or train-only
effect absent held-out. Between = INCONCLUSIVE, reported as such.
Even CONFIRMED = independent optimizability only. NOT quantum advantage, NOT
retrieval gain, NOT thermo advantage — separate axes.

## 4. Missing inputs — status
Originally missing, now pinned in confirmatory/PINNED-PROTOCOL.md (verify before run):
- PCA population: ALL corpus doc embeddings per dataset; sign: largest-|loading|
  entry positive; angles = raw PCA-8 scores; sensitivity pi*tanh(x/(2sigma_i)).
- theta0 = 0 primary; sign-flip at uniform +/-0.1 (theta0=0 flip degenerate).
- Candidate set: top-50 dense cosine Gemma, identical-id excluded; query used
  only if >=1 judged relevant in top-50; target highest-graded relevant.
- TORX weights: lambda_iso=1.0, lambda_E=0.01, c_i=1/(i+1); sensitivities
  lambda_iso {0.1,10}, lambda_E {0,0.1}. Candidate-set Gram (per-query g_T;
  corpus Gram would make permutation null degenerate).
- Quantum loss/tau: -log softmax(K/tau), tau=0.05; sensitivity {0.02,0.1,0.2,1.0}.
- Datasets: SciFact primary (300 judged; reuse contamination disclosed — already
  used exploratorily), NFCorpus held-out replication (323, untouched).
REMAINING GAPS: (a) ChatGPT formalism review of pinned choices (esp. query/doc-swap
construction, tau, candidate-Gram deviation from §5 corpus Gram); (b) opencode
NVIDIA/CUDA-Q environment check for confirmatory run route; (c) Igor sign-off on
pinned protocol before confirmatory execution counts as confirmatory.

## 5. Phase steps
0. Freeze spec: PINNED-PROTOCOL.md hashed; thresholds §3 locked; no post-hoc moves.
1. Analytic vs CUDA-Q: 20 sampled (q,d) pairs, real cuda-quantum statevector
   fidelity (8-qubit ry, compute-uncompute) must match analytic K to 1e-6.
   Fail = stop, no gradient trusted. Also parameter-shift vs analytic <1e-6 rel.
2. Gradient computation: g_Q, g_T per query (SciFact, then NFCorpus replication).
3. Orthogonality: cos distribution vs random null E[cos^2]=0.125; bootstrap CI.
4. Symmetry: M matrix, A, query/doc-swap, sign-flip KS, norm floor.
5. Nulls: 10,000 permutation shuffles, random rotation, label shuffle.
6. Verdict vs §3. If REFUTED -> §6 sine/cosine fallback (phase/amplitude/
   harmonics/tan-tail/sign-swap, Holm-corrected; descriptive, cannot rescue).
7. Held-out retrieval: alpha-sweep quantum-kernel rerank top-50 (alpha<1 vs 1)
   on dev; nDCG@10 delta judged-only, pytrec+hand. Tune on dev, test once.
8. Energy: J/query + J/doc sampled power (ESTIMATED label), Pareto frontier
   (nDCG, -J/query, determinism pass) — no scalar TORX score until Igor weights.
9. Determinism: hash-repeat encode equality, max abs diff, per arm.

## 6. Analysis tables / plots
- Table: per-dataset mean/median cos, mean cos^2, 90% CI, perm p, A, swap A,
  KS p, median norms, verdict per gate.
- Plot: cos_q histogram vs random-null density; M heatmap + M-M^T heatmap;
  permutation null distribution with observed marker; sensitivity tornado
  (tau, lambda_iso, lambda_E, angle scaling); alpha vs nDCG curve; Pareto scatter.
- Fallback (if triggered): FFT harmonic power g_Q vs g_T, tan-tail mass fraction.

## 7. Falsification
Any §3 REFUTED mode falsifies as stated. Trivial gradients = refuted-inconclusive,
not confirmed. Train-only = distribution shift, no structural claim. A confirmed
§6 source licenses a NEW pre-registered run, never retroactive confirmation.

## 8. Golden-ratio third backup
Igor's recursive prime-derivation pattern (L-theorem / porous axiom, GitHub) —
not textbook phi. Status: not yet formalized/verified from GitHub source.
Gate: extract exact recurrence from repo, state as angle-offset schedule
theta_i = f(i) candidate, pre-register before any test; third in queue behind
§5 confirmatory and §6 fallback. No claim until formalized.

## 9. Compute routes
- Kaggle (primary confirmatory): API-driven, T4, CUDA-Q 0.17 proven, predictable
  quota; gradient math is CPU-light once embeddings exist.
- Colab (interactive): free T4 proven Dec 20; session/idle limits; browser-driven.
- Xenon hub: unreachable Dec 20; NVIDIA API via opencode = model catalog only
  (Nemotron embed present), not CUDA-Q execution. Ising NIM Hopper/Blackwell only.
- Local VM: no GPU; fine for analytic gradient/permutation stages on saved embeddings.

## 10. Timeline / effort (estimates, labeled)
- Formalism review (ChatGPT) + Igor protocol sign-off: ~1 day elapsed.
- Confirmatory run SciFact+NFCorpus: hours compute, ~0.5 day analysis.
- Fallback §6 if refuted: ~1 day. Alpha-sweep + energy: ~0.5 day.
- Report + plots + Crosswalk/HF/GitHub update: ~0.5 day. Total ~3 days elapsed.

## 11. Deliverables
Verdict report (CONFIRMED/REFUTED/INCONCLUSIVE per gate), tables/plots §6,
gradient arrays + hashes, reproduction script (gradient_confirmatory.py),
updated publish package version, Crosswalk summary. No publish/submit beyond
already-authorized results package without Igor per-item go-ahead.

## 12. Wolfram symbolic-verification gate (added Dec 20, 2026, Igor directive)
ChatGPT to utilize the Wolfram plugin (OpenAI/ChatGPT) — Crosswalk task
#yqyvoz, post #pt489u (reply to #j2rdva); companion formalism task #t0sogm.
Gate items, Wolfram-verified with exact expressions + Wolfram inputs shown:
(a) antiderivatives/integrals of gated sine -K tan(delta/2) (single-coordinate
K=cos^2(delta/2) and general product K separately) and -1/2 sin(2 delta);
singularities/domain/principal value stated.
(b) orthogonality integrals over delta in [-pi,pi]: inner product, norms,
normalized cosine; what does/does not lift to 8-coordinate product kernel.
(c) prime-meeting point: formalize candidate precise statements of Igor's
"just like a prime number when they meet"; test each symbolically; no prime
claim without a precise statement.
(d) golden-ratio prime recurrence (§8): extract exact recurrence or state
missing input; verify first terms in Wolfram only if located.
(e) assumptions + falsification conditions per result; verdict
verified/false/undefined-pending-input.
Confirmatory numeric run (§5) does not count as confirmatory until this gate
and §4 gates (formalism review, route check, Igor pinned-protocol sign-off)
are cleared. Thresholds §3 unchanged.
