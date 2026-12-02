"""THE medicine database: `dataset/annotations/medicines.csv` (three columns).

ONE CSV FILE. THREE COLUMNS:

    name_en,name_fa,dose

One row is ONE medicine entry with ONE dose; the same medicine may appear in
several rows with different doses. The owner maintains the file by hand —
the application never invents Persian names, never guesses doses and never
writes to the file.

This is the ONLY database the application reads for recognition. The legacy
files (labels.csv, aliases.csv, aliases_proposed.csv, medicine_catalog.csv)
remain in the repository as backup data only; NOTHING in `src/`, `main.py` or
`config.py` reads them (tests/test_legacy_db_isolation.py enforces that).

Loading rules (fail fast on ambiguity, warn on recoverable problems):
  * header must be exactly the three columns;
  * an empty `name_en` is FATAL (the English name is the row's identity);
  * `name_fa` must be Persian text when present (Arabic-script letters, no
    Latin letters) — otherwise a warning is issued and the cell is ignored;
  * `dose` is parsed with the shared strength utilities (value + canonical
    unit). A non-empty dose that cannot be parsed stays in the file but is
    treated as UNREGISTERED for matching (never guessed);
  * duplicate rows collapse with a warning (same name and same dose); the
    same name with DIFFERENT doses stays — that is the point of the file.
"""
from __future__ import annotations

import csv
import re
import unicodedata
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path

from src.text_processing.normalizer import compact_key, contains_rtl, normalize_text
from src.text_processing.strength import find_strengths

COLUMNS = ("name_en", "name_fa", "dose")
MAX_NAME_LENGTH = 200


class MedicineStoreError(ValueError):
    """Raised when medicines.csv is missing or structurally broken."""


@dataclass(frozen=True)
class Medicine:
    """One CSV row: the owner's three fields plus their comparison keys."""

    name_en: str                       # display form, as the owner typed it
    name_fa: str | None                # display form or None (unknown)
    dose: str | None                   # display form or None (unknown)
    norm_en: str                       # normalize_text form (exact matching)
    norm_fa: str | None
    key_en: str                        # compact key (fuzzy matching)
    key_fa: str | None
    dose_value: Decimal | None         # parsed dose (None = unregistered)
    dose_unit: str | None              # canonical unit, e.g. "MG", "IU", "MG/ML"

    @property
    def has_registered_dose(self) -> bool:
        return self.dose_value is not None and self.dose_unit is not None

    def identity(self) -> tuple:
        """What makes one row a distinct product (for ambiguity decisions)."""
        return (self.key_en, self.key_fa, self.dose_value, self.dose_unit)

    def to_output(self, status: str) -> dict:
        """The ONLY medicine output shape in the whole application."""
        return {
            "status": status,
            "name_en": self.name_en,
            "name_fa": self.name_fa,
            "dose": self.dose,
        }


@dataclass(frozen=True)
class UnknownResult:
    """Shared UNKNOWN / AMBIGUOUS shape: no medicine information at all."""

    status: str

    def to_output(self) -> dict:
        return {"status": self.status, "name_en": None, "name_fa": None, "dose": None}


def _is_at_risk_token(token: str) -> bool:
    """True for tokens the generic tokenizer would drop as OCR noise.

    Single letters ("V", "D"), mostly-digit tokens ("B12", "500") and pure
    digits ("12") are dropped from OCR text by default — unless they are part
    of a real medicine name.
    """
    if len(token) < 2 or not any(ch.isalpha() for ch in token):
        return True
    digits = sum(ch.isdigit() for ch in token)
    return bool(digits and digits / len(token) > 0.4)


def derive_protected_tokens(names, ignored: frozenset = frozenset()) -> frozenset:
    """Name fragments that tokenization must keep ("B12", "D3", "CO", "ب").

    Derived ONLY from medicines.csv names (the three columns). A token that is
    intrinsically at risk or collides with a packaging-noise word while being
    part of a real name ("CO" in CO-TRIMOXAZOLE) is protected.
    """
    protected: set[str] = set()
    for name in names:
        for token in normalize_text(name or "").split():
            if token in ignored or _is_at_risk_token(token):
                protected.add(token)
    return frozenset(protected)


