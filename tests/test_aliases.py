"""Persian alias tests: loader validation, exact/fuzzy alias matching, dedup."""
import pytest

from config import Config
from src.database.dataset_loader import AliasEntry, Dataset, DatasetError, DatasetLoader, MedicineLabel
from src.decision.decision_engine import decide
from src.matching.candidate_ranker import rank_candidates
from src.matching.matcher import Matcher
from src.ocr.text_detector import TextRegion
from src.text_processing.normalizer import compact_key


def make_config(tmp_path=None, aliases_path=None, **overrides):
    cfg = Config(log_requests=False)
    if aliases_path is not None:
        cfg.aliases_path = aliases_path
    for key, value in overrides.items():
        setattr(cfg, key, value)
    return cfg


def labels(*names):
    return [MedicineLabel(label=name, key=compact_key(name)) for name in names]


def match_with_aliases(regions, names, aliases, cfg=None):
    cfg = cfg or make_config()
    entries = [
        a if isinstance(a, AliasEntry) else AliasEntry(alias=a[0], key=compact_key(a[0]), medicine_label=a[1])
        for a in aliases
    ]
    matcher = Matcher(Dataset(labels=labels(*names)).labels, cfg, aliases=entries)
    outcome = matcher.match(regions)
    ranked = rank_candidates(outcome.matches, cfg)
    return ranked, decide(ranked, [r.text for r in regions], cfg.match_threshold, config=cfg)


def region(text, box=(10, 10, 300, 50), conf=0.95):
    return TextRegion(text=text, ocr_confidence=conf, bounding_box=list(box))


# --------------------------------------------------------------------- loader

def write_aliases(tmp_path, content):
    path = tmp_path / "aliases.csv"
    path.write_text(content, encoding="utf-8")
    return path


def write_labels(tmp_path, content):
    path = tmp_path / "labels.csv"
    path.write_text(content, encoding="utf-8")
    return path


def test_loader_loads_aliases_and_maps_to_canonical(tmp_path):
    labels_path = write_labels(
        tmp_path, "image_name,medicine_label\na.jpg,AMOXICILLIN\n"
    )
    aliases_path = write_aliases(
        tmp_path, "alias,medicine_label\nآموکسی سیلین,AMOXICILLIN\nآموکسی‌سیلین,AMOXICILLIN\n"
    )
    dataset = DatasetLoader(labels_path, tmp_path / "images", aliases_path).load()
    assert len(dataset.aliases) == 2
    assert all(a.medicine_label == "AMOXICILLIN" for a in dataset.aliases)
    # labels_in_dataset stays the UNIQUE CANONICAL count (aliases not counted).
    assert len(dataset) == 1


def test_loader_rejects_alias_with_unknown_label(tmp_path):
    labels_path = write_labels(tmp_path, "image_name,medicine_label\na.jpg,AMOXICILLIN\n")
    aliases_path = write_aliases(
        tmp_path, "alias,medicine_label\nآموکسی سیلین,NOTADRUG\n"
    )
    with pytest.raises(DatasetError):
        DatasetLoader(labels_path, tmp_path / "images", aliases_path).load()


def test_loader_rejects_wrong_alias_header(tmp_path):
    labels_path = write_labels(tmp_path, "image_name,medicine_label\na.jpg,AMOXICILLIN\n")
    aliases_path = write_aliases(tmp_path, "name,drug\nآموکسی,AMOXICILLIN\n")
    with pytest.raises(DatasetError):
        DatasetLoader(labels_path, tmp_path / "images", aliases_path).load()


def test_loader_missing_aliases_file_is_fine(tmp_path):
    labels_path = write_labels(tmp_path, "image_name,medicine_label\na.jpg,AMOXICILLIN\n")
    dataset = DatasetLoader(labels_path, tmp_path / "images", tmp_path / "nope.csv").load()
    assert dataset.aliases == []


def test_loader_rejects_alias_colliding_with_other_medicine_label(tmp_path):
    """M-04: an alias may not BE another medicine's canonical name."""
    labels_path = write_labels(
        tmp_path, "image_name,medicine_label\na.jpg,AMOXICILLIN\nb.jpg,IBUPROFEN\n"
    )
    # AMOXICILLIN is already the canonical key of a DIFFERENT medicine.
    aliases_path = write_aliases(tmp_path, "alias,medicine_label\nAMOXICILLIN,IBUPROFEN\n")
    with pytest.raises(DatasetError) as error:
        DatasetLoader(labels_path, tmp_path / "images", aliases_path).load()
    assert "collides with the canonical label 'AMOXICILLIN'" in str(error.value)
    assert "line 2" in str(error.value)


