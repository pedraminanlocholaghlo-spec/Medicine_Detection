# CHANGELOG / تاریخچه‌ی تغییرات

تمام تغییرهای مهم این پروژه در این فایل ثبت می‌شود.
قالب بر پایه‌ی [Keep a Changelog](https://keepachangelog.com/) و نسخه‌گذاری معنایی (SemVer).
The v2.1.0 entry is in English (matching the v2.1.0 engineering task); earlier
entries keep their original language.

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
