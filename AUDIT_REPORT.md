# AUDIT_REPORT.md — MEDI2 Complete Engineering Audit

Date: 2026-11-30 · Auditor: independent re-audit of the repository as cloned from
`pedraminanlocholaghlo-spec/medi2` (single commit `4be6839`, tree clean).

Every claim below was verified against the actual source files and by executing the
test suite, static analysis and CLI/API probes in a Linux CPU sandbox
(Python 3.12.16, all pinned dependencies from `requirements.txt` installed **except**
`paddlepaddle`/`paddleocr`, which are not present in the audit environment).

---

## 1. Repository architecture

```
medi2/
├── main.py                     CLI entry point (recognize / --serve)
├── config.py                   All tunables + Config.validate() fail-fast
├── src/
│   ├── pipeline.py             MedicineRecognizer: orchestrates all stages, model reuse
│   ├── api.py                  FastAPI app factory (recognize / confirm / manual-input / health)
│   ├── preprocessing/image_processor.py   header peek, decode, limits, resize, optional enhancement
│   ├── ocr/text_extractor.py   PaddleOCR wrapper (engine built once, raw output retained)
│   ├── ocr/text_detector.py    TextRegion, geometry (same row / stacked / RTL pairing)
│   ├── text_processing/normalizer.py      EN+FA normalization, compact keys, OCR-confusion variant
│   ├── text_processing/strength.py        strength parsing/comparison (v2.2.0)
│   ├── database/dataset_loader.py         labels.csv / aliases.csv / medicine_catalog.csv loading
│   ├── matching/matcher.py                exact + fuzzy two-stage matching, query building
│   ├── matching/candidate_ranker.py       evidence-aware ranking, ambiguity
│   ├── matching/strength_matcher.py       proximity-based strength assessment (v2.2.0)
│   ├── decision/decision_engine.py        SUGGESTED vs UNKNOWN threshold decision
│   ├── decision/confirmation.py           request state machine (in-memory)
│   └── evaluation/performance.py          StageTimer, PerformanceReport
├── scripts/                    13 offline tools (evaluate, benchmark, dataset makers/validators)
├── tests/                      21 files, 225 tests (stubbed OCR, no model downloads by design)
├── dataset/
│   ├── annotations/            labels.csv (192 unique labels), aliases.csv (3 verified),
│   │                           aliases_proposed.csv (322, verified=no), splits.csv, smoke variants
│   └── images/                 2 real photos (test1.jpg, test2.jpg, 595×1280 JPEG)
├── out.json / out2.json        stale CLI debug outputs (tracked — see §7)
├── README.md                   INCORRECT (see §4.1)
└── CHANGELOG.md                v1.0.0 → v2.2.0 history
```

The layering is genuinely clean: configuration → validation → preprocessing → OCR →
normalization → catalog/matching → ranking → decision → API/CLI. Each module has one
responsibility; the matcher, ranker and decision engine communicate through small
frozen dataclasses (`Query`, `Match`, `Candidate`, `Decision`). No circular imports
exist (`config.py` imports only `src.text_processing.normalizer`, which imports
nothing from `config`; everything downstream receives `Config` instances).

## 2. Current execution flow

1. `main.py` (CLI) or `src/api.create_app()` builds a `Config` (validated at
   construction; invalid values raise `ConfigError` before anything loads).
2. `MedicineRecognizer.load()` loads the dataset (labels → catalog → aliases →
   protected tokens) **once**, then builds the OCR engine **once** (`PaddleOCRExtractor.load()`).
   Both live for the process lifetime; the API serializes inference with
   `inference_lock` and offloads blocking OCR to the threadpool (`run_in_threadpool`).
3. Per request: bytes/path → header peek (`peek_image_dimensions`, Pillow, no decode) →
   dimension/pixel caps → `cv2.imdecode` → `validate_image` (min side, max side, max
   pixels) → resize long side to ≤ 960 px → OCR (`engine.predict`) → regions filtered
   by `ocr_min_confidence` → reading-order sort → query building (per-region tokens +
   adjacent-region combinations, noise filtering, protected tokens, controlled
   OCR-confusion variant) → exact lookup on label/alias/name keys → RapidFuzz fuzzy
   with prefix gate + top-K after the gate → evidence ranking (score, strength status,
   method, region support, query support, coverage, prefix, OCR confidence) → strength
   assessment (MATCH / MISMATCH / NOT_DETECTED / CONFLICT / NOT_REGISTERED, proximity
   tiers SAME_REGION > ADJACENT > PAGE) → `decide()` threshold + ambiguity → JSON.
