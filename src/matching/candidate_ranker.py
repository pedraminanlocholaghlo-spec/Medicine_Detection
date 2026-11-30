"""Candidate ranking: one entry per medicine label, highest evidence first.

v2.1.0 (audit H-04): ranking is EVIDENCE-AWARE and alphabetical order no
longer decides anything. Each candidate aggregates, per canonical label:

  * match_score        - RapidFuzz similarity, EXACT is always 100,
  * matching_method    - EXACT beats FUZZY,
  * support            - number of DISTINCT query keys that hit the label
                         (independent OCR regions agreeing is real evidence),
  * coverage           - how much of the target key the matched query spans,
  * prefix_len         - shared leading characters (word beginnings survive
                         OCR errors; endings do not prove identity),
  * ocr_confidence     - only as the last tiebreaker.

When two candidates are truly indistinguishable (equal score and method), the
ranker keeps a deterministic insertion order and the decision engine reports
them as ambiguous - the user sees both alternatives. An ambiguous result is
preferable to an unsupported suggestion.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from src.matching.matcher import Match


@dataclass
class Candidate:
    medicine_label: str
    match_score: float
    matched_text: str
    ocr_confidence: float
    matching_method: str
    matched_alias: str | None = None
    support: int = 1                      # distinct query keys hitting this label
    coverage: float = 1.0                 # of the strongest match
    prefix_len: int = 0                   # of the strongest match

    def to_dict(self) -> dict:
        result = {
            "medicine_label": self.medicine_label,
            "match_score": round(self.match_score, 1),
            "matched_text": self.matched_text,
            "ocr_confidence": round(self.ocr_confidence, 3),
            "matching_method": self.matching_method,
            # Additive optional field (None unless the hit used a Persian alias).
            "matched_alias": self.matched_alias,
            # Additive evidence field (v2.1.0): independent queries supporting
            # this label. Existing consumers can ignore it safely.
            "support": self.support,
        }
        return result


@dataclass
class RankedCandidates:
    candidates: list[Candidate] = field(default_factory=list)

    @property
    def best(self) -> Candidate | None:
        return self.candidates[0] if self.candidates else None

    @property
    def best_score(self) -> float:
        return self.best.match_score if self.best else 0.0


def rank_candidates(matches: list[Match], config) -> RankedCandidates:
    """Deduplicate by label, keep the strongest evidence, then sort by evidence.

    The final sort deliberately has NO alphabetical component: a label with
    equal evidence keeps its insertion order (first seen), and equal-evidence
    labels are reported as ambiguous by decision_engine instead of being
    resolved by name.
    """
    support: dict[str, set[str]] = {}
    best: dict[str, Candidate] = {}
    for match in matches:
        support.setdefault(match.medicine_label, set()).add(match.query_key)
        candidate = Candidate(
            medicine_label=match.medicine_label,
            match_score=match.match_score,
            matched_text=match.matched_text,
            ocr_confidence=match.ocr_confidence,
            matching_method=match.matching_method,
            matched_alias=match.matched_alias,
            coverage=match.coverage,
            prefix_len=match.prefix_len,
        )
        current = best.get(match.medicine_label)
        if current is None or _is_stronger(candidate, current):
            best[match.medicine_label] = candidate

    ordered = sorted(
        best.values(),
        key=lambda item: (
            -item.match_score,
            item.matching_method != "EXACT",
            -len(support.get(item.medicine_label, ())),
            -item.coverage,
            -item.prefix_len,
            -item.ocr_confidence,
        ),
    )
    for candidate in ordered:
        candidate.support = len(support.get(candidate.medicine_label, ()))
    return RankedCandidates(candidates=ordered[: config.max_candidates])


def _is_stronger(new: Candidate, current: Candidate) -> bool:
    if new.match_score != current.match_score:
        return new.match_score > current.match_score
    if new.matching_method != current.matching_method:
        return new.matching_method == "EXACT"
    if new.coverage != current.coverage:
        return new.coverage > current.coverage
    if new.prefix_len != current.prefix_len:
        return new.prefix_len > current.prefix_len
    return new.ocr_confidence > current.ocr_confidence


def ambiguity(ranked: RankedCandidates, margin: float) -> tuple[bool, list[str]]:
    """Report near-ties so the user can review alternatives.

    `margin` is the ambiguity margin in score points (config.ambiguity_margin).
    Equal scores are always a near-tie regardless of the margin: identical
    evidence must not silently hide a competing medicine.
    """
    candidates = ranked.candidates
    if len(candidates) < 2:
        return False, []
    top, second = candidates[0], candidates[1]
    if top.match_score - second.match_score > margin:
        return False, []
    alternatives = [
        item.medicine_label
        for item in candidates[1:]
        if top.match_score - item.match_score <= margin
    ]
    return True, alternatives
