"""Persian (Farsi) normalization tests: unification, digits, noise, mixed text.

English behavior must remain EXACTLY as before (see test_normalizer.py).
"""
from config import Config
from src.text_processing.normalizer import (
    compact_key,
    detect_script,
    normalize_text,
    ocr_corrected,
    tokenize,
)

# English noise set used by the existing tests.
EN_IGNORED = frozenset({"MG", "ML", "EXP", "BATCH", "LOT", "CAPSULE", "CAPSULES", "TABLET"})


def fa_ignored() -> frozenset:
    return frozenset(Config().persian_ignored_tokens)


def test_arabic_yeh_and_kaf_unify_to_persian():
    # OCR (arabic v5 model) emits Arabic Yeh/Kaf on Persian text.
    assert normalize_text("مترونيدازول") == normalize_text("مترونیدازول")
    assert normalize_text("متروماكس") == normalize_text("متروماکس")
    assert compact_key("كلرامفنيكول") == compact_key("کلرامفنیکول")
    assert normalize_text("ى") == normalize_text("ی")  # alef maksura
    assert normalize_text("آموکسی") != normalize_text("اموکسی")  # آ is kept distinct


def test_teh_marbuta_and_hamza_forms():
    assert normalize_text("دورة") == normalize_text("دوره")
    assert normalize_text("أموکسي") == normalize_text("اموکسی")  # أ -> ا, ي -> ی
    assert normalize_text("إسراف") == normalize_text("اسراف")    # إ -> ا
    assert normalize_text("ٱستامینوفن") == normalize_text("استامینوفن")


def test_zwnj_equivalent_to_space():
    assert compact_key("آموکسی‌سیلین") == compact_key("آموکسی سیلین")
    assert compact_key("آموکسی‌سیلین") == compact_key("آموکسیسیلین")
    # normalize_text keeps the word boundary (ZWNJ became a space)
    assert normalize_text("آموکسی‌سیلین") == "آموکسی سیلین"


def test_persian_and_arabic_indic_digits_become_ascii():
    assert normalize_text("۵۰۰") == "500"
    assert normalize_text("٢٥٠") == "250"
    assert normalize_text("قطره ۵۰۰ میلی") == "قطره 500 میلی"
    assert compact_key("ویتامین ب۱۲") == "ویتامینب12"
    assert compact_key("B12") == "B12"


def test_diacritics_tatweel_and_zwj_removed():
    assert normalize_text("مُسَکِّن") == normalize_text("مسکن")
    assert normalize_text("طـبیـب") == normalize_text("طبیب")  # tatweel
    assert normalize_text("ع‌الاج") == normalize_text("ع الاج")  # ZWJ becomes removable space


def test_persian_letters_survive_normalization():
    # The Persian-specific letters پ چ ژ گ must not be stripped.
    assert normalize_text("پروپرانولول چای ژل گلوکز") == "پروپرانولول چای ژل گلوکز"
    assert compact_key("گنتامایسین") == "گنتامایسین"


def test_persian_noise_tokens_removed_from_queries():
    ignored = fa_ignored()
    assert tokenize("آموکسی سیلین ۵۰۰ میلی گرم", ignored) == ["آموکسی", "سیلین"]
    assert tokenize("قرص آسپرین", ignored) == ["آسپرین"]
    assert tokenize("کپسول آزیترومایسین انقضا", ignored) == ["آزیترومایسین"]
    # Arabic-Kaf spelling from OCR still matches the normalized noise entry,
    # and tokens come back in NORMALIZED form.
    assert tokenize("قطره آموکسیلين", ignored) == ["آموکسیلین"]
    assert tokenize("دور از دسترس کودکان", ignored) == []


def test_noise_sets_do_not_contain_real_drug_names():
    persian = fa_ignored()
    english = Config().ignored_tokens
    for drug in ("آموکسی", "آسپرین", "مترونیدازول", "سیلین", "متفورمین", "آزیترومایسین"):
        assert drug not in persian
    assert "ASPIRIN" not in english and "AMOXICILLIN" not in english


def test_english_results_unchanged():
    assert normalize_text("  amoxicillin  500 mg ") == "AMOXICILLIN 500 MG"
    assert normalize_text("Amoxicillin, (500mg)!") == "AMOXICILLIN 500MG"
    assert compact_key("Amoxicillin-500 MG") == "AMOXICILLIN500MG"
    assert compact_key("amoxicillin") == compact_key("AMOXI CILLIN")
    assert ocr_corrected("AM0XICILLIN") == "AMOXICILLIN"


def test_latin_ocr_correction_never_applies_to_persian():
    # Persian tokens are not [A-Z0-9], so the Latin digit->letter map is never
    # applied to them — the token comes back untouched.
    assert ocr_corrected("مترونیدازول") == "مترونیدازول"
    assert ocr_corrected("ب12") == "ب12"
    assert ocr_corrected("ب۱۲") == "ب۱۲"  # raw (un-normalized) input: guard returns it as is
    assert ocr_corrected("آسپرین") == "آسپرین"


def test_mixed_persian_and_latin_text():
    assert normalize_text("Amoxcill 500 آموکسی سیلین") == "AMOXCILL 500 آموکسی سیلین"
    assert tokenize("CIPRO 500 قطره", EN_IGNORED | fa_ignored()) == ["CIPRO"]
    assert compact_key("B12 ویتامین") == "B12ویتامین"
    assert detect_script("Amoxcill 500 آموکسی") == "mixed"


def test_detect_script_tags():
    assert detect_script("AMOXICILLIN 500") == "latin"
    assert detect_script("آموکسی سیلین") == "persian"
    assert detect_script("Metromax متروماکس") == "mixed"
    assert detect_script("12345") == "other"
    assert detect_script("") == "other"
