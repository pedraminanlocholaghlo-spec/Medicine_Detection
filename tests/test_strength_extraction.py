"""v2.2.0 strength extraction: units, separators, Persian/Arabic digits, safety rules."""
from decimal import Decimal

from src.ocr.text_detector import TextRegion
from src.text_processing.strength import (
    canonical_unit, extract_strengths, find_strengths, is_dosing_text,
    number_out, parse_number, same_strength, strip_strength,
)


def one(text):
    found = find_strengths(text)
    assert len(found) == 1, found
    value, unit, _, _ = found[0]
    return number_out(value), unit


def test_required_examples():
    assert one("500 MG") == (500, "MG")
    assert one("250 MG") == (250, "MG")
    assert one("1000 IU") == (1000, "IU")
    assert one("50000 IU") == (50000, "IU")
    assert one("5 MG") == (5, "MG")
    assert one("0.5 MG") == (0.5, "MG")
    assert one("100 MCG") == (100, "MCG")
    assert one("1 G") == (1, "G")


def test_spacing_and_case_variants():
    assert one("500MG") == (500, "MG")
    assert one("500 mg") == (500, "MG")
    assert one("500   Mg") == (500, "MG")
    assert one("VITAMIN D3 50000IU") == (50000, "IU")
    assert one("I.U. 1000 I.U.".replace("I.U. 1000", "1000")) == (1000, "IU")


def test_mcg_spellings():
    assert one("100 µg") == (100, "MCG")
    assert one("100 μg") == (100, "MCG")
    assert one("100 ug") == (100, "MCG")


def test_persian_and_arabic_indic_digits():
    assert one("۵۰۰ MG") == (500, "MG")
    assert one("٥٠٠٠٠ IU") == (50000, "IU")
    assert one("۰٫۵ MG") == (0.5, "MG")


def test_persian_unit_words():
    assert one("آموکسی سیلین ۵۰۰ میلی‌گرم") == (500, "MG")
    assert one("۵۰۰ میلی گرم") == (500, "MG")
    assert one("۱۰۰ میکروگرم") == (100, "MCG")
    assert one("۱ گرم") == (1, "G")
    assert one("۵۰۰۰۰ واحد بین المللی") == (50000, "IU")


def test_decimal_and_thousands_separators():
    assert parse_number("50,000") == Decimal(50000)
    assert parse_number("0,5") == Decimal("0.5")
    assert parse_number("1.5") == Decimal("1.5")
    assert one("50,000 IU") == (50000, "IU")
    assert one("0,5 MG") == (0.5, "MG")


def test_decimal_point_survives_unlike_normalize_text():
    # normalize_text would turn "0.5" into "0 5"; strength uses the raw text.
    from src.text_processing.normalizer import normalize_text
    assert normalize_text("0.5 MG") == "0 5 MG"
    assert one("0.5 MG") == (0.5, "MG")


def test_never_guesses_ambiguous_numbers():
    assert find_strengths("250-500 MG") == []        # range
    assert find_strengths("EXP 2027") == []          # bare number
    assert find_strengths("500") == []
    assert find_strengths("500 TABLETS") == []       # not a unit
    assert find_strengths("AMOXICILLIN") == []
    assert find_strengths("0 MG") == []              # non-positive


def test_pack_volume_is_not_a_strength():
    assert find_strengths("SYRUP 100 ML") == []
    assert find_strengths("60 ML") == []


def test_concentration_is_kept_with_its_own_unit():
    assert one("5 MG/ML") == (5, "MG/ML")
    assert one("5 MG/5 ML") == (1, "MG/ML")


def test_strength_not_taken_from_glued_name_tokens():
    # "B12 MCG" must not become "12 MCG" (the 12 belongs to the name B12).
    assert find_strengths("B12MCG") == []
    assert one("B12 1000 MCG") == (1000, "MCG")


def test_unit_comparison_is_dimension_aware():
    assert same_strength(Decimal(1), "G", Decimal(1000), "MG")
    assert same_strength(Decimal("0.5"), "MG", Decimal(500), "MCG")
    assert not same_strength(Decimal(1000), "IU", Decimal(1000), "MG")
    assert not same_strength(Decimal(500), "MG", Decimal(250), "MG")
    assert not same_strength(Decimal(5), "MG/ML", Decimal(5), "MG")


def test_canonical_unit_aliases():
    assert canonical_unit("mg") == "MG"
    assert canonical_unit(" IU ") == "IU"
    assert canonical_unit("mcg") == "MCG"
    assert canonical_unit("میلی گرم") == "MG"
    assert canonical_unit("furlongs") is None
    assert canonical_unit("") is None


def test_strip_strength_keeps_name_only():
    assert strip_strength("VITAMIN D3 50000 IU") == "VITAMIN D3"
    assert strip_strength("AMOXICILLIN 500 MG") == "AMOXICILLIN"
    assert strip_strength("VITAMIN B12") == "VITAMIN B12"


def test_dosing_instruction_is_not_package_strength():
    assert is_dosing_text("Adults: take 2 tablets every 8 hours (500 mg)")
    assert is_dosing_text("مصرف روزانه ۲ قرص ۵۰۰ میلی گرم")
    assert not is_dosing_text("AMOXICILLIN 500 MG")
    assert not is_dosing_text("تاریخ مصرف 2027")  # expiry date wording
    regions = [
        TextRegion("AMOXICILLIN 250 MG", 0.95, [0, 0, 100, 20]),
        TextRegion("Take 2 tablets every 8 hours 500 mg", 0.95, [0, 40, 100, 60]),
    ]
    mentions, info = extract_strengths(regions)
    assert [(number_out(m.value), m.unit) for m in mentions] == [(250, "MG")]
    assert info["ignored_dosing"] == 1


def test_low_confidence_region_gives_no_usable_strength():
    regions = [TextRegion("VITAMIN D3 50000 IU", 0.35, [0, 0, 100, 20])]
    mentions, info = extract_strengths(regions, min_confidence=0.5)
    assert mentions == []
    assert info["ignored_low_confidence"][0]["value"] == 50000


def test_multiple_regions_keep_region_index():
    regions = [
        TextRegion("VITAMIN D3", 0.95, [0, 0, 100, 20]),
        TextRegion("50000 IU", 0.9, [0, 25, 100, 45]),
    ]
    mentions, _ = extract_strengths(regions)
    assert len(mentions) == 1 and mentions[0].region_index == 1
