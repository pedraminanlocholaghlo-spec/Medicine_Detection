# MEDI2 v2.3.0 — FINAL IMPLEMENTATION REPORT
## Bilingual (English–Persian) medicine database implementation

**Date:** 2026-12-01 · **Version:** 2.2.1 → 2.3.0 (`config.service_version`)
**Suite state:** 266 executed / 266 passed / 0 failed / 0 skipped
(includes the 2026-12-01 maintenance passes described in §5a)

---

## 1. What was implemented

The matching engine's bilingual support (catalog loading, `name_en`/`name_fa` as
match targets, catalog-keyed candidates, evidence ranking, strength assessment)
already existed since v2.2.0 and was **preserved and verified**. v2.3.0 ships the
missing piece — the actual catalog **data file** — and completes the feature:

1. **`dataset/annotations/medicine_catalog.csv`** — 192 rows, one per canonical
   `labels.csv` label, generated programmatically (never hand-typed).
2. **Display format `AMOXICILLIN (آموکسی سیلین)`** everywhere (suggestion,
   candidates, alternatives, closest labels, CLI confirmation prompt/answer);
   English-only while `name_fa` is empty; `None`/`null` can never appear.
3. **CLI confirmation** in the bilingual form: `Is it AMOXICILLIN (آموکسی سیلین)?
   [y/n/Enter=skip]:` → `CONFIRMED -> AMOXICILLIN (آموکسی سیلین)`.
4. **API** `medicine.name_en` / `medicine.name_fa` / `medicine.display_name` in
   `/api/recognize` (top level + every candidate) and `/api/confirm` — the API
   already returns the bilingual medicine metadata, and all existing legacy
   fields remain compatible (responses only gained additive fields). To
   actually show both languages, Nabz **must render `medicine.display_name`**
   (README §8 documents that contract; a client that keeps rendering only the
   legacy `suggested_medicine` string will keep seeing the English label only).
   The Nabz mobile application itself lives OUTSIDE this repository — adopting
   that field is a small change on the app side that MEDI2 cannot make from
   here.
5. **Catalog tooling** — `scripts/generate_catalog.py` (create / `--merge`
   preserving owner edits / `--validate`) and `scripts/validate_dataset.py
   --strict` (exit 3 unless the catalog covers every canonical label).
6. **Owner workflow** — open the CSV in Excel, fill empty `name_fa` cells with
   verified names, save (UTF-8 CSV), restart MEDI2. The new names are searchable
   and displayed automatically; no aliases row, no photo, no OCR retraining,
   no code change.

### Explicit design decisions

- **Only verified Persian names ship.** `AMOXICILLIN → آموکسی سیلین` and
  `METRONIDAZOLE → مترونیدازول` (from the task). The other **190** `name_fa`
  fields are EMPTY — nothing invented, no translation API, and
  `aliases_proposed.csv` remains untouched/unapproved.
- **`medicine_id`, `strength_value`, `strength_unit`, `dosage_form` stay empty:**
  the repository has no reliable source for them. Strength is therefore never
  compared until the owner fills it (pure name matching, as before) — no
  threshold or safeguard was touched.
- **CSV stays the format** (no JSON migration); UTF-8 **with BOM** so Excel
  renders Persian correctly; the loader reads `utf-8-sig`.
- **Overwrite protection:** `generate_catalog.py` refuses to clobber an existing
  catalog (it is user data); `--merge` keeps every non-empty cell and only
  appends rows for labels missing from the file.

## 2. Files created

| File | Purpose |
|---|---|
| `dataset/annotations/medicine_catalog.csv` | the catalog: 192 rows, 2 verified FA names, 190 empty |
| `scripts/generate_catalog.py` | generate / merge / validate the catalog through the real loader path |
| `tests/test_bilingual_catalog.py` | 35 tests: the 14 task categories + 8 maintenance-pass regression tests (2 `--merge` + 6 Persian-name validation) |
| `FINAL_IMPLEMENTATION_REPORT.md` | this report |

