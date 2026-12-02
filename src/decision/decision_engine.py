"""Selection rules: which CSV row (if any) does the evidence support?

Input: name matches from the matching engine + the dose read from the package.
Output: exactly one of three statuses, carrying ONLY the three CSV fields.

    MATCHED    — exactly one medicine row survives the evidence check.
    AMBIGUOUS  — the name matched but several rows (same name, different
                 doses, or several possible names) remain possible; no row is
                 selected arbitrarily.
    UNKNOWN    — no reliable match exists.

Rules (deliberately simple, no scoring heuristics):
  * a medicine name must match before anything can be selected;
  * when a row registers a dose and the package shows an EXPLICITLY
    CONFLICTING dose, that row is rejected — never offered as a match;
  * a row without a registered dose never conflicts (unknown != wrong);
  * the detected dose DISAMBIGUATES same-name rows with different doses;
  * if several rows survive and the evidence cannot separate them, the result
    is AMBIGUOUS rather than an arbitrary pick;
  * everything else is UNKNOWN.
"""
from __future__ import annotations

from dataclasses import dataclass

from src.database.medicine_store import Medicine, UnknownResult
from src.matching.medicine_matcher import DoseEvidence, MatchOutcome

MATCHED = "MATCHED"
AMBIGUOUS = "AMBIGUOUS"
UNKNOWN = "UNKNOWN"


@dataclass
class Decision:
    status: str
    medicine: Medicine | None = None

    def to_dict(self) -> dict:
        """The ONLY output shape in the whole application (three fields + status)."""
        if self.medicine is None:
            return UnknownResult(self.status).to_output()
        return self.medicine.to_output(self.status)


def decide(outcome: MatchOutcome) -> Decision:
    """Apply the selection rules to one page of matching evidence."""
    if not outcome.matches:
        return Decision(UNKNOWN)

    # Distinct products among the name matches (duplicate rows collapse).
    products: list[Medicine] = []
    for match in outcome.matches:
        if all(match.medicine.identity() != item.identity() for item in products):
            products.append(match.medicine)

    dose: DoseEvidence | None = outcome.dose
    if dose is None or outcome.dose_unreliable:
        # No usable dose evidence: nothing may be rejected or preferred.
        if len(products) == 1:
            return Decision(MATCHED, products[0])
        return Decision(AMBIGUOUS)

    survivors = [item for item in products if not item.has_registered_dose or dose.matches(item)]
    if len(survivors) == 1:
        return Decision(MATCHED, survivors[0])
    if len(survivors) > 1:
        return Decision(AMBIGUOUS)
    # Every candidate's registered dose conflicts with the package.
    # A single explicitly-conflicting candidate is a plain UNKNOWN; several
    # conflicting candidates for one matched name mean the package is not any
    # registered dose of it — still UNKNOWN, never a guess.
    return Decision(UNKNOWN)
