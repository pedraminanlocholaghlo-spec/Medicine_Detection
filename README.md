# Medicine Name Recognition v2.1.0

OCR-based **medicine name suggestion** for a mobile app backend. The system
reads a photograph of a medicine box or blister pack, extracts text, matches
it against a locally registered label list (English canonical names + Persian
aliases) and returns a **suggestion the user must confirm** — or UNKNOWN.

> **This is not a medical device.** The output is a spelling-level suggestion
> to help a human pick the right entry in a form. It never recommends a
> medicine, never infers dosage or treatment, and never accepts a medicine
> without explicit user confirmation. Match scores are text-similarity
> numbers, not probabilities of correctness.

- Version: **2.1.0** (`config.service_version`)
- Historical documentation: [docs/README_v1.md](docs/README_v1.md) (v1),
  [docs/README_v2.0.0.fa.md](docs/README_v2.0.0.fa.md) (v2.0.0, Persian)
- Change history: [CHANGELOG.md](CHANGELOG.md)

## 1. Project introduction

The application sits between a phone camera and a data-entry form. A photo of
packaging is uploaded to a FastAPI endpoint; the server runs PaddleOCR
detection + recognition, normalizes the text (English and Persian rules),
builds candidate queries from tokens and adjacent text regions, matches them
against a locally owned dataset (`dataset/annotations/labels.csv`, 192
canonical labels, plus optional verified Persian aliases), ranks candidates
by evidence and returns a threshold decision: SUGGESTED or UNKNOWN. The user
confirms the suggestion, rejects it, or types the name manually. Manually
entered names are acknowledged for the current request only and are **never**
written to the dataset.

The project is intentionally local: no external medicine database is queried,
no network call leaves the process, and no uploaded photograph is stored.

## 2. Project objectives

1. Reduce typing effort when registering a medicine from its packaging.
2. Stay safe under OCR uncertainty: a correct UNKNOWN is preferable to an
   unsupported suggestion.
3. Keep the medicine vocabulary local, reviewable and human-controlled
   (verified aliases are curated; proposed aliases are never auto-promoted).
4. Behave identically for English and Persian packaging text, with explicit
   documented limits for Persian (see §12 and §35).
5. Preserve a small, testable, dependency-light codebase (143 tests, CPU-only
   OCR, no GPU required).

## 3. System capabilities

- Photo → text: PaddleOCR mobile detector + Arabic-script-capable recognizer,
  CPU-only, one process-lifetime model instance.
- Text → normalized queries: shared normalization authority, noise-token
  filtering with a protected-token mechanism for name fragments (B12, D3, V,
  CO, ب, 12 …).
- Queries → candidates: exact match on labels and verified aliases, then
  RapidFuzz fuzzy match with prefix/high-evidence safeguards.
- Candidates → decision: evidence-aware ranking, ambiguity detection, fixed
  threshold (60) — never auto-tuned on the locked test set.
- Confirmation workflow: confirm / reject / manual input, idempotent retries,
  contradictory transitions rejected.
- JSON API for the mobile app (`/api/health`, `/api/recognize`,
  `/api/confirm`, `/api/manual-input`) plus a CLI and an interactive demo.

## 4. System limitations

- **No validated real-world accuracy.** Independent evaluation is
  BLOCKED BY MISSING DATA: the repository contains only two real photos, the
  negative set is empty and the locked tuning/test split has no images. All
  numbers below are either smoke results on the two repo photos or SYNTHETIC
  mechanism checks (§30).
- Persian recognition is NOT solved by using an Arabic-script recognizer:
  small/curved/foil printing (e.g. the Persian name on `test1.jpg`) is still
  unreadable for OCR, initial letters are frequently corrupted (پ↔ب dots,
  آ↔ا, dropped alef), and Persian digits ۰-۹ are sometimes dropped.
- Synonym labels (e.g. ACETAMINOPHEN vs PARACETAMOL) are distinct canonical
  labels by design; packaging that prints the synonym spelling may produce a
  suggestion pointing at the other label of the same molecule (§23, M-08
  report).
