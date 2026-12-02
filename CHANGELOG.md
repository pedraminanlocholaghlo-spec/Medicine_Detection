# CHANGELOG / تاریخچه‌ی تغییرات

تمام تغییرهای مهم این پروژه در این فایل ثبت می‌شود.
قالب بر پایه‌ی [Keep a Changelog](https://keepachangelog.com/) و نسخه‌گذاری معنایی (SemVer).
The v2.1.0 entry is in English (matching the v2.1.0 engineering task); earlier
entries keep their original language.

---

## [3.0.0] - 2026-12-01 - SIMPLIFIED: one CSV, three columns, one matching engine

Breaking architectural simplification requested by the owner. **ONE CSV file.
THREE columns. ONE OCR pipeline. ONE matching engine.** No thresholds moved
without intent (the fuzzy threshold/safeguard set is kept verbatim); the
database layer and the output contract changed deliberately.

### Added

- **`dataset/annotations/medicines.csv`** — THE medicine database: exactly the
  three columns `name_en,name_fa,dose`; one row per medicine entry with one
  dose; same medicine may repeat with different doses. Migrated from the legacy
  annotations by `scripts/migrate_medicines_csv.py`: 192 canonical English
  names, 2 verified Persian names (AMOXICILLIN, METRONIDAZOLE), 0 doses (no
  verified strength data existed — nothing invented). UTF-8 with BOM.
- **`src/database/medicine_store.py`** — read-only loader for medicines.csv.
  Header must be exactly the three columns; empty `name_en` is fatal; exact
  duplicate rows collapse with a warning; unparseable doses are kept as written
  but treated as unregistered (never guessed). Also derives the protected
  name-fragment tokens from the CSV names only.
- **`src/matching/medicine_matcher.py`** — the ONE matching engine. Exact
  whole-word name matching against `name_en` OR `name_fa` within one OCR region
  or across directly adjacent regions (distant regions never concatenate);
  RapidFuzz fuzzy fallback only when exact finds nothing, with the audited
  safeguards unchanged (prefix floors per script, strong-similarity override,
  controlled 0→O correction variant, match_threshold); dose evidence parsed
  with the shared strength utilities (dosing-instruction and low-confidence
  regions excluded; several distinct doses on one page = unreliable, never
  guessed).
- **`tests/test_legacy_db_isolation.py`** — proves the legacy CSVs are never
  read: AST-based static scan (string literals in code, docstrings exempt) plus
  runtime runs against poisoned decoy files, a config-shape check and a
  "database is followed exclusively" test.

### Changed

- `src/pipeline.py`, `src/decision/decision_engine.py`, `src/api.py`,
  `main.py`, `scripts/demo.py` — every interface returns ONLY
  `{"status", "name_en", "name_fa", "dose"}` with status
  `MATCHED` / `AMBIGUOUS` / `UNKNOWN`. AMBIGUOUS never selects a row; a
  registered dose that explicitly conflicts with the package rejects the row
  (UNKNOWN); a row without a registered dose never conflicts. CLI `--debug` and
  demo add diagnostics under `debug` without touching the medicine fields.
- `config.py` — one database path (`medicines_path`); `labels_path`,
  `aliases_path`, `catalog_path`, `ambiguity_margin`, `max_candidates`,
  `strength_enabled`, `strength_mismatch_penalty` removed;
  `strength_min_confidence` renamed to `dose_min_confidence`;
  `service_version` → 3.0.0. OCR, image-validation and fuzzy-safeguard values
  unchanged.
- `README.md` — rewritten for the simplified architecture only.
- Tests re-targeted to the new architecture: the 15 required categories are
  covered by `test_medicine_store.py`, `test_medicine_matcher.py`,
  `test_pipeline.py`, `test_api.py`, `test_cli.py`,
  `test_legacy_db_isolation.py`; normalization/strength/OCR/image suites kept
  unchanged. Suite: 139 tests.

### Removed

- Runtime database dependencies on `labels.csv`, `aliases.csv`,
  `aliases_proposed.csv`, `medicine_catalog.csv` (the files remain as backup
  data; nothing reads them — enforced by tests).
- `src/database/dataset_loader.py`, `src/matching/matcher.py`,
  `src/matching/candidate_ranker.py`, `src/matching/strength_matcher.py`,
  `src/decision/confirmation.py` and the confirmation workflow
  (`/api/confirm`, `/api/manual-input`, request registry) — replaced by the
  simple matcher/decision pair.
- Legacy-only tooling: `scripts/generate_catalog.py`,
  `scripts/validate_dataset.py`, `scripts/evaluate.py`,
  `scripts/evaluate_synthetic_fa.py`, `scripts/experiment_confidence.py`,
  `scripts/report_synonyms.py`, `scripts/make_alias_files.py`,
  `scripts/make_split.py`, and their obsolete test files (preserved in git
  history).

---

## [2.3.0] - 2026-12-01 - Bilingual medicine catalog (EN/FA) shipped end-to-end

The bilingual product catalog is now a **shipped data file** and every user-facing
surface displays and matches Persian names from it. All changes are backward
compatible: no threshold moved, every legacy response field is unchanged. The
API already returns the bilingual medicine metadata; to actually show both
languages the Nabz app must render `medicine.display_name` — the mobile
application itself lives outside this repository (README §8 documents the
contract).

### Added

- **`dataset/annotations/medicine_catalog.csv` (192 rows)** — generated from the
  actual unique `labels.csv` labels by the new `scripts/generate_catalog.py`
  (never hand-typed). Schema: `medicine_label,medicine_id,name_en,name_fa,
  strength_value,strength_unit,dosage_form`. `name_en` is pre-filled from the
  canonical label; `name_fa` contains ONLY the two verified Persian names
  (AMOXICILLIN → آموکسی سیلین, METRONIDAZOLE → مترونیدازول); the 190 unverified
  Persian fields ship EMPTY for the owner to complete — nothing is invented.
  Written as UTF-8 with BOM so Excel renders Persian correctly (loader reads
  `utf-8-sig`). `medicine_id` / strengths / dosage forms stay empty: no reliable
  source exists in the repository.
- **`scripts/generate_catalog.py`** — regenerate/merge/validate the catalog.
  Refuses to overwrite an existing catalog (it is user data); `--merge` appends
  missing labels while keeping every owner edit; `--validate` runs the full
  contract check (all canonical labels present, no duplicates, no unknown rows,
  verified names correct) through the REAL `DatasetLoader` path.
- **`scripts/validate_dataset.py --strict`** — fails (exit 3) unless the catalog
  covers every canonical label with no unknown rows and no loader warnings;
  now also reports how many catalog rows have a Persian name.
- **Bilingual display everywhere** — `Candidate.medicine_block()` /
  `display_name()` render `AMOXICILLIN (آموکسی سیلین)`, English-only while
  `name_fa` is empty, never `None`/`null`/`( )`. The CLI demo shows the bilingual
  name in the suggestion, the alternatives line, the closest-labels line, the
  confirmation prompt (`Is it AMOXICILLIN (آموکسی سیلین)? [y/n/Enter=skip]:`)
  and the answer (`CONFIRMED -> AMOXICILLIN (آموکسی سیلین)`). The demo no longer
  crashes on an unresolved strength (it prints the selection requirement instead).
- **Tests** — `tests/test_bilingual_catalog.py` (35 tests): catalog schema and
  192/192 completeness, verified/empty Persian names, generator merge semantics
  plus the maintenance-pass regressions (`--merge` append/abort and the
  Persian-name validation contract: ZWNJ variants, whitespace variants, merge
  after an owner Persian edit, merge appends without overwriting Persian
  names, different-word rejection, structural gate),
  bilingual and English-only display, "no `None` in display", per-candidate
  bilingual metadata, Persian exact/fuzzy matching straight from the catalog,
  the owner edit → reload workflow, CLI confirmation bilingual prompt, API
  recognize/confirm/health bilingual fields, UNKNOWN behavior, UTF-8 round-trips
  and legacy backward compatibility. Full suite: 266 tests, all passing.

### Changed

- `display_name` format is `EN (FA)` (was `EN | FA`); generated dynamically from
  the catalog, never hardcoded.
- Service version 2.2.1 → 2.3.0 (`config.service_version`).
- README §6 documents the shipped catalog, the owner workflow for filling
  `name_fa`, the tooling, and how Nabz should consume `display_name`.

### Fixed (maintenance pass)

- **`generate_catalog.py --merge` validated before it merged** — the script ran
  the full task-contract `validate_catalog()` on the EXISTING catalog before
  merging, so the moment a new canonical medicine was added to `labels.csv`
  (exactly the scenario `--merge` exists for) validation failed on the missing
  row and the merge could never run. New behavior: the existing catalog is
  checked for **schema and data integrity first** (exact columns; duplicate
  `medicine_label` / `medicine_id` stay fatal; any loader warning aborts the
  merge before writing, because merging only appends and cannot repair existing
  problems), all owner-entered values are preserved untouched, missing canonical
  labels are appended, and the **full contract validation runs AFTER** the
  merged file is written. Validation was not weakened — `--validate` and the
  post-merge check enforce the same contract as before. Regression tests:
  `test_merge_appends_label_added_to_labels_csv_after_catalog_was_generated`,
  `test_merge_still_aborts_on_corrupt_catalog_without_writing`.
- **README corrections** — stale test count (231 → actual at the time), one leftover
  `EN | FA` display example replaced with the current `EN (FA)` format,
  latest-version references updated to 2.3.0, the catalog-tooling section now
  describes the fixed `--merge` validation order, and the §8 guidance now states
  explicitly that Nabz **must** render `medicine.display_name` verbatim.
- **Persian-name validation was byte-for-byte** — `validate_catalog()` compared
  the verified Persian names against hardcoded exact Unicode strings, so an
  owner formatting edit failed validation even though it normalizes to the same
  word (`آموکسی‌سیلین` with ZWNJ vs `آموکسی سیلین` with a space — same compact
  key), and `--merge` consequently aborted after writing the merged file. The
  check now compares **compact keys** through the existing Persian
  normalization utilities (`compact_key`, `detect_script`): formatting variants
  (ZWNJ/space, Arabic/Persian letter variants, extra whitespace) are accepted,
  and `VERIFIED_FA` still seeds NEW rows only — nothing invented. Limits kept:
  structurally invalid Persian (empty / Latin text / digits) is rejected, a
  DIFFERENT Persian word (different compact key) is NOT auto-approved (renaming
  a verified entry stays a conscious maintainer decision), nothing is written
  to `aliases.csv`, and the complete catalog is still validated after merging.
  Regression tests: `test_persian_name_with_zwnj_passes_validation`,
  `test_persian_name_with_normal_spaces_passes_validation`,
  `test_merge_succeeds_after_owner_edits_persian_name`,
  `test_merge_appends_without_overwriting_existing_persian_names`,
  `test_different_persian_word_on_verified_row_is_not_auto_approved`,
  `test_structurally_invalid_persian_rejected_valid_owner_name_accepted`.
- **Misleading "Nabz needs no modification" claim removed** — from
  `FINAL_IMPLEMENTATION_REPORT.md` and this changelog: the API already returns
  bilingual metadata and legacy fields stay compatible, but Nabz must render
  `medicine.display_name` to show both languages, and the mobile app itself is
  outside this repository.

### Unchanged (verified by tests)

- Matching thresholds, fuzzy safeguards, UNKNOWN safeguards, `aliases.csv`
  schema and role, canonical label identity system, PaddleOCR stack, CSV
  storage (no JSON migration), all existing API fields.

---

## [2.2.1] - 2026-11-30 - Independent re-audit: fixes, cleanup, documentation

A complete second audit (see `AUDIT_REPORT.md`) verified every claim of v2.2.0
against the source, re-ran the suite and fixed what it found. All changes are
backward compatible; no threshold changed; the API schema is unchanged.

### Fixed

- **B-3 fuzzy-target hole for Persian-only catalog entries** — `Matcher` excluded a
  strength-bearing label key from fuzzy targets only when `name_en` was set;
  entries with ONLY `name_fa` kept digit-polluted keys (e.g. `داروABC500MG`) as
  fuzzy targets. Either name now makes the name key searchable; regression test
  added (`test_persian_only_catalog_name_excludes_strength_label_from_fuzzy_targets`).
- **B-2 unit test required real PaddleOCR** —
  `test_oversized_upload_via_recognizer_rejected` built a live engine on load.
  The stub now overrides `load()`; the suite runs fully without paddle (and never
  downloads models).
- **B-4 missing OCR engine produced raw tracebacks** — new `OcrEngineError`
  (with the exact install command) replaces `ModuleNotFoundError` in the CLI and
  API startup; the CLI also catches `OSError` (unreadable image) for a clean
  `Error: ...` + exit code 2. Tests: `tests/test_cli.py` (4 cases), OcrEngineError
  unit test.
- **B-5 hardcoded 25 MB upload read cap** — the multipart read bound is now derived
  from `Config.max_upload_mb` (reads at most limit + 1 byte before answering 413).

### Removed (dead code / clutter)

- `NormalizedText` (unused dataclass) and the duplicate `_NON_ALNUM` regex in
  `normalizer.py`; unused `Dataset.find()` in `dataset_loader.py`; unused imports
  in `scripts/verify_persian_from_photos.py`, `scripts/make_synthetic_fa.py`,
  `scripts/ocr_check.py`, `tests/test_protected_tokens.py`, `tests/test_api.py`,
  `tests/test_image_validation.py`; unused local in `scripts/make_alias_files.py`.
- Tracked clutter: `out.json`, `out2.json` (stale CLI debug outputs; still in git
  history), `__pycache__` directories.
- `.gitignore` now excludes `outputs/` (runtime request logs / benchmark reports).

### Documentation

- **B-1 README rewritten from scratch** — the old file documented a nonexistent
  `dataset/persian_test/` folder and nothing else. The new README covers
  objectives, architecture, directory structure, installation, configuration,
  dataset/catalog formats, adding medicines and aliases, CLI/API usage with
  request/response examples, UNKNOWN behavior, testing, performance and
  limitations. Historical CHANGELOG references to absent `docs/` files and
  `dataset/synthetic_fa/` are historical records of the machines they were made
  on; the current tree is the source of truth.
- Stale "(English only)" docstring in `text_extractor.py` corrected.
- `AUDIT_REPORT.md` / `FINAL_AUDIT_REPORT.md` added (audit trail).

### Testing

- Suite: 225 → **231 tests**, all passing without Paddle (4 s). Added: Persian-only
  catalog fuzzy regression, 4 CLI contract tests, OcrEngineError unit test.
  Static analysis (pyflakes) clean on `src/`, `scripts/`, `tests/`, `main.py`,
  `config.py`.

### Not done (honestly reported)

- Paddle could not be installed in the audit sandbox: the latency numbers could
  not be re-measured and the two-photo smoke run could not be re-executed. The
  historical measurements stay attributed to their machine; re-run
  `scripts/benchmark.py` on the target CPU box.

---

## [2.2.0] - 2026-11-30 - Catalog, strength extraction, bilingual output

Added: `medicine_catalog.csv` + loader validation (duplicate label/id = DatasetError with line; incomplete rows = warnings, no crash);
`strength.py` (independent strength extraction/comparison); `strength_matcher.py` (proximity linking, MATCH/MISMATCH/NOT_DETECTED/CONFLICT);
bilingual `medicine` block, `strength`, `alternatives_detail`; selection-required confirmation for unresolved strengths;
`scripts/validate_dataset.py`; config `catalog_path`, `strength_enabled`, `strength_min_confidence`, `strength_mismatch_penalty`.
Fixed: region-based support (`region_support`), top-K after prefix gate, raw OCR text removed from request log.
Changed: generic aliases may map to several strengths of one product family. Backward compatible: all v2.1.0 response fields kept;
legacy labels without catalog behave as before. Thresholds (60 / 5 / 50) unchanged.

---

## [2.1.0] — 2026-11-29 · Engineering upgrade, reliability, testing, documentation

Full engineering pass over v2.0.0: every finding of the previous technical
audit was verified against the code, then fixed, tested and documented. No
medical behavior was loosened: suggestion-only, user confirmation required,
no automatic dataset updates, raw OCR text never modified.

### Verified and FIXED (HIGH)

- **H-03 Important tokens removed** — `tokenize()` dropped "B12"/"B1"/"D3"
  (digit-ratio rule), single letters "V"/"D" (min length) and "CO" of
  CO-TRIMOXAZOLE (noise list). New protected-token mechanism
  (`derive_protected_tokens`): fragments appearing in canonical labels or
  VERIFIED aliases bypass the noise filters; proposed (unverified) aliases do
  NOT contribute. VITAMIN B12, PENICILLIN V, CALCIUM + VITAMIN D and
  CO-TRIMOXAZOLE now match exactly on their strength/letter tokens.
- **H-04 Unsupported ranking winners / alphabetical ties** — candidate
  ranking is now evidence-aware: `support` (distinct queries per label),
  `coverage` (query spans target) and `prefix_len` rank candidates; the
  alphabetical term was removed from the sort. Equal-evidence ties are
  reported as ambiguous with alternatives (never silently resolved by name).
- **H-02 Persian fuzzy false positives** — two-gate fuzzy safeguard: a fuzzy
  hit needs a common word prefix (3 Latin / 2 Persian chars) OR a
  high-evidence similarity (≥ 80, new `fuzzy_prefix_override_score`).
  Measured on real OCR replays: MELATONIN→METRONIDAZOLE (54.5) and
  کپسول→کاپتوپریل (57.1) stay rejected; genuine single-initial-letter
  Persian OCR corruptions (پ→ب, dropped alef; ratio ≥ 90) are rescued.
- **H-05 Blocking OCR inside the async endpoint** — `/api/recognize` now runs
  inference via `run_in_threadpool`; the `inference_lock` still serializes
  PaddleOCR. Tests prove `/api/health` answers during a 2 s blocking OCR.
- **H-06 Latency confirmation** — measured on the Linux CPU test machine
  (Python 3.12.16, paddlepaddle 3.3.1, paddleocr 3.7.0, 20 runs / 4 images):
  average 1466.8 ms, median 1088.0 ms, max 3340.5 ms, p95 3340.5 ms, peak RSS
  reported in the benchmark JSON; all runs under the 6 s budget. The Windows
  development machine must re-run `scripts/benchmark.py` for final numbers.

### Verified and FIXED (MEDIUM)

- **M-01** injected `Dataset` ignored aliases — `MedicineRecognizer.load()`
  now reads `dataset.aliases` in BOTH paths; integration test added.
- **M-02** missing image pixel limit — new `max_image_dimension` (10000) and
  `max_image_pixels` (30 MP); headers are peeked with Pillow BEFORE the full
  decode (`peek_image_dimensions`); PIL's DecompressionBombError is converted
  to a clean 400. Tests: valid JPG/PNG, empty, corrupted JPEG, truncated PNG,
  oversized dimensions, pixel-count overflow, minimum size.
- **M-03** alias generation could overwrite verified rows —
  `make_alias_files.py` now refuses (exit 3) when existing files contain rows
  it would lose (including `verified` flag flips); `--force` bypasses.
- **M-04** alias collisions — the loader now rejects an alias key that EQUALS
  another medicine's canonical label (previously silently skipped), with file
  and line number in the error.
- **M-05** circular evidence — synthetic evaluations are explicitly labeled
  mechanism checks (proposed aliases were derived from the same label list);
  independent accuracy still requires real photos (labels_fa/negatives_fa are
  empty).
- **M-06** confirmation state management — `ConfirmationService` is
  lock-guarded with an explicit state machine: PENDING →
  CONFIRMED/REJECTED/MANUAL_ACCEPTED, REJECTED → MANUAL_ACCEPTED allowed;
  same-outcome retries are idempotent, contradictory ones raise. Concurrency
  tests included. No dataset learning, no image storage.
- **M-07** OCR confidence experiment — `scripts/experiment_confidence.py`
  replays 18 stored real OCR outputs at floors 0.30/0.45/0.60/0.75: raising
  the floor to 0.60 changes nothing, 0.75 changes one image. Production
  default (0.30) unchanged.
- **M-08** label synonyms — `scripts/report_synonyms.py` generates
  `docs/synonym_taxonomy_report.md`: 11 groups reviewed (ACETAMINOPHEN/
  PARACETAMOL, THIAMINE/VITAMIN B1, CYANOCOBALAMIN/VITAMIN B12,
  CHOLECALCIFEROL/VITAMIN D3, external synonyms, lookalike families). No
  label merged or renamed.
- **M-09** dependency gaps — `requirements.txt` now declares every direct
  dependency with the versions actually verified (Pillow added for M-02
  header peek; httpx added for tests). A fresh virtualenv install passes the
  full suite (141 tests at the time of that check).

### Verified and FIXED (LOW)

- **L-01** README drift — README rewritten for v2.1.0; v1 preserved at
  `docs/README_v1.md`, v2.0.0 (Persian) at `docs/README_v2.0.0.fa.md`.
- **L-02** duplicated ambiguity logic — single implementation in
  `candidate_ranker.ambiguity(ranked, margin)`.
- **L-03** internal exceptions leaked — 500 responses are generic; details go
  to the server log only.
- **L-04** evaluation robustness — unexpected per-image exceptions are
  caught and counted; report directories are created; synthetic eval also
  creates its output directory.
- **L-05** configuration validation — `Config.validate()` (runs on
  construction) rejects invalid values with `ConfigError`.
- **L-06** machine-specific paths — evaluation reports store repo-relative
  paths; `.gitignore` stops `__pycache__` artifacts from being tracked.
- **L-07** misleading fuzzy test — `test_fuzzy_alias_hit_returns_canonical_label`
  actually exercised the EXACT path; it now asserts the fuzzy path and a
  separate test covers the exact combination.
- **L-08** numpy safety in OCR parsing — protected conversions avoid
  ambiguous-truth-value failures on engine output.
- **L-09** unbounded request log — size-rotated (`log_max_mb`, one backup),
  written under a lock; log entries never contain raw OCR.
- **L-10** singleton ignoring different configs — `get_recognizer(config)`
  raises on a second call with a different config instead of silently
  keeping the first one.

### Changed

- `Candidate.to_dict()` gained the additive field `support`; `Match` gained
  internal evidence fields `coverage`/`prefix_len` (defaults keep positional
  construction compatible). API response contract is otherwise unchanged.
- API metadata: version "2.1.0" (`config.service_version`).
- New configuration: `max_image_dimension`, `max_image_pixels`,
  `fuzzy_min_common_prefix`, `fuzzy_min_common_prefix_fa`,
  `fuzzy_prefix_override_score`, `log_max_mb`, `log_backups`,
  `service_version`.

### Testing

- Suite grew from 82 to **143 tests** (all passing) covering the 17 required
  areas: normalizer, tokenizer, English/Persian matching, aliases, ranking,
  ambiguity, decision engine, pipeline integration, OCR parsing robustness,
  image validation, API behavior, API concurrency, confirmation states,
  evaluation helpers, dataset loading, config validation, adversarial inputs
  (crafted PNG headers, corrupted JPEG, header-only bombs).

### Evaluation (real numbers, Linux CPU test machine)

- Smoke on the two repo photos: test1 → AMOXICILLIN 60.9 (fuzzy);
  test2 → METRONIDAZOLE 100 (EXACT via alias متروماکس).
- SYNTHETIC Persian (mechanism check only): with verified aliases only
  top1=0.0667 (unchanged); with proposed aliases top1=0.9833, 1 incorrect
  suggestion (syn_fa_008: PARACETAMOL truth suggested as ACETAMINOPHEN —
  an M-08 synonym group, needs human decision), 0 UNKNOWN.
- Real-world evaluation: **BLOCKED BY MISSING DATA** (no photos for the
  192 labels; negatives.csv empty; locked test split untouched).

### Backward compatibility

- API responses unchanged except additive fields; thresholds
  (match_threshold 60, ambiguity_margin 5, cutoffs) unchanged; labels.csv,
  splits.csv and all original images byte-identical; raw OCR text never
  modified.

---

## [2.0.0] — 2026-11-29 · پشتیبانی از متن فارسی (Farsi / Persian)

این نسخه، نسخه‌ی ۱.۰.۰ (فقط انگلیسی) را به نسخه‌ی دوزبانه (انگلیسی + فارسی) ارتقا می‌دهد؛ **رفتار انگلیسی تغییری نکرده است** و قرارداد API فقط با فیلدهای اختیاریِ افزوده گسترش یافته است.

### افزوده (Added)

- **OCR فارسی:** مدل recognition `arabic_PP-OCRv5_mobile_rec` (رسمی PaddleOCR؛ پوشش عربی/فارسی/اردو/انگلیسی) با همان detector قبلی (`PP-OCRv5_mobile_det`). حروف خاص فارسی پ چ ژ گ و ترتیب منطقی حروف تأیید شده است (گزارش فاز ۱). برگشت به حالت فقط-انگلیسی با تغییر یک خط در `config.py`.
- **نام‌های فارسی معادل:**
  - `dataset/annotations/aliases.csv` — سطرهای **تأییدشده** (`alias,medicine_label`): آموکسی سیلین، مترونیدازول، متروماکس.
  - `dataset/annotations/aliases_proposed.csv` — ۳۱۹ سطر **پیشنهادی ماشین** برای هر ۱۹۲ برچسب با ستون `verified=no`؛ تا زمان تأیید کاربر بارگذاری نمی‌شوند.
  - اعتبارسنجی هنگام لود: نام معادلِ اشاره‌کننده به برچسب ناشناخته یا دو معادلِ هم‌کلید با برچسب‌های مختلف → `DatasetError` با شماره‌ی خط.
  - تطبیق معادل‌ها دقیقاً مثل برچسب‌ها (اول دقیق، بعد تقریبی) و خروجی همیشه برچسب انگلیسی رسمی است؛ فیلد اختیاری `matched_alias` نام معادل مچ‌شده را نشان می‌دهد.
- **نرمال‌سازی دوزبانه** در `normalizer.py`: یکی‌سازی `ي ى→ی`، `ك→ک`، `ة→ه`، `أ إ ٱ→ا` (`آ` دست‌نخورده)، حذف اعراب/کشیده/ZWJ، برابر کردن ZWNJ با فاصله، تبدیل ارقام `۰-۹` و `٠-٩` به `0-9`، و نگه‌داشتن حروف فارسی در کلید فشرده. خروجی برای ورودی ASCII بایت‌به‌بایت مثل قبل است.
- **کلمات نویز فارسی** (`persian_ignored_tokens` در `config.py`): واحدها و شکل‌ها (میلی، گرم، قرص، کپسول، شربت، قطره، کرم، پماد، آمپول، تزریقی، دوز) و بسته‌بندی/مقررات (تاریخ، انقضا، ساخت، تولید، شماره، سری، ایران، شرکت، داروسازی، دارویی، قیمت، بسته، ورق، نگهداری، دور، نور، دسترس، کودکان، فقط، با، از، نسخه، پزشک) — به شکل نرمال‌شده ذخیره می‌شوند؛ هیچ‌کدام نام دارو نیستند.
- **هندسه‌ی راست‌به‌چپ:** جفت‌های هم‌ردیف وقتی متن فارسی دارند راست‌به‌چپ مرتب می‌شوند (کادر راست‌تر اول)، لاتین مثل قبل چپ‌به‌راست؛ نام فارسیِ شکسته‌شده روی یک ردیف یا دو خط مچ می‌شود و نواحی دور از هم هیچ‌وقت به هم نمی‌چسبند.
- **تگ script:** هر ناحیه‌ی OCR فیلد `script` (`latin`/`persian`/`mixed`/`other`) دارد و خروجی پایپ‌لاین فیلد جمع‌بندی `detected_scripts` را اضافه می‌کند (هر دو additive).
- **ورود دستی فارسی:** `_validate_manual_name` نام با حروف فارسی یا انگلیسی را می‌پذیرد؛ باز هم نام فقط-عددی، خالی، کوتاه‌تر از ۲ و بلندتر از ۱۲۰ کاراکتر رد می‌شود و `dataset_updated` همچنان همیشه `false` است.
- **پارامتر جدید config:** `min_fuzzy_query_length_fa = 6` (سقف تطبیق تقریبی برای کلیدهای فارسی؛ دلیل مستند در README: `کپسول` با امتیاز ۵۷ به `کاپتوپریل` تطبیق می‌خورد). `aliases_path` هم به بخش مسیرها اضافه شد.
- **دیتاست و ابزارهای فارسی:**
  - `dataset/persian_test/` — جای عکس‌های واقعی کاربر (فعلاً فقط README).
  - `dataset/synthetic_fa/` — ۶۲ تصویر **مصنوعی** متن فارسی + `manifest.csv`.
  - `dataset/annotations/labels_fa.csv` و `negatives_fa.csv` — قالب آماده، فقط هدر (منتظر عکس واقعی).
  - اسکریپت‌ها: `make_synthetic_fa.py`، `evaluate_synthetic_fa.py`، `compare_ocr.py`، `make_alias_files.py`، `verify_persian_from_photos.py`.
- **۳۸ تست جدید** (`test_normalizer_fa.py`، `test_aliases.py`، `test_rtl_geometry.py`، `test_confirmation_fa.py`)؛ مجموع تست‌ها از ۴۴ به **۸۲** رسید.

### تغییر (Changed)

- `config.py`: مقدار `ocr_rec_model` از `en_PP-OCRv3_mobile_rec` به `arabic_PP-OCRv5_mobile_rec` تغییر کرد (تصمیم مستند فاز ۱؛ مقایسه در README §۲).
- `README.md`: بازنویسی بخش‌های مربوطه به فارسیِ فعلی — زبان‌های پشتیبانی‌شده، مدل‌ها، قالب aliases، پارامترهای جدید، محدودیت‌های فارسی، نتایج ارزیابی؛ ادعای «فقط انگلیسی» حذف شد.

### نتایج اندازه‌گیری‌شده (واقعی، روی ماشین تست لینوکسی CPU — paddle 3.3.1 / paddleocr 3.7.0)

| مورد | قبل (v1، مدل en) | بعد (v2، مدل عربی + aliases) |
|---|---|---|
| تعداد تست‌های پاس | 44 | **82** |
| smoke ارزیابی روی کل ۱۹۲ برچسب (test1/test2) | top1=0.5، test2 پیشنهاد اشتباه MELATONIN 66.7 | **top1=1.0، test2 درست: METRONIDAZOLE 100 از مسیر معادل فارسی «متروماکس»** |
| میانگین/بیشترین زمان (benchmark --runs 3) | 1384.7 / 1800.3 ms | 2462.2 / 3301.2 ms — زیر بودجه‌ی ۶ ثانیه |
| ارزیابی مصنوعی فارسی (SYNTHETIC، ۶۰ عکس) | — | با aliases تأییدشده: top1=0.067؛ با پیشنهادی‌ها (شبیه‌سازی پس از تأیید): **top1=0.983**، UNKNOWN=0 |
| عکس فقط-نویز بسته‌بندی | — | UNKNOWN بدون هیچ کاندیدا |

### دست‌نخورده (Unchanged — تضمین‌ها)

- `match_threshold=60`، `ambiguity_margin=5`، `fuzzy_candidate_cutoff=50`، `min_query_length=3`، `min_fuzzy_query_length=4` — هیچ آستانه‌ای برای «بهتر شدن اعداد» تغییر نکرد.
- `labels.csv` و `splits.csv` قفل مانده‌اند؛ `--force` روی split اصلی استفاده نشد؛ **split اجرا نشد**.
- ۴۴ تست قدیمی بدون هیچ تغییر یا تضعیف پاس‌اند.
- متن خام OCR هیچ‌وقت تغییر یا حذف نمی‌شود؛ اصلاحات فقط به‌صورت variant اضافه‌اند و نگاشت رقم‌به‌حرف لاتین به توکن‌های فارسی اعمال نمی‌شود.
- رفتار «فقط پیشنهاد، تأیید با کاربر» و ممنوعیت توصیه‌ی پزشکی محفوظ است.
- قرارداد API سازگار به عقب است (فیلدهای جدید همه optional/additive).

### محدودیت‌های شناخته‌شده (Known Issues)

- عکس‌های واقعی ۱۹۲ ردیفی در مخزن نیستند → ارزیابی رسمی tuning/test هنوز اجرا نشده؛ اعداد بالا از ارزیابی smoke روی ۲ عکس واقعی موجود و تصاویر مصنوعی می‌آیند.
- مدل عربی حدود ۱.۷–۱.۹ برابر مدل انگلیسی کندتر است؛ روی ماشین توسعه‌ی واقعی یک بار `scripts/benchmark.py` اجرا شود؛ اگر میانگین از ۶ ثانیه گذشت، طرح دو-موتوره جایگزین شود (مستند در README).
- چاپ فارسیِ کوچک/خمیده (روی فویل test1.jpg) برای چشم خواناست ولی OCR آن را نمی‌خواند.
- در یک ناحیه‌ی OCR که هر دو الفبا در یک خط چاپ شده‌اند، فقط الفبای غالب نگه داشته می‌شود.
- ارقام فارسی ۰-۹ گاهی حذف می‌شوند (روی تطبیق نام اثر ندارد).
- رونویسی‌های پیشنهادی (`aliases_proposed.csv`) حدس ماشین‌اند و باید روی عکس واقعی تأیید شوند.

---

## [1.0.0] — نسخه‌ی اولیه

- پایپ‌لاین کامل تشخیص نام دارو از عکس (فقط انگلیسی): اعتبارسنجی عکس → پیش‌پردازش → OCR با PaddleOCR (`PP-OCRv5_mobile_det` + `en_PP-OCRv3_mobile_rec`) → نرمال‌سازی → تطبیق دقیق/تقریبی (RapidFuzz) → رتبه‌بندی → تصمیم آستانه‌ای (SUGGESTED/UNKNOWN) → تأیید/ورود دستی.
- بک‌اند FastAPI برای اپ موبایل، دیتاست ۱۹۲ برچسبی (`labels.csv`)، تقسیم قفل‌شده‌ی tuning/test (`make_split.py`)، ارزیابی (`evaluate.py`) و بنچمارک (`benchmark.py`)، دمو تعاملی.
- ۴۴ تست pytest با StubExtractor (بدون OCR واقعی).