## 3. Files modified

| File | Change |
|---|---|
| `src/matching/candidate_ranker.py` | `Candidate.display_name()` + `medicine_block()` now render `EN (FA)` (was `EN \| FA`), never `None` |
| `scripts/demo.py` | bilingual suggestion/alternatives/closest-labels, bilingual confirm prompt + `CONFIRMED ->` line, unresolved-strength no longer crashes the demo |
| `scripts/validate_dataset.py` | `--strict` coverage mode (exit 3), Persian fill-count reporting |
| `config.py` | `service_version` 2.2.1 → 2.3.0 |
| `README.md` | §6: shipped catalog + owner workflow + tooling; §8: bilingual API schema + Nabz `display_name` guidance; §11/§12 limitation + roadmap updated; test count |
| `CHANGELOG.md` | full v2.3.0 entry |
| `tests/test_strength_matching.py` | 1 assertion adapted to the new display format (same behavior asserted) |
| `tests/test_new_medicine_by_files_only.py` | 1 assertion adapted to the new display format |
| `tests/test_confirmation_strength.py` | 2 fixture display strings adapted (input data, not engine output) |

**Inspected and intentionally NOT modified** (functionality verified by the new
tests instead): `src/database/dataset_loader.py`, `src/matching/matcher.py`,
`src/pipeline.py`, `src/decision/decision_engine.py`,
`src/decision/confirmation.py` (already propagates bilingual blocks),
`src/api.py`, `main.py` (JSON passthrough already carries the bilingual fields),
`requirements.txt`, `labels.csv`, `aliases.csv`, `aliases_proposed.csv`.

## 4. Catalog numbers

| Metric | Value |
|---|---|
| Catalog entries | **192** (= 192 unique canonical labels in `labels.csv`) |
| Verified Persian names (`name_fa` filled) | **2** (AMOXICILLIN, METRONIDAZOLE) |
| Empty Persian fields (for the owner) | **190** |
| Empty `medicine_id` / strength / dosage_form fields | 192 / 192 / 192 |
| Unknown labels introduced | 0 |
| Duplicate labels / IDs | 0 |
| Loader warnings on load | 0 |

## 5. Tests

| Metric | Value |
|---|---|
| Tests executed | **266** |
| Tests passed | **266** |
| Tests failed | **0** |
| Pre-existing suite | 231 — all still pass; none weakened (3 display-format strings updated to the new required format, same behavior asserted) |
| New tests | 35 in `tests/test_bilingual_catalog.py` (27 original + 8 maintenance-pass regression tests: 2 `--merge` + 6 Persian-name validation, §5a) |

Task-test mapping (the 14 required categories, all in
`tests/test_bilingual_catalog.py`): 1/2 catalog generation & 192-label
completeness (4 tests) · 3/4 Persian present/empty (3) · 5/6 English-only &
bilingual display incl. "never None" (4) · 7 Persian matching from the catalog
+ owner-reload workflow + `name_en` target + live-catalog match (5) · 8 CLI
confirmation bilingual + English-only prompt (3) · 9/10 API recognize + confirm
+ health (3) · 11 UNKNOWN behavior (1) · 12 per-candidate bilingual metadata
(1) · 13 UTF-8 file/loader/JSON round-trips (2) · 14 backward compatibility
(2). Lint: pyflakes clean. No OCR model is downloaded by the suite.
Maintenance-pass regression tests live in the same file: 2 for `--merge`
(append a newly added label, abort on a corrupt catalog) and 6 for the
Persian-name validation contract (§5a, items 5–6).

### 5a. Maintenance pass (2026-12-01, same release)

Focused fixes applied after an independent review, without touching the
recognition algorithm, thresholds, safeguards or the catalog schema:

