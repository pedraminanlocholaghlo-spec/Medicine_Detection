"""Manual dataset loading: `dataset/annotations/labels.csv`.

CSV contract (exactly two required columns):
    image_name,medicine_label

Several images may point to the same medicine; labels are deduplicated into a
unique list. No external medicine database is ever consulted.

Persian aliases (optional, `dataset/annotations/aliases.csv`):
    alias,medicine_label
Each alias maps a Persian spelling to a CANONICAL label that must already
exist in labels.csv; unknown canonical labels raise a DatasetError.
"""
from __future__ import annotations

import csv
from dataclasses import dataclass, field
from pathlib import Path

from src.text_processing.normalizer import compact_key, normalize_text

REQUIRED_COLUMNS = ("image_name", "medicine_label")
ALIAS_COLUMNS = ("alias", "medicine_label")


class DatasetError(ValueError):
    """Raised when the annotation file is missing or malformed."""


@dataclass(frozen=True)
class MedicineLabel:
    label: str          # normalized display form, e.g. "AMOXICILLIN"
    key: str            # comparison key, e.g. "AMOXICILLIN"
    image_count: int = 1


@dataclass(frozen=True)
class AliasEntry:
    alias: str          # normalized display form, e.g. "آموکسی سیلین"
    key: str            # comparison key (compact), matched like a label key
    medicine_label: str  # CANONICAL label from labels.csv, e.g. "AMOXICILLIN"


@dataclass
class Dataset:
    labels: list[MedicineLabel]
    rows: list[dict] = field(default_factory=list)
    duplicate_rows: int = 0
    missing_images: list[str] = field(default_factory=list)
    aliases: list[AliasEntry] = field(default_factory=list)
    # H-03: medicine-specific tokens (from canonical labels and verified
    # aliases) that must survive tokenization: "B12", "D3", "V", "CO", "ب",
    # "12" ... see derive_protected_tokens().
    protected_tokens: frozenset = field(default_factory=frozenset)

    def __len__(self) -> int:
        return len(self.labels)

    @property
    def label_names(self) -> list[str]:
        return [item.label for item in self.labels]

    def find(self, key: str) -> MedicineLabel | None:
        return next((item for item in self.labels if item.key == key), None)


def _is_at_risk_token(token: str) -> bool:
    """True for tokens the generic tokenizer would drop as OCR noise.

    Three drop rules exist (see normalizer.tokenize): single characters,
    mostly-digit tokens (strengths such as "B12", "D3", "500"), and anything
    in the ignored/noise sets. A token that appears inside a canonical label
    or a verified alias is a *name fragment*, not noise, however short or
    numeric it looks.
    """
    if len(token) < 2 or not any(ch.isalpha() for ch in token):
        return True  # single letters ("V", "D") or pure digits ("12")
    digits = sum(ch.isdigit() for ch in token)
    return bool(digits and digits / len(token) > 0.4)  # "B12", "B1", "D3"


def _alias_display(alias) -> str:
    """Alias text from an AliasEntry or a (alias, canonical_label) tuple."""
    if isinstance(alias, AliasEntry):
        return alias.alias
    if isinstance(alias, (tuple, list)) and alias:
        return str(alias[0])
    return getattr(alias, "alias", "")


def derive_protected_tokens(labels, aliases=(), ignored: frozenset = frozenset()) -> frozenset:
    """Tokens from canonical labels + VERIFIED aliases that tokenization keeps.

    A token is protected when it is intrinsically at risk (single letters,
    strength-style tokens such as "B12", pure digits such as "12") or when it
    collides with a noise word despite being part of a real name ("CO" in
    CO-TRIMOXAZOLE). Pass the merged noise set as `ignored` to cover the
    second case; without it only intrinsic risks are returned.

    Proposed (unverified) aliases must NOT contribute: they are machine
    guesses and protecting their tokens would let guessed spellings weaken
    the noise filter. This keeps normalization consistent: the same token is
    protected whether the query comes from one region or a combined pair.
    """
    protected: set[str] = set()
    for label in labels:
        for token in normalize_text(label.label).split():
            if token in ignored or _is_at_risk_token(token):
                protected.add(token)
    for alias in aliases:
        for token in normalize_text(_alias_display(alias)).split():
            if token in ignored or _is_at_risk_token(token):
                protected.add(token)
    return frozenset(protected)