4. `match_score < 60` or a strength MISMATCH ⇒ `UNKNOWN` (manual input offered).
   Ambiguity within 5 points ⇒ alternatives reported, never silently resolved.
   Unresolved same-name different-strength competition ⇒ `strength_unresolved`,
   bare "confirm" is refused until the user picks one product or types the name.

## 3. Technical strengths (verified, not taken from docs)

- **Fail-fast configuration** with 23 validation checks; every threshold lives in
  `config.py` (verified: no threshold is hardcoded inside `src/` except the API's
  25 MB read cap, §7).
- **Image security chain** is real and tested: extension → byte-size → Pillow header
  peek (decompression-bomb guard converted to `ValueError`) → per-side/pixel caps →
  decode → min-side check. Tests craft patched PNG IHDR headers to prove rejection
  happens *before* full decode. No temp files are written; uploads stay in memory.
- **Model reuse**: the OCR engine and dataset are built exactly once per process
  (verified in `pipeline.load()` / `api.lifespan`); a second `get_recognizer(config)`
  with a different config raises instead of silently rebuilding (L-10).
- **Honest scoring**: `Decision` docstring and README-facing comments state that the
  RapidFuzz score is *not* a calibrated probability; the decision layer treats 60 as a
  text-similarity threshold plus evidence gating, and UNKNOWN is preferred everywhere
  safety is in doubt (mismatch → UNKNOWN regardless of score; unregistered strength
  → UNKNOWN when the package shows a different strength).
- **Persian correctness**: Arabic Yeh/Kaf/Alef variants unified, ZWNJ handled as a
  word boundary, Persian/Arabic-Indic digits mapped, Persian-specific letters kept,
  RTL geometry pairs right-to-left (all covered by `test_normalizer_fa.py` /
  `test_rtl_geometry.py`).
- **Strength is a first-class feature** (v2.2.0): never guessed, never taken from
  dosing text or low-confidence regions, dimension-aware comparison (1 G == 1000 MG,
  IU ≠ MG), wrong-strength candidates demoted below the threshold, and 50 000 IU vs
  1000 IU products never collapse into one answer.
- **Test suite quality** (verified by execution): 224/225 pass in 4.4 s in an
  environment **without** Paddle — OCR is stubbed everywhere except one test
  (the exception is listed as a finding below). Assertions are meaningful: they check
  contract fields, UNKNOWN outcomes, ambiguity flags, ranking order, and that raw OCR
  text never reaches the request log.

## 4. Technical weaknesses / critical bugs

### B-1 (HIGH, documentation): README.md does not describe this project
`README.md` is a 22-line note about `dataset/persian_test/` — a directory that does
not exist in the repository. None of the required topics (overview, architecture,
installation, dataset format, how to add labels/aliases, API examples, testing,
performance, limitations) are documented. Additionally, the CHANGELOG (L-01, v2.1.0)
claims `docs/README_v1.md`, `docs/README_v2.0.0.fa.md` and
`docs/synonym_taxonomy_report.md` exist — the `docs/` directory does not exist in the
repo, and the v2.0.0 entry references `dataset/synthetic_fa/` (62 images + manifest)
which is also absent. The docs claims are stale relative to the actual tree.

### B-2 (HIGH, testing): one "unit" test silently requires PaddleOCR + model downloads
`tests/test_image_validation.py::test_oversized_upload_via_recognizer_rejected`
subclasses the *real* `PaddleOCRExtractor` and does not override `load()`, so the
pipeline's model load constructs a live `PaddleOCR` engine. Consequences (verified):
with Paddle absent the test fails with `ModuleNotFoundError`; with Paddle present it
would fetch/initialize real models on first run. This violates the project rule
"ordinary unit tests must not require downloading large OCR models".