1. **`scripts/generate_catalog.py --merge` fixed** — it previously ran the full
   contract `validate_catalog()` BEFORE merging, so a catalog missing a label
   newly added to `labels.csv` failed validation and `--merge` could never
   append it. New order: schema + data-integrity check of the existing catalog
   first (`validate_catalog_integrity`: exact columns, duplicate label/id still
   fatal, any loader warning aborts before writing), all owner-entered values
   preserved, missing canonical labels appended, FULL contract validation after
   the merged file is written. Nothing was weakened.
2. **`tests/test_bilingual_catalog.py`** — 2 regression tests added (merge
   appends a new label and keeps owner edits; a corrupt catalog still aborts
   the merge without writing). 27 → 29 tests; suite 258 → 260, all passing.
3. **`README.md`** — stale test count corrected (231 → 260 actual), the last
   leftover `EN \| FA` display example replaced with `EN (FA)`, latest-version
   references updated to 2.3.0, the catalog-tooling section describes the fixed
   `--merge` validation order, illustrative example values clarified, and §8
   now states that Nabz **must** render `medicine.display_name` verbatim.
4. **`CHANGELOG.md`** — "Fixed (maintenance pass)" subsection added to the
   `[2.3.0]` entry; test counts updated.
5. **Persian-name validation fixed** — `validate_catalog()` compared the
   verified Persian names byte-for-byte against the hardcoded strings, so an
   owner formatting edit failed validation even though it normalizes to the
   same word (`آموکسی‌سیلین` with ZWNJ vs `آموکسی سیلین` with a space — same
   compact key), and `--merge` consequently aborted after writing. The check
   now compares **compact keys** through the existing Persian normalization
   utilities (`compact_key`, `detect_script`): formatting variants are
   accepted; `VERIFIED_FA` still seeds NEW rows only (nothing invented, no
   translation added). Two hard limits kept: structurally invalid Persian
   (empty / Latin text / digits) is rejected, and a DIFFERENT Persian word
   (different compact key) is NOT auto-approved — renaming a verified entry
   stays a conscious maintainer decision, and nothing is written to
   `aliases.csv`. The complete catalog is still validated after merging.
6. **6 regression tests added** (29 → 35 in `tests/test_bilingual_catalog.py`;
   suite 260 → 266, all passing): Persian names with ZWNJ · Persian names with
   normal spaces · `--merge` after the owner edits an existing Persian name ·
   `--merge` appends new labels without overwriting existing Persian names · a
   different Persian word on a verified row is not auto-approved · the
   structural gate (invalid Persian rejected, valid owner Persian accepted as
   owner data, never marked verified).
7. **This report corrected** — the misleading "Nabz needs no modification"
   statement was replaced by the precise integration contract (§1 item 4: the
   API already returns bilingual metadata, legacy fields stay compatible, Nabz
   must render `medicine.display_name`, the mobile app itself is outside this
   repository); `CHANGELOG.md`'s matching claim was fixed and this pass
   documented.

Everything else (matching, ranking, decision, API, OCR, dataset files) is
byte-for-byte untouched by the maintenance pass.

## 6. Strict-rule compliance

No project rebuild · PaddleOCR untouched · no CSV→JSON migration · canonical
label identity system untouched · no invented Persian translations · the 192
canonical labels untouched · no images required as medicine references · no
paid APIs · thresholds unchanged (`config.py` matching section unmodified) ·
UNKNOWN safeguards unchanged · **not committed/pushed to git** · no user data
overwritten (catalog generated fresh; merge mode exists to protect future
edits). `git status` intentionally shows uncommitted changes only.

## 7. What the owner does next

1. Open `dataset/annotations/medicine_catalog.csv` in Excel.
2. Fill the 190 empty `name_fa` cells (and optionally strength/dosage form/ID)
   with **verified** names only.
3. Save as CSV UTF-8, run `python scripts/validate_dataset.py --strict`.
4. Restart MEDI2 (CLI or `--serve`). Persian names are matched and displayed
   everywhere automatically.

New medicines later: add the label row, then `python scripts/generate_catalog.py
--merge` to append its catalog row without losing any manual edit.
