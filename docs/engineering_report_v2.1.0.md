# Engineering Report — Medicine Name Recognition v2.1.0

Date: 2026-11-29 · Branch: `development/v2.1.0` (baseline `75361a1` = v2.0.0
snapshot of the working tree; 12 implementation commits on top).
Environment for all numbers below: Linux x86_64 CPU test machine, Python
3.12.16, paddlepaddle 3.3.1, paddleocr 3.7.0, 4 OCR threads. The Windows
development machine was not available in this session; where that matters it
is called out explicitly.

---

## 1. Executive Summary

v2.1.0 is a full engineering pass over v2.0.0 driven by the previous
technical audit. All 25 audit findings (H-01…H-06, M-01…M-09, L-01…L-10) were
re-verified against the actual code before any change; 21 were fixed, 3 are
partially fixed (one needs real-world data, one needs a human medical
decision, one needs the original dev machine), and one is blocked by missing
data. The test suite grew from 82 to **148 tests (all passing, 89% line
coverage over `src/` + `config.py`)**. Latency was **measured** on the CPU
test machine (average 1466.8 ms, max 3340.5 ms — inside the 6 s budget).
Safety behavior is unchanged in kind and stricter in letter: suggestion-only,
mandatory confirmation, no dataset writes, and the Persian false-positive
path observed by the audit now goes through measured two-gate evidence
checks. Real-world accuracy remains **unvalidated (BLOCKED BY MISSING
DATA)** — this is reported honestly in the README instead of papered over.

## 2. Project Health

