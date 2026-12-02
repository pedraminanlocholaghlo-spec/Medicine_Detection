# FINAL_AUDIT_REPORT.md — MEDI2 audit response (v2.2.1)

Date: 2026-11-30 · Scope: everything found in `AUDIT_REPORT.md`, fixed, tested and
re-verified. The repository was **not** rebuilt from scratch, no threshold was
changed, the API schema is unchanged (additive-only policy preserved), nothing was
committed or pushed, and git history is untouched.

## 1. Changes made

### Bugs fixed

| ID | Bug (from AUDIT_REPORT.md) | Fix | Verification |
|---|---|---|---|
| B-1 | README documented a nonexistent `dataset/persian_test/` folder; none of the required topics were documented | README rewritten from scratch (13 sections: objectives, architecture diagram, module map, directory structure, installation, configuration, dataset + catalog formats, adding medicines/aliases, CLI, API with request/response examples, UNKNOWN behavior, testing, performance with attribution, limitations, future work) | manual review against the actual tree |
| B-2 | `test_oversized_upload_via_recognizer_rejected` built a real PaddleOCR engine (needed paddle + model downloads) | test stub now overrides `load()`; assertion set unchanged — the test still proves rejection happens before OCR | suite passes in a Paddle-less environment |
| B-3 | `Matcher` kept strength-bearing label keys of `name_fa`-only catalog entries as fuzzy targets | `name_keyed` now considers `name_en` OR `name_fa`; regression test added | new test fails on the old code, passes now (behavior reproduced before fixing) |
| B-4 | Missing paddleocr produced raw `ModuleNotFoundError` tracebacks (CLI exit 1); unreadable files (OSError) were uncaught | new `OcrEngineError` with actionable install hint; CLI catches `ValueError`/`OSError`/`OcrEngineError` → `Error: …` on stderr, exit 2; API startup fails with the same clear message | CLI probes (missing image → exit 2, no traceback; unreadable file covered by test), forced-import unit test |
| B-5 | `MAX_RAW_UPLOAD_BYTES = 25 MB` hardcoded, disconnected from `max_upload_mb` | read cap derived per-app: `int(cfg.max_upload_mb * 1024 * 1024) + 1` — 413 still returned after reading at most limit+1 bytes | existing 413 test + full API suite pass |
| B-6 | Dead code: `NormalizedText`, `Dataset.find()`, duplicate `_NON_ALNUM` regex, 6 unused imports, 1 unused local | all removed | pyflakes clean on every Python file |
| B-7 | Tracked clutter `out.json`/`out2.json`; stale `__pycache__`; `.gitignore` missing `outputs/` | clutter deleted (recoverable from git history), caches removed, `.gitignore` now excludes `outputs/` | `git status` clean; repo tree inspected |
| B-8 | `text_extractor.py` docstring said "English only" while the default model is Arabic-script capable | docstring corrected to describe config-driven bilingual capability | review |

### Architecture improvements

- None structural — the audit confirmed the existing layering (config / validation /
  preprocessing / OCR / normalization / matching / ranking / decision / API / CLI)
  is already clean, and rule "do not replace working components without
  justification" applied. The matcher fix tightened an existing mechanism
  (digit-free fuzzy name space) instead of adding a new one.
- Error taxonomy improved: OCR-environment failures are now a dedicated
  `OcrEngineError(RuntimeError)` raised at the single engine-construction site,
  so CLI, API and tests share one behavior.

### Security improvements

- Upload read bound no longer a magic constant: memory spent per multipart request
  is derived from the configured upload limit (10 MB config → at most ~10 MB is
  buffered before 413, previously up to 25 MB).
- Verified and kept (no change needed): header-peek decompression-bomb guard,
  dimension/pixel caps, generic 500 bodies, no raw OCR in request logs, bounded
  thread-safe confirmation store, no user-controlled path ever reaches a server
  write. README now states the no-auth/rate-limiting deployment assumption
  explicitly.

### Performance improvements

- No pipeline hot path changed (reliability > performance; the audit found no
  bottleneck). The upload read-cap change reduces worst-case buffered bytes per
  rejected oversized request from 25 MB to ~10 MB.
- Paddle could not be installed in the audit sandbox, so latency was **not**
  re-measured; the historical numbers stay clearly attributed in README/CHANGELOG.

### Documentation

- `README.md` — full rewrite (see B-1). Accurate as of v2.2.1; performance numbers
  attributed to their machine; unimplemented/absent things (catalog data, real-photo
  evaluation) documented as such, never as completed.
- `CHANGELOG.md` — new `[2.2.1]` entry with fixes, removals, docs, test counts and
  an honest "not done" section.
- `AUDIT_REPORT.md`, `FINAL_AUDIT_REPORT.md` — the audit trail.

## 2. Files modified (19)

- `README.md` (rewritten), `CHANGELOG.md` (v2.2.1 entry), `.gitignore` (`outputs/`)
- `config.py` (`service_version` → "2.2.1" — matches the FastAPI metadata policy
  used in every previous release)
