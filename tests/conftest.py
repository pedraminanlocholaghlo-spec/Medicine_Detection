"""Shared fixtures for the simplified matching tests."""
import csv
import json

import numpy as np
import pytest
from pathlib import Path

from config import Config
from src.database.medicine_store import COLUMNS, Medicine, MedicineStore
from src.ocr.text_detector import TextRegion
from src.text_processing.normalizer import compact_key, normalize_text
from src.text_processing.strength import find_strengths

ZWNJ = "\u200c"


def write_medicines_csv(path: Path, rows) -> Path:
    """rows: iterable of (name_en, name_fa, dose) — empty string = unknown."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.writer(handle, lineterminator="\n")
        writer.writerow(COLUMNS)
        for row in rows:
            writer.writerow(row)
    return path


def make_medicine(name_en: str, name_fa: str | None = None, dose: str | None = None) -> Medicine:
    dose_value = dose_unit = None
    if dose:
        mentions = find_strengths(dose)
        assert len(mentions) == 1, f"test dose {dose!r} must be parseable"
        dose_value, dose_unit = mentions[0][0], mentions[0][1]
    return Medicine(
        name_en=name_en,
        name_fa=name_fa or None,
        dose=dose or None,
        norm_en=normalize_text(name_en),
        norm_fa=normalize_text(name_fa) if name_fa else None,
        key_en=compact_key(name_en),
        key_fa=compact_key(name_fa) if name_fa else None,
        dose_value=dose_value,
        dose_unit=dose_unit,
    )


def make_store(rows) -> MedicineStore:
    """rows: iterable of (name_en, name_fa, dose)."""
    return MedicineStore(
        medicines=[make_medicine(*row) for row in rows],
        warnings=[],
        path="memory",
    )


class StubExtractor:
    """Returns fixed regions; never touches PaddleOCR."""

    def __init__(self, regions):
        self.regions = regions
        self.loaded = False
        self.last_raw_output = None

    def load(self):
        self.loaded = True
        self.model_load_ms = 12.5

    def extract(self, image):
        return self.regions


def blank_image(height=400, width=600):
    return np.full((height, width, 3), 235, dtype=np.uint8)


def region(text, box=(10, 10, 300, 50), conf=0.95):
    return TextRegion(text=text, ocr_confidence=conf, bounding_box=list(box))


@pytest.fixture
def config():
    return Config(log_requests=False)


def assert_three_field_shape(result: dict):
    """The ONLY medicine output shape allowed anywhere in the application."""
    assert set(result.keys()) == {"status", "name_en", "name_fa", "dose"}
    assert result["status"] in {"MATCHED", "AMBIGUOUS", "UNKNOWN"}


def utf8_roundtrip(result: dict) -> dict:
    """Simulate the JSON transport the API and CLI use (Persian must survive)."""
    return json.loads(json.dumps(result, ensure_ascii=False))
