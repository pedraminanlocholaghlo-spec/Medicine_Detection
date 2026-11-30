# Phase 2–5 Report (Persian support implementation)

Date: 2026-11-28. All numbers below come from commands actually run on the
Linux test machine (Python 3.12, paddlepaddle 3.3.1, paddleocr 3.7.0, CPU).

## 1. What changed (file list, short diff summary)

Modified (focused changes only):
- `src/text_processing/normalizer.py` — Unicode-aware `normalize_text`/`compact_key`
  (Persian letters kept, Arabic Yeh/Kaf/Teh-marbuta/hamza unified to Persian forms,
  ZWNJ→space, tatweel/ZWJ/harakat removed, Persian+Arabic-Indic digits→ASCII).
  English output for ASCII input is byte-identical (proven by unchanged tests).
  Added `contains_rtl()` and `detect_script()`.
- `src/ocr/text_detector.py` — `TextRegion.script` tag (auto-filled) + additive
  `script` field in `to_dict()`; `adjacent_pairs` orders same-row pairs
  right-to-left when either region contains Arabic script, left-to-right otherwise.
- `src/ocr/text_extractor.py` — unchanged (regions now get script automatically
  via the dataclass).
- `src/database/dataset_loader.py` — optional `aliases.csv` loading
  (`alias,medicine_label`), canonical-label validation (unknown label →
  `DatasetError` with line number), duplicate-alias-to-different-label check,
  `Dataset.aliases`; `len(dataset)` still counts canonical labels only.
- `src/matching/matcher.py` — noise token union (English + Persian config sets),
  Persian-specific fuzzy floor (`min_fuzzy_query_length_fa`) chosen per query
  script, alias keys searched exactly like label keys, hits mapped back to the
  canonical label, `Match.matched_alias` added.
- `src/matching/candidate_ranker.py` — carries `matched_alias`; `to_dict()`
  includes it additively (null when the hit did not use an alias).
- `src/decision/confirmation.py` — `_validate_manual_name` accepts Persian
  letters (or English); still rejects empty/short/long/digit-only names;
  `dataset_updated` stays false.
- `src/pipeline.py` — loads aliases, passes them to the Matcher, adds additive
  top-level `detected_scripts`.
- `config.py` — `aliases_path`, `persian_ignored_tokens` (normalized Persian
  noise words), `min_fuzzy_query_length_fa=6` (documented); `ocr_rec_model`
  switched to `arabic_PP-OCRv5_mobile_rec` (Phase 1 decision). No thresholds changed.
- `README.md` — Persian support documented end-to-end, "only English" claims removed.

Added:
- `tests/test_normalizer_fa.py` (12), `tests/test_aliases.py` (10),
  `tests/test_rtl_geometry.py` (7), `tests/test_confirmation_fa.py` (9).
- `scripts/compare_ocr.py`, `scripts/make_synthetic_fa.py`,
  `scripts/evaluate_synthetic_fa.py`, `scripts/make_alias_files.py`,
  `scripts/verify_persian_from_photos.py`.
- `dataset/annotations/aliases.csv` (3 verified rows),
  `dataset/annotations/aliases_proposed.csv` (319 rows, verified=no, all 192
  labels covered, collision-checked),
  `dataset/annotations/labels_fa.csv` / `negatives_fa.csv` (header-only, await
  real photos), `dataset/persian_test/README.md` (placeholder for user photos),
  `dataset/synthetic_fa/` (62 synthetic images + manifest).

NOT changed (hard rules respected): `labels.csv`, `splits.csv` (never touched,
no `--force` used on them), `match_threshold`, `ambiguity_margin`,
`fuzzy_candidate_cutoff`, `min_query_length`, `min_fuzzy_query_length`,
existing tests (all 44 still pass), public API contract (additive fields only),
raw OCR text (never modified), suggestion-only behavior.

## 2. Commands run and real outputs

- `python -m pytest tests -q` → **82 passed** (44 old + 38 new).
- Smoke tuning eval, full 192-label set, threshold untouched
  (`evaluate.py --labels labels_full_smoke.csv --splits splits_smoke.csv --subset tuning`):
  - before (en model, no aliases): test1 AMOXICILLIN 73.7 correct; test2
    **MELATONIN 66.7 incorrect**; top1 0.5, top5 1.0; avg 1355.8 ms.
  - final (arabic model + verified aliases): test1 AMOXICILLIN 70.6 correct;
    test2 **METRONIDAZOLE 100.0 correct via alias متروماکس**; top1 1.0;
    avg 2382.6 ms, max 3250.2 ms, under 6 s.
