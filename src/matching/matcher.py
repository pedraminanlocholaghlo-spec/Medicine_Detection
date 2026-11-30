"""Two-stage medicine label matching: exact first, then RapidFuzz fuzzy.

Queries are built only from meaningful tokens and from *adjacent* OCR regions
(same row / directly stacked). The whole page is never blindly concatenated.

Persian aliases (optional) add comparison keys: an alias key matches exactly
like a label key and a hit returns the CANONICAL English label. Candidates are
still deduplicated per canonical label by the ranker.

Fuzzy safeguards (v2.1.0, audit H-02/H-04):
  * a fuzzy hit must share at least `fuzzy_min_common_prefix` (Latin) or
    `fuzzy_min_common_prefix_fa` (Persian) leading characters with the target,
    so suffix-only lookalikes (-CILLIN, -DAZOLE) cannot win;
  * every match carries evidence (query coverage, common-prefix length) which
    the candidate ranker uses instead of alphabetical tie-breaking.
"""
from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Sequence

from rapidfuzz import fuzz, process

from src.database.dataset_loader import AliasEntry, MedicineLabel, derive_protected_tokens
from src.ocr.text_detector import TextRegion, adjacent_pairs
from src.text_processing.normalizer import compact_key, contains_rtl, corrected_tokens, normalize_text, tokenize


@dataclass(frozen=True)
class Query:
    text: str                 # human readable OCR-derived text
    key: str                  # compact comparison key
    ocr_confidence: float
    region_indices: tuple


@dataclass(frozen=True)
class Match:
    medicine_label: str       # CANONICAL label
    match_score: float
    matched_text: str
    ocr_confidence: float
    matching_method: str      # "EXACT" or "FUZZY"
    query_key: str
    matched_alias: str | None = None   # alias display form when the hit used an alias key
    # Evidence fields for the ranker (H-04). Defaults keep positional
    # construction in older tests working.
    coverage: float = 1.0     # len(query key) / len(target key), capped at 1.0
    prefix_len: int = 0       # common leading characters of query and target key


@dataclass
class MatchOutcome:
    matches: list[Match]
    queries: int
    exact_hits: int
    timings_ms: dict


def common_prefix_len(a: str, b: str) -> int:
    """Length of the shared leading character run of two comparison keys."""
    limit = min(len(a), len(b))
    index = 0
    while index < limit and a[index] == b[index]:
        index += 1
    return index


def _ignored_tokens(config) -> frozenset:
    """English + Persian noise tokens (both stored in normalized form)."""
    persian = getattr(config, "persian_ignored_tokens", frozenset())
    return frozenset(config.ignored_tokens) | frozenset(persian)


def _min_fuzzy_length(query: Query, config) -> int:
    """Persian keys use the Persian-specific floor, Latin keys the global one."""
    if contains_rtl(query.key):
        return getattr(config, "min_fuzzy_query_length_fa", config.min_fuzzy_query_length)
    return config.min_fuzzy_query_length


def _min_prefix(query: Query, config) -> int:
    """Required shared prefix for a fuzzy hit (Persian keys use their own floor)."""
    if contains_rtl(query.key):
        return getattr(config, "fuzzy_min_common_prefix_fa", config.fuzzy_min_common_prefix)
    return config.fuzzy_min_common_prefix


def _token_combinations(tokens: Sequence[str]) -> list[list[str]]:
    """Single tokens, adjacent pairs and the full (short) sequence."""
    combinations: list[list[str]] = [[token] for token in tokens]
    combinations.extend([tokens[i : i + 2] for i in range(len(tokens) - 1)])
    if 2 <= len(tokens) <= 6:
        combinations.append(list(tokens))
    return combinations


def build_queries(regions: Sequence[TextRegion], config, protected: frozenset = frozenset()) -> list[Query]:
    candidates: list[tuple[list[str], float, tuple]] = []
    tokens_per_region: list[list[str]] = []
    ignored = _ignored_tokens(config)

    for index, region in enumerate(regions):
        tokens = tokenize(region.text, ignored, protected)
        tokens_per_region.append(tokens)
        for combination in _token_combinations(tokens):
            candidates.append((combination, region.ocr_confidence, (index,)))

    if config.combine_adjacent:
        for left, right in adjacent_pairs(regions):
            combined = tokens_per_region[left] + tokens_per_region[right]
            if not combined:
                continue
            # Keep short, name-sized combinations only.
            for combination in _token_combinations(combined[-6:]):
                if len(combination) < 2:
                    continue
                candidates.append(
                    (
                        combination,
                        min(regions[left].ocr_confidence, regions[right].ocr_confidence),
                        (left, right),
                    )
                )

    best: dict[str, Query] = {}
    for tokens, confidence, indices in candidates:
        # Original tokens and the controlled OCR-corrected variant are both
        # searched; the original is never replaced. Persian tokens never
        # receive the Latin digit->letter correction (see normalizer).
        for variant in (list(tokens), corrected_tokens(tokens)):
            text = normalize_text(" ".join(variant))
            key = compact_key(text)
            if len(key) < config.min_query_length:
                continue
            current = best.get(key)
            if current is None or confidence > current.ocr_confidence:
                best[key] = Query(text=text, key=key, ocr_confidence=confidence, region_indices=indices)

    queries = sorted(best.values(), key=lambda query: -query.ocr_confidence)
    return queries[: config.max_queries]


