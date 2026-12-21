# SciFact generic pull-lift confirmatory — REFUTED [MEASURED]
Prereg sha256 d929ed3a8b2d5529f457db4ca448c3e20aaf1158488d1fa9803a4d262329bb59 (hashed before run).
Igor approved Dec 21 2026 07:03 ET. Frozen literal top-50, eta=1.0 beta=0.1,
A_j=1 tau=0 kappa=0 theta=0, no SciFact tuning. Retained fp16 Gemma-2.
Gates: baseline cosine 0.850790 vs 0.8520 (diff -0.00121, within 0.002, 300 judged);
B0 identity exact PASS.
Primary: pull-lift nDCG@10 0.828650, delta -0.022140, bootstrap95
[-0.039481,-0.005820] seed 20261221, permutation p=0.00950 seed 20261222.
VERDICT REFUTED for SciFact transfer (CI excludes 0 in negative direction).
FiQA lift stays exploratory/generic, not a system claim.
Exploratory labelled: NFC config eta0.1/beta0 0.853567 delta +0.002777 CI
includes 0 p=0.317; blend eta0.01/beta0.1 0.837965 delta -0.012825 CI includes 0.
No prime-L/TORX/CUDA-Q/tower claim. Notebook twin needs retained embeddings +
elf6-a6-run/elf6-ab-run scripts/cache to rerun.
