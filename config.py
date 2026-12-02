"""Central configuration for the Medicine Name Recognition system.

Every tunable value lives here so that the pipeline modules stay free of
hardcoded paths, thresholds and model names.

`Config.validate()` (called automatically on construction) rejects invalid
values early with `ConfigError`, so a misconfigured deployment fails at
startup instead of producing nonsense suggestions.
"""
from dataclasses import dataclass, field
from pathlib import Path

from src.text_processing.normalizer import normalize_text

ROOT = Path(__file__).resolve().parent


class ConfigError(ValueError):
    """Raised when a configuration value is invalid."""


def _ignored_tokens() -> frozenset:
    """Short non-name tokens that must not be matched against medicine labels."""
    return frozenset(
        {
            # dosage units / forms
            "MG", "ML", "MCG", "G", "IU", "KG", "TAB", "TABS", "TABLET", "TABLETS",
            "CAP", "CAPS", "CAPSULE", "CAPSULES", "SYRUP", "SUSPENSION", "CREAM",
            "OINTMENT", "DROPS", "GEL", "INJECTION", "SOLUTION", "SPRAY",
            # packaging / regulatory
            "EXP", "EXPIRY", "MFG", "MFD", "BATCH", "LOT", "BN", "REF", "CODE",
            "STORE", "KEEP", "BELOW", "ABOVE", "PROTECT", "LIGHT", "MOISTURE",
            "WARNING", "CHILDREN", "REACH", "OUT", "FROM", "PRICE", "PACK", "BOX",
            "STRIP", "BLISTER", "PHARMA", "PHARMACEUTICAL", "PHARMACEUTICALS",
            "LTD", "CO", "INC", "GMBH", "PLC", "MADE", "USE", "ORAL", "EACH",
            "CONTAINS", "CONTAIN", "ACTIVE", "INGREDIENT", "DOSE", "DOSAGE",
            "THE", "AND", "OF", "WITH", "FOR", "IN", "BY", "NO",
        }
    )


def _persian_ignored_tokens() -> frozenset:
    """Persian non-name tokens (dosage forms, packaging, regulatory text).

    Stored in NORMALIZED form (see normalizer.normalize_text), so Arabic-Yeh/
    Kaf spellings from OCR unify onto these entries. Single words only:
    ignoring is token-level, so phrases like "دور از دسترس کودکان" are covered
    by their words (دور، از، دسترس، کودکان). None of these can be a drug name.
    """
    words = (
        # dosage units / forms
        "میلی", "گرم", "میلیگرم", "قرص", "کپسول", "شربت", "قطره", "کرم", "پماد",
        "تزریقی", "آمپول", "دوز",
        # packaging / regulatory
        "تاریخ", "انقضا", "ساخت", "تولید", "شماره", "سری", "ایران", "شرکت",
        "داروسازی", "دارویی", "قیمت", "بسته", "ورق", "نگهداری", "دور", "نور",
        "دسترس", "کودکان", "فقط", "با", "از", "نسخه", "پزشک",
    )
    return frozenset(token for token in (normalize_text(w) for w in words) if token)