class Matcher:
    def __init__(
        self,
        labels: Sequence[MedicineLabel],
        config,
        aliases: Sequence[AliasEntry] | Sequence[tuple[str, str]] = (),
    ):
        self.labels = list(labels)
        self.config = config
        self._by_key = {label.key: label for label in self.labels}
        self._scorer = getattr(fuzz, config.fuzzy_scorer)

        # alias comparison key -> (canonical label, alias display form)
        self._alias_by_key: dict[str, tuple[str, str]] = {}
        for alias in aliases:
            if isinstance(alias, AliasEntry):
                alias_key, alias_display, canonical = alias.key, alias.alias, alias.medicine_label
            else:  # tolerate (key, canonical_label) tuples in tests
                alias_key, canonical = alias
                alias_display = alias_key
            if alias_key in self._by_key:
                continue  # identical to the canonical key; exact path already covers it
            self._alias_by_key[alias_key] = (canonical, alias_display)

        # Fuzzy search runs over label keys and alias keys alike.
        self._fuzzy_targets = list(self._by_key.keys()) + [
            key for key in self._alias_by_key if key not in self._by_key
        ]

        # H-03: name fragments from canonical labels and verified aliases
        # survive tokenization ("VITAMIN B12" keeps B12, "CO-TRIMOXAZOLE"
        # keeps CO although CO is also a packaging noise word).
        self._protected = derive_protected_tokens(
            self.labels, aliases, ignored=_ignored_tokens(config)
        )

    def _canonical(self, key: str) -> tuple[str, str | None]:
        """Return (canonical label, alias display or None) for a comparison key."""
        label = self._by_key.get(key)
        if label is not None:
            return label.label, None
        alias_hit = self._alias_by_key.get(key)
        if alias_hit is not None:
            return alias_hit[0], alias_hit[1]
        return "", None

    def match(self, regions: Sequence[TextRegion]) -> MatchOutcome:
        timings = {"exact_matching": 0.0, "fuzzy_matching": 0.0}
        matches: list[Match] = []
        exact_hits = 0

        started = time.perf_counter()
        queries = build_queries(regions, self.config, self._protected)
        timings["normalization"] = (time.perf_counter() - started) * 1000

        exact_started = time.perf_counter()
        fuzzy_queries: list[Query] = []
        for query in queries:
            canonical, matched_alias = self._canonical(query.key)
            if canonical == "":
                fuzzy_queries.append(query)
                continue
            exact_hits += 1
            matches.append(
                Match(
                    medicine_label=canonical,
                    match_score=100.0,
                    matched_text=query.text,
                    ocr_confidence=query.ocr_confidence,
                    matching_method="EXACT",
                    query_key=query.key,
                    matched_alias=matched_alias,
                    coverage=1.0,
                    prefix_len=len(query.key),
                )
            )
        timings["exact_matching"] = (time.perf_counter() - exact_started) * 1000

        fuzzy_started = time.perf_counter()
        for query in fuzzy_queries:
            if len(query.key) < _min_fuzzy_length(query, self.config):
                continue
            required_prefix = _min_prefix(query, self.config)
            results = process.extract(
                query.key,
                self._fuzzy_targets,
                scorer=self._scorer,
                score_cutoff=self.config.fuzzy_candidate_cutoff,
                limit=self.config.top_k_per_query,
            )
            for key, score, _ in results:
                # H-02: reject suffix-only lookalikes. A fuzzy candidate must
                # share the beginning of the word with the query; drug-name
                # suffixes (-CILLIN, -DAZOLE, -DROPS) alone are not evidence.
                # EXCEPTION (measured on real OCR replays): Arabic-script OCR
                # frequently corrupts ONLY the first letter (dots of پ/ب, آ/ا,
                # a dropped alef), zeroing the prefix on an otherwise
                # near-identical word. When the similarity is itself strong
                # (>= fuzzy_prefix_override_score), the candidate is kept.
                prefix = common_prefix_len(query.key, key)
                if (
                    prefix < required_prefix
                    and score < self.config.fuzzy_prefix_override_score
                ):
                    continue
                canonical, matched_alias = self._canonical(key)
                if not canonical:
                    continue
                matches.append(
                    Match(
                        medicine_label=canonical,
                        match_score=float(score),
                        matched_text=query.text,
                        ocr_confidence=query.ocr_confidence,
                        matching_method="FUZZY",
                        query_key=query.key,
                        matched_alias=matched_alias,
                        coverage=min(1.0, len(query.key) / max(1, len(key))),
                        prefix_len=prefix,
                    )
                )
        timings["fuzzy_matching"] = (time.perf_counter() - fuzzy_started) * 1000

        return MatchOutcome(
            matches=matches, queries=len(queries), exact_hits=exact_hits, timings_ms=timings
        )
