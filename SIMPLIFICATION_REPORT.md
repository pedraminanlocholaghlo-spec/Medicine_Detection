# MEDI2 v3.0.0 — SIMPLIFICATION IMPLEMENTATION REPORT

**Date:** 2026-12-01 · **Version:** 2.3.0 → 3.0.0 (`config.service_version`)
**Scope:** ONE CSV file · THREE columns · ONE OCR pipeline · ONE matching engine
**Suite state:** 139 executed / 139 passed / 0 failed / 0 skipped

---

## 1. Files created

| File | Purpose |
|---|---|
| `dataset/annotations/medicines.csv` | THE medicine database — exactly `name_en,name_fa,dose`, 192 rows, UTF-8 with BOM |
| `scripts/migrate_medicines_csv.py` | One-time migration from the legacy backup data, self-verifying through the real runtime loader |
| `src/database/medicine_store.py` | Read-only loader of medicines.csv (the single runtime database) |
| `src/matching/medicine_matcher.py` | THE matching engine: OCR text vs name_en / name_fa / dose only |
| `tests/conftest.py` | Shared fixtures (stub OCR extractor, CSV writer, output-shape guard) |
| `tests/test_medicine_store.py` | Database loading rules (three-column enforcement, doses, duplicates, UTF-8) |
| `tests/test_medicine_matcher.py` | The 13 behavior categories (EN/FA/mixed names, dose cases, digits, spacing, ambiguity, UNKNOWN, UTF-8) |
| `tests/test_pipeline.py` | End-to-end pipeline contract (three fields, debug isolation) |
| `tests/test_api.py` | API contract (exactly three fields, UTF-8, 413/415/400/500, removed endpoints) |
| `tests/test_cli.py` | CLI contract (three fields as UTF-8 JSON, controlled errors, --serve) |
| `tests/test_legacy_db_isolation.py` | Categories 14/15: legacy CSVs never loaded; medicines.csv is the only database |

## 2. Files modified

| File | Change |
|---|---|
| `src/pipeline.py` | Rewritten around the new store/matcher/decision; medicine output is exactly the three fields; diagnostics only under `include_debug` |
| `src/decision/decision_engine.py` | Rewritten as simple selection rules (conflict rejection, dose disambiguation, ambiguity, UNKNOWN) |
| `src/api.py` | `/api/recognize` returns the three-field object; `/api/confirm` + `/api/manual-input` and the request registry removed; reliability infrastructure (inference lock, threadpool, 413/415 caps, rotated logging) kept unchanged |
| `config.py` | Single `medicines_path`; legacy paths and scoring knobs (`ambiguity_margin`, `max_candidates`, `strength_enabled`, `strength_mismatch_penalty`) removed; `strength_min_confidence` → `dose_min_confidence`; version 3.0.0 |
| `main.py` | Docstring/description updated to the new contract (behavior unchanged) |
| `scripts/demo.py` | Rewritten: uses the SAME pipeline (no separate logic), prints the three fields |
| `scripts/benchmark.py` | Reads the new result/debug shape |
| `src/evaluation/performance.py` | STAGES renamed to the new pipeline stages |
| `README.md` | Fully rewritten: simplified architecture only (database, matching, results, running, API, legacy-note, limitations) |
| `CHANGELOG.md` | Full `[3.0.0]` entry |
| `tests/test_rtl_geometry.py` | Kept (RTL pairing + split-name behavior), re-targeted to the new engine |
| `tests/test_image_validation.py` | One test re-targeted to the new store (validation logic itself unchanged and still passing) |

## 3. Legacy components removed from runtime

- **Database files demoted to backup (still in the repo, never read):**
  `labels.csv`, `aliases.csv`, `aliases_proposed.csv`, `medicine_catalog.csv`
  (+ `splits.csv`, `negatives_fa.csv`, example files). Enforcement:
  `tests/test_legacy_db_isolation.py` — AST-based static scan of `src/`,
  `main.py`, `config.py` for legacy file-name string literals, plus runtime
  runs with poisoned decoy files.
- **Modules deleted:** `src/database/dataset_loader.py`,
  `src/matching/matcher.py`, `src/matching/candidate_ranker.py`,
  `src/matching/strength_matcher.py`, `src/decision/confirmation.py`
  (preserved in git history).
- **Workflows removed:** the suggestion/confirmation flow (`/api/confirm`,
  `/api/manual-input`, request registry) and alias matching — per the strict
  restrictions (no aliases, no fallback sources).