@dataclass
class Config:
    # ---------- paths ----------
    root: Path = ROOT
    # THE medicine database (one CSV file, three columns: name_en, name_fa,
    # dose). The legacy files (labels.csv, aliases.csv, aliases_proposed.csv,
    # medicine_catalog.csv) stay in the repository as backup data only and are
    # never read by the application (enforced by tests/test_legacy_db_isolation.py).
    medicines_path: Path = ROOT / "dataset" / "annotations" / "medicines.csv"
    images_dir: Path = ROOT / "dataset" / "images"
    outputs_dir: Path = ROOT / "outputs"

    # ---------- upload validation ----------
    allowed_extensions: tuple = (".jpg", ".jpeg", ".png")
    max_upload_mb: float = 10.0
    min_image_side: int = 120
    # M-02: bound decompression bombs BEFORE the image is fully decoded. The
    # file header is peeked first; files wider/taller than max_image_dimension
    # or with more pixels than max_image_pixels are rejected without decoding.
    max_image_dimension: int = 10000
    max_image_pixels: int = 30_000_000  # ~30 MP (a 10000x10000 gray image is ~100 MB RAM)

    # ---------- preprocessing ----------
    max_image_side: int = 960
    enable_enhancement: bool = False
    enhancement_ops: tuple = ("clahe", "sharpen")

    # ---------- OCR ----------
    ocr_language: str = "en"
    ocr_min_confidence: float = 0.30
    # Lightweight CPU models: mobile detector + mobile recognizer.
    # Measured on the target machine; see README for numbers.
    # For higher accuracy at a cost in latency, switch the recognizer to
    # "PP-OCRv5_mobile_rec" or "PP-OCRv6_medium_rec" in config.py.
    ocr_det_model: str = "PP-OCRv5_mobile_det"
    # arabic_PP-OCRv5_mobile_rec covers Arabic, Persian, Urdu, Uyghur and
    # English with the same PP-OCRv5 detector; see Phase 1 comparison in the
    # README. Set it back to "en_PP-OCRv3_mobile_rec" for English-only runs.
    ocr_rec_model: str = "arabic_PP-OCRv5_mobile_rec"
    ocr_rec_batch_size: int = 16
    # Detection runs on the same 960px image. Capping threads at 4 measured
    # faster and more stable than letting Paddle use all 16 cores.
    ocr_det_limit_side_len: int = 960
    ocr_det_limit_type: str = "max"
    ocr_num_threads: int = 4
    ocr_use_mkldnn: bool = False  # oneDNN crashes on this Paddle build

    # ---------- matching (three CSV fields only) ----------
    match_threshold: float = 60.0
    fuzzy_scorer: str = "ratio"  # RapidFuzz fuzz.ratio (0..100)
    fuzzy_candidate_cutoff: float = 50.0
    min_query_length: int = 3
    min_fuzzy_query_length: int = 4
    # Persian-specific floor for FUZZY matching. Persian names are short
    # ("آسپرین" -> 6 chars) and packaging words are 3-5 chars, so keys shorter
    # than this only ever match EXACTLY. Global min_fuzzy_query_length is kept
    # unchanged for Latin. Measured false-positive risk is analyzed in the
    # README; raise (not lower) this value if wrong fuzzy hits appear.
    min_fuzzy_query_length_fa: int = 6
    # H-02/H-04 safeguard: a FUZZY match must share at least this many leading
    # characters with the target key. Suffix-only similarity (drug-name
    # endings such as -CILLIN / -DAZOLE / -DROPS) is the dominant false
    # positive source ("MELATONIN" vs "METRONIDAZOLE" share no prefix beyond
    # "ME"). OCR errors overwhelmingly preserve word beginnings, so this keeps
    # real hits while rejecting suffix collisions. Separated for Persian
    # because Arabic-script words are shorter and morphologically denser.
    fuzzy_min_common_prefix: int = 3
    fuzzy_min_common_prefix_fa: int = 2
    # H-02 exception verified on real OCR replays: Arabic-script OCR often
    # misreads or drops the FIRST letter alone (پ<->ب dots, آ<->ا, dropped
    # alef), which zero-lengths the prefix on an otherwise near-identical
    # word. A fuzzy hit may therefore bypass the prefix floor when the
    # similarity itself is strong evidence (>= this score): near-identical
    # keys cannot be a suffix-collision lookalike. Measured rejections stay
    # rejected (MELATONIN/METRONIDAZOLE 54.5, kapsul/kaptopril 57.1 < 80) and
    # measured single-letter rescues pass (bropranolol 90.9 >= 80).
    fuzzy_prefix_override_score: float = 80.0
    # Dose evidence: OCR regions below this confidence give no dose evidence,
    # and dosing-instruction regions ("take 2 tablets...") are always excluded
    # (package dose != prescribed dose). No mismatch penalty exists: an
    # explicitly conflicting dose REJECTS a row outright (decision engine).
    dose_min_confidence: float = 0.50
    top_k_per_query: int = 5
    max_queries: int = 300
    combine_adjacent: bool = True
    ignored_tokens: frozenset = field(default_factory=_ignored_tokens)
    persian_ignored_tokens: frozenset = field(default_factory=_persian_ignored_tokens)

    # ---------- service ----------
    log_requests: bool = True
    service_title: str = "Medicine Name Recognition"
    service_version: str = "3.0.0"
    # L-09: request logs are rotated instead of growing without bound.
    log_max_mb: float = 5.0
    log_backups: int = 1

    def __post_init__(self):
        self.validate()

    def validate(self) -> None:
        """Reject invalid configuration values with ConfigError (fail fast)."""
        checks = (
            (0.0 <= self.match_threshold <= 100.0, "match_threshold must be within 0..100"),
            (0.0 <= self.fuzzy_candidate_cutoff <= 100.0, "fuzzy_candidate_cutoff must be within 0..100"),
            (self.min_query_length >= 1, "min_query_length must be >= 1"),
            (self.min_fuzzy_query_length >= 0, "min_fuzzy_query_length must be >= 0"),
            (self.min_fuzzy_query_length_fa >= 0, "min_fuzzy_query_length_fa must be >= 0"),
            (self.fuzzy_min_common_prefix >= 0, "fuzzy_min_common_prefix must be >= 0"),
            (self.fuzzy_min_common_prefix_fa >= 0, "fuzzy_min_common_prefix_fa must be >= 0"),
            (0.0 <= self.fuzzy_prefix_override_score <= 100.0, "fuzzy_prefix_override_score must be within 0..100"),
            (0.0 <= self.dose_min_confidence <= 1.0, "dose_min_confidence must be within 0..1"),
            (self.top_k_per_query >= 1, "top_k_per_query must be >= 1"),
            (self.max_queries >= 1, "max_queries must be >= 1"),
            (self.max_upload_mb > 0, "max_upload_mb must be > 0"),
            (self.min_image_side >= 32, "min_image_side must be >= 32"),
            (200 <= self.max_image_side <= 4096, "max_image_side must be within 200..4096"),
            (self.max_image_dimension >= 1000, "max_image_dimension must be >= 1000"),
            (self.max_image_pixels >= 1_000_000, "max_image_pixels must be >= 1_000_000"),
            (self.ocr_num_threads >= 0, "ocr_num_threads must be >= 0"),
            (0.0 <= self.ocr_min_confidence <= 1.0, "ocr_min_confidence must be within 0..1"),
            (len(self.allowed_extensions) > 0, "allowed_extensions must not be empty"),
            (self.log_max_mb > 0, "log_max_mb must be > 0"),
            (self.log_backups >= 0, "log_backups must be >= 0"),
        )
        for ok, message in checks:
            if not ok:
                raise ConfigError(message)

    def image_files(self) -> list:
        if not self.images_dir.exists():
            return []
        return sorted(
            p for p in self.images_dir.iterdir() if p.suffix.lower() in self.allowed_extensions
        )