def test_loader_rejects_alias_pointing_to_two_medicines(tmp_path):
    labels_path = write_labels(
        tmp_path, "image_name,medicine_label\na.jpg,AMOXICILLIN\nb.jpg,IBUPROFEN\n"
    )
    aliases_path = write_aliases(
        tmp_path,
        "alias,medicine_label\nآموکسی سیلین,AMOXICILLIN\nآموکسی سیلین,IBUPROFEN\n",
    )
    with pytest.raises(DatasetError) as error:
        DatasetLoader(labels_path, tmp_path / "images", aliases_path).load()
    assert "maps to both" in str(error.value)
    assert "line 3" in str(error.value)


def test_dataset_protected_tokens_are_derived(tmp_path):
    """H-03 companion: loader fills Dataset.protected_tokens."""
    labels_path = write_labels(
        tmp_path, "image_name,medicine_label\na.jpg,VITAMIN B12\nb.jpg,AMOXICILLIN\n"
    )
    dataset = DatasetLoader(labels_path, tmp_path / "images").load()
    assert "B12" in dataset.protected_tokens
    assert "AMOXICILLIN" not in dataset.protected_tokens  # no at-risk fragment


# -------------------------------------------------------------------- matcher

def test_exact_alias_hit_returns_canonical_label():
    regions = [region("آموکسی سیلین")]
    ranked, decision = match_with_aliases(
        regions, ("AMOXICILLIN",), [("آموکسی سیلین", "AMOXICILLIN")]
    )
    assert ranked.best.medicine_label == "AMOXICILLIN"
    assert ranked.best.match_score == 100.0
    assert ranked.best.matching_method == "EXACT"
    assert ranked.best.matched_alias == "آموکسی سیلین"
    assert decision.status == "SUGGESTED"
    assert decision.suggested_medicine == "AMOXICILLIN"


def test_alias_with_arabic_kaf_yeh_spelling_hits_normalized_alias():
    # OCR returns Arabic-script variants; normalization must unify them.
    regions = [region("آموكسي سيلين")]
    ranked, _ = match_with_aliases(
        regions, ("AMOXICILLIN",), [("آموکسی سیلین", "AMOXICILLIN")]
    )
    assert ranked.best.medicine_label == "AMOXICILLIN"
    assert ranked.best.match_score == 100.0


def test_fuzzy_alias_hit_returns_canonical_label():
    regions = [region("آموکسی سیلين ۵۰۰")]  # extra token, close to the alias
    ranked, decision = match_with_aliases(
        regions, ("AMOXICILLIN",), [("آموکسی سیلین", "AMOXICILLIN")]
    )
    assert ranked.best.medicine_label == "AMOXICILLIN"
    assert decision.status == "SUGGESTED"


def test_alias_and_label_deduplicated_per_canonical():
    regions = [region("AMOXICILLIN"), region("آموکسی سیلین")]
    ranked, _ = match_with_aliases(
        regions, ("AMOXICILLIN",), [("آموکسی سیلین", "AMOXICILLIN")]
    )
    assert len(ranked.candidates) == 1
    assert ranked.candidates[0].match_score == 100.0


def test_alias_to_canonical_candidate_dict_has_matched_alias():
    ranked, _ = match_with_aliases(
        [region("آموکسی سیلین")], ("AMOXICILLIN",), [("آموکسی سیلین", "AMOXICILLIN")]
    )
    payload = ranked.candidates[0].to_dict()
    assert payload["matched_alias"] == "آموکسی سیلین"


def test_without_aliases_persian_text_yields_no_match():
    ranked, decision = match_with_aliases(
        [region("آموکسی سیلین")], ("AMOXICILLIN",), []
    )
    # A bare fuzzy comparison of Persian OCR text against the Latin label is
    # below the cutoff: no suggestion without aliases.
    assert decision.status == "UNKNOWN"
    assert all(c.medicine_label != "AMOXICILLIN" or c.match_score < 60 for c in ranked.candidates)