| Aspect | Status |
|---|---|
| Tests | 148 passed / 0 failed / 0 skipped (15 third-party deprecation warnings from paddleocr's dependency chain, not project code) |
| Coverage | 89% lines (`pytest --cov=src --cov=config`; 1081 stmts, 123 missed — misses are mostly OCR-engine plumbing that requires Paddle) |
| Locked artifacts | `labels.csv`, `splits.csv`, `test1.jpg`, `test2.jpg` byte-identical to the initial commit (verified via `git diff 079ee94`) |
| Dependencies | Every direct import declared and pinned; fresh-virtualenv install passes the full suite |
| Git hygiene | Work committed in 8 logical commits on the development branch; nothing destructive; `__pycache__` untracked via `.gitignore` |
| Documentation | README rewritten for v2.1.0 (37 sections); v1 and v2.0.0 docs archived; CHANGELOG updated |

## 3. Architecture Changes

No architectural rewrites. The pipeline OCR → Normalization → Query
Generation → Matching → Ranking → Decision → Confirmation is intact. The
v2.1.0 changes are localized:

- `dataset_loader.derive_protected_tokens()` — new, single source of
  protected-token derivation (H-03), consumed by `Matcher`.
- `matcher.build_queries()`/`match()` — pass protected tokens; fuzzy loop
  applies the two-gate safeguard and attaches evidence fields.
- `candidate_ranker.rank_candidates()` — evidence-aware sort, no
  alphabetical term; `ambiguity(ranked, margin)` is now the only ambiguity
  implementation (L-02).
- `pipeline.load()` — alias propagation fixed for injected datasets (M-01).
- `image_processor.peek_image_dimensions()/validate_dimensions()` — header
  peek before decode (M-02); `pipeline._read_image()` uses them.
- `api.py` — inference off the event loop via `run_in_threadpool` behind the
  unchanged `inference_lock` (H-05); generic 500s (L-03); rotated request log
  (L-09).
- `confirmation.py` — lock + explicit state machine (M-06).
- `config.py` — new fields + `validate()` with `ConfigError` (L-05).

## 4. Fixed Audit Findings (per-finding detail)

| ID | Severity | Verified? | Status | Tests added |
|---|---|---|---|---|
| H-01 Accuracy not independently validated | HIGH | yes | **BLOCKED BY MISSING DATA** | — |
| H-02 Persian fuzzy false positives | HIGH | yes (reproduced the audited case class) | **FIXED** | 4 (suffix reject, Persian lookalike reject, initial-letter rescue, override disable) |
| H-03 Important tokens removed | HIGH | yes (B12/B1/D3/V/CO dropped) | **FIXED** | 10 (`tests/test_protected_tokens.py`) |
| H-04 Unsupported ranking winners / alphabetical ties | HIGH | yes (alphabetical term in sort key) | **FIXED** | 5 (`tests/test_ranking_evidence.py`) |
| H-05 Blocking OCR in async endpoint | HIGH | yes (`async def` + blocking call) | **FIXED** | 3 (health-during-OCR, generic 500, concurrent recognize+confirm) |
| H-06 Latency unconfirmed on real machine | HIGH | yes (no recent measurement) | **PARTIALLY FIXED** (measured on test machine; dev machine pending) | benchmark extension (peak RSS) |
| M-01 Injected dataset ignores aliases | MED | yes (`_aliases` only set on config-load path) | **FIXED** | 2 (integration + parity) |
| M-02 Missing image pixel limit | MED | yes | **FIXED** | 11 (`tests/test_image_validation.py`) |
| M-03 Alias generation overwrites data | MED | yes (unconditional write) | **FIXED** | guarded run verified live (exit 3 / `--force`); script-level |
| M-04 Alias/label collisions | MED | partial (2 of 3 checks existed; cross-label collision silently skipped) | **FIXED** | 2 (`DatasetError` with line numbers) |
| M-05 Circular evaluation evidence | MED | yes | **PARTIALLY FIXED** (framing + labels done; independent eval still needs data) | — |
| M-06 Confirmation state management | MED | yes (no lock, no terminal states) | **FIXED** | 12 (`tests/test_confirmation_states.py`) |
| M-07 OCR confidence not considered | MED | yes (single filter, no decision use) | **PARTIALLY FIXED** (experiment executed; default unchanged pending data) | experiment script + report |
| M-08 Label synonyms | MED | yes (4 in-dataset duplicate groups) | **PARTIALLY FIXED** (report generated; human decision pending) | report generator script |
| M-09 Dependency/portability gaps | MED | yes (Pillow undeclared, httpx undeclared, stale pins) | **FIXED** | fresh-venv install test (141 tests at check time) |
| L-01 README drift | LOW | yes | **FIXED** | — |
| L-02 Duplicated ambiguity logic | LOW | yes | **FIXED** | existing suite |
| L-03 Exception details leaked to clients | LOW | yes (`detail=f"Recognition failed: {error}"`) | **FIXED** | generic-500 test asserts no leak |
| L-04 Output dir / evaluation exception handling | LOW | partial (mkdir existed in evaluate.py; Exception not caught) | **FIXED** | robust per-image handling |
| L-05 Missing config validation | LOW | yes | **FIXED** | 4 cases in `test_image_validation.py` |
| L-06 Machine-specific paths in artifacts | LOW | yes (`/home/z/...` in generated JSON) | **FIXED** (0 hits in scanned artifact types) | — |
| L-07 Misleading fuzzy test | LOW | yes (empirically EXACT, name said fuzzy) | **FIXED** | test rewritten + exact-path test separated |
| L-08 Unsafe numpy in OCR parsing | LOW | yes (`ndarray or []` raises) | **FIXED** | 5 (`tests/test_ocr_parsing.py`) |
| L-09 Unbounded request logs / raw serialization | LOW | yes (append-only JSONL) | **FIXED** | rotation implemented; log content audited |
| L-10 Singleton ignores different configs | LOW | yes (`get_recognizer` caches first config) | **FIXED** | guard implemented |

Remaining concerns are consolidated in §19.

## 5. Matching Improvements

- **Protected tokens (H-03).** `derive_protected_tokens()` scans canonical
  labels and VERIFIED aliases for tokens the generic tokenizer would drop
  (single letters, >40% digits, noise-list collisions) and exempts exactly
  those. Measured end-to-end: VITAMIN B12, VITAMIN B1/B6, VITAMIN D3,
  PENICILLIN V, CALCIUM + VITAMIN D and CO-TRIMOXAZOLE now exact-match on
  their full keys; "EXP 2027 500 MG" still produces zero queries.
- **Two-gate fuzzy safeguard (H-02).** Gate 1: common-prefix floor (3
  Latin / 2 Persian). Gate 2: high-evidence override at similarity ≥ 80 for
  candidates with a corrupted first letter — a mode measured on real OCR
  replays (Persian initial-letter dots/drop). Measured behavior:
  MELATONIN→METRONIDAZOLE (54.5) and کپسول→کاپتوپریل (57.1) rejected;
  بروپرانولول→پروپرانولول (90.9) rescued.
- **Evidence ranking (H-04).** Candidates aggregate `support` (distinct
  query keys), `coverage`, `prefix_len`; sort has no alphabetical term;
  equal-evidence ties are flagged ambiguous with alternatives. Equal-score
  ties are always treated as near-ties regardless of margin.
- **Threshold discipline.** `match_threshold` (60), `ambiguity_margin` (5),
  `fuzzy_candidate_cutoff` (50) and `min_*_query_length` are unchanged. No
  number was tuned to improve metrics.

## 6. Persian Recognition and Matching Assessment

Recognition uses the Arabic-script PP-OCRv5 recognizer; Persian *matching*
works through verified aliases (3 rows) with 319 proposed rows awaiting
human verification. Measured on this machine:

- Smoke: test2.jpg → METRONIDAZOLE score 100 via alias متروماکس (EXACT).
  test1.jpg → AMOXICILLIN 60.9 (fuzzy over English fragments; the Persian
  foil print remains unreadable).
- SYNTHETIC Persian (mechanism check, 60 images): verified-aliases-only
  top1 = 0.0667 (unchanged from v2.0.0); with proposed aliases top1 =
  0.9833, suggestion_rate 1.0, **1 incorrect suggestion** (syn_fa_008: truth
  PARACETAMOL suggested ACETAMINOPHEN — an M-08 synonym group; the printed
  spelling استامینوفن IS a licensed synonym of the truth label), 0 UNKNOWN.
  The intermediate strict-prefix variant measured 0.9333 with 4 UNKNOWNs
  (3 of them genuine single-initial-letter OCR corruptions) — that
  measurement motivated the override gate.
- Persian digits ۰-۹ sometimes vanish from OCR output; no effect on label
  matching.
- Honest statement: Persian recognition is NOT "complete because the model
  is Arabic". Small/curved foil printing and first-letter corruption remain
  open problems (README §35).

## 7. Pipeline Improvements

- Injected `Dataset` objects now behave identically to config-loaded ones —
  aliases AND behavior parity regression-tested (M-01).
- No duplicated loading logic: `DatasetLoader` remains the single loader;
  `Matcher` derives protection from its inputs (works for both paths).
- Raw OCR text is still stored verbatim; corrections only add comparison
  variants; Persian tokens never receive the Latin digit→letter map.
- Stage timings unchanged in structure; `evaluation/performance.py` reports
  min/median/p95/max and `under_6_seconds`.

## 8. API and Concurrency Improvements

- `/api/recognize` is `async def` but no longer blocks the event loop:
  inference runs through `run_in_threadpool`; the `inference_lock` still
  serializes PaddleOCR; shared recognizer state is touched only inside the
  lock (H-05). Verified by a test that issues `/api/health` 0.4 s into a
  2 s blocking OCR and asserts a sub-second response, plus a 4-way parallel
  recognize+confirm test.
- 500 responses are generic; the exception text (including paths) goes to
  the server log only (L-03, asserted by test).
- Confirmation: thread-safe state machine; idempotent same-outcome retries;
  contradictory transitions raise (surfaced as 400); REJECTED→MANUAL_ACCEPTED
  is the only legal transition; 5-thread race test (M-06).
- Response contract: unchanged except additive fields
  (`matched_alias`, `script`, `detected_scripts`, `support`, timings).

## 9. Dataset and Alias Improvements

- Loader validation extended: alias key equal to another medicine's
  canonical label now raises `DatasetError` with file + line (M-04).
- `make_alias_files.py`: refuses destructive regeneration when existing
  alias rows (including `verified` flag flips) would be lost; `--force`
  bypasses; verified live (exit 3 on a planted user row) (M-03).
- Proposed aliases remain separate (`verified=no`) and never influence the
  matcher; promotion is a documented human workflow.
- `docs/synonym_taxonomy_report.md` (11 groups, 8 in-dataset) generated by
  `scripts/report_synonyms.py`; no label merged or renamed (M-08).

## 10. Security Improvements

- Image upload path: extension whitelist → byte cap → header dimension/pixel
  caps BEFORE decode → decode validation → min/max re-check on the array.
  Crafted header-only bombs are rejected without decoding (tested).
- `PIL.Image.DecompressionBombError` is converted to a clean `ValueError`
  (API 400), keeping PIL's own guard as defense-in-depth.
- Internal exception details no longer reach clients (L-03).
- Request log is size-rotated and lock-serialized; entries carry
  status/scores/timings only — no raw OCR payloads (L-09).
- Uploaded images are never written to disk; manual input never mutates the
  dataset (M-06, tested).
- Honest gap list (documented in README §33/§34): no TLS, no authentication,
  no rate limiting implemented — deployment responsibilities.

## 11. Testing Results

```
python -m pytest tests -q   →  148 passed, 0 failed, 0 skipped
python -m pytest tests -q --cov=src --cov=config  →  TOTAL 89% (1081 stmts, 123 missed)
```

Suite composition (v2.1.0 deltas): +10 protected-token, +8 ranking/evidence,
+12 confirmation state machine, +11 image validation, +5 OCR parsing
robustness, +4 API concurrency/error contract, +3 alias collisions/loader,
+2 injected-dataset integration, +2 config validation, plus rewritten
fuzzy-alias test (L-07). Mocked OCR everywhere; no test needs the Paddle
model; the real-OCR evidence comes from the evaluation/benchmark runs below.
Mocked tests do NOT validate real OCR accuracy — that is stated, not implied.

## 12. Evaluation Results

| Evaluation | Scope | Result | Status |
|---|---|---|---|
| Smoke, repo photos | test1/test2 | AMOXICILLIN 60.9 · METRONIDAZOLE 100 (alias) | mechanism evidence |
| SYNTHETIC FA, verified aliases | 60 images | top1 0.0667, unknown 0.9333 | mechanism evidence |
| SYNTHETIC FA, proposed aliases | 60 images | top1 0.9833, 1 incorrect (synonym), 0 unknown | mechanism evidence (circular by construction) |
| Independent real-world (tuning/test split + negatives) | 0 images available | — | **BLOCKED BY MISSING DATA** |

The tuning/test split remains frozen and untouched; the negative schema and
the full metric set (top-1/3/5, accuracy-on-suggestions, incorrect-rate,
correct-UNKNOWN, false-suggestion, latency) are implemented and run as soon
as photos exist. No real-world sample or ground-truth label was fabricated.

## 13. Performance Results

`scripts/benchmark.py --runs 5` over 4 representative images (real photos +
2 synthetic), model preloaded, Linux CPU test machine:

| metric | value |
|---|---|
| startup (model + dataset) | 2579.5 ms (measured once, separate) |
| average total | 1466.8 ms |
| median | 1088.0 ms |
| max / p95 | 3340.5 ms |
| stage average: ocr | 1432.0 ms |
| stage average: matching+ranking | ≈ 5 ms |
| peak RSS | 767.9 MB |
| under 6 s budget | 100% of runs |

Full report: `outputs/performance_report_v2.1.0.json`. **The Windows
development machine must re-run this benchmark for the final latency
record**; numbers from different machines are not comparable.

## 14. Documentation Changes

- `README.md` — complete rewrite for v2.1.0: 37 numbered sections covering
  objectives, capabilities, limits, architecture, models, languages,
  preprocessing, normalization, Persian processing, tokenization, aliases,
  matching/ranking/ambiguity/decision, configuration reference, dataset,
  alias management, installation, execution, API + examples, confirmation,
  testing, evaluation methodology, negative dataset, benchmark, security,
  deployment, known limitations, technical decisions, roadmap.
- `docs/README_v1.md` — v1 README preserved verbatim (from git history).
- `docs/README_v2.0.0.fa.md` — v2.0.0 Persian README preserved verbatim.
- `CHANGELOG.md` — English v2.1.0 entry (Keep-a-Changelog style) + retained
  history.
- `docs/synonym_taxonomy_report.md` — M-08 review material (generated).

## 15. Versioning Changes

- `config.service_version = "2.1.0"`; FastAPI `version` reads it (single
  source of truth).
- README, CHANGELOG, engineering report all carry the version.
- No package metadata added (project stays a plain Python application).
- Git: `development/v2.1.0` branch; 11 commits from baseline `75361a1`;
  v2.0.0 snapshot preserved as the first commit on the branch.

## 16. Files Modified (code + docs, v2.0.0 baseline → HEAD)

`config.py`, `main.py`, `requirements.txt`, `README.md`, `CHANGELOG.md`,
`src/api.py`, `src/pipeline.py`, `src/database/dataset_loader.py`,
`src/matching/matcher.py`, `src/matching/candidate_ranker.py`,
`src/decision/decision_engine.py`, `src/decision/confirmation.py`,
`src/preprocessing/image_processor.py`, `src/ocr/text_extractor.py`,
`scripts/benchmark.py`, `scripts/evaluate.py`,
`scripts/evaluate_synthetic_fa.py`, `scripts/make_alias_files.py`,
`tests/test_matching.py`, `tests/test_aliases.py`, `tests/test_api.py`,
`tests/test_pipeline.py`, plus regenerated `outputs/*` report artifacts.
(56 files changed in total including tests and outputs; see
`git diff --stat 75361a1..HEAD`.)

## 17. Files Created

`tests/test_protected_tokens.py`, `tests/test_ranking_evidence.py`,
`tests/test_confirmation_states.py`, `tests/test_image_validation.py`,
`tests/test_ocr_parsing.py`, `scripts/experiment_confidence.py`,
`scripts/report_synonyms.py`, `docs/synonym_taxonomy_report.md`,
`docs/engineering_report_v2.1.0.md` (this file), `docs/README_v1.md`,
`docs/README_v2.0.0.fa.md`, `.gitignore`,
`outputs/performance_report_v2.1.0.json`,
`outputs/eval_synthetic_fa_verified_v2.1.0.json`,
`outputs/eval_synthetic_fa_proposed_v2.1.0.json`,
`outputs/experiment_confidence.json`.

## 18. Files Preserved (verified byte-identical to the initial commit)

- `dataset/annotations/labels.csv` (192 canonical labels) — `git diff
  079ee94` empty.
- `dataset/annotations/splits.csv` (locked tuning/test split) — `git diff`
  empty; never regenerated; `--force` never used.
- `dataset/images/test1.jpg`, `dataset/images/test2.jpg` (the only real
  photos) — `git diff` empty.
- All original OCR raw outputs (`outputs/raw_*.json`) — untouched.
- 44 v1 tests survive inside the 148 (none weakened; two were *updated* to
  encode intended new behavior — the AMPICILLIN lookalike case now follows
  the two-gate rule, and the ambiguity call signature follows the L-02
  consolidation).

## 19. Unresolved Issues

1. **H-01 / M-05 (BLOCKED BY MISSING DATA):** real-world accuracy unknown.
   Needed: real photos for the 192 labels (tuning + test), negative samples,
   then `make_split.py` → tune on tuning → run test once. The tools are
   ready; the data is not.
2. **M-08 (human decision):** synonym groups (ACETAMINOPHEN/PARACETAMOL,
   THIAMINE/VITAMIN B1, CYANOCOBALAMIN/VITAMIN B12,
   CHOLECALCIFEROL/VITAMIN D3 + external synonyms) need a domain decision;
   until then a synonym-printed package can suggest the sibling label of the
   same molecule (counted incorrect by the strict metric).
3. **M-07 (needs tuning data):** confidence-aware thresholds designed and
   replay-tested; production default (0.30) unchanged until independent
   tuning evidence exists.
4. **H-06 (needs the dev machine):** final latency record must come from
   `scripts/benchmark.py` on the Windows development machine; cross-machine
   OCR variance is measured and documented (same image read perfectly in
   v2.0.0's session, misread in its first letter here).
5. **Deployment controls (TLS/auth/rate limiting)** are not implemented and
   are not claimed anywhere.
6. Third-party deprecation warnings (pyparsing via paddleocr chain) — no
   action needed in this project; watch upstream.

## 20. Production Readiness Assessment

**Not production-ready as a medical tool — honestly and deliberately.**

- Engineering readiness: good — 148 green tests, 89% coverage, typed
  modular code, guarded dataset tooling, measured latency within budget,
  explicit failure modes (UNKNOWN) and a safe confirmation workflow.
- What blocks production use, in order: (1) independent real-world
  evaluation on both positives and negatives does not exist; (2) synonym
  taxonomy needs a medical-domain decision; (3) deployment controls
  (TLS/auth/rate limiting) are unimplemented; (4) final latency sign-off on
  the development machine pending.
- The system is honest by construction: suggestion-only, confirmation
  mandatory, scores are similarities not probabilities, no dataset
  self-learning, UNKNOWN preferred over unsupported suggestions. Passing
  unit tests is NOT claimed to equal real-world accuracy anywhere in the
  documentation.
