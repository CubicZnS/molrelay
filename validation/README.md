# Gaussian 09 and 16 regression corpus

The pinned [cclib-data tree](https://github.com/cclib/cclib-data/tree/fe0f0f7fa4a36e3693a6ec36c5ce6250627bd7cf/Gaussian) supplies public program outputs. Selection includes every .log or .out under Gaussian09 and Gaussian16 below 1,600,000 bytes at that revision. The 47 Gaussian 09 and 27 Gaussian 16 files were checked against the Git blob IDs without newline conversion. The repository stores [SHA-256 digests](sources.json) and the [comparison matrix](comparison.csv), excluding upstream logs.

## Reproduction

From the repository root, use a separate environment with Python 3.14, cclib 1.8.1, NumPy 2.5.5, SciPy 1.18.1 and the core MolRelay requirements. Run `python -m validation.check /path/to/local-cache`. The script fetches missing files from the pinned revision, verifies content and fails on a changed comparison. The online corpus is separate from the offline CI suite. The source project contains regression cases, including partial and deliberately difficult outputs. This is not a random reliability estimate.

| Field | Agreement | Criterion |
| --- | --- | --- |
| Last printed SCF energy | 64 / 66 | 1e-6 Hartree after converting cclib eV |
| Last printed geometry | 70 / 70 | 1e-5 Å per Cartesian component, same order and frame |
| Frequency array | 15 / 15 | 0.001 cm⁻¹ |
| IR array | 14 / 15 | 0.001 km/mol |
| Mulliken charges | 66 / 68 | 1e-5 elementary charges |

MolRelay classified 65 files as normal, 6 for review, 2 incomplete and 1 error termination. These are parser labels. The [cclib field definitions](https://cclib.github.io/data_notes.html) provide an independent comparison for available fields, not ground truth. Four reference reads had no usable result. Empty cells are excluded, never counted as passes. Each comparison uses the last available value or array across sections. Examine the sections individually for scientific use.

The differences are confined to 09_OPT_oniom.log and 09_oniom_IR_intensity.log. Both are flagged for review because layer-specific observables cannot be used as a single combined result. Fragment guess charges are taken from the whole-system block before fragment-only calculations. Regression tests separately check the fragment boundary. No Gaussian executable ran in this validation.