- The matcher only knows the 192 registered labels; anything else is UNKNOWN
  by construction.

## 5. Architecture overview

```
image (bytes/path/ndarray)
   │
   ▼
src/preprocessing/image_processor.py   header peek → dimension limits → decode → resize (960) [+ optional enhancement]
   │
   ▼
src/ocr/text_extractor.py              PaddleOCR predict → parse (numpy-safe) → TextRegion(text, confidence, box, script)
   │
   ▼
src/ocr/text_detector.py               reading order, adjacent pairs (RTL-aware: Persian pairs read right→left)
   │
   ▼
src/matching/matcher.py                tokenize (protected + noise rules) → exact keys → fuzzy (RapidFuzz, 2-gate safeguard)
   │
   ▼
src/matching/candidate_ranker.py       dedup by label, evidence ranking (support/coverage/prefix), ambiguity list
   │
   ▼
src/decision/decision_engine.py        threshold decision SUGGESTED / UNKNOWN (+ ambiguous flag)
   │
   ▼
src/decision/confirmation.py           thread-safe confirmation state machine (no dataset writes)
   │
   ▼
src/api.py                             FastAPI surface; inference runs in the threadpool behind an inference lock
```

Single normalization authority: `src/text_processing/normalizer.py`. The
matcher never re-implements normalization. Raw OCR text is stored verbatim in
results; corrections only produce *additional* comparison variants.

## 6. Directory structure

```
config.py                        all tunables + validation (ConfigError)
main.py                          CLI: recognize an image / serve the API
src/
  api.py                         FastAPI app factory, request log (rotated)
  pipeline.py                    MedicineRecognizer: model + dataset + stages
  preprocessing/image_processor.py
  ocr/text_extractor.py          PaddleOCR wrapper (+ raw output for debugging)
  ocr/text_detector.py           TextRegion, boxes, adjacency, reading order
  text_processing/normalizer.py  normalization/tokenization (EN + FA)
  database/dataset_loader.py     labels.csv/aliases.csv loading + validation + protected tokens
  matching/matcher.py            queries, exact/fuzzy matching, safeguards
  matching/candidate_ranker.py   evidence ranking + ambiguity
  decision/decision_engine.py    threshold decision
  decision/confirmation.py       confirmation/manual-input state machine
  evaluation/performance.py      stage timer + performance summary
scripts/                         make_split / evaluate / benchmark / synthetic-FA tooling /
                                 alias generation (M-03 guarded) / synonym report / confidence experiment
dataset/annotations/             labels.csv (LOCKED), splits.csv (LOCKED), aliases.csv (verified),
                                 aliases_proposed.csv (verified=no), labels_fa.csv + negatives_fa.csv (empty templates)
dataset/images/                  test1.jpg, test2.jpg (the only real photos)
dataset/synthetic_fa/            62 SYNTHETIC Persian images + manifest.csv (mechanism checks)
dataset/persian_test/            drop zone for future real Persian photos (currently a README)
docs/                            README_v1.md, README_v2.0.0.fa.md, synonym_taxonomy_report.md
outputs/                         generated reports (never required at runtime)
tests/                           143 pytest tests (stubs; no OCR model needed)
```

## 7. OCR detection model

`PP-OCRv5_mobile_det`, running on the 960 px image
(`ocr_det_limit_side_len = 960`, `ocr_det_limit_type = "max"`), 4 CPU
threads, mkldnn disabled (crashes on this Paddle build). Detection config was
measured on the target machine and is deliberately unchanged in v2.1.0.

## 8. OCR recognition model

`arabic_PP-OCRv5_mobile_rec` — the official PaddleOCR Arabic-script
recognition model (covers Arabic, Persian, Urdu, Uyghur and Latin). Chosen in
v2.0.0 after a measured comparison (see docs/README_v2.0.0.fa.md §2): it reads
English drug names as well as the English-only model while also reading
Persian. Cost: ~1.7-1.9× the English model's latency on the test machine —
still far below the 6 s budget (§32). Revert to `en_PP-OCRv3_mobile_rec` in
`config.py` for English-only deployments.