### B-3 (MEDIUM, correctness): fuzzy-target exclusion ignores `name_fa`-only catalog entries
`Matcher._fuzzy_targets` drops a strength-bearing label key when
`compact_key(entry.name_en)` exists (so digits/units don't dilute name similarity),
but checks only `name_en`. A catalog entry with **only** `name_fa` keeps its
strength-bearing label key (e.g. `داروABC500MG`) as a fuzzy target. Reproduced
directly: `fuzzy targets: ['داروABC500MG', 'داروایبیسی']`. A Persian OCR query can
therefore fuzzy-match against a digit-polluted key — exactly the dilution the
mechanism was built to prevent.

### B-4 (MEDIUM, robustness): missing OCR engine produces a raw traceback
Neither `main.py` nor `src/api.py` translates an OCR-engine import failure into a
controlled error. In an environment without `paddleocr`, `python main.py img.jpg`
crashes with a bare `ModuleNotFoundError` traceback (verified) and the API lifespan
would abort with the same. A clear, actionable message ("install paddlepaddle /
paddleocr") is required; the CLI must also catch `OSError` (e.g. unreadable image
file → `PermissionError`) so file-system problems exit with a message instead of a
traceback.

### B-5 (MEDIUM, API consistency): hardcoded 25 MB upload read cap
`MAX_RAW_UPLOAD_BYTES = 25 * 1024 * 1024` in `src/api.py` is disconnected from
`Config.max_upload_mb` (10 MB default). The bound is a good DoS protection (starlette
spools large bodies to disk), but the magic number belongs in configuration or must
be derived from `max_upload_mb`.

### B-6 (LOW, dead code): unused public API and duplicate definitions
- `NormalizedText` dataclass in `normalizer.py` — defined, never used anywhere.
- `Dataset.find()` — defined, never used.
- Duplicate regex: `_NON_ALNUM` is identical to `_NON_KEEP` in `normalizer.py`.
- Unused imports: `numpy` in `scripts/verify_persian_from_photos.py`, `sys` in
  `scripts/make_synthetic_fa.py`, `json` in `scripts/ocr_check.py`, `io` in
  `tests/test_image_validation.py`, `Dataset` in `tests/test_protected_tokens.py`,
  `import time as _time` (shadowing an unused top-level `import time` variant) in
  `tests/test_api.py`.
- Unused local `planned_proposed` in `scripts/make_alias_files.py`.

### B-7 (LOW, hygiene): repository clutter is committed
`out.json` and `out2.json` (26 KB each, UTF-8 BOM, byte-near-duplicates of one CLI
debug run) are tracked at the repo root. `__pycache__/` directories exist in the
working tree (correctly ignored by git but stale). `.gitignore` does not exclude the
runtime `outputs/` directory, so `requests.jsonl` request logs would be committed on
the first API run.

### B-8 (LOW, observability): stale/misleading docstring
`src/ocr/text_extractor.py` module docstring says "(English only)" while the
configured default recognition model is `arabic_PP-OCRv5_mobile_rec` (Persian/Arabic
capable). Misleading for new engineers.

## 5. Security issues

Verified positively (no issue found in these areas):

- **Decompression bombs**: header peek before decode + `Config.max_image_dimension`
  (10 000 px) + `Config.max_image_pixels` (30 MP) + PIL's own bomb guard converted to
  a clean `ValueError`. Tested with crafted IHDR headers.
- **Path traversal**: no user-supplied path is ever joined into a server write path.
  The upload filename is used only for the extension check and a log field (never for
  storage); recognition input is the raw byte stream. CLI takes explicit paths from
  the operator.
- **Information disclosure**: HTTP 500 bodies are generic ("Recognition failed due to
  an internal error"); exception text goes to the server log only (verified in code
  and by `test_internal_error_returns_generic_message`). The request log never
  contains raw OCR text (verified by `test_request_log_never_contains_raw_ocr_text`).
- **Input limits**: extension allow-list (.jpg/.jpeg/.png), 10 MB upload cap with 413,
  read cap bounding multipart spooling, inference serialized by a lock, request
  logging size-rotated under a lock, confirmation store bounded (500 entries, oldest
  evicted) and thread-safe.
- **Medical safety**: the system never prescribes, never recommends dosage, never
  updates the dataset from user input (`dataset_updated` always `False`), refuses
  bare confirmation when strength is unresolved, and prefers UNKNOWN on any
  contradiction.

Remaining hardening suggestions (not fixed unless noted): the API has no
authentication/rate limiting — acceptable for the intended on-premise/LAN deployment
of the Nabz app, but worth stating in the README (done in the rewrite).

## 6. Performance issues

- Per the CHANGELOG's measured numbers (Linux CPU, paddle 3.3.1 / paddleocr 3.7.0,
  20 runs / 4 images): mean ≈ 1.47 s, median ≈ 1.09 s, max ≈ 3.34 s — within the 6 s
  budget. These numbers could **not** be re-measured in the audit sandbox (no Paddle
  wheel); they are quoted as historical, clearly attributed, not re-verified.
- Structural risks checked and found sound: engine built once, threads capped at 4,
  doc-unwarping/orientation models disabled, enhancement off by default, resize to
  ≤ 960 px before OCR, fuzzy search limited by cutoff + prefix gate + top-K, request
  logging cheap and rotated, confirmation store bounded.
- `Dataset.find()` is a linear scan but is unused; `ConfirmationService` eviction is
  O(n) at n=500 — negligible.

## 7. Test coverage assessment

Executed baseline: **225 collected, 224 passed, 1 failed** (`B-2`, environment
dependent) in 4.4 s — no Paddle needed for the rest, which is exactly the intent.

Coverage by required area (test file → what it actually asserts):

