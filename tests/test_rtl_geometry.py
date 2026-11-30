"""RTL geometry tests: Persian regions pair right-to-left, Latin left-to-right.

Also end-to-end: a Persian name split across two boxes (one row or two lines)
must still reach the matcher; unrelated far-apart regions must NOT combine.
"""
from config import Config
from src.database.dataset_loader import AliasEntry, Dataset, MedicineLabel
from src.decision.decision_engine import decide
from src.matching.candidate_ranker import rank_candidates
from src.matching.matcher import Matcher
from src.ocr.text_detector import TextRegion, adjacent_pairs
from src.text_processing.normalizer import compact_key


def make_config(**overrides):
    cfg = Config(log_requests=False)
    for key, value in overrides.items():
        setattr(cfg, key, value)
    return cfg


def region(text, box=(10, 10, 300, 50), conf=0.95):
    return TextRegion(text=text, ocr_confidence=conf, bounding_box=list(box))


def match_regions(regions, names, cfg=None, aliases=()):
    cfg = cfg or make_config()
    labels = [MedicineLabel(label=name, key=compact_key(name)) for name in names]
    entries = [
        AliasEntry(alias=a[0], key=compact_key(a[0]), medicine_label=a[1]) for a in aliases
    ]
    matcher = Matcher(Dataset(labels=labels).labels, cfg, aliases=entries)
    outcome = matcher.match(regions)
    ranked = rank_candidates(outcome.matches, cfg)
    return ranked, decide(ranked, [r.text for r in regions], cfg.match_threshold, config=cfg)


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
    # "آموکسی سیلین" printed right-to-left in two boxes on one row. The alias
    # bridges the Persian spelling to the canonical English label.
    regions = [
        region("آموکسی", box=(260, 100, 400, 140)),
        region("سیلین", box=(100, 100, 250, 140)),
    ]
    ranked, decision = match_regions(
        regions, ("AMOXICILLIN",), aliases=[("آموکسی سیلین", "AMOXICILLIN")]
    )
    assert ranked.best is not None
    assert ranked.best.medicine_label == "AMOXICILLIN"
    assert ranked.best.match_score == 100.0
    assert decision.status == "SUGGESTED"
    # The matched query text reads right-to-left, i.e. آموکسی before سیلین.
    assert ranked.best.matched_text.startswith("آموکسی")


def test_split_persian_name_across_two_lines_matches():
    # Two stacked lines, each holding part of the name.
    regions = [
        region("آموکسی", box=(100, 100, 250, 140)),
        region("سیلین", box=(105, 145, 260, 185)),
    ]
    ranked, decision = match_regions(
        regions, ("AMOXICILLIN",), aliases=[("آموکسی سیلین", "AMOXICILLIN")]
    )
    assert ranked.best.medicine_label == "AMOXICILLIN"
    assert ranked.best.match_score == 100.0
    assert decision.status == "SUGGESTED"


def test_unrelated_persian_regions_are_not_concatenated():
    regions = [
        region("آموکسی", box=(10, 10, 100, 40)),
        region("سیلین", box=(600, 500, 700, 540)),
    ]
    cfg = make_config(match_threshold=80)
    ranked, decision = match_regions(regions, ("AMOXICILLIN",), cfg)
    assert ranked.best is None or ranked.best.match_score < 100
    assert decision.status == "UNKNOWN"


def test_region_script_is_tagged_automatically():
    assert region("AMOXICILLIN").script == "latin"
    assert region("آموکسی سیلین").script == "persian"
    assert region("Metromax متروماکس").script == "mixed"
    assert region("500 MG").script == "latin"  # letters, even with digits
    assert region("۵۰۰ ۲۵۰").script == "other"  # digits only, no letters
    assert region("آموکسی سیلین").to_dict()["script"] == "persian"
