"""H-04 evidence-aware ranking tests: no alphabetical winners, ambiguity on ties.

Also covers the H-02 prefix safeguard (suffix-only lookalikes are rejected)
for both Latin and Persian keys.
"""
from config import Config
from src.database.dataset_loader import MedicineLabel
from src.decision.decision_engine import decide
from src.matching.candidate_ranker import rank_candidates
from src.matching.matcher import Match, Matcher
from src.ocr.text_detector import TextRegion
from src.text_processing.normalizer import compact_key


def make_config(**overrides):
    cfg = Config(log_requests=False)
    for key, value in overrides.items():
        setattr(cfg, key, value)
    return cfg


def region(text, box=(10, 10, 300, 50), conf=0.95):
    return TextRegion(text=text, ocr_confidence=conf, bounding_box=list(box))


def run_matcher(regions, names, cfg=None, aliases=()):
    cfg = cfg or make_config()
    labels = [MedicineLabel(label=n, key=compact_key(n)) for n in names]
    matcher = Matcher(labels, cfg, aliases=aliases)
    outcome = matcher.match(regions)
    ranked = rank_candidates(outcome.matches, cfg)
    decision = decide(ranked, [r.text for r in regions], cfg.match_threshold, config=cfg)
    return outcome, ranked, decision, cfg


def test_support_counts_distinct_queries():
    # Two different OCR regions both point at the same label -> support 2.
    matches = [
        Match("AMOXICILLIN", 72.0, "AMOXICILIN", 0.9, "FUZZY", "AMOXICILIN"),
        Match("AMOXICILLIN", 64.0, "MOXICILLIN", 0.8, "FUZZY", "MOXICILLIN"),
    ]
    ranked = rank_candidates(matches, make_config())
    assert ranked.candidates[0].support == 2
    assert ranked.candidates[0].match_score == 72.0  # strongest evidence kept


def test_support_breaks_score_ties_before_alphabet():
    # Equal scores: the label with two independent queries outranks the one
    # with one, even though the single-support label is alphabetically first.
    matches = [
        Match("AZELEX", 70.0, "query-a", 0.9, "FUZZY", "QUERYA"),
        Match("BEXYLE", 70.0, "query-b1", 0.9, "FUZZY", "QUERYB1"),
        Match("BEXYLE", 70.0, "query-b2", 0.85, "FUZZY", "QUERYB2"),
    ]
    ranked = rank_candidates(matches, make_config())
    assert ranked.candidates[0].medicine_label == "BEXYLE"
    assert ranked.candidates[0].support == 2
    assert ranked.candidates[1].medicine_label == "AZELEX"


def test_exact_tie_is_flagged_ambiguous_not_alphabetical():
    # Two labels with literally identical evidence: the first seen wins, the
    # tie is flagged, and BOTH names are reported as alternatives. Alphabetic
    # order decides nothing here (first-seen order is the OCR evidence order).
    matches = [
        Match("ZEBETA", 70.0, "query-1", 0.9, "FUZZY", "QUERY1"),
        Match("AYGESTIN", 70.0, "query-1", 0.9, "FUZZY", "QUERY1"),
    ]
    cfg = make_config()
    ranked = rank_candidates(matches, cfg)
    decision = decide(ranked, ["query-1"], cfg.match_threshold, config=cfg)
    assert decision.status == "SUGGESTED"
    assert decision.ambiguous is True
    assert set(decision.alternatives) == {"ZEBETA", "AYGESTIN"} - {decision.suggested_medicine}


def test_prefix_safeguard_rejects_suffix_lookalike_latin():
    # The classic H-04 false positive: MELATONIN scored 66.7 against
    # METRONIDAZOLE in v1. They share only the prefix "ME" (2 < 3), so the
    # candidate is now rejected outright.
    _, ranked, decision, _ = run_matcher([region("MELATONIN")], ("METRONIDAZOLE",))
    assert all(c.medicine_label != "METRONIDAZOLE" for c in ranked.candidates)
    assert decision.status == "UNKNOWN"


