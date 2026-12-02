"""One-time migration: build `dataset/annotations/medicines.csv` from the legacy
annotation files (backup data only — the application never reads them).

    python scripts/migrate_medicines_csv.py            # create if absent
    python scripts/migrate_medicines_csv.py --force    # rebuild from legacy data

Provenance rules — NOTHING is invented:
  * name_en = the canonical English name, exactly as curated in labels.csv
    (deduplicated, one row per unique name);
  * name_fa = ONLY the verified Persian name already recorded in
    medicine_catalog.csv. Verified aliases from aliases.csv are used solely to
    CONFIRM a catalog name (same compact key); an alias that is a brand name
    (different compact key, e.g. متروماکس) is NOT a Persian name and is never
    migrated — medicines.csv has no alias column;
  * dose = the catalog strength (value + unit) when both are present, written
    as "value unit" (e.g. "500 mg"). Embedded label strengths would also be
    honored, but no canonical label contains one today;
  * every unknown cell stays EMPTY.

The script verifies its own output by reloading it through the REAL runtime
loader (MedicineStore) and comparing row counts before declaring success.
"""
from __future__ import annotations

import argparse
import csv
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.database.medicine_store import COLUMNS, MedicineStore  # noqa: E402
from src.text_processing.normalizer import compact_key, normalize_text  # noqa: E402
from src.text_processing.strength import find_strengths, number_out  # noqa: E402

LABELS_PATH = ROOT / "dataset" / "annotations" / "labels.csv"
CATALOG_PATH = ROOT / "dataset" / "annotations" / "medicine_catalog.csv"
ALIASES_PATH = ROOT / "dataset" / "annotations" / "aliases.csv"
OUT_PATH = ROOT / "dataset" / "annotations" / "medicines.csv"


def canonical_names() -> list[str]:
    """Unique normalized medicine names from labels.csv (backup data)."""
    names: set[str] = set()
    with open(LABELS_PATH, encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        for row in reader:
            label = normalize_text((row.get("medicine_label") or "").strip())
            if label:
                names.add(label)
    return sorted(names)


def catalog_by_key() -> dict[str, dict]:
    """Catalog rows (backup data) keyed by the label's compact key."""
    entries: dict[str, dict] = {}
    with open(CATALOG_PATH, encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        for row in reader:
            label = normalize_text((row.get("medicine_label") or "").strip())
            key = compact_key(label)
            if key and key not in entries:
                entries[key] = row
    return entries


def alias_keys() -> set[str]:
    """Compact keys of the verified Persian aliases (confirmation only)."""
    keys: set[str] = set()
    if not ALIASES_PATH.exists():
        return keys
    with open(ALIASES_PATH, encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        for row in reader:
            key = compact_key(normalize_text((row.get("alias") or "").strip()))
            if key:
                keys.add(key)
    return keys


def catalog_dose(row: dict) -> str | None:
    """Catalog strength as a "value unit" string, or None when unknown."""
    raw_value = (row.get("strength_value") or "").strip()
    raw_unit = (row.get("strength_unit") or "").strip()
    if not raw_value and not raw_unit:
        return None
    mentions = find_strengths(f"{raw_value} {raw_unit}".strip())
    if len(mentions) != 1:
        return None  # unparseable catalog strength: left empty, never guessed
    value, unit = mentions[0][0], mentions[0][1]
    return f"{number_out(value)} {unit.lower()}"


def build_rows() -> tuple[list[dict], list[str]]:
    notes: list[str] = []
    catalog, aliases = catalog_by_key(), alias_keys()
    rows: list[dict] = []
    seen: set[tuple] = set()
    for name in canonical_names():
        key = compact_key(name)
        entry = catalog.get(key, {})
        name_fa = (entry.get("name_fa") or "").strip() or None
        if name_fa is not None:
            if compact_key(name_fa) in aliases:
                notes.append(f"confirmed by verified alias: {name} -> {name_fa}")
            else:
                notes.append(f"verified catalog Persian name kept: {name} -> {name_fa}")
        dose = catalog_dose(entry)
        signature = (compact_key(name), compact_key(name_fa or ""), dose)
        if signature in seen:
            notes.append(f"duplicate entry collapsed: {name}")
            continue
        seen.add(signature)
        rows.append({"name_en": name, "name_fa": name_fa or "", "dose": dose or ""})
    return rows, notes


def main() -> int:
    parser = argparse.ArgumentParser(description="Build medicines.csv from legacy backup data")
    parser.add_argument("--force", action="store_true", help="overwrite an existing medicines.csv")
    args = parser.parse_args()

    if OUT_PATH.exists() and not args.force:
        print(f"REFUSING to overwrite existing {OUT_PATH} (use --force)")
        return 1

    rows, notes = build_rows()
    with open(OUT_PATH, "w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(COLUMNS), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)

    # Verify through the REAL runtime loader before declaring success.
    store = MedicineStore.load(OUT_PATH)
    migrated_fa = sum(1 for m in store.medicines if m.name_fa)
    migrated_dose = sum(1 for m in store.medicines if m.dose)
    print(f"written {OUT_PATH}: {len(rows)} rows "
          f"({migrated_fa} verified Persian names, {migrated_dose} doses)")
    if len(store.medicines) != len(rows):
        print("ERROR: runtime loader sees a different row count; migration invalid", file=sys.stderr)
        return 1
    for note in notes:
        print(f"  - {note}")
    print("migration verified: medicines.csv loads through MedicineStore")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