- **Legacy tooling retired:** `scripts/generate_catalog.py`,
  `scripts/validate_dataset.py`, `scripts/evaluate.py`,
  `scripts/evaluate_synthetic_fa.py`, `scripts/experiment_confidence.py`,
  `scripts/report_synonyms.py`, `scripts/make_alias_files.py`,
  `scripts/make_split.py`, plus their obsolete test files
  (test_aliases, test_bilingual_catalog, test_catalog_loader,
  test_dataset_loader, test_confirmation_*, test_matching, test_ranking_*,
  test_strength_matching, test_api_v22, test_new_medicine_by_files_only,
  test_protected_tokens).
- **Kept untouched:** the OCR engine (`src/ocr/`), image validation and
  preprocessing (`src/preprocessing/`), text normalization
  (`src/text_processing/normalizer.py`), dose/strength parsing utilities
  (`src/text_processing/strength.py`), and all fuzzy safeguards/threshold
  values in `config.py`.

## 4. Migration numbers

| Metric | Value |
|---|---|
| Canonical English names migrated | **192** (one row each; no canonical label contained a dose pattern, checked programmatically) |
| Verified Persian names migrated | **2** (AMOXICILLIN → آموکسی سیلین, METRONIDAZOLE → مترونیدازول; confirmed against the verified alias list) |
| Doses migrated | **0** — the legacy catalog had no verified strength data; all dose cells stay empty (nothing invented) |
| Brand aliases deliberately NOT migrated | 1 (متروماکس — an alias, not a Persian name; medicines.csv has no alias column) |
| Migration verification | File reloaded through the real `MedicineStore`: 192/192 rows, header exactly three columns, zero load warnings |

## 5. Tests

| Metric | Value |
|---|---|
| Tests executed | **139** |
| Tests passed | **139** |
| Tests failed | **0** |
| Skipped | 0 |
| Runtime | ~0.9 s (no OCR model download required) |

Required category coverage: 1 EN names · 2 FA names (ZWNJ/space/Arabic-letter
variants) · 3 mixed FA+EN OCR · 4 correct dose · 5 same name, different doses ·
6 Persian digits · 7 Arabic digits · 8 OCR spacing errors (glued tokens, no
space before unit) · 9 missing dose · 10 conflicting dose · 11 ambiguous ·
12 UNKNOWN · 13 UTF-8 Persian output · 14 legacy CSVs not loaded (static +
runtime) · 15 only medicines.csv used (single-path config, poisoned-decoy
runtime proof, "database is followed exclusively" test).

## 6. Final validation results (all actually run)

1. `medicines.csv` has exactly three columns — enforced by the loader and
   asserted by tests; header verified byte-exact.
2. The application loads only medicines.csv — `config.medicines_path` is the
   only database path; legacy config attributes no longer exist.
3. No legacy database is used during recognition — static AST scan + poisoned
   decoy runtime tests pass.
4. `python -m pytest tests/ -q` → **139 passed**, exit 0.
5. English matching — exact, in-package-text and fuzzy (0→O rescue) tests pass;
   lookalike rejection passes.
6. Persian matching — ZWNJ, space and Arabic-letter spellings all match.
7. Dose matching — unit/case/space normalization, g↔mg dimension equivalence,
   mg/5 ml concentration, IU-vs-MG conflict rejection.
8. UNKNOWN behavior — unmatched names, packaging-only text, conflicting dose
   and empty pages all return the strict unknown shape.
9. CLI execution — unit-tested end to end with a stubbed OCR engine (exact
   three-field UTF-8 JSON, controlled exit codes, `--serve` wiring). A live
   OCR run was NOT possible in this environment: Paddle/PaddleOCR wheels are
   not installed here (documented limitation; unchanged from the previous
   audit environment).
10. API responses — TestClient runs prove the exact three-field shape, real
    UTF-8 Persian bytes, 413/415/400/500 handling and that the removed
    endpoints answer 404.
11. Persian UTF-8 output — CLI stdout and API bodies carry real Persian
    characters (no `\uXXXX` escapes), round-trip asserted.

## 7. Known limitations

- **Data, not code:** Persian names (190 of 192) and all doses ship empty until
  the owner fills medicines.csv — the application never invents them. Dose
  disambiguation only becomes active once rows carry doses.
- **Ambiguity is intentional:** same name with several doses and an unreadable
  package dose yields `AMBIGUOUS` with null fields, by design.
- **PaddleOCR is required for live recognition** and is not installed in this
  sandbox; the OCR-dependent stages are verified with stubbed extractors (the
  declared dependency set is unchanged).
- The fuzzy layer is conservative by design (threshold 60, prefix floors); it
  prefers UNKNOWN over lookalike risks.
