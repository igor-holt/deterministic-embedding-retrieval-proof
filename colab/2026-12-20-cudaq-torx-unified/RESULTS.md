# Unified Colab CUDA-Q + TORX run — Dec 20, 2026

Executed Dec 20, 2026 21:57–22:05 ET on Google Colab (T4), per Igor's direction
("go ahead and get it done", 21:56 ET) and standing rule: all Colab runs posted
to GitHub (notebook + outputs/results + hashes, protocol disclosure).
Colab notebook: https://colab.research.google.com/drive/1GKHHVCHN0tc5v1D6WRgFp-AVi5bTsXh8
(not shared publicly; this repo copy is the public record).

## Results [MEASURED]
- SciFact judged-only nDCG@10: **0.8531** (0.8531351129077205, 300 judged queries)
- CUDA-Q 0.17.0 Bell state: 00:505 / 11:495 (1000 shots)
- CUDA-Q fidelity vs analytic kernel: max_abs_diff 0.0039 — OK
- TORX gradient orthogonality: mean cos^2 = 0.15855, CI90 [0.14193, 0.17535],
  asymmetry A = 1.02616 — **REFUTED** (bar cos^2 <= 0.0625, random null 0.125;
  replicates Kaggle confirmatory 0.1585 / A 1.026)

## Protocol disclosure
Single unified notebook: EmbeddingGemma-2 SciFact judged-only retrieval,
CUDA-Q Bell + fidelity check, TORX gradient test (PCA-8, pinned confirmatory
protocol). Negative result reported as measured; no retrieval-lift claim.

## Hashes (sha256)
- colab_cudaq_torx_unified.ipynb: f371c7dd1a5ea56cee706f5a3df6f86877ea69704b0051afd69d0649b9906184
- run summary: 41cdaee7ae6a1a3aa1e0f6f0c35b7e6fcb0b7b9ecfbfb4f8e2b53d26b4c56a6a