## 9. Supported languages

- English/Latin: full support (unchanged since v1).
- Persian/Farsi: normalization, protected tokens, verified-alias matching,
  RTL geometry and manual input. Recognition quality depends on print size
  and quality (see §12, §35).
- Other Arabic-script languages ride along through the recognizer but are
  untested and unsupported.

## 10. Image preprocessing

1. Header peek (Pillow) — dimensions read WITHOUT decoding; files above
   `max_image_dimension` (10000 px/side) or `max_image_pixels` (30 MP) are
   rejected before any pixel is decoded (M-02, decompression-bomb guard).
2. Decode (OpenCV, `IMREAD_COLOR`).
3. Validation: 3-channel image, min side ≥ 120 px, max limits re-checked on
   the decoded array.
4. Resize long side to ≤ 960 px (always), optional CLAHE + sharpen
   (`enable_enhancement`, default off).

## 11. Text normalization

`normalize_text()`: NFKC, uppercase, punctuation → space, whitespace
collapse; keeps `A-Z0-9` and the Arabic-script ranges (including پ چ ژ گ ک ی).
`compact_key()`: letters+digits only. ASCII input yields byte-identical output
to the v1 implementation (regression-tested). The controlled OCR-correction
variant (0→O, 1→I, 5→S, 8→B) is applied only to mostly-alphabetic Latin
tokens ≥ 4 chars — never to Persian tokens, never to the stored raw text.

## 12. Persian text processing

- Arabic Yeh ي/ى → Persian ی, Kaf ك → ک, ة → ه, hamza forms أ إ ٱ → ا (آ kept
  distinct), diacritics/tatweel/ZWJ removed, ZWNJ treated as a space.
- Persian ۰-۹ and Arabic-Indic ٠-٩ digits → ASCII.
- Persian noise vocabulary (dosage forms, packaging/regulatory words) is
  ignored at token level; protected tokens (from labels + verified aliases)
  survive the filters so strength tokens like ب 12 match.
- RTL geometry: same-row Persian pairs are ordered right→left before joining;
  split names (one row or two stacked lines) re-join; distant regions never
  concatenate.
