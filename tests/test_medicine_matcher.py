"""Matching-engine tests: OCR text vs the three CSV fields ONLY.

Required categories (numbering per the simplification task):
  1. English name matching        2. Persian name matching
  3. Mixed Persian/English OCR    4. Correct dose matching
  5. Different doses, same name   6. Persian digit normalization
  7. Arabic digit normalization   8. OCR spacing errors
  9. Missing dose                10. Conflicting dose
 11. Ambiguous candidates        12. Unknown medicines
 13. UTF-8 Persian output
(14/15 live in test_legacy_db_isolation.py)
"""
import json

from src.decision.decision_engine import AMBIGUOUS, MATCHED, UNKNOWN
from tests.conftest import (
    assert_three_field_shape,
    make_store,
    region,
    utf8_roundtrip,
    ZWNJ,
)

FA_AMOX = f"آموکسی{ZWNJ}سیلین"          # the owner's spelling with ZWNJ
FA_AMOX_SPACE = "آموکسی سیلین"           # same words with a plain space


def decide_rows(regions, rows, config):
    from src.matching.medicine_matcher import MedicineMatcher
    from src.decision.decision_engine import decide

    matcher = MedicineMatcher(make_store(rows), config)
    return decide(matcher.match(regions))


# --------------------------------------------------------------- 1. English
def test_english_name_exact_match(config):
    decision = decide_rows([region("AMOXICILLIN")], [("AMOXICILLIN", "", "")], config)
    assert decision.status == MATCHED
    assert decision.medicine.name_en == "AMOXICILLIN"


def test_english_name_inside_package_text(config):
    regions = [region("AMOXICILLIN"), region("CAPSULE"), region("EXP 2027"), region("500 MG")]
    decision = decide_rows(regions, [("AMOXICILLIN", "", "")], config)
    assert decision.status == MATCHED


def test_english_name_fuzzy_rescues_ocr_zero(config):
    # 0->O confusion: AM0XICILLIN. No exact hit; the controlled-correction
    # fuzzy variant plus the audited prefix safeguards identify the row.
    decision = decide_rows([region("AM0XICILLIN")], [("AMOXICILLIN", "", "")], config)
    assert decision.status == MATCHED


def test_fuzzy_lookalike_rejected(config):
    # Suffix-only lookalike (shared ending, no shared word beginning): the
    # H-02 prefix safeguard must keep this UNKNOWN.
    decision = decide_rows([region("MELATONIN")], [("METRONIDAZOLE", "", "")], config)
    assert decision.status == UNKNOWN


# --------------------------------------------------------------- 2. Persian
def test_persian_name_exact_match_with_zwnj(config):
    decision = decide_rows([region(FA_AMOX)], [("AMOXICILLIN", FA_AMOX, "")], config)
    assert decision.status == MATCHED
    assert decision.medicine.name_fa == FA_AMOX


def test_persian_name_space_spelling_matches_zwnj_row(config):
    # OCR printed a plain space where the CSV row uses ZWNJ: normalization
    # makes them the same words.
    decision = decide_rows([region(FA_AMOX_SPACE)], [("AMOXICILLIN", FA_AMOX, "")], config)
    assert decision.status == MATCHED


def test_persian_name_arabic_letter_variants_match(config):
    # Arabic Yeh/Kaf spelling from OCR unifies onto the Persian letters.
    decision = decide_rows([region("آموکسي سيلين")], [("AMOXICILLIN", FA_AMOX_SPACE, "")], config)
    assert decision.status == MATCHED


# --------------------------------------------------------------- 3. Mixed
def test_mixed_persian_english_ocr(config):
    regions = [region("شرکت داروسازی"), region(FA_AMOX), region("CAPSULE 500 MG")]
    decision = decide_rows(regions, [("AMOXICILLIN", FA_AMOX, "500 mg")], config)
    assert decision.status == MATCHED
    assert decision.medicine.name_en == "AMOXICILLIN"


