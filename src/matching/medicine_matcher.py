"""THE matching engine: OCR text vs the three CSV fields. Nothing else.

Inputs are the OCR text regions (unchanged PaddleOCR pipeline). Only
medicines.csv participates: name_en, name_fa, dose. There are no aliases, no
brand names, no medicine IDs, no catalog metadata and no hidden Python name
lists.

Phase 1 — EXACT name match (whole word):
    the normalized OCR text (all regions joined in reading order) must contain
    the normalized English OR Persian name as a whole word. Either language is
    sufficient to identify a name candidate.

Phase 2 — FUZZY fallback (runs ONLY when exact matching found nothing):
    per-token queries (single tokens, adjacent pairs, short sequences, plus the
    controlled 0->O OCR-correction variant) are scored against the compact
    name keys with RapidFuzz. The audited safeguards are kept unchanged:
    fuzzy_candidate_cutoff for collection, match_threshold for acceptance, the
    common-prefix floor (fuzzy_min_common_prefix / _fa) against suffix-only
    lookalikes, and the strong-similarity override for Arabic-script first-
    letter OCR errors.

Dose evidence is parsed from the raw OCR text with the shared strength
utilities (Persian/Arabic digits, unit capitalization, mg / g / mcg / IU / %
and mg/5 ml concentrations). Dosing-instruction regions ("take 2 tablets...")
and low-confidence regions never produce dose evidence. When the page shows
more than one DISTINCT dose, the evidence is discarded as unreliable — never
guessed.

The selection rules (conflict rejection, disambiguation by dose, ambiguity,
UNKNOWN) live in decision_engine.decide(); this module only gathers evidence.
"""
from __future__ import annotations

import re
import time
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Sequence

from rapidfuzz import fuzz, process

from src.database.medicine_store import Medicine, MedicineStore, derive_protected_tokens
from src.ocr.text_detector import TextRegion, adjacent_pairs
from src.text_processing.normalizer import (
    compact_key,
    contains_rtl,
    corrected_tokens,
    normalize_text,
    tokenize,
)
from src.text_processing.strength import extract_strengths, same_strength


@dataclass(frozen=True)
class DoseEvidence:
    """One distinct dose read from the package (value in canonical unit)."""

    value: Decimal
    unit: str        # canonical unit, e.g. "MG", "IU", "MG/ML"
    raw: str         # matched OCR snippet (debug only, never logged)

    def matches(self, medicine: Medicine) -> bool:
        """True when the medicine's REGISTERED dose equals the detected dose."""
        if not medicine.has_registered_dose:
            return False
        return same_strength(medicine.dose_value, medicine.dose_unit, self.value, self.unit)


@dataclass(frozen=True)
class NameMatch:
    """One CSV row whose name (English or Persian) matched the OCR text."""

    medicine: Medicine
    method: str          # "EXACT" or "FUZZY"
    score: float         # 100 for exact, RapidFuzz score for fuzzy
    matched_key: str     # the name key that matched
    language: str        # "en" or "fa"


@dataclass
class MatchOutcome:
    matches: list[NameMatch] = field(default_factory=list)
    dose: DoseEvidence | None = None
    dose_unreliable: bool = False       # several distinct doses on the page
    queries: int = 0
    timings_ms: dict = field(default_factory=dict)


def _contains_word(haystack: str, needle: str) -> bool:
    """Whole-word containment on whitespace-normalized text."""
    if not needle:
        return False
    return re.search(rf"(?:^| ){re.escape(needle)}(?: |$)", haystack) is not None


def _token_combinations(tokens: Sequence[str]) -> list[list[str]]:
    """Single tokens, adjacent pairs and the full (short) sequence."""
    combinations: list[list[str]] = [[token] for token in tokens]
    combinations.extend([tokens[i : i + 2] for i in range(len(tokens) - 1)])
    if 2 <= len(tokens) <= 6:
        combinations.append(list(tokens))
    return combinations


def build_queries(regions: Sequence[TextRegion], config, protected: frozenset) -> list[tuple[str, float]]:
    """Normalized comparison keys built from meaningful OCR token groups.

    Same token-grouping strategy as before (single tokens, adjacent pairs,
    directly stacked region pairs), with the controlled OCR-corrected variant
    searched alongside the original — never instead of it.
    """
    candidates: list[tuple[list[str], float]] = []
    tokens_per_region: list[list[str]] = []
    ignored = frozenset(config.ignored_tokens) | frozenset(getattr(config, "persian_ignored_tokens", frozenset()))

    for region in regions:
        tokens = tokenize(region.text, ignored, protected)
        tokens_per_region.append(tokens)
        for combination in _token_combinations(tokens):
            candidates.append((combination, region.ocr_confidence))

    if config.combine_adjacent:
        for left, right in adjacent_pairs(regions):
            combined = tokens_per_region[left] + tokens_per_region[right]
            if len(combined) < 2:
                continue
            for combination in _token_combinations(combined[-6:]):
                candidates.append(
                    (
                        combination,
                        min(regions[left].ocr_confidence, regions[right].ocr_confidence),
                    )
                )

    best: dict[str, float] = {}
    for tokens, confidence in candidates:
        for variant in (list(tokens), corrected_tokens(tokens)):
            key = compact_key(normalize_text(" ".join(variant)))
            if len(key) < config.min_query_length:
                continue
            if confidence > best.get(key, -1.0):
                best[key] = confidence
    return sorted(best.items(), key=lambda item: -item[1])[: config.max_queries]


def _min_fuzzy_length(key: str, config) -> int:
    """Persian keys use the Persian-specific floor, Latin keys the global one."""
    if contains_rtl(key):
        return getattr(config, "min_fuzzy_query_length_fa", config.min_fuzzy_query_length)
    return config.min_fuzzy_query_length