- Known Persian OCR failure modes (measured): initial-letter corruption
  (پ→ب, آ→ا, dropped ا/ی), which motivated the high-evidence fuzzy override
  (§16); small curved foil printing unreadable (`test1.jpg`'s Persian name).

## 13. Tokenization

`tokenize(text, ignored, protected)` drops: ignored noise tokens (units,
packaging, regulatory words — EN + FA sets), single characters, and
mostly-digit tokens (> 40% digits). PROTECTED tokens — derived from canonical
labels and VERIFIED aliases only (H-03) — bypass all three rules, so
"VITAMIN B12" keeps B12, "PENICILLIN V" keeps V and "CO-TRIMOXAZOLE" keeps CO
while "EXP 2027" and "500" still vanish. Queries are built from single
tokens, adjacent pairs and short full sequences; the whole page is never
blindly concatenated.

## 14. Alias architecture

- `aliases.csv` — VERIFIED rows only (currently 3, evidence documented in the
  repo). Loaded by default.
- `aliases_proposed.csv` — 319 machine-proposed rows (`verified=no`) for all
  192 labels. NEVER loaded into the matcher; promotion into
  `aliases.csv`/`VERIFIED` requires human verification against real photos.
- Alias matching returns the CANONICAL English label and the alias display
  form (`matched_alias` field).
- Validation at load: unknown canonical label, alias→two different labels,
  alias equal to another medicine's label — all raise `DatasetError` with the
  file line number (M-04).
- `scripts/make_alias_files.py` regenerates both files and REFUSES to
  overwrite user-verified rows without `--force` (M-03).

## 15. Exact matching

Compact query key == label key or verified-alias key → score 100.0, method
EXACT. Alias keys identical to their own canonical key are skipped (the label
path already covers them); keys identical to a DIFFERENT medicine's label are
rejected at load time. Exact hits carry full evidence (coverage 1.0,
prefix = key length).

## 16. Fuzzy matching

RapidFuzz `fuzz.ratio` (0..100) over label + alias keys, cutoff
`fuzzy_candidate_cutoff` = 50, per-query top-5. Two safety gates (v2.1.0):

1. **Prefix gate**: the query key must share ≥ `fuzzy_min_common_prefix`
   (3, Latin) or `fuzzy_min_common_prefix_fa` (2, Persian) leading characters
   with the target — suffix-only lookalikes (drug-name endings) are rejected.
2. **High-evidence override**: `fuzzy_prefix_override_score` = 80 — a
   candidate with similarity ≥ 80 is kept even without the prefix, because
   near-identical keys cannot be a suffix collision. This gate was calibrated
   on real OCR replays: Persian OCR often corrupts ONLY the first letter
   (پ→ب dots, آ↔ا, dropped alef) which zeroes the prefix on an otherwise
   near-identical word (measured 90.9); the audited dangerous pairs stay
   rejected (MELATONIN→METRONIDAZOLE 54.5; کپسول→کاپتوپریل 57.1).

`min_fuzzy_query_length` (4, Latin) and `min_fuzzy_query_length_fa` (6,
Persian) still guard minimum query length. Persian digits ۰-۹ are never
mapped to letters (that Latin digit→letter correction is not applied to
Arabic-script tokens).

## 17. Candidate ranking

Per canonical label: strongest match kept (score → EXACT → coverage →
prefix → confidence), `support` = number of distinct query keys that hit the
label. Order: score ↓, EXACT first, support ↓, coverage ↓, prefix ↓,
confidence ↓. **No alphabetical term** (H-04): when evidence is truly
indistinguishable the candidates keep their OCR-order and the decision
reports them as ambiguous. The additive `support` field is exposed in the
candidate payload.

## 18. Ambiguity handling

Single implementation (`candidate_ranker.ambiguity(ranked, margin)`): the top
candidate is flagged ambiguous when a second candidate is within
`ambiguity_margin` (5.0) — including exact score ties regardless of margin.
An ambiguous result keeps `status = SUGGESTED` (user confirmation is already
mandatory) and lists `alternatives`; UNKNOWN is produced when the top score
is below the threshold or nothing matched.

## 19. Decision engine

`decide()`: best candidate score ≥ `match_threshold` (60.0, unchanged since
v1, never tuned on the test set) → SUGGESTED with
`user_confirmation_required = true`; otherwise UNKNOWN with
`manual_input_required = true`. The score is a RapidFuzz similarity, NOT a
probability; the decision is suggestion-only.

## 20. Full processing pipeline

`MedicineRecognizer.recognize()` stages (timed, reported in every result):
image_loading → preprocessing → ocr → normalization → exact_matching →
fuzzy_matching → ranking → decision. Total time is the sum of the stages.
The same pipeline serves the CLI, the demo and the API. When a `Dataset` is
injected, it behaves exactly like a config-loaded one — including aliases
(M-01 regression-tested).

## 21. Configuration reference

All in `config.py`; invalid values raise `ConfigError` at startup (L-05).

| Group | Key | Default | Meaning |
|---|---|---|---|
| paths | `labels_path` / `aliases_path` / `images_dir` / `outputs_dir` | repo defaults | dataset locations |
| upload | `allowed_extensions` | .jpg .jpeg .png | accepted upload types |
| upload | `max_upload_mb` | 10.0 | byte-size cap (413) |
| upload | `min_image_side` | 120 | minimum side after decode |
| upload | `max_image_dimension` | 10000 | per-side cap from the header (M-02) |
| upload | `max_image_pixels` | 30,000,000 | total-pixel cap from the header (M-02) |
| preprocess | `max_image_side` | 960 | resize long side |
| preprocess | `enable_enhancement` / `enhancement_ops` | off / clahe+sharpen | optional enhancement |
| ocr | `ocr_det_model` | PP-OCRv5_mobile_det | detector |
| ocr | `ocr_rec_model` | arabic_PP-OCRv5_mobile_rec | recognizer |
| ocr | `ocr_min_confidence` | 0.30 | region floor |
| ocr | `ocr_det_limit_side_len` / `_type` | 960 / max | detection input size |
| ocr | `ocr_num_threads` | 4 | CPU threads |
| matching | `match_threshold` | 60.0 | SUGGESTED threshold (never test-tuned) |
| matching | `fuzzy_scorer` / `fuzzy_candidate_cutoff` | ratio / 50 | fuzzy backend |
| matching | `min_query_length` / `min_fuzzy_query_length` / `min_fuzzy_query_length_fa` | 3 / 4 / 6 | query floors |
| matching | `fuzzy_min_common_prefix` / `_fa` | 3 / 2 | prefix gate (H-02) |
| matching | `fuzzy_prefix_override_score` | 80.0 | high-evidence override (H-02) |
| matching | `ambiguity_margin` | 5.0 | near-tie margin |
| matching | `top_k_per_query` / `max_candidates` / `max_queries` | 5 / 5 / 300 | caps |
| service | `log_requests` / `log_max_mb` / `log_backups` | true / 5 / 1 | request-log rotation (L-09) |
| service | `service_title` / `service_version` | Medicine Name Recognition / 2.1.0 | API metadata |

## 22. Dataset structure

- `dataset/annotations/labels.csv` — **LOCKED**: `image_name,medicine_label`,
  192 unique canonical labels, byte-identical to the initial commit (verified
  by git). Labels are normalized/deduplicated on load.
- `dataset/annotations/splits.csv` — **LOCKED**: frozen tuning/test split
  produced once by `scripts/make_split.py` (`--force` required to replace).
  The split has NO images yet, so it has never been evaluated.
- `dataset/annotations/labels_fa.csv`, `negatives_fa.csv` — header-only
  templates for future real Persian photos and negative samples.
- `dataset/synthetic_fa/` — 62 SYNTHETIC Persian images + manifest (mechanism
  checks only; never part of the test split).

## 23. Alias management

Lifecycle: propose (`make_alias_files.py`) → verify against real photos by a
human → move verified rows into the script's `VERIFIED` list → regenerate
(the M-03 guard refuses destructive regeneration). Loader validation (M-04)
rejects unknown targets, conflicting mappings and label collisions with line
numbers. Questionable entries are NEVER auto-approved or auto-deleted; they
stay in `aliases_proposed.csv` with `verified=no`.

Semantic duplicates (ACETAMINOPHEN/PARACETAMOL, THIAMINE/VITAMIN B1,
CYANOCOBALAMIN/VITAMIN B12, CHOLECALCIFEROL/VITAMIN D3, …) are documented in
[docs/synonym_taxonomy_report.md](docs/synonym_taxonomy_report.md) (11
groups) and require a human medical-domain decision; nothing was merged.

## 24. Installation

```bash
python -m venv venv && source venv/bin/activate    # Windows: venv\Scripts\activate
pip install -r requirements.txt
python -m pytest tests -q                          # 143 tests, no OCR model needed
```

`requirements.txt` pins the versions verified on the Linux CPU test machine
(Python 3.12.16, x86_64): opencv-python-headless 4.13.0.90, numpy 2.1.3,
rapidfuzz 3.14.3, pillow 11.3.0 (header peek, M-02), paddlepaddle 3.3.1,
paddleocr 3.7.0, fastapi 0.128.0, uvicorn 0.44.0, python-multipart 0.0.24,
pytest 9.0.2, httpx 0.28.1. A fresh-venv install of these pins passes the
full suite. On other platforms install the matching Paddle CPU wheels first
(https://www.paddlepaddle.org.cn/install/quick). The first OCR run downloads
the model files to the local Paddle cache (~40 MB) and adds a few seconds.

## 25. Execution methods

```bash
python main.py dataset/images/test1.jpg --debug   # CLI recognition (JSON)
python main.py --serve --port 8000                # API server (uvicorn)
python scripts/demo.py                            # interactive demo
python scripts/benchmark.py --runs 5              # latency benchmark
python scripts/evaluate.py --subset tuning        # evaluation (needs images)
python scripts/evaluate_synthetic_fa.py           # SYNTHETIC Persian check
python scripts/make_alias_files.py [--force]      # regenerate alias files (guarded)
python scripts/report_synonyms.py                 # synonym taxonomy report
python scripts/experiment_confidence.py           # M-07 offline experiment
```

## 26. API documentation

FastAPI, no docs UI (`docs_url=None`). Endpoints:

- `GET /api/health` → status, `ocr_loaded`, `labels_in_dataset`,
  `ocr_model_load_ms`, `threshold`.
- `POST /api/recognize` — multipart `file` (jpg/png ≤ 10 MB). Errors: 415
  wrong type, 413 too large, 400 invalid/oversized image, 500 generic
  internal error (details logged, never returned; L-03). Blocking inference
  runs in the FastAPI threadpool behind an inference lock (H-05); health
  stays responsive during recognition (tested).
- `POST /api/confirm` — `{request_id, accepted, medicine_name?}`.
- `POST /api/manual-input` — `{request_id, medicine_name}` (English or
  Persian letters required; 2-120 chars after normalization).

Response contract (unchanged since v1 except additive fields):

```json
{
  "status": "SUGGESTED",
  "suggested_medicine": "METRONIDAZOLE",
  "match_score": 100.0,
  "matched_text": "متروماکس",
  "detected_texts": ["MetromaX 250", "متروماكس", "..."],
  "user_confirmation_required": true,
  "manual_input_required": false,
  "threshold": 60.0,
  "ambiguous": false,
  "alternatives": [],
  "ocr_confidence": 0.9419,
  "candidates": [
    {"medicine_label": "METRONIDAZOLE", "match_score": 100.0, "matched_text": "متروماکس",
     "ocr_confidence": 0.9419, "matching_method": "EXACT", "matched_alias": "متروماکس",
     "support": 1}
  ],
  "processing_time_ms": 1523.4,
  "timings_ms": {"image_loading": 21.0, "preprocessing": 9.0, "ocr": 1400.0,
                 "normalization": 1.5, "exact_matching": 0.1, "fuzzy_matching": 2.0,
                 "ranking": 0.0, "total": 1433.7},
  "detected_regions": [{"text": "MetromaX 250", "ocr_confidence": 0.9419,
                        "bounding_box": [209, 252, 366, 295], "script": "mixed"}],
  "detected_scripts": ["latin", "persian"],
  "queries_matched": 22,
  "labels_in_dataset": 192,
  "request_id": "1f0c3c2e9ab4"
}
```

UNKNOWN responses carry `suggested_medicine: null`, `match_score: null`,
`manual_input_required: true`. Additive v2.x fields: `matched_alias`,
`script`, `detected_scripts`, `support`, `request_id`, timings.

## 27. API response examples

Suggestion from a verified Persian alias (test2.jpg, real run):

```
status=SUGGESTED  suggested_medicine=METRONIDAZOLE  match_score=100.0
matched_text=متروماکس  matching_method=EXACT  matched_alias=متروماکس
```

Partial English print (test1.jpg, real run):

```
status=SUGGESTED  suggested_medicine=AMOXICILLIN  match_score=60.9
matching_method=FUZZY   (curved foil Persian name unreadable; the English
fragments rescue the match)
```

Unregistered medicine:

```
status=UNKNOWN  suggested_medicine=null  manual_input_required=true
```

## 28. Confirmation workflow

1. `POST /api/recognize` returns a `request_id` and remembers the outcome.
2. `POST /api/confirm {accepted: true}` → CONFIRMED (only when a suggestion
   exists). `accepted: false` → REJECTED; with `medicine_name` it flows
   straight into manual input.
3. `POST /api/manual-input` → MANUAL_ACCEPTED (also allowed after REJECTED).
4. Repeating the same final action is idempotent (safe network retries);
   contradictory transitions (confirm after reject, manual after confirm,
   different name after manual) return 400 (M-06, state-machine tested under
   concurrency).
5. `dataset_updated` is ALWAYS false. Nothing is written to the dataset; no
   photo is stored.

## 29. Testing strategy

143 deterministic pytest tests (v2.1.0; 44 in v1, 82 in v2.0.0). OCR is
stubbed everywhere except tool runs; no test depends on the Paddle model.
Areas: normalizer (EN/FA), tokenizer + protected tokens, exact/fuzzy
matching, prefix/override safeguards, alias loading + collisions, evidence
ranking + ties, ambiguity, decision engine, pipeline integration (injected
datasets), OCR parsing robustness, image validation (crafted header-only
PNGs, corrupted JPEG, truncated PNG, pixel bombs), API contract + concurrency
(health during 2 s blocking OCR, parallel recognize+confirm), confirmation
state machine (incl. thread races), dataset loading/splits, config
validation, adversarial inputs. Third-party deprecation warnings (pyparsing
via paddleocr's dependency chain) are noted and harmless.

## 30. Evaluation methodology

Three explicitly separated evidence classes (M-05):

1. **Smoke (real photos, repo)**: test1/test2 through the pipeline.
2. **SYNTHETIC mechanism checks** (dataset/synthetic_fa): proves the Persian
   path works; proposed aliases were derived from the same label list, so
   these numbers are circular for accuracy and are never presented as real
   accuracy.
3. **Independent real-world evaluation** — **BLOCKED BY MISSING DATA**: the
   locked tuning/test split has no photos; `negatives_fa.csv` is empty; no
   new real photo was fabricated. The required workflow (schema, tooling,
   metrics: top-1/3/5 hit rate, accuracy among suggestions, incorrect
   suggestion rate, correct-UNKNOWN rate, false-suggestion rate on
   negatives, latency) is implemented in `scripts/evaluate.py` and
   `scripts/make_split.py` and runs as soon as photos exist. Tuning happens
   on tuning only; the test split is run once.

## 31. Negative dataset

`negatives.csv` (English) / `negatives_fa.csv` (Persian) hold photos of
medicines NOT in labels.csv; the only correct answer for them is UNKNOWN.
`evaluate.py` reports `correct_unknown_rate` and `false_suggestion_rate` and
skips any "negative" whose label is actually registered (with a warning).
Both files are currently empty — providing negative photos is the highest
priority data task (H-01).

## 32. Benchmark results

Measured **on the Linux CPU test machine** (Python 3.12.16, paddlepaddle
3.3.1, paddleocr 3.7.0, 4 threads, 20 runs over test1.jpg, test2.jpg and two
synthetic images; model already loaded):

| metric | value |
|---|---|
| average total | 1466.8 ms |
| median | 1088.0 ms |
| max | 3340.5 ms |
| p95 | 3340.5 ms |
| stage average (ocr) | 1432.0 ms |
| stage average (matching+ranking) | ~5 ms |
| under 6 s budget | 100% of runs |

Report: `outputs/performance_report_v2.1.0.json` (includes peak RSS).
⚠️ These are NOT the final latency numbers: the Windows development machine
must re-run `scripts/benchmark.py`; do not compare measurements from
different machines as one environment.

## 33. Security

- Uploads: extension whitelist (415), byte-size cap (413), header dimension/
  pixel caps before decode (400), corrupted-file rejection. No upload is
  ever written to disk.
- Errors: client-visible 500 messages are generic; internal details go to
  the server log (L-03). Validation messages never contain server paths.
- Request log: JSONL, size-rotated, lock-serialized; contains status/scores/
  timings — never raw OCR dumps or exception internals (L-09).
- State: confirmation store is in-memory, bounded (500), lock-guarded; no
  persistence, no dataset mutation from API input (M-06).
- What is NOT implemented (do not assume it): HTTPS/TLS termination,
  authentication, rate limiting, audit logging, multi-tenancy. See §34.

## 34. Deployment

- Process: `uvicorn src.api:app` behind a reverse proxy; single OCR model in
  one process (scale horizontally by running more processes, not threads —
  the inference lock serializes OCR within one process).
- **Required but NOT provided by this repo**: TLS (terminate at the proxy),
  authentication/authorization on every endpoint, rate limiting, request
  size limits at the proxy, log shipping with retention, monitoring of
  `processing_time_ms` and UNKNOWN rates. These are deployment
  responsibilities and must be in place before any real-world use; they are
  claimed nowhere as implemented.
- Memory: single process, CPU-only; peak RSS on the test machine is recorded
  in the benchmark JSON.

## 35. Known limitations

1. Real-world accuracy unmeasured (BLOCKED BY MISSING DATA, §30).
2. Cross-environment OCR variance is real and measured: the same synthetic
   image was read correctly during the v2.0.0 evaluation and misread in its
   first letter (پ→ب) on the v2.1.0 machine. Never transfer expectations
   between machines without re-running the benchmark and evaluation.
3. Persian small/curved/foil printing is unreadable (test1's Persian name).
4. Synonym labels may cross-suggest (ACETAMINOPHEN↔PARACETAMOL) until the
   M-08 taxonomy review decides canonical spellings; such a suggestion is a
   different LABEL of the same molecule — visible to the user, counted
   incorrect by the strict metric.
5. Prefix gate + high-evidence override is calibrated on 18 stored real OCR
   replays and 60 synthetic images — not a guarantee for unseen packaging.
6. `ocr_min_confidence` 0.30 is inherited from v1, untested against
   independent tuning data (M-07 experiment tooling is ready for when data
   exists).
7. Persian digits ۰-۹ sometimes disappear from OCR output; harmless for name
   matching (digits are not the distinguishing part of these labels).

## 36. Technical decisions

- **Two-gate fuzzy safeguard instead of a Persian-specific threshold** (H-02):
  the audited false-positive pairs (54.5, 57.1) are far below BOTH the global
  threshold and the override bar, while genuine single-letter rescues are
  ≥ 80 — so evidence gates avoid inventing a new arbitrary threshold.
- **Protected tokens from labels + verified aliases only** (H-03): deriving
  protection from data (not a hardcoded list) keeps normalization shared and
  lets proposed aliases never influence matching.
- **Evidence ranking without alphabetical fallback** (H-04): ties are flagged
  ambiguous instead of resolved by name.
- **Threadpool + lock for OCR** (H-05): preserves inference serialization
  while freeing the event loop; concurrency is tested.
- **Header peek with Pillow** (M-02): adds one small dependency to prevent
  decompression bombs before any decode; PIL's own bomb guard is kept as
  defense-in-depth and converted to a clean 400.
- **Single ambiguity implementation, config validation, rotated logs** (L-02/05/09):
  small correctness fixes, no framework introduction.
- **Arabic v5 recognizer kept** (H-06): its measured latency on the test
  machine is well within budget; the Windows dev machine may re-decide using
  `scripts/benchmark.py`.

## 37. Roadmap

1. **Data**: collect real photos for the 192 labels + negative set (H-01);
   fill labels_fa/negatives_fa; freeze the tuning split; run tuning there;
   run the test split once.
2. **Verify proposed aliases** against real Persian photos; promote into the
   VERIFIED list (M-03 guard supports the workflow).
3. **Human decision on the synonym taxonomy** (M-08): canonical spellings +
   verified alias bridges.
4. **Re-benchmark on the Windows dev machine**; if the 6 s budget is exceeded
   with the Arabic model, evaluate the documented two-engine fallback.
5. **Confidence-aware decision tuning** once tuning data exists (M-07
   tooling ready; production default unchanged until then).
6. **Deployment hardening**: TLS, authentication, rate limiting (§34).
7. Consider Persian strength-token normalization review after real-world
   alias feedback (e.g. ویتامین ب 12 spellings).
