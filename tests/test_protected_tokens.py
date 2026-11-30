"""H-03 protected-token tests: medicine-name fragments survive tokenization.

The tokenizer must keep strength tokens ("B12", "D3"), single letters that are
part of real names ("V" in PENICILLIN V, "D" in CALCIUM + VITAMIN D) and noise-
collision tokens ("CO" in CO-TRIMOXAZOLE) - but only when they come from
canonical labels or VERIFIED aliases. Unrelated numeric OCR fragments are
still dropped.
"""
from config import Config
from src.database.dataset_loader import AliasEntry, Dataset, MedicineLabel, derive_protected_tokens
from src.decision.decision_engine import decide
from src.matching.candidate_ranker import rank_candidates
from src.matching.matcher import Matcher
from src.ocr.text_detector import TextRegion
from src.text_processing.normalizer import compact_key, tokenize


def make_config(**overrides):
    cfg = Config(log_requests=False)
    for key, value in overrides.items():
        setattr(cfg, key, value)
    return cfg


def labels_for(*names):
    return [MedicineLabel(label=name, key=compact_key(name)) for name in names]


def region(text, box=(10, 10, 300, 50), conf=0.95):
    return TextRegion(text=text, ocr_confidence=conf, bounding_box=list(box))


def match_regions(regions, names, aliases=(), cfg=None):
    cfg = cfg or make_config()
    entries = [
        a if isinstance(a, AliasEntry) else AliasEntry(alias=a[0], key=compact_key(a[0]), medicine_label=a[1])
        for a in aliases
    ]
    matcher = Matcher(labels_for(*names), cfg, aliases=entries)
    outcome = matcher.match(regions)
    ranked = rank_candidates(outcome.matches, cfg)
    return ranked, decide(ranked, [r.text for r in regions], cfg.match_threshold, config=cfg)


# ------------------------------------------------------------ tokenizer unit

def test_b12_survives_tokenization_when_label_is_registered():
    cfg = make_config()
    matcher = Matcher(labels_for("VITAMIN B12"), cfg)
    protected = matcher._protected
    assert "B12" in protected
    assert tokenize("VITAMIN B12 1000", cfg.ignored_tokens, protected) == ["VITAMIN", "B12"]


def test_strength_token_without_registered_label_still_dropped():
    # "B12" is only protected when a label/alias actually contains it.
    cfg = make_config()
    matcher = Matcher(labels_for("AMOXICILLIN"), cfg)
    assert tokenize("VITAMIN B12", cfg.ignored_tokens, matcher._protected) == ["VITAMIN"]


def test_single_letter_v_from_penicillin_v_survives():
    ranked, _ = match_regions([region("PENICILLIN V")], ("PENICILLIN V",))
    assert ranked.best.medicine_label == "PENICILLIN V"
    assert ranked.best.match_score == 100.0


def test_vitamin_b12_exact_match_end_to_end():
    ranked, decision = match_regions([region("VITAMIN B12")], ("VITAMIN B12",))
    assert ranked.best.medicine_label == "VITAMIN B12"
    assert ranked.best.matching_method == "EXACT"
    assert decision.status == "SUGGESTED"


def test_vitamin_d3_and_b1_protected():
    cfg = make_config()
    matcher = Matcher(labels_for("VITAMIN D3", "VITAMIN B1", "VITAMIN B6"), cfg)
    assert {"D3", "B1", "B6"} <= matcher._protected
    ranked, decision = match_regions([region("VITAMIN D3")], ("VITAMIN D3",), cfg=cfg)
    assert ranked.best.medicine_label == "VITAMIN D3"
    assert decision.status == "SUGGESTED"


def test_co_of_co_trimoxazole_survives_noise_filter():
    # "CO" is in the packaging noise set, but CO-TRIMOXAZOLE needs it.
    cfg = make_config()
    matcher = Matcher(labels_for("CO-TRIMOXAZOLE"), cfg)
    assert "CO" in matcher._protected
    ranked, decision = match_regions([region("CO-TRIMOXAZOLE")], ("CO-TRIMOXAZOLE",), cfg=cfg)
    assert ranked.best.medicine_label == "CO-TRIMOXAZOLE"
    assert ranked.best.match_score == 100.0


def test_calcium_plus_vitamin_d_exact():
    ranked, decision = match_regions([region("CALCIUM + VITAMIN D")], ("CALCIUM + VITAMIN D",))
    assert ranked.best.medicine_label == "CALCIUM + VITAMIN D"
    assert decision.status == "SUGGESTED"


def test_unrelated_numeric_fragments_still_dropped():
    cfg = make_config()
    matcher = Matcher(labels_for("AMOXICILLIN"), cfg)
    assert tokenize("EXP 2027 500 MG", cfg.ignored_tokens, matcher._protected) == []
    assert tokenize("AMOXICILLIN 500", cfg.ignored_tokens, matcher._protected) == ["AMOXICILLIN"]


# ------------------------------------------------------- derivation internals

def test_derive_protected_tokens_from_labels_and_verified_aliases():
    labels = labels_for("VITAMIN B12")
    aliases = [AliasEntry(alias="ویتامین ب 12", key=compact_key("ویتامین ب 12"), medicine_label="VITAMIN B12")]
    protected = derive_protected_tokens(labels, aliases)
    assert "B12" in protected
    assert "ب" in protected      # single Persian letter inside the alias
    assert "12" in protected     # digits-only token inside the alias


def test_derive_protected_tokens_ignores_non_risky_label_tokens():
    protected = derive_protected_tokens(labels_for("AMOXICILLIN"))
    assert protected == frozenset()  # AMOXICILLIN has no at-risk fragment


def test_noise_collision_protection_requires_ignored_set():
    labels = labels_for("CO-TRIMOXAZOLE")
    assert "CO" not in derive_protected_tokens(labels)                 # intrinsic only
    assert "CO" in derive_protected_tokens(labels, ignored={"CO"})     # with noise set


def test_verified_alias_enables_persian_strength_query():
    # Alias tokens survive tokenization, so the Persian strength reaches the
    # alias key and matches exactly.
    ranked, decision = match_regions(
        [region("ویتامین ب 12")],
        ("VITAMIN B12",),
        aliases=[("ویتامین ب 12", "VITAMIN B12")],
    )
    assert ranked.best.medicine_label == "VITAMIN B12"
    assert decision.status == "SUGGESTED"
    assert ranked.best.matched_alias is not None
