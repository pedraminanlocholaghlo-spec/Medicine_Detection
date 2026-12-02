"""RTL geometry tests: Persian regions pair right-to-left, Latin left-to-right.

Also end-to-end: a Persian name split across two boxes (one row or two lines)
must still reach the matching engine; unrelated far-apart regions must NOT
combine into a name.
"""
from config import Config
from src.database.medicine_store import Medicine, MedicineStore
from src.decision.decision_engine import decide
from src.matching.medicine_matcher import MedicineMatcher
from src.ocr.text_detector import TextRegion, adjacent_pairs


def make_config(**overrides):
    cfg = Config(log_requests=False)
    for key, value in overrides.items():
        setattr(cfg, key, value)
    return cfg


def region(text, box=(10, 10, 300, 50), conf=0.95):
    return TextRegion(text=text, ocr_confidence=conf, bounding_box=list(box))


def medicine(name_en, name_fa=None, dose=None):
    from src.text_processing.normalizer import compact_key, normalize_text
    return Medicine(
        name_en=name_en, name_fa=name_fa, dose=dose,
        norm_en=normalize_text(name_en), norm_fa=normalize_text(name_fa) if name_fa else None,
        key_en=compact_key(name_en), key_fa=compact_key(name_fa) if name_fa else None,
        dose_value=None, dose_unit=None,
    )


def store_of(*medicines) -> MedicineStore:
    return MedicineStore(medicines=list(medicines), warnings=[], path="memory")


def match_regions(regions, medicines, cfg=None):
    cfg = cfg or make_config()
    matcher = MedicineMatcher(store_of(*medicines), cfg)
    return decide(matcher.match(regions))


AMOXICILLIN = medicine("AMOXICILLIN", name_fa="آموکسی سیلین")


def test_adjacent_pairs_orders_latin_left_to_right():
    regions = [region("AMOXI", box=(100, 100, 200, 140)), region("CILLIN", box=(210, 100, 300, 140))]
    assert adjacent_pairs(regions) == [(0, 1)]


def test_adjacent_pairs_orders_persian_right_to_left():
    # Visual order on the box: آموکسی on the RIGHT, سیلین on the LEFT.
    regions = [
        region("آموکسی", box=(210, 100, 300, 140)),
        region("سیلین", box=(100, 100, 200, 140)),
    ]
    assert adjacent_pairs(regions) == [(0, 1)]  # آموکسی first despite larger x1


def test_adjacent_pairs_persian_far_apart_not_paired():
    regions = [
        region("آموکسی", box=(400, 100, 500, 140)),
        region("سیلین", box=(10, 100, 110, 140)),
    ]
    assert adjacent_pairs(regions) == []


def test_split_persian_name_on_one_row_matches():
    # "آموکسی سیلین" printed right-to-left in two boxes on one row. The
    # adjacent-pair context keeps the reading order, so the Persian name of
    # the medicines.csv row matches exactly.
    regions = [
        region("آموکسی", box=(260, 100, 400, 140)),
        region("سیلین", box=(100, 100, 250, 140)),
    ]
    decision = match_regions(regions, (AMOXICILLIN,))
    assert decision.status == "MATCHED"
    assert decision.medicine.name_en == "AMOXICILLIN"
    assert decision.medicine.name_fa == "آموکسی سیلین"


def test_split_persian_name_across_two_lines_matches():
    # Two stacked lines, each holding part of the name.
    regions = [
        region("آموکسی", box=(100, 100, 250, 140)),
        region("سیلین", box=(105, 145, 260, 185)),
    ]
    decision = match_regions(regions, (AMOXICILLIN,))
    assert decision.status == "MATCHED"
    assert decision.medicine.name_en == "AMOXICILLIN"


def test_unrelated_persian_regions_are_not_concatenated():
    regions = [
        region("آموکسی", box=(10, 10, 100, 40)),
        region("سیلین", box=(600, 500, 700, 540)),
    ]
    decision = match_regions(regions, (AMOXICILLIN,), cfg=make_config(match_threshold=80))
    assert decision.status == "UNKNOWN"


def test_region_script_is_tagged_automatically():
    assert region("AMOXICILLIN").script == "latin"
    assert region("آموکسی سیلین").script == "persian"
    assert region("Metromax متروماکس").script == "mixed"
    assert region("500 MG").script == "latin"  # letters, even with digits
    assert region("۵۰۰ ۲۵۰").script == "other"  # digits only, no letters
    assert region("آموکسی سیلین").to_dict()["script"] == "persian"