class DatasetLoader:
    def __init__(self, labels_path, images_dir, aliases_path=None, ignored_tokens: frozenset = frozenset()):
        self.labels_path = Path(labels_path)
        self.images_dir = Path(images_dir)
        self.aliases_path = Path(aliases_path) if aliases_path else None
        # Noise set used when deriving Dataset.protected_tokens (informational;
        # the Matcher always derives its own set from the config).
        self.ignored_tokens = frozenset(ignored_tokens)

    @classmethod
    def from_config(cls, config) -> "DatasetLoader":
        merged = frozenset(config.ignored_tokens) | frozenset(
            getattr(config, "persian_ignored_tokens", frozenset())
        )
        return cls(
            config.labels_path,
            config.images_dir,
            getattr(config, "aliases_path", None),
            ignored_tokens=merged,
        )

    def load(self, check_images: bool = False) -> Dataset:
        if not self.labels_path.exists():
            raise DatasetError(
                f"Annotation file not found: {self.labels_path}. "
                "Create it from dataset/annotations/labels.example.csv."
            )

        rows: list[dict] = []
        missing_images: list[str] = []
        seen: dict[str, MedicineLabel] = {}
        duplicate_rows = 0

        with open(self.labels_path, encoding="utf-8-sig", newline="") as handle:
            reader = csv.DictReader(handle)
            fieldnames = [name.strip() for name in (reader.fieldnames or [])]
            missing = [column for column in REQUIRED_COLUMNS if column not in fieldnames]
            if missing:
                raise DatasetError(
                    f"{self.labels_path.name} is missing required column(s): {', '.join(missing)}. "
                    f"Expected header: {','.join(REQUIRED_COLUMNS)}"
                )
            for row in reader:
                image_name = (row.get("image_name") or "").strip()
                raw_label = (row.get("medicine_label") or "").strip()
                if not image_name or not raw_label:
                    continue
                label = normalize_text(raw_label)
                key = compact_key(label)
                if not key:
                    continue
                rows.append({"image_name": image_name, "medicine_label": label})
                if check_images and not (self.images_dir / image_name).exists():
                    missing_images.append(image_name)
                existing = seen.get(key)
                if existing is None:
                    seen[key] = MedicineLabel(label=label, key=key, image_count=1)
                else:
                    duplicate_rows += 1
                    seen[key] = MedicineLabel(label=existing.label, key=key, image_count=existing.image_count + 1)

        labels = sorted(seen.values(), key=lambda item: item.label)
        dataset = Dataset(labels=labels, rows=rows, duplicate_rows=duplicate_rows, missing_images=missing_images)
        dataset.aliases = self._load_aliases(labels)
        dataset.protected_tokens = derive_protected_tokens(
            dataset.labels, dataset.aliases, self.ignored_tokens
        )
        return dataset

    def _load_aliases(self, labels: list[MedicineLabel]) -> list[AliasEntry]:
        """Load aliases.csv if present; every canonical label must exist."""
        if self.aliases_path is None or not self.aliases_path.exists():
            return []
        known = {label.key: label.label for label in labels}

        entries: list[AliasEntry] = []
        seen_keys: dict[str, str] = {}
        with open(self.aliases_path, encoding="utf-8-sig", newline="") as handle:
            reader = csv.DictReader(handle)
            fieldnames = [name.strip() for name in (reader.fieldnames or [])]
            missing = [column for column in ALIAS_COLUMNS if column not in fieldnames]
            if missing:
                raise DatasetError(
                    f"{self.aliases_path.name} is missing required column(s): {', '.join(missing)}. "
                    f"Expected header: {','.join(ALIAS_COLUMNS)}"
                )
            for line, row in enumerate(reader, start=2):
                raw_alias = (row.get("alias") or "").strip()
                raw_label = (row.get("medicine_label") or "").strip()
                if not raw_alias or not raw_label:
                    continue
                alias = normalize_text(raw_alias)
                key = compact_key(alias)
                if not key:
                    continue
                canonical_key = compact_key(normalize_text(raw_label))
                if canonical_key not in known:
                    raise DatasetError(
                        f"{self.aliases_path.name} line {line}: alias '{raw_alias}' points to "
                        f"'{raw_label}' which is NOT in {self.labels_path.name}. "
                        "Aliases may only reference existing canonical labels."
                    )
                # M-04: an alias may not BE another medicine's canonical name.
                # Such a row would silently never match (label keys win) and is
                # almost certainly a typo pointing at the wrong medicine.
                owner = known.get(key)
                if owner is not None and owner != known[canonical_key]:
                    raise DatasetError(
                        f"{self.aliases_path.name} line {line}: alias '{raw_alias}' collides with "
                        f"the canonical label '{owner}' of a DIFFERENT medicine "
                        f"(this row maps to '{known[canonical_key]}'). "
                        "Alias keys that equal another medicine's label key are rejected."
                    )
                if key in seen_keys and seen_keys[key] != known[canonical_key]:
                    raise DatasetError(
                        f"{self.aliases_path.name} line {line}: alias '{raw_alias}' maps to both "
                        f"'{seen_keys[key]}' and '{known[canonical_key]}'."
                    )
                seen_keys[key] = known[canonical_key]
                entries.append(AliasEntry(alias=alias, key=key, medicine_label=known[canonical_key]))

        # An alias key identical to its own canonical label key is redundant but
        # harmless; exact label keys win in the matcher because they are checked
        # first. A key equal to a DIFFERENT label's key raises above.
        return entries