def _clean_cell(raw: str) -> str:
    """NFC + whitespace collapse for one CSV cell."""
    return re.sub(r"\s+", " ", unicodedata.normalize("NFC", raw or "")).strip()


def _is_valid_persian(text: str) -> bool:
    """Persian text = Arabic-script letters present, no Latin letters."""
    return bool(text) and contains_rtl(text) and not re.search(r"[A-Za-z]", text)


class MedicineStore:
    """Read-only view of medicines.csv (the single runtime database)."""

    def __init__(self, medicines: list[Medicine], warnings: list[str], path: Path):
        self.medicines = medicines
        self.warnings = warnings
        self.path = Path(path)

    def __len__(self) -> int:
        return len(self.medicines)

    @classmethod
    def load(cls, path) -> "MedicineStore":
        path = Path(path)
        if not path.exists():
            raise MedicineStoreError(
                f"Medicine database not found: {path}. "
                "Create dataset/annotations/medicines.csv with the three columns "
                "name_en,name_fa,dose (see README section 'The medicine database')."
            )
        warnings: list[str] = []
        medicines: list[Medicine] = []
        seen: dict[tuple, int] = {}

        with open(path, encoding="utf-8-sig", newline="") as handle:
            reader = csv.DictReader(handle)
            fieldnames = [(name or "").strip() for name in (reader.fieldnames or [])]
            if fieldnames != list(COLUMNS):
                raise MedicineStoreError(
                    f"{path.name} must contain EXACTLY the three columns "
                    f"{','.join(COLUMNS)} (found: {','.join(fieldnames) or 'none'})"
                )
            for line, raw_row in enumerate(reader, start=2):
                row = {(k or "").strip(): _clean_cell(v or "") for k, v in raw_row.items() if k is not None}
                name_en = row.get("name_en", "")
                if not name_en:
                    raise MedicineStoreError(
                        f"{path.name} line {line}: name_en is empty — the English "
                        "name is the row's identity and must be filled in"
                    )
                if len(name_en) > MAX_NAME_LENGTH:
                    warnings.append(
                        f"{path.name} line {line}: name_en is longer than "
                        f"{MAX_NAME_LENGTH} characters; kept as written"
                    )

                name_fa = row.get("name_fa", "") or None
                if name_fa is not None and not _is_valid_persian(name_fa):
                    warnings.append(
                        f"{path.name} line {line}: name_fa '{name_fa}' is not Persian "
                        "text (needs Arabic-script letters, no Latin letters); ignored"
                    )
                    name_fa = None

                dose = row.get("dose", "") or None
                dose_value, dose_unit = None, None
                if dose is not None:
                    mentions = find_strengths(dose)
                    if len(mentions) == 1:
                        dose_value, dose_unit = mentions[0][0], mentions[0][1]
                    else:
                        reason = "not a recognizable value + unit" if not mentions else "contains more than one dose"
                        warnings.append(
                            f"{path.name} line {line}: dose '{dose}' {reason}; "
                            "treated as unregistered (never guessed)"
                        )

                medicine = Medicine(
                    name_en=name_en,
                    name_fa=name_fa,
                    dose=dose,
                    norm_en=normalize_text(name_en),
                    norm_fa=normalize_text(name_fa) if name_fa else None,
                    key_en=compact_key(name_en),
                    key_fa=compact_key(name_fa) if name_fa else None,
                    dose_value=dose_value,
                    dose_unit=dose_unit,
                )
                if not medicine.key_en:
                    raise MedicineStoreError(
                        f"{path.name} line {line}: name_en '{name_en}' has no usable "
                        "letters or digits after normalization; fix the row"
                    )
                signature = medicine.identity()
                if signature in seen:
                    warnings.append(
                        f"{path.name} line {line}: duplicate of line {seen[signature]} "
                        f"('{medicine.name_en}'); row collapsed"
                    )
                    continue
                seen[signature] = line
                medicines.append(medicine)

        if not medicines:
            raise MedicineStoreError(f"{path.name} contains no medicine rows")
        return cls(medicines, warnings, path)

    def name_texts(self) -> list[str]:
        """All non-empty names (EN + FA) — used for protected-token derivation."""
        texts: list[str] = []
        for medicine in self.medicines:
            texts.append(medicine.name_en)
            if medicine.name_fa:
                texts.append(medicine.name_fa)
        return texts