def _min_prefix(key: str, config) -> int:
    """Required shared prefix for a fuzzy hit (Persian keys use their own floor)."""
    if contains_rtl(key):
        return getattr(config, "fuzzy_min_common_prefix_fa", config.fuzzy_min_common_prefix)
    return config.fuzzy_min_common_prefix


def common_prefix_len(a: str, b: str) -> int:
    limit = min(len(a), len(b))
    index = 0
    while index < limit and a[index] == b[index]:
        index += 1
    return index


class MedicineMatcher:
    """Compares OCR text against name_en / name_fa / dose ONLY."""

    def __init__(self, store: MedicineStore, config):
        self.store = store
        self.config = config
        self._scorer = getattr(fuzz, config.fuzzy_scorer)
        self._protected = derive_protected_tokens(
            store.name_texts(),
            ignored=frozenset(config.ignored_tokens)
            | frozenset(getattr(config, "persian_ignored_tokens", frozenset())),
        )
        # Fuzzy targets: (compact name key, medicine, language). Keys shorter
        # than min_query_length can never match reliably and are excluded.
        self._targets: list[tuple[str, Medicine, str]] = []
        seen: set[tuple[str, str]] = set()
        for medicine in store.medicines:
            for language, key in (("en", medicine.key_en), ("fa", medicine.key_fa)):
                if key and len(key) >= config.min_query_length and (key, language) not in seen:
                    seen.add((key, language))
                    self._targets.append((key, medicine, language))

    # ------------------------------------------------------------ evidence
    def match(self, regions: Sequence[TextRegion]) -> MatchOutcome:
        outcome = MatchOutcome()
        started = time.perf_counter()

        # Exact-name contexts, same discipline as the fuzzy queries: a name is
        # only searched WITHIN one region or across DIRECTLY adjacent regions.
        # Distant regions are never concatenated (a far-apart "آموکسی" must
        # not silently meet a far-apart "سیلین").
        contexts = [normalize_text(region.text) for region in regions]
        for left, right in adjacent_pairs(regions):
            contexts.append(normalize_text(f"{regions[left].text} {regions[right].text}"))
        outcome.timings_ms["normalization"] = (time.perf_counter() - started) * 1000

        exact_started = time.perf_counter()
        seen: set[tuple] = set()
        for context in contexts:
            for medicine in self.store.medicines:
                if medicine.norm_en and len(medicine.key_en) >= self.config.min_query_length \
                        and _contains_word(context, medicine.norm_en):
                    signature = (medicine.identity(), "en")
                elif medicine.norm_fa and len(medicine.key_fa) >= self.config.min_query_length \
                        and _contains_word(context, medicine.norm_fa):
                    signature = (medicine.identity(), "fa")
                else:
                    continue
                if signature in seen:
                    continue
                seen.add(signature)
                outcome.matches.append(
                    NameMatch(medicine, "EXACT", 100.0,
                              medicine.key_en if signature[1] == "en" else medicine.key_fa,
                              signature[1])
                )
        outcome.timings_ms["exact_matching"] = (time.perf_counter() - exact_started) * 1000

        if not outcome.matches:
            fuzzy_started = time.perf_counter()
            queries = build_queries(regions, self.config, self._protected)
            outcome.queries = len(queries)
            choices = [key for key, _, _ in self._targets]
            for query_key, confidence in queries:
                if len(query_key) < _min_fuzzy_length(query_key, self.config):
                    continue
                required_prefix = _min_prefix(query_key, self.config)
                results = process.extract(
                    query_key,
                    choices,
                    scorer=self._scorer,
                    score_cutoff=self.config.fuzzy_candidate_cutoff,
                    limit=max(self.config.top_k_per_query * 8, 40),
                )
                accepted = 0
                for key, score, _ in results:
                    if accepted >= self.config.top_k_per_query:
                        break
                    # H-02 safeguard: reject suffix-only lookalikes unless the
                    # similarity alone is strong evidence (first-letter OCR
                    # errors in Arabic script zero the prefix on near-identical
                    # words — measured exception, unchanged).
                    prefix = common_prefix_len(query_key, key)
                    if prefix < required_prefix and score < self.config.fuzzy_prefix_override_score:
                        continue
                    if score < self.config.match_threshold:
                        continue
                    index = choices.index(key)
                    _, medicine, language = self._targets[index]
                    outcome.matches.append(
                        NameMatch(medicine, "FUZZY", float(score), key, language)
                    )
                    accepted += 1
            outcome.timings_ms["fuzzy_matching"] = (time.perf_counter() - fuzzy_started) * 1000

        dose_started = time.perf_counter()
        outcome.dose, outcome.dose_unreliable = self._dose_evidence(regions)
        outcome.timings_ms["dose_extraction"] = (time.perf_counter() - dose_started) * 1000
        return outcome

    def _dose_evidence(self, regions: Sequence[TextRegion]) -> tuple[DoseEvidence | None, bool]:
        """The single distinct dose on the package, or None when unreliable.

        Conservative by construction: dosing-instruction regions and
        low-confidence regions produce no evidence (extract_strengths), bare
        numbers without a unit never count, and several DISTINCT doses on one
        page mean the evidence is discarded, not averaged or guessed.
        """
        mentions, _ = extract_strengths(regions, self.config.dose_min_confidence)
        distinct: dict[tuple[Decimal, str], str] = {}
        for mention in mentions:
            distinct.setdefault((mention.value, mention.unit), mention.raw)
        if not distinct:
            return None, False
        if len(distinct) > 1:
            return None, True
        (value, unit), raw = next(iter(distinct.items()))
        return DoseEvidence(value=value, unit=unit, raw=raw), False
