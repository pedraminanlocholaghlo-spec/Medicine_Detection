"""Strength extraction and comparison (v2.2.0).

The strength printed on a package ("50000 IU", "500 MG", "0.5 MG") is parsed
as an independent, structured feature - value + canonical unit - instead of
being left to string similarity against the medicine name.

Design rules (all deliberate, all covered by tests):
  * Works on the RAW OCR text (folded for Arabic-script/digit variants), never
    on normalize_text() output, which would turn "0.5" into "0 5".
  * Conservative: a number is only a strength when it is directly followed by a
    known unit. Ranges ("250-500 MG"), glued tokens ("B12 MCG", "TAB500MG") and
    bare numbers produce NO mention - the system never guesses a strength.
  * "ML" alone is a pack VOLUME, not a strength, and is ignored. Concentrations
    ("5 MG/ML", "5 MG/5 ML") are kept with their own unit ("MG/ML").
  * Regions that describe the PATIENT DOSE ("take 2 tablets every 8 hours",
    "مصرف روزانه") are excluded: package strength != prescribed dose.
  * Comparison is dimension-aware: 1 G == 1000 MG == 1000000 MCG, but IU never
    equals MG.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation

from src.text_processing.normalizer import fold_arabic_script

MAX_PLAUSIBLE_VALUE = Decimal("10000000")

# canonical unit -> (dimension, factor to the dimension's base unit)
_UNIT_BASE = {
    "MG": ("MASS", Decimal(1)),
    "G": ("MASS", Decimal(1000)),
    "MCG": ("MASS", Decimal("0.001")),
    "IU": ("IU", Decimal(1)),
    "%": ("PERCENT", Decimal(1)),
    "MG/ML": ("MASS_PER_ML", Decimal(1)),
    "G/ML": ("MASS_PER_ML", Decimal(1000)),
    "MCG/ML": ("MASS_PER_ML", Decimal("0.001")),
    "IU/ML": ("IU_PER_ML", Decimal(1)),
}
SUPPORTED_UNITS = tuple(_UNIT_BASE)

# spelling (spaces/dots removed, folded) -> canonical unit
_UNIT_ALIASES = {
    "MG": "MG", "G": "G", "MCG": "MCG", "UG": "MCG", "IU": "IU", "UI": "IU", "%": "%",
    "MG/ML": "MG/ML", "G/ML": "G/ML", "MCG/ML": "MCG/ML", "UG/ML": "MCG/ML", "IU/ML": "IU/ML",
    "میلیگرم": "MG", "گرم": "G", "میکروگرم": "MCG", "واحدبینالمللی": "IU",
}

_NUMBER = r"\d+(?:[.,]\d+)*"
_UNITS = r"MCG|UG|MG|IU|UI|G|%|میلی\s*گرم|میکرو\s*گرم|گرم|واحد\s*بین\s*المللی"
_STRENGTH_RE = re.compile(
    rf"(?<![A-Z0-9.,\-\u0600-\u06FF])(?P<num>{_NUMBER})\s*(?P<unit>{_UNITS})"
    rf"(?P<per>\s*/\s*(?:(?P<den>\d+(?:[.,]\d+)?)\s*)?ML)?(?![A-Z\u0600-\u06FF])"
)
_DOSING_RE = re.compile(
    r"\b(?:DOSE|DOSAGE|DOSING|TAKE|DAILY|TWICE|THRICE|ONCE|EVERY|ADULTS?|PER\s+DAY|TIMES|HOURS?)\b"
    r"|روزانه|روزی|ساعت|بزرگسال|مقدار\s*مصرف|میزان\s*مصرف"
)


@dataclass(frozen=True)
class StrengthMention:
    value: Decimal
    unit: str                      # canonical unit, e.g. "IU", "MG", "MG/ML"
    raw: str                       # matched snippet (for the API; never logged)
    region_index: int | None = None
    ocr_confidence: float = 1.0

    def to_dict(self) -> dict:
        return {"value": number_out(self.value), "unit": self.unit, "raw": self.raw,
                "region_index": self.region_index, "ocr_confidence": round(float(self.ocr_confidence), 3)}


def number_out(value: Decimal):
    """JSON-friendly number: 50000 stays int, 0.5 stays float."""
    return int(value) if value == value.to_integral_value() else float(value)


def parse_number(text: str) -> Decimal | None:
    """Parse a folded numeric string. "50,000"->50000, "0,5"->0.5, "1.5"->1.5.

    Comma followed by exactly three digits after a 1-3 digit non-zero integer
    part is a thousands separator; any other comma is a decimal comma.
    A dot is always a decimal point ("1.000" is 1, documented limitation).
    """
    value = (text or "").strip()
    if not value:
        return None
    if re.fullmatch(r"[1-9]\d{0,2}(?:,\d{3})+(?:\.\d+)?", value):
        value = value.replace(",", "")
    else:
        value = value.replace(",", ".")
    try:
        number = Decimal(value)
    except InvalidOperation:
        return None
    return number if number.is_finite() else None


def canonical_unit(raw: str | None) -> str | None:
    """Canonical unit for a spelling ("mg", "IU", "میلی گرم", "mcg/ml") or None."""
    folded = re.sub(r"[\s.]+", "", fold_arabic_script(raw or "")).replace("\u039C", "M")
    folded = folded.replace("\u039CG", "MCG")
    return _UNIT_ALIASES.get(folded)


def to_base(value: Decimal, unit: str) -> tuple[str, Decimal]:
    dimension, factor = _UNIT_BASE[unit]
    return dimension, value * factor


def same_strength(value_a: Decimal, unit_a: str, value_b: Decimal, unit_b: str) -> bool:
    """Equal quantity in a compatible dimension (1 G == 1000 MG; IU != MG)."""
    dim_a, base_a = to_base(value_a, unit_a)
    dim_b, base_b = to_base(value_b, unit_b)
    return dim_a == dim_b and base_a == base_b


def _prepare(text: str) -> str:
    value = fold_arabic_script(text)
    value = value.replace("\u039CG", "MCG").replace("\u039C", "U")
    value = re.sub(r"\bI\.\s?U\.?", "IU", value)
    return value


def find_strengths(text: str) -> list[tuple[Decimal, str, str, tuple[int, int]]]:
    """All (value, canonical_unit, raw_snippet, span) strengths in one text."""
    folded = _prepare(text)
    found = []
    for match in _STRENGTH_RE.finditer(folded):
        number = parse_number(match.group("num"))
        unit = canonical_unit(match.group("unit"))
        if number is None or unit is None or number <= 0 or number > MAX_PLAUSIBLE_VALUE:
            continue
        if match.group("per"):
            if unit not in ("MG", "G", "MCG", "IU"):
                continue
            denominator = parse_number(match.group("den") or "1")
            if denominator is None or denominator <= 0:
                continue
            number, unit = number / denominator, f"{unit}/ML"
        found.append((number, unit, match.group(0).strip(), match.span()))
    return found


def strip_strength(text: str) -> str:
    """Text with strength snippets removed ("VITAMIN D3 50000 IU" -> "VITAMIN D3")."""
    folded = _prepare(text)
    pieces, last = [], 0
    for _, _, _, (start, end) in find_strengths(text):
        pieces.append(folded[last:start])
        last = end
    pieces.append(folded[last:])
    return re.sub(r"\s+", " ", "".join(pieces)).strip()


def is_dosing_text(text: str) -> bool:
    return bool(_DOSING_RE.search(_prepare(text).replace("تاریخ مصرف", " ")))


def extract_strengths(regions, min_confidence: float = 0.5) -> tuple[list[StrengthMention], dict]:
    """Strength mentions of every OCR region (reading-order index kept).

    Returns (usable_mentions, info). Mentions from dosing-instruction regions
    and from low-confidence regions are NOT usable; they are only counted in
    `info` so the API can report that strength evidence was weak.
    """
    usable: list[StrengthMention] = []
    ignored_dosing = 0
    low_confidence: list[StrengthMention] = []
    for index, region in enumerate(regions):
        seen = set()
        dosing = is_dosing_text(region.text)
        for value, unit, raw, _ in find_strengths(region.text):
            if (value, unit) in seen:
                continue
            seen.add((value, unit))
            mention = StrengthMention(value, unit, raw, index, float(region.ocr_confidence))
            if dosing:
                ignored_dosing += 1
            elif mention.ocr_confidence < min_confidence:
                low_confidence.append(mention)
            else:
                usable.append(mention)
    info = {
        "mentions": [m.to_dict() for m in usable],
        "ignored_dosing": ignored_dosing,
        "ignored_low_confidence": [m.to_dict() for m in low_confidence],
    }
    return usable, info