def test_prefix_safeguard_rejects_short_persian_lookalike():
    # H-02 case from the audit: the packaging word "کپسول" (6 chars, passes
    # min_fuzzy_query_length_fa) must not fuzzy-match "کاپتوپریل" - the shared
    # prefix is one character (below the Persian floor) AND the similarity
    # (57.1) is below the high-evidence override bar, so both gates reject it.
    _, ranked, decision, _ = run_matcher([region("کپسول")], ("کاپتوپریل",))
    assert all(c.medicine_label != "کاپتوپریل" for c in ranked.candidates)
    assert decision.status == "UNKNOWN"


def test_prefix_override_rescues_single_initial_letter_corruption():
    # Measured on real OCR replays: Arabic-script OCR often corrupts ONLY the
    # first letter (پ->ب dots here), zeroing the prefix on a near-identical
    # word (ratio 90.9). The high-evidence override keeps the match.
    _, ranked, _, _ = run_matcher(
        [region("بروپرانولول")], ("PROPRANOLOL",), aliases=[("پروپرانولول", "PROPRANOLOL")]
    )
    assert ranked.best is not None and ranked.best.matching_method == "FUZZY"
    assert ranked.best.medicine_label == "PROPRANOLOL"


def test_prefix_override_can_be_disabled():
    # Raising the override bar above the observed similarity restores the
    # strict prefix-only behavior.
    cfg = make_config(fuzzy_prefix_override_score=95.0)
    _, ranked, _, _ = run_matcher(
        [region("بروپرانولول")], ("PROPRANOLOL",), aliases=[("پروپرانولول", "PROPRANOLOL")], cfg=cfg
    )
    assert all(c.medicine_label != "PROPRANOLOL" for c in ranked.candidates)


def test_persian_typo_with_shared_prefix_still_matches():
    # A real Persian typo keeps its beginning ("مترونیدازول" -> "مترونيدازول"
    # normalizes away; a dropped middle letter keeps the prefix) and still
    # clears the Persian prefix floor.
    _, ranked, _, _ = run_matcher(
        [region("مترونیوزول")], ("METRONIDAZOLE",), aliases=[("مترونیدازول", "METRONIDAZOLE")]
    )
    assert ranked.best is not None and ranked.best.matching_method == "FUZZY"
    assert ranked.best.matched_alias == "مترونیدازول"


def test_exact_match_carries_full_evidence():
    matches = [
        Match("AMOXICILLIN", 100.0, "AMOXICILLIN", 0.9, "EXACT", "AMOXICILLIN", coverage=1.0, prefix_len=11)
    ]
    ranked = rank_candidates(matches, make_config())
    candidate = ranked.candidates[0]
    assert candidate.coverage == 1.0
    assert candidate.prefix_len == len("AMOXICILLIN")
    assert candidate.support == 1


def test_fuzzy_match_records_coverage_and_prefix():
    # Query spans the whole target (coverage 1.0) and shares a real prefix.
    matches = [
        Match("CIPROFLOXACIN", 62.5, "CIPRO", 0.9, "FUZZY", "CIPRO", coverage=5 / 13, prefix_len=5)
    ]
    ranked = rank_candidates(matches, make_config())
    candidate = ranked.candidates[0]
    assert candidate.coverage == 5 / 13
    assert candidate.prefix_len == 5
    payload = candidate.to_dict()
    assert payload["support"] == 1  # additive evidence field in the API payload


def test_max_candidates_cap_applies_to_evidence_order():
    matches = [
        Match(f"DRUG{chr(65 + i)}", 70.0 + i, f"q{i}", 0.9, "FUZZY", f"Q{i}") for i in range(8)
    ]
    ranked = rank_candidates(matches, make_config(max_candidates=5))
    assert len(ranked.candidates) == 5
    scores = [c.match_score for c in ranked.candidates]
    assert scores == sorted(scores, reverse=True)
