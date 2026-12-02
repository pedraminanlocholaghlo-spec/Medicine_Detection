# MEDI2 — Simplified Medicine Matching System

A lightweight, CPU-only medicine-name recognition service for the **Nabz** mobile
application. The user photographs a medicine box or blister; PaddleOCR reads the
printed text (English and Persian), and ONE matching engine compares that text
against ONE manually maintained CSV file with THREE columns. The result is the
matching row — English name, Persian name, dose — or an explicit refusal.

This is **not** a medical diagnosis system. It never prescribes medication or
determines dosage; the `dose` field is only the strength printed on the package
that the owner registered. Every result is informational; nothing is written
back to the database automatically.

---

## 1. The architecture in one sentence

**ONE CSV file. THREE columns. ONE OCR pipeline. ONE matching engine.**

```
photograph ──> PaddleOCR (unchanged) ──> text regions
                    │
                    ▼
        normalize Persian/English text
                    │
                    ▼
   compare ONLY against medicines.csv fields
        name_en ── name_fa ── dose
                    │
                    ▼
   {"status", "name_en", "name_fa", "dose"}
```

## 2. The medicine database

`dataset/annotations/medicines.csv` — the **only** medicine database the
application reads. It has **exactly three columns**:

```csv
name_en,name_fa,dose
Amoxicillin,آموکسی‌سیلین,500 mg
Amoxicillin,آموکسی‌سیلین,250 mg
Metronidazole,مترونیدازول,250 mg
Ibuprofen,ایبوپروفن,400 mg
Acetaminophen,استامینوفن,500 mg
```

- **One row is one medicine entry with one dose.** The same medicine may appear
  in several rows with different doses; the detected dose distinguishes them.
- The owner maintains the file by hand (Excel works: the file is UTF-8 with BOM,
  so Persian renders correctly).
- **Nothing is invented:** a missing Persian name or dose stays empty. Empty
  cells mean "unknown", never guessed.
- The initial file was migrated from the legacy annotations: all 192 canonical
  English names plus the verified Persian names (AMOXICILLIN → آموکسی سیلین,
  METRONIDAZOLE → مترونیدازول). Doses were left empty because the repository
  had no verified strength data — fill them in as the owner.
- `scripts/migrate_medicines_csv.py` documents that migration and can rebuild
  the file from the backup data (`--force`).

### How to add a new medicine

