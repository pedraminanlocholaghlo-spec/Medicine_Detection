"""MedicineStore tests: the ONE database file with EXACTLY three columns."""
import pytest

from src.database.medicine_store import (
    MedicineStore,
    MedicineStoreError,
    derive_protected_tokens,
)
from tests.conftest import write_medicines_csv, ZWNJ


def test_header_must_be_exactly_three_columns(tmp_path):
    path = tmp_path / "medicines.csv"
    path.write_text("name_en,name_fa,dose\nAspirin,اسپرین,500 mg\n", encoding="utf-8-sig")
    store = MedicineStore.load(path)
    assert [m.name_en for m in store.medicines] == ["Aspirin"]


def test_extra_column_is_fatal(tmp_path):
    path = tmp_path / "medicines.csv"
    path.write_text("name_en,name_fa,dose,medicine_id\nAspirin,,,\n", encoding="utf-8-sig")
    with pytest.raises(MedicineStoreError, match="EXACTLY the three columns"):
        MedicineStore.load(path)


def test_missing_column_is_fatal(tmp_path):
    path = tmp_path / "medicines.csv"
    path.write_text("name_en,name_fa\nAspirin,اسپرین\n", encoding="utf-8-sig")
    with pytest.raises(MedicineStoreError, match="EXACTLY the three columns"):
        MedicineStore.load(path)


def test_missing_file_is_fatal(tmp_path):
    with pytest.raises(MedicineStoreError, match="not found"):
        MedicineStore.load(tmp_path / "medicines.csv")


def test_empty_name_en_is_fatal(tmp_path):
    path = write_medicines_csv(tmp_path / "medicines.csv", [("", "اسپرین", "500 mg")])
    with pytest.raises(MedicineStoreError, match="name_en is empty"):
        MedicineStore.load(path)


def test_same_name_multiple_doses_are_distinct_rows(tmp_path):
    path = write_medicines_csv(tmp_path / "medicines.csv", [
        ("Amoxicillin", "آموکسی‌سیلین", "500 mg"),
        ("Amoxicillin", "آموکسی‌سیلین", "250 mg"),
    ])
    store = MedicineStore.load(path)
    assert len(store) == 2
    assert {m.dose for m in store.medicines} == {"500 mg", "250 mg"}


def test_exact_duplicate_rows_collapse_with_warning(tmp_path):
    path = write_medicines_csv(tmp_path / "medicines.csv", [
        ("Aspirin", "", "500 mg"),
        ("Aspirin", "", "500 mg"),
    ])
    store = MedicineStore.load(path)
    assert len(store) == 1
    assert any("duplicate" in warning for warning in store.warnings)


def test_case_only_duplicate_dose_collapses(tmp_path):
    path = write_medicines_csv(tmp_path / "medicines.csv", [
        ("Aspirin", "", "500 mg"),
        ("Aspirin", "", "500 MG"),
    ])
    store = MedicineStore.load(path)
    assert len(store) == 1  # 500 mg and 500 MG are the same registered dose


def test_dose_units_are_parsed(tmp_path):
    path = write_medicines_csv(tmp_path / "medicines.csv", [
        ("A", "", "500 mg"),
        ("B", "", "1000 IU"),
        ("C", "", "0.5 g"),
        ("D", "", "5 mg/5 ml"),
    ])
    store = MedicineStore.load(path)
    parsed = {(m.name_en, m.dose_unit) for m in store.medicines}
    assert parsed == {("A", "MG"), ("B", "IU"), ("C", "G"), ("D", "MG/ML")}


def test_unparseable_dose_warns_and_is_unregistered(tmp_path):
    path = write_medicines_csv(tmp_path / "medicines.csv", [("Aspirin", "", "twice a day")])
    store = MedicineStore.load(path)
    assert len(store) == 1
    assert store.medicines[0].dose == "twice a day"       # kept as the owner typed it
    assert not store.medicines[0].has_registered_dose      # but never used for matching
    assert any("unregistered" in warning for warning in store.warnings)


def test_invalid_persian_name_warns_and_is_ignored(tmp_path):
    path = write_medicines_csv(tmp_path / "medicines.csv", [("Aspirin", "Aspirin300", "")])
    store = MedicineStore.load(path)
    assert store.medicines[0].name_fa is None
    assert any("not Persian text" in warning for warning in store.warnings)


def test_persian_names_survive_utf8_bom_roundtrip(tmp_path):
    path = write_medicines_csv(tmp_path / "medicines.csv", [
        ("Amoxicillin", f"آموکسی{ZWNJ}سیلین", ""),
        ("استامینوفن-name", "استامینوفن", ""),  # Latin digits in name_en are fine
    ])
    store = MedicineStore.load(path)
    assert store.medicines[0].name_fa == f"آموکسی{ZWNJ}سیلین"
    assert store.medicines[0].key_fa == "آموکسیسیلین"
    assert store.medicines[1].name_fa == "استامینوفن"


def test_protected_tokens_come_only_from_csv_names():
    # Production passes the config noise sets (see MedicineMatcher.__init__):
    # "CO" is protected because it is part of CO-TRIMOXAZOLE despite being a
    # packaging word; "D3" is not part of any name here.
    from config import Config
    config = Config()
    ignored = frozenset(config.ignored_tokens) | frozenset(config.persian_ignored_tokens)
    protected = derive_protected_tokens(
        ["VITAMIN B12", "CO-TRIMOXAZOLE", "استامینوفن"], ignored=ignored
    )
    assert "B12" in protected and "CO" in protected and "D3" not in protected


def test_shipped_medicines_csv_is_valid_and_migrated():
    """The shipped database: exactly 3 columns, 192 rows, verified data only."""
    from config import ROOT
    path = ROOT / "dataset" / "annotations" / "medicines.csv"
    store = MedicineStore.load(path)
    assert len(store) == 192
    persian = {m.name_en: m.name_fa for m in store.medicines if m.name_fa}
    assert persian == {"AMOXICILLIN": "آموکسی سیلین", "METRONIDAZOLE": "مترونیدازول"}
    assert all(m.dose is None for m in store.medicines)  # nothing invented
    assert store.warnings == []
