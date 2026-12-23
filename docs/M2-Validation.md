# ChemDraw M0–M2 qualification

## Frozen development baseline · 2026-12-23

- MacBook arm64 macOS 27.0.1, caa408e plus the existing uncommitted panel 1.1 (2), Python 3.14.6, RDKit 2026.09.3, ChemDraw 23.1.1.
- Mac mini macOS 27.0.1, 2895243, Python 3.12.13. Temporary loopback controller and SQLite only for tests.
- Windows checkout 68271e1, RDKit 2026.09.3, Gaussian 16W A.03. No update of the deployed worker or services. Same gaussian-v1 deck and contracts as the laptop.
- Reference from the 68271e1 Windows test report, manual examples/quantum/water.json conditions. SCF −76.4089539737 Eh, modes 1712.9230, 3727.7901, 3849.7982 cm⁻¹, ZPE 0.021165 Eh, G −76.405456 Eh. Refine separately ends at −76.4628933488 Eh (Def2TZVP).
- First qualification group is SP, Opt, Freq, Opt+Freq and refine. Compare printed values from independent reading of each section to half the last printed digit. For the same build and water conditions allow 1e-6 Eh and 0.01 cm⁻¹ across runs (larger than printing noise and the recorded 0.0001 cm⁻¹ restart difference). Compare distances after atom-order checks, within 1e-4 Å to accommodate six-decimal orientation printing. Other templates remain preview-only research evidence. No accuracy benchmark implied.

## Actual Windows results · 2026-12-23

The MacBook prepared requests and verified results. An isolated mini process used
the real authenticated loopback HTTP controller. Test clients relayed requests
over existing SSH sessions. The Windows v0.3 worker ran one job per fresh
temporary directory using its local files-mode adapter. No production submission,
new listener outside loopback, service change, login task or production passphrase.
This verifies the three hosts and their contracts, excluding the production HTTPS
route and the human authorization dialog. An initial test relay confused a progress
event with a request. Its isolated queue was discarded. Only the subsequently
completed runs are included below.

A second Windows run used separately hand-written water decks with a different
title, the same coordinates, charge 0, multiplicity 1, 2 cores, 1 GB, gas phase,
B3LYP/6-31G(d) and UltraFine. Directly read SCF and frequency lines matched
the queued runs at every printed digit. The automated input hashes live in
`molrelay/templates.py`. Only those five exact decks carry the water check label.

| Water task | Normal sections | Last SCF (Eh) | Modes (cm⁻¹) |
| --- | ---: | ---: | --- |
| SP | 1 | −76.4009349476 | Not requested |
| Opt | 1 | −76.4089539737 | Not requested |
| Freq at input geometry | 1 | −76.4009349476 | 1343.5735, 4531.4750, 4725.0320 |
| Opt + Freq | 2 | −76.4089539737 | 1712.9230, 3727.7901, 3849.7982 |
| refine | 3 | −76.4628889223 | Same low-level modes as Opt + Freq |

The low-level Opt + Freq section has ZPE 0.021165 Eh, H −76.384010 Eh and
G −76.405456 Eh at 298.15 K and 1 atm. The subsequent Def2TZVP SP has no G.
The historical refine result differs by 0.0000044265 Eh, outside the original
tolerance. The old report also lists a different low-level energy. Its exact input
and reason for the difference remain unconfirmed. Never mix those references.

## Drawing qualification

- Six self-authored structures in `examples/chemdraw/` and `tests/test_research.py`.
  Ethanol, S/R lactic acid, E/Z 2-butene and acetate passed graph, charge and
  conformer checks for both MOL versions, SMILES and restricted CDXML. The
  two mapped MOL examples retain map 20. These are generated fixtures.
- Mac ChemDraw 23.1.1 opened the self-authored S-lactic acid MOL. Edit → Copy As
  → SMILES pasted into the native test build, gave C3H6O3, charge 0, center 2S
  and a 12-atom Opt + Freq preview. Ordinary Copy yielded no accepted text.
  Copy As → CDXML Text of this drawing contained an AND enhanced stereo
  group. It was correctly refused. A general claim about every ChemDraw export
  or clipboard flavor is unsupported. Plain text paste and file URLs were also
  tested using a private AppKit pasteboard, separate from ChemDraw.
- Three additional real Windows jobs used 2 cores, 1 GB and HF/STO-3G as a
  low-cost pipeline check. Ethanol MOL Opt finished at −152.133066064 Eh.
  S-lactic acid MOL and R-lactic acid CDXML Opt + Freq each delivered 2 normal
  sections, 30 modes, zero imaginary modes and retained stereo on geometry
  review. These were independently embedded conformers. Their energies cannot
  be used to infer an enantiomer stability difference.
- The local checker compares atom order, distance matrices across links,
  modes, thermochemistry and input fingerprint. A covalent-radius contact
  screen and stereo reconstruction flag possible geometry changes. These
  heuristics cannot certify connectivity, protonation or unique symmetry maps.
- Open qualification items include the full six-sample ChemDraw save/copy matrix,
  actual Finder drag gestures, the production panel password and HTTPS path,
  and independent references for other methods, solvents, TD, TS and IRC.
  No M3 batch claim or general scientific benchmark.

## Reproduction

From a development environment run the project checks in AGENTS.md. macOS
can also run the isolated native input checks without accessing the general clipboard.

```sh
work=$(mktemp -d)
swiftc panel/DrawingInput.swift validation/PanelInputTests.swift -o "$work/inputs"
"$work/inputs"
python -m molrelay quantum templates
python -m molrelay quantum draft "$work/lactic" --drawing examples/chemdraw/lactic-S.mol
python -m molrelay quantum draft "$work/acetate" --drawing examples/chemdraw/acetate.cdxml --charge -1
```

On both macOS and Windows all 49 checkout tests passed. Windows used a temporary
copy of the source and tests with the existing worker virtual environment.
Mac WebKit checks at widths 390 and 1200 used local bridge fixtures for preview,
invalidation and separate refine sections. Production endpoints were excluded.
