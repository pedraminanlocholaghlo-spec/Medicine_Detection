# One-page summary — Persian (Farsi) support for Medicine Name Recognition

Date: 2026-11-28 · Test machine: Linux CPU, Python 3.12, paddlepaddle 3.3.1, paddleocr 3.7.0

## Chosen OCR design

**One recognizer for both scripts: `arabic_PP-OCRv5_mobile_rec`** (PaddleOCR official;
covers Arabic/Persian/Urdu/English), sharing the unchanged `PP-OCRv5_mobile_det`
detector. Evidence (all measured, see reports):
- Persian: `متروماكس` 0.99, `ترونيدازول` 0.79, پ چ ژ گ all read correctly, logical
  character order (no reversal fix needed).
- English: equal or better readings than `en_PP-OCRv3_mobile_rec` on real photos
  (`MetromaX 250` vs `Metromay250`); smoke top-1 unchanged, so the ≤3pp tolerance holds.
- Latency: ~1.7–1.9× the English model; avg 2462 ms / max 3301 ms on the test
  machine — under the 6000 ms budget. ⚠️ Re-run `scripts/benchmark.py` on the real
  dev machine; if >6 s, the documented fallback is the two-engine design.
- The two-engine design was evaluated and rejected for now: recognition is the cost
  driver; running two recognizers costs more than the single arabic pass and the
  arabic model already reads English as well as the English-only model.

## Before/after metrics (English and Persian reported separately)

Real-photo smoke evaluation (test1/test2, **full 192-label set**, thresholds untouched —
NOT the official tuning set, whose photos are missing from the repo):

| metric | before (en model) | after (arabic model + verified aliases) |
|---|---|---|
| top1 / top5 hit | 0.5 / 1.0 | **1.0 / 1.0** |
| accuracy_on_suggestions | 0.5 | **1.0** |
| test2 outcome | MELATONIN 66.7 (wrong) | **METRONIDAZOLE 100.0 (via alias متروماکس)** |
| avg / max ms | 1355.8 / 1732.2 | 2382.6 / 3250.2 |
| under 6 s | yes | yes |

SYNTHETIC Persian images (60, labeled SYNTHETIC — never counted as real accuracy):
- with verified-only aliases (3 rows): top1 0.067 (expected — almost no aliases yet).
- with proposed aliases (319 rows, simulating post-verification): **top1 0.983**, unknown 0.0.
- packaging-noise image → UNKNOWN with zero candidates (noise list works).

Official tuning/test split: **not run** — the 192 real photos are missing from the
repository; `splits.csv` untouched, `--force` never used. **Test split not run.**

## Tests and compatibility

`python -m pytest tests -q` → **82 passed** (44 original + 38 new). Original tests
untouched; public API backward compatible (additive fields only: region `script`,
top-level `detected_scripts`, candidate `matched_alias`); raw OCR text never modified;
suggestion-only behavior preserved; no medical advice added.

## Known limitations

1. Persian OCR accuracy depends on photo quality: small/curved foil print (test1.jpg)
   is human-readable but not machine-readable.
2. A single OCR region mixing both scripts keeps only the dominant script (real boxes
   usually separate lines per script).
3. Persian digits ۰-۹ are sometimes dropped by the model; drug-name matching is
   unaffected (digit-heavy tokens are excluded from queries).
4. Correctness of aliases depends on transliteration variants; machine-proposed rows
   await verification.
5. Latency on the real Windows dev machine must be re-measured with the heavier model.

## Aliases that still need manual verification

- `aliases.csv` currently holds only 3 verified rows: آموکسی سیلین→AMOXICILLIN
  (task-brief + visible on test1.jpg, not machine-readable — please confirm),
  مترونیدازول→METRONIDAZOLE and متروماکس→METRONIDAZOLE (both machine-verified on test2.jpg).
- **All 319 rows in `aliases_proposed.csv` (verified=no) need your confirmation** —
  one or more Persian spellings for each of the 192 labels, collision-checked.
  Move confirmed rows to `aliases.csv` (or mark them) after checking against real boxes.
- `dataset/persian_test/` awaits your real photos; `labels_fa.csv`/`negatives_fa.csv`
  are ready (header-only) for real Persian photo annotations.

## Key files

Code: `src/text_processing/normalizer.py`, `src/ocr/text_detector.py`,
`src/database/dataset_loader.py`, `src/matching/matcher.py`,
`src/matching/candidate_ranker.py`, `src/decision/confirmation.py`, `src/pipeline.py`, `config.py`.
Data: `dataset/annotations/aliases*.csv`, `dataset/synthetic_fa/`, `dataset/persian_test/`.
Tools: `scripts/compare_ocr.py`, `scripts/make_synthetic_fa.py`,
`scripts/evaluate_synthetic_fa.py`, `scripts/make_alias_files.py`,
`scripts/verify_persian_from_photos.py`.
Reports: `outputs/phase0_phase1_report.md`, `outputs/phase2_to_5_report.md`,
`outputs/eval_*.json`, `outputs/perf_*.json`, `outputs/persian_crops_verification.json`.