- `benchmark.py --runs 3` (final config): avg **2462.2 ms**, median 2468.2,
  max **3301.2 ms**, `under_6_seconds: true`. (Baseline en model on the same
  machine: avg 1384.7 ms / max 1800.3 ms.)
- Synthetic (SYNTHETIC label, never mixed with real accuracy), 60 images:
  - verified-only aliases: top1 0.067, unknown 0.85, avg 404.3 ms.
  - proposed aliases (simulation after user verification): **top1 0.983**,
    unknown 0.0, avg 389.5 ms. The single miss is a dataset-design ambiguity:
    استامینوفن maps to ACETAMINOPHEN while the manifest said PARACETAMOL —
    both labels exist for the same molecule in labels.csv.
  - noise probe (pure packaging phrases) → UNKNOWN with zero candidates.
- Persian false-positive analysis (real alias keys, `fuzz.ratio`, cutoff 50):
  قرص/قطره/کرم/شربت → no hits; کپسول → کاپتوپریل 57.1 (blocked by
  `min_fuzzy_query_length_fa=6` and by the noise list); پماد → ترامادول 50.0
  (blocked likewise).
- `main.py dataset/images/test2.jpg` end-to-end: SUGGESTED METRONIDAZOLE 100.0,
  matched_text متروماکس, `matched_alias: متروماکس`, `detected_scripts:
  [latin, other, persian]`, 3152 ms.

## 3. Open questions / things not verifiable here

1. The official tuning/test evaluation cannot run: the 192 `LABEL_ONLY_*.jpg`
   photos are missing from the repo. **Test split not run** (and tuning could
   not be run either — reported, not guessed).
2. Latency on the real Windows dev machine must be re-measured with the arabic
   model (`scripts/benchmark.py`). Extrapolating the ~1.7–1.9× ratio from the
   en-model baseline (2766 ms) suggests ~4.7–5.3 s average — under 6 s but with
   a thinner margin; the two-engine fallback is documented if it exceeds.
3. `aliases_proposed.csv` rows are machine-proposed transliterations
   (verified=no). They may contain errors; they must be checked against real
   photos or user confirmation.
4. Real-photo verification status: مترونیدازول and متروماکس were machine-verified
   on `test2.jpg` (arabic v5 read مترونتدازول 0.833 / متروماكس 0.941).
   آموکسی سیلین is visible on `test1.jpg` and required by the task brief, but
   the foil print is too curved/small for the OCR to read — it is included in
   `aliases.csv` on the strength of the task brief, flagged for your confirmation.
5. Persian digits ۰-۹ are sometimes dropped by the arabic v5 model (e.g. ۵۰۰ on
   a synthetic image). Names are unaffected (digit-heavy tokens are excluded
   from queries anyway).

## 4. A/B/C/D labels for the non-trivial changes

| Change | Label |
|---|---|
| Unicode-aware normalizer + Persian unification + ZWNJ/digits (Phase 2) | **A** |
| Persian noise-token set in config (Phase 2) | **A** |
| OCR recognizer switch to `arabic_PP-OCRv5_mobile_rec`, single model (Phase 1) | **A** (decision documented) |
| Alias file + loader validation + canonical mapping (Phase 3) | **A** |
| RTL same-row ordering per script (Phase 3) | **A** |
| Persian manual-name acceptance in `confirmation.py` (Phase 3) | **A** |
| New `min_fuzzy_query_length_fa=6` with documented rationale (Phase 3) | **B** (new explicit parameter; global thresholds untouched) |
| Additive `script` / `detected_scripts` / `matched_alias` fields (Phase 3) | **C** (cheap, useful; contract kept) |
| Synthetic dataset + evaluation script, reported separately (Phase 4) | **B** (test tooling) |
| `labels_fa.csv` / `negatives_fa.csv` header-only placeholders (Phase 4) | **C** |
| `persian_test/` placeholder + README for user photos (Phase 4) | **C** |
| OCR-correction digit→letter map, Latin logic | **D** (unchanged, never applied to Persian) |
| All global thresholds; `labels.csv`; `splits.csv`; API contract; suggestion-only wording | **D** (unchanged) |