def test_english_or_persian_alone_is_sufficient(config):
    # Either language identifies the name candidate.
    assert decide_rows([region("AMOXICILLIN")], [("AMOXICILLIN", FA_AMOX, "")], config).status == MATCHED
    assert decide_rows([region(FA_AMOX_SPACE)], [("AMOXICILLIN", FA_AMOX, "")], config).status == MATCHED


# --------------------------------------------------------------- 4. Dose
def test_correct_dose_matches(config):
    regions = [region("AMOXICILLIN"), region("500 MG")]
    decision = decide_rows(regions, [("AMOXICILLIN", "", "500 mg")], config)
    assert decision.status == MATCHED
    assert decision.medicine.dose == "500 mg"


def test_dose_unit_capitalization_and_spacing_normalized(config):
    regions = [region("AMOXICILLIN"), region("500mg")]
    decision = decide_rows(regions, [("AMOXICILLIN", "", "500 mg")], config)
    assert decision.status == MATCHED


def test_dose_dimension_equivalence_g_vs_mg(config):
    regions = [region("AMOXICILLIN"), region("0.5 G")]
    decision = decide_rows(regions, [("AMOXICILLIN", "", "500 mg")], config)
    assert decision.status == MATCHED  # 0.5 g == 500 mg


def test_concentration_dose(config):
    regions = [region("SOMEDRUG SYRUP"), region("5 mg/5 ml")]
    decision = decide_rows(regions, [("SOMEDRUG", "", "5 mg/5 ml")], config)
    assert decision.status == MATCHED


def test_iu_never_equals_mg(config):
    regions = [region("VITAMIN D3"), region("500 MG")]
    decision = decide_rows(regions, [("VITAMIN D3", "", "500 IU")], config)
    assert decision.status == UNKNOWN  # dimension mismatch = explicit conflict


# ------------------------------------------- 5. Different doses, same name
def test_detected_dose_distinguishes_same_name_rows(config):
    rows = [("Amoxicillin", "", "500 mg"), ("Amoxicillin", "", "250 mg")]
    decision = decide_rows([region("AMOXICILLIN"), region("250 MG")], rows, config)
    assert decision.status == MATCHED
    assert decision.medicine.dose == "250 mg"


# --------------------------------------------- 6. Persian digit normalization
def test_persian_digits_in_dose(config):
    regions = [region("AMOXICILLIN"), region("۵۰۰ MG")]
    decision = decide_rows(regions, [("AMOXICILLIN", "", "500 mg")], config)
    assert decision.status == MATCHED


def test_persian_digits_in_name_ocr(config):
    decision = decide_rows([region("AMOXICILLIN ۵۰۰")], [("AMOXICILLIN", "", "500 mg")], config)
    assert decision.status == MATCHED


# ---------------------------------------------- 7. Arabic digit normalization
def test_arabic_digits_in_dose(config):
    regions = [region("AMOXICILLIN"), region("٢٥٠ MG")]
    decision = decide_rows(regions, [("Amoxicillin", "", "250 mg"), ("Amoxicillin", "", "500 mg")], config)
    assert decision.status == MATCHED
    assert decision.medicine.dose == "250 mg"


# ---------------------------------------------------- 8. OCR spacing errors
def test_glued_name_and_dose_matches(config):
    # "AMOXICILLIN500MG" is one OCR token; the mostly-alphabetic token
    # survives tokenization and the fuzzy phase with safeguards accepts it.
    decision = decide_rows([region("AMOXICILLIN500MG")], [("AMOXICILLIN", "", "500 mg")], config)
    assert decision.status == MATCHED


def test_dose_without_space(config):
    decision = decide_rows([region("AMOXICILLIN"), region("250MG")],
                           [("Amoxicillin", "", "250 mg")], config)
    assert decision.status == MATCHED