| Area | Tests | Verdict |
|---|---|---|
| Configuration | `ConfigError` cases (bad threshold, negative MB, tiny min side, post-hoc override) | adequate |
| Image validation | valid JPG/PNG, empty bytes, corrupted JPEG, truncated PNG, patched-header oversized, pixel overflow, min side, extension, missing file | strong |
| Preprocessing | resize/enhancement covered indirectly via pipeline contract (`preprocess_ops`) | adequate |
| OCR parsing | numpy arrays, empty/missing fields, None scores, malformed boxes, JSON-safe raw output | strong |
| EN normalization | case, punctuation, compact keys, controlled 0→O corrections, tokenizer noise rules | adequate |
| FA normalization | Yeh/Kaf/maksura, hamza, marbuta, ZWNJ, digits, diacritics/tatweel/ZWJ, Persian letters kept, noise tokens, mixed script | strong |
| Exact matching | 100-score contract, alias → canonical, dedup, split-name geometry | strong |
| Fuzzy matching | typo hits, prefix gate rejects MELATONIN/METRONIDAZOLE and کپسول/کاپتوپریل, override rescues single-letter FA corruption, top-K after gate | strong |
| Alias matching | loader validation incl. collisions and multi-target families, exact/fuzzy alias paths, RTL pairing | strong |
| Strength extraction | units/spellings/FA words/digits, ranges refused, pack volume refused, dosing text refused, concentrations, glued tokens, separators | strong |
| Strength matching | MATCH/MISMATCH/NOT_DETECTED/CONFLICT, proximity tiers, unit conversion, Persian digits | strong |
| Unknown detection | random chars, unrelated regions, threshold 99.9, wrong strength, unregistered strength, empty OCR | strong |
| Confidence/decision | ambiguity, alternatives, requires_selection, threshold contract | strong |
| API validation | 415/413/400/404 codes, contract fields, generic 500, health during blocking OCR, log privacy | strong |
| Error handling | confirmation state machine incl. race tests, bounded store | strong |
| End-to-end | pipeline contract, injected-vs-loaded dataset parity, new-medicine-by-files-only | strong |

Gaps found: no test asserts that a *Persian-only* catalog entry behaves like an
English-named one (the B-3 hole); no unit test covers the CLI exit codes; no test
covers the API lifespan failure path when the OCR engine cannot load (B-4). Both are
added during the refactor.

## 8. Prioritized action plan

1. **P0 — README.md full rewrite** (B-1): document the real architecture, dataset
   contract, catalog format, alias workflow, API with request/response examples,
   UNKNOWN behavior, testing, performance (attributed), limitations; mark the
   historical CHANGELOG references to absent directories as historical.
2. **P0 — Fix B-2**: override `load()` in the test's stub extractor so the
   oversized-header test never builds a Paddle engine.
3. **P1 — Fix B-3**: exclude strength-bearing label keys from fuzzy targets when
   `name_fa` (as well as `name_en`) provides a searchable name key; add a regression
   test.
4. **P1 — Fix B-4**: translate engine import failure into a clear `RuntimeError`
   (CLI/API both benefit); catch `OSError` in `main()` for clean exit codes.
5. **P1 — Fix B-5**: derive the upload read cap from `Config.max_upload_mb`.
6. **P2 — Dead code (B-6)**: remove `NormalizedText`, `Dataset.find()`, merge the
   duplicate regex, drop unused imports/locals.
7. **P2 — Hygiene (B-7)**: delete `out.json`/`out2.json` (recoverable from git
   history), remove `__pycache__`, add `outputs/` to `.gitignore`.
8. **P2 — Docs**: fix the stale "(English only)" docstring (B-8); add the missing
   CHANGELOG Testing section for v2.2.0; add a v2.2.1 entry describing this audit.
9. **P3 — Re-benchmark on a machine with Paddle** (cannot be done in this sandbox);
   keep thresholds unchanged.

## 9. Claims in the repository that were checked

- "143 tests (all passing)" (v2.1.0 CHANGELOG) — plausible historically; the current
  suite has 225 tests, and 224 pass without Paddle (B-2 accounts for the one failure).
- Thresholds unchanged (60 / 5 / 50 / cutoff 50 / min lengths) — verified in
  `config.py` and asserted by tests.
- "raw OCR text never modified" — verified: `ocr_corrected` only produces an
  additional search variant; `detected_texts`/`raw_ocr` keep engine output.
- "no automatic dataset learning" — verified in `confirmation.py`.
- smoke results test1→AMOXICILLIN 60.9, test2→METRONIDAZOLE 100 — **not re-verified**
  (no Paddle in the audit environment); quoted from CHANGELOG only.