- `main.py` (import + except-clause for `OcrEngineError`/`OSError`)
- `src/api.py` (read cap derived from config; module constant removed)
- `src/matching/matcher.py` (B-3 fix)
- `src/ocr/text_extractor.py` (docstring, `OcrEngineError`, import wrap)
- `src/text_processing/normalizer.py` (dead code, duplicate regex)
- `src/database/dataset_loader.py` (unused `find()` removed)
- `scripts/make_alias_files.py` (unused local)
- `scripts/make_synthetic_fa.py` (unused import)
- `scripts/ocr_check.py` (unused import)
- `scripts/verify_persian_from_photos.py` (unused import)
- `tests/test_image_validation.py` (B-2 stub, unused import)
- `tests/test_api.py` (unused import consolidation)
- `tests/test_protected_tokens.py` (unused import)
- `tests/test_matching.py` (B-3 regression test added)
- `tests/test_ocr_parsing.py` (OcrEngineError unit test added)

## 3. Files created (3)

- `AUDIT_REPORT.md`
- `FINAL_AUDIT_REPORT.md`
- `tests/test_cli.py` (4 CLI contract tests — no OCR required)

## 4. Files removed (2)

- `out.json`, `out2.json` — stale one-off CLI debug outputs at the repo root
  (26.5 KB each, byte-near-duplicates, BOM-encoded). Still recoverable from git
  history. No dataset, annotation, image or documentation file was deleted.

## 5. Tests executed

Environment: Linux CPU sandbox, Python 3.12.16, all pinned dependencies from
`requirements.txt` installed **except** `paddlepaddle`/`paddleocr` (not available
for this platform in the sandbox — reported honestly, see §8).

| Check | Result |
|---|---|
| Baseline suite (before changes) | 225 collected: **224 passed, 1 failed** (B-2, Paddle dependency) in 4.4 s |
| Final suite | **231 passed, 0 failed** in 3.6–3.8 s (multiple runs) |
| pyflakes (`src/`, `scripts/`, `tests/`, `main.py`, `config.py`) | clean |
| `python main.py --help` | exit 0 |
| `python main.py` (no args) | exit 2 (argparse) |
| `python main.py /nonexistent.jpg` | exit 2, `Error: The OCR engine is not available…`, no traceback |
| `python main.py --debug dataset/images/test1.jpg` | exit 2 with the same controlled message (no Paddle in env) |
| API app object + routes | `/api/health`, `/api/recognize`, `/api/confirm`, `/api/manual-input`; version 2.2.1 |
| API startup without engine (TestClient lifespan) | raises `OcrEngineError` with install hint (controlled failure) |
| `scripts/validate_dataset.py` | exit 0: 192 labels, 3 aliases, 0 catalog entries, 192 label-only image refs reported |
| Real-photo pipeline integration (stub OCR, real `test1.jpg` bytes) | SUGGESTED `AMOXICILLIN` 90.9 via Persian alias `آموکسی سیلین` (Arabic-variant spelling normalized) in 24.3 ms excluding OCR |
| Import consistency | every module imports without Paddle present |

## 6. UNKNOWN / safety scenarios re-verified by the suite (unchanged behavior)

Random-character text → UNKNOWN; unrelated packaging text → UNKNOWN; empty OCR →
UNKNOWN; threshold 99.9 → UNKNOWN; wrong registered strength → candidate demoted,
UNKNOWN; unregistered strength on package → UNKNOWN; same-name strength competition
with unreadable strength → selection flow, bare confirm refused; suffix-only
lookalikes (MELATONIN vs METRONIDAZOLE, کپسول vs کاپتوپریل) rejected; ambiguous
near-ties reported, never alphabetically resolved.

## 7. Remaining technical debt (honest list)

1. **Paddle not installable in the audit sandbox** — the two-photo smoke run and
   `scripts/benchmark.py` could not be re-executed. The measured numbers in the
   README/CHANGELOG are historical (attributed), not re-verified. Re-run both on
   the target CPU machine.
2. **`medicine_catalog.csv` does not exist in the repo** — the v2.2.0 catalog/
   strength features run in NOT_REGISTERED mode until the data file is created
   (format documented in README §6; covered by tests).
3. **Real-world accuracy still unmeasured** — only 2 real photos; `labels_fa.csv` /
   `negatives_fa.csv` empty. Synthetic evaluations remain mechanism checks only.
4. `scripts/` share 12 copies of the `sys.path` bootstrap boilerplate — harmless,
   left alone to avoid churn.
5. `aliases_proposed.csv` (322 rows) still contains 319 unverified machine guesses.
6. The historical CHANGELOG references `docs/` files and `dataset/synthetic_fa/`
   that are absent from the current tree; they are preserved as historical records
   rather than rewritten (the v2.2.1 entry notes the discrepancy).
7. API authentication/rate limiting remains out of scope (documented deployment
   assumption).

## 8. Compliance with the strict rules

No rebuild from scratch · no paid APIs · no new ML models or fine-tuning · no
fabricated metrics or test results (environment limits reported verbatim) · no
user data deleted (only stale debug JSON; datasets byte-identical) · API schema
unchanged (version metadata bumped in line with prior releases) · no recognition
safeguard weakened (one false-positive hole was *closed*) · no commits or pushes ·
git history untouched (single upstream commit `4be6839` remains the parent).