# ----------------------------------------------------------- 9. Missing dose
def test_missing_ocr_dose_single_row_still_matches(config):
    decision = decide_rows([region("AMOXICILLIN")], [("AMOXICILLIN", "", "500 mg")], config)
    assert decision.status == MATCHED
    assert decision.medicine.dose == "500 mg"


def test_missing_ocr_dose_and_no_registered_dose(config):
    decision = decide_rows([region("AMOXICILLIN")], [("AMOXICILLIN", "", "")], config)
    assert decision.status == MATCHED
    assert decision.medicine.dose is None


# --------------------------------------------------------- 10. Conflicting dose
def test_conflicting_dose_rejects_the_row(config):
    decision = decide_rows(
        [region("AMOXICILLIN"), region("250 MG")],
        [("AMOXICILLIN", "", "500 mg")],
        config,
    )
    assert decision.status == UNKNOWN


def test_unregistered_dose_never_conflicts(config):
    decision = decide_rows(
        [region("AMOXICILLIN"), region("250 MG")],
        [("AMOXICILLIN", "", "")],
        config,
    )
    assert decision.status == MATCHED  # unknown dose != wrong dose


# ------------------------------------------------------ 11. Ambiguous candidates
def test_same_name_two_doses_no_ocr_dose_is_ambiguous(config):
    rows = [("Amoxicillin", "", "500 mg"), ("Amoxicillin", "", "250 mg")]
    decision = decide_rows([region("AMOXICILLIN")], rows, config)
    assert decision.status == AMBIGUOUS
    assert decision.medicine is None


def test_ambiguous_result_carries_no_medicine_selection(config):
    rows = [("Amoxicillin", "", "500 mg"), ("Amoxicillin", "", "250 mg")]
    result = decide_rows([region("AMOXICILLIN")], rows, config).to_dict()
    assert_three_field_shape(result)
    assert result["status"] == "AMBIGUOUS"
    assert result["name_en"] is None and result["name_fa"] is None and result["dose"] is None


def test_two_doses_on_page_is_unreliable_not_guessed(config):
    rows = [("Amoxicillin", "", "500 mg"), ("Amoxicillin", "", "250 mg")]
    regions = [region("AMOXICILLIN"), region("500 MG"), region("250 MG")]
    decision = decide_rows(regions, rows, config)
    assert decision.status == AMBIGUOUS  # conflicting page evidence: no pick


# ---------------------------------------------------------- 12. Unknown
def test_unknown_medicine(config):
    decision = decide_rows([region("COMPLETELYUNKNOWN")], [("AMOXICILLIN", "", "")], config)
    assert decision.status == UNKNOWN


def test_unknown_output_shape(config):
    result = decide_rows([region("IRRELEVANT")], [("AMOXICILLIN", "", "")], config).to_dict()
    assert_three_field_shape(result)
    assert result == {"status": "UNKNOWN", "name_en": None, "name_fa": None, "dose": None}


def test_empty_page_is_unknown(config):
    decision = decide_rows([], [("AMOXICILLIN", "", "")], config)
    assert decision.status == UNKNOWN


def test_packaging_text_is_not_identity(config):
    # Dose/packaging words alone must never identify a medicine.
    decision = decide_rows(
        [region("500 MG"), region("CAPSULE"), region("EXP 2027")],
        [("AMOXICILLIN", "", "500 mg")],
        config,
    )
    assert decision.status == UNKNOWN


# -------------------------------------------------- 13. UTF-8 Persian output
def test_persian_output_survives_utf8_json(config):
    decision = decide_rows([region(FA_AMOX_SPACE)], [("AMOXICILLIN", FA_AMOX, "")], config)
    result = utf8_roundtrip(decision.to_dict())
    # The output carries the OWNER'S spelling verbatim (ZWNJ), not a rewrite.
    assert result["name_fa"] == FA_AMOX
    assert "آموکسی" in result["name_fa"]
    assert "\\u" not in json.dumps(result, ensure_ascii=False)
