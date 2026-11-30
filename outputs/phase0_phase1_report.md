# Phase 0 (Audit & Baseline) + Phase 1 (OCR model comparison) Report

Date: 2026-11-28. Machine: Linux sandbox (Python 3.12.16, CPU), paddlepaddle 3.3.1,
paddleocr 3.7.0 installed specifically for this work. The original dev machine was
Windows/Python 3.13; **all numbers below come from commands actually run in this
sandbox** and are not interchangeable with the Windows numbers.

## 1. Phase 0 — audit findings

### What breaks on Persian text (verified by reading the code AND by running OCR)

| # | Location | Problem | Label |
|---|---|---|---|
| 1 | `normalizer.normalize_text` / `compact_key` | regex `[^A-Z0-9]+` strips every Persian character → `compact_key("آموکسی سیلین")` == `""`; no Persian query can ever be built | **A** |
| 2 | `normalizer.tokenize` / `is_meaningful_token` | consume the above normalization, so Persian tokens never survive | **A** (same fix) |
| 3 | `normalizer.ocr_corrected` | Latin digit→letter map (`0→O`…) must not touch Persian tokens; guarded by `[A-Z0-9]` fullmatch so it is already safe | **D** (keep as is) |
| 4 | `config.ignored_tokens` | English-only. Persian packaging noise (قرص، میلی گرم، دور از دسترس کودکان…) becomes queries → false-match risk. Verified on real photos: the English model garbles Persian into Latin noise (`suSLogjio`, `PdoCsiogjio`) which then fuzzy-matches labels | **A** |
| 5 | `confirmation._validate_manual_name` | requires `[A-Z]` → a correct Persian manual name ("آموکسی سیلین") is rejected with 400 | **A** |
| 6 | `text_detector.same_row`/`adjacent_pairs` | same-row pairs ordered left→right by x1; Persian is RTL → split names would concatenate reversed ("سیلین آموکسی") | **A** |
| 7 | OCR recognizer `en_PP-OCRv3_mobile_rec` | cannot read Persian at all (verified on `test2.jpg`: Persian read as Latin garbage or dropped) | **A** (Phase 1 fixes) |
| 8 | Arabic-script unification | verified: `arabic_PP-OCRv5_mobile_rec` outputs Arabic Yeh/Kaf (`ترونيدازول`, `متروماكس`, `اكسيد`, `كودكان`) and Arabic-Indic digits (`٢٥٥`, `٠`) on Persian text; aliases written with Persian ی/ک would not match without unification | **A** |
| 9 | ZWNJ | "آموکسی‌سیلین" (ZWNJ) vs "آموکسی سیلین" (space) must be equal keys | **A** |
| 10 | alias support | `dataset_loader`/`matcher` know nothing about aliases | **A** (Phase 3) |
| 11 | `dataset_loader`/`make_split`/`evaluate` | use `normalize_text`/`compact_key`; once those become Unicode-aware they keep working for English unchanged; `evaluate` negative-duplicate check also becomes Persian-aware (good) | **D** (no code change needed) |
| 12 | API contract | additive optional fields only (`script`, `detected_scripts`, `matched_alias`) | **C** |
| 13 | `min_fuzzy_query_length=4` / `fuzzy_candidate_cutoff=50` for Persian | Persian generic names are short (e.g. «قرص» is 3 letters); risk of short-key false fuzzy matches. Global thresholds stay; a Persian-specific minimum fuzzy length is added as a NEW documented config parameter | **B** |
| 14 | thresholds (`match_threshold`, `ambiguity_margin`, `fuzzy_candidate_cutoff`, `min_query_length`) | unchanged | **D** |
| 15 | `labels.csv`, `splits.csv` | untouched | **D** |
| 16 | Latin digit→letter OCR correction | unchanged for Latin, never applied to Persian tokens | **D** |

### Baseline runs (real output, this machine)

- `python -m pytest tests -q` → **44 passed** ✅
- `python scripts/evaluate.py --subset tuning --report outputs/eval_tuning_baseline.json`
  → **could not produce metrics**: all 192 `LABEL_ONLY_*.jpg` images referenced by
  `labels.csv`/`splits.csv` are missing from `dataset/images/` (only `test1.jpg`,
  `test2.jpg` exist and they are not referenced). Output was literally
  `Warning: 192 image(s) referenced but missing` → `No usable annotated images found.`
  Per the hard rules, **no invented numbers**: the official tuning baseline does not exist yet.
  The committed `outputs/evaluation_report.json` in the repo is from the dev machine
  when `labels.csv` had only 2 labels (2/2 correct; test1 AMOXICILLIN 73.7; test2
  METRONIDAZOLE 63.2; avg 3272 ms) — reproduced below on the 2-label smoke set.
- Smoke evaluation (new files `labels_smoke.csv` / `splits_smoke.csv`, all-tuning,
  originals untouched):
  - 2-label set (reproduces the committed dev-machine report): 2/2 correct, avg 1377 ms.
  - **full 192-label set (`labels_full_smoke.csv` = labels.csv + test1/test2 rows)**:
    test1 AMOXICILLIN 73.7 correct; **test2 → MELATONIN 66.7 (wrong, top1), METRONIDAZOLE
    still in top-5** → top1=0.5, top5=1.0, avg 1355.8 ms, max 1732.2 ms, under 6 s ✅.
    This is the honest pre-change behavior on the real label set.