Append one row with at least the English name (it is the row's identity):

```csv
Diazepam,دیازپام,
```

Persian name and dose may stay empty; fill them in when verified.

### How to add a different dose

Add another row with the same names and the new dose:

```csv
Diazepam,دیازپام,2 mg
Diazepam,دیازپام,5 mg
```

The dose format supports `mg`, `g`, `mcg`, `IU`, `%` and concentrations such as
`5 mg/5 ml`. Capitalization and spacing are normalized (`500MG` ≡ `500 mg`);
Persian and Arabic digits (`۵۰۰`, `٥٠٠`) are accepted.

Loading rules (enforced with line numbers): the header must be exactly
`name_en,name_fa,dose`; an empty `name_en` is fatal; exact duplicate rows
collapse with a warning; a non-empty `dose` that cannot be parsed is kept as
written but treated as unregistered (never guessed).

## 3. How matching works

### Name matching (step 3)

The OCR text is normalized (shared rules for both languages: Arabic Yeh/Kaf →
Persian ی/ک, ZWNJ treated as a space, Persian/Arabic digits → ASCII, punctuation
and packaging noise removed).

- A row's **name_en** or **name_fa** (either language is sufficient) must appear
  as a whole word inside ONE OCR region or across two directly adjacent regions.
  Distant regions are never concatenated.
- If exact matching finds nothing, a fuzzy fallback tolerates OCR errors: token
  groups are scored with RapidFuzz; the audited safeguards are unchanged — a
  fuzzy hit needs the configured similarity threshold **and** a shared word
  beginning (so suffix-only lookalikes like MELATONIN/METRONIDAZOLE lose), with
  a measured exception for Arabic-script first-letter errors at very high
  similarity. A controlled `0→O`/`1→I` correction variant is searched alongside
  the original text, never instead of it.

### Dose matching (step 4)

All number+unit patterns in the OCR text are parsed with the same conservative
strength utilities (a bare number without a unit is never a dose; "take 2
tablets every 8 hours" instruction regions and low-confidence regions give no
dose evidence). The detected dose is compared dimension-aware against the
`dose` column: `1 g` equals `1000 mg`, but `IU` never equals `mg`.

### Selection rules (step 5)

| Situation | Result |
|---|---|
| Exactly one row matches (by name, dose consistent or unknown) | `MATCHED` |
| Several rows share the name, the detected dose picks one | `MATCHED` |
| Several rows share the name, dose unreadable/missing | `AMBIGUOUS` |
| The detected dose explicitly conflicts with the only row's registered dose | `UNKNOWN` |
| Several rows survive and the evidence cannot separate them | `AMBIGUOUS` |
| Nothing matches | `UNKNOWN` |

A row without a registered dose never conflicts (unknown ≠ wrong). The system
never arbitrarily selects one of several possible rows, never uses packaging
text as identity, and never looks at anything outside the three columns.

## 4. Results

The medicine information is **only** these fields — everywhere (CLI, API, demo):

```json
{"status": "MATCHED", "name_en": "Amoxicillin", "name_fa": "آموکسی‌سیلین", "dose": "500 mg"}
```

Unknown:

```json
{"status": "UNKNOWN", "name_en": null, "name_fa": null, "dose": null}
```

- `MATCHED` — the three fields come verbatim from the matching CSV row (the
  owner's spellings, including ZWNJ).
- `AMBIGUOUS` — the name matched but several registered entries remain possible;
  no field is filled, because no reliable selection exists.
- `UNKNOWN` — no reliable match.
- There are no `medicine_id`, brand, alias, dosage-form or label fields anywhere
  in the output.

## 5. Running the application

```bash
pip install -r requirements.txt          # PaddleOCR stays as declared

# CLI: recognize one image
python main.py dataset/images/test1.jpg          # prints the JSON result
python main.py dataset/images/test1.jpg --debug  # + raw OCR text, timings

# API server for Nabz
python main.py --serve --port 8000               # or: uvicorn src.api:app

# Interactive demo (same pipeline, terminal output)
python scripts/demo.py dataset/images/test1.jpg

# Tests (139, no OCR model download needed)
python -m pytest tests/ -q
```

The OCR model loads once per process; recognition itself takes ~2-4 s per image
on CPU (mobile models, see `config.py`).

## 6. API

| Endpoint | Method | Purpose |
|---|---|---|
| `/api/health` | GET | service + database state (row count, load warnings) |
| `/api/recognize` | POST | multipart `file` upload → the three-field JSON result |

`/api/recognize` returns exactly the medicine object shown above (UTF-8 JSON,
real Persian characters, no `\uXXXX` escapes). Status codes: `200` ok,
`400` invalid image, `413` file too large, `415` unsupported extension,
`500` generic internal error (details only in the server log). The previous
`/api/confirm` and `/api/manual-input` endpoints were removed together with the
confirmation workflow — the database is the owner's CSV and the API never
writes to it.

There is **no authentication or rate limiting** — deploy on a trusted network.

## 7. Project layout

```
├── main.py                  CLI: recognize an image or start the API server
├── config.py                central configuration (paths, thresholds, OCR setup)
├── src/
│   ├── database/medicine_store.py     THE database loader (medicines.csv only)
│   ├── matching/medicine_matcher.py   THE matching engine (three fields only)
│   ├── decision/decision_engine.py    selection rules (MATCHED/AMBIGUOUS/UNKNOWN)
│   ├── pipeline.py                    image → OCR → match → result
│   ├── api.py                         FastAPI backend
│   ├── ocr/                           PaddleOCR extraction (unchanged)
│   ├── preprocessing/                 image validation and preprocessing (unchanged)
│   ├── text_processing/               Persian/English normalization, dose parsing (unchanged)
│   └── evaluation/                    stage timing helpers
├── scripts/
│   ├── demo.py                  interactive demo (same engine as API/CLI)
│   ├── migrate_medicines_csv.py one-time migration from the legacy backup data
│   ├── ocr_check.py             OCR diagnostic
│   └── benchmark.py             performance measurement
├── dataset/annotations/medicines.csv   ← the medicine database
└── tests/                       pytest suite
```

## 8. Legacy files (backup only)

`labels.csv`, `aliases.csv`, `aliases_proposed.csv`, `medicine_catalog.csv` and
the old annotation images remain in `dataset/annotations/` for reference. **The
application never reads them** — this is enforced by
`tests/test_legacy_db_isolation.py`, which scans every runtime module (AST-based,
so documentation prose cannot hide a real reference) and runs the pipeline in a
directory of poisoned decoy files to prove nothing leaks in. The maintenance
scripts that belonged to those files were retired (see CHANGELOG 3.0.0).

## 9. Known limitations

- Persian names and doses ship mostly EMPTY (verified data only, nothing
  invented) — until the owner fills them, recognition is English-name based and
  dose-based disambiguation is unavailable.
- Several distinct doses printed on one package make the dose evidence
  unreliable: the result is then `AMBIGUOUS` rather than a guess.
- The fuzzy layer is intentionally conservative; heavily damaged photos may
  yield `UNKNOWN` even when the medicine is registered.
- PaddleOCR must be installed for real recognition (`requirements.txt`); the
  test suite runs without it.