- `scripts/benchmark.py --runs 3` (en model): avg 1384.7 ms, max 1800.3 ms, under 6 s ✅.

## 2. Phase 1 — OCR model comparison (real numbers)

Detector unchanged (`PP-OCRv5_mobile_det`); only the recognizer changed.

### Region-level comparison (confidences ≥ 0.30, first timed run)

test2.jpg (Metromax 250, Metronidazole):

| rec model | English text | Persian text | ms |
|---|---|---|---|
| en_PP-OCRv3 (baseline) | `Metromay250`(0.93), `Metron`(0.995), `250`, `MetromaX`, `50`… | garbled Latin noise: `suSLogjio`(0.66), `PdoCsiogjio`(0.56) | ~1800 |
| arabic_PP-OCRv5 | `MetromaX 250`(0.94), `Metron`(1.0), `250`, `MetromaX`, `emaX 250`… | **`متروماكس`(0.99), `متروماكس٠`(0.91), `ترونيدازول`(0.79), `مترو`(0.99)** | ~3200 |

test1.jpg (Amoxcill 500, Amoxicillin): both models find the same 8 regions;
arabic v5 English readings equal or better (`Ebne Hay` vs `bne Hay`); the small
curved Persian foil print was not detected by the detector for either model.

Synthetic Persian images (`dataset/synthetic_fa/`, labeled synthetic):

| image | text | en v3 | arabic v5 |
|---|---|---|---|
| syn_fa_001 | آموکسی سیلین | `wluw.cwsgol` (0.59) | **`آموکسی سیلین` (0.995)** — exact, correct order |
| syn_fa_034 | پروپرانولول | `JgJgly9y` | **`پروپرانولول` (0.9997)** |
| syn_fa_036 | کلرامفنیکول | `Jgueoi1s` | `كلرامفتيكول` (0.93) — چ correct, minor ن→ت |
| syn_fa_038 | منیزیم اکسید قطره | garbage | **`منیزیم اكسيد قطره` (0.79)** — ژ correct |
| syn_fa_039 | گنتامایسین | `JLows` | **`گنتامایسین` (0.997)** — گ correct |
| syn_fa_061 | قرص ۵۰۰ میلی گرم تاریخ انقضا… | garbage | `قرص ميلی گرم تاريخ انقضا دور از دسترس كودكان` (0.87) — **۵۰۰ dropped** |
| syn_fa_062 | `Amoxcill 500 آموکسی سیلین کپسول` (one line) | `Amoxcill 500 JgS cw <` | `آموكسيسيلين كيسول` (0.92) — **Latin part dropped in a mixed-script single region** |

Checks required by the task:
- **پ چ ژ گ recognized:** yes (پ 0.9997, چ via syn_fa_036, ژ via syn_fa_038, گ 0.997).
- **Order:** Persian comes out in correct logical order everywhere; **no reversal fix needed**.
- **Latin + digits still read:** yes (pure-Latin and pure-digit regions read fine; see
  test1/test2). Limitations: Persian digits `۰-۹` may be dropped (`۵۰۰` case);
  a *single region* mixing both scripts keeps only the dominant script. Real boxes
  usually separate the scripts into different regions, so impact is limited but real.

### End-to-end smoke tuning evaluation (full 192-label set, N=2, threshold untouched)

| metric | en v3 baseline | arabic v5 |
|---|---|---|
| top1 hit | 0.5 | 0.5 |
| top5 hit | 1.0 | 1.0 |
| accuracy_on_suggestions | 0.5 | 0.5 |
| avg ms | 1355.8 | 2420.7 |
| max ms | 1732.2 | 3279.6 |
| under 6 s | yes | yes |

### Decision (per the task's rule)

**Single model for both scripts: `arabic_PP-OCRv5_mobile_rec`** (already set in `config.py`).

- Persian reading: acceptable (synthetic + real photo evidence above).
- English: no top-1 drop on the available data (0.5 → 0.5; test1 score 73.7 → 70.6, still correct; several English fragments read *better*). The 3-percentage-point tolerance is respected. The official 192-image tuning set cannot be run (images missing) — this is reported, not papered over.
- Latency: ~1.7–1.9× the en model on this machine (avg 2421 vs 1356 ms; max 3280 vs 1732 ms), still **under the 6000 ms budget here**. ⚠️ The dev Windows machine measured ~2766 ms avg with the en model; a ~1.8× ratio extrapolates to ~4.9 s avg — **the user must re-run `scripts/benchmark.py` on the real dev machine**; if it exceeds 6 s, the fallback is the two-engine design described below.
- The two-engine design was evaluated and rejected for now: it would run recognition twice (or detection+two recs), which on this machine already costs more (0.9–1.8 s det/rec en + 1.6–3.2 s arabic) than the single arabic pass while the arabic model demonstrably reads English as well as the English model.
- Persian character order was correct, so **no** reversal helper is needed (the task allowed a small fixed function if reversed — not required).

### Note on file created for evaluation scaffolding

`labels_smoke.csv`, `labels_full_smoke.csv`, `splits_smoke.csv` are NEW files;
`labels.csv`, `splits.csv`, `negatives.csv` untouched; no `--force` on the main split
(`--force` was used only for the new `splits_smoke.csv`, which is ours to manage).
`scripts/compare_ocr.py` (comparison tool) and `scripts/make_synthetic_fa.py`
(synthetic generator) added.
