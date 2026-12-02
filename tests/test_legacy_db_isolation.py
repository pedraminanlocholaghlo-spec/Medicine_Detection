"""Legacy database isolation: medicines.csv is the ONLY runtime database.

14. Legacy CSV files are NOT loaded during recognition.
15. ONLY medicines.csv is used as the medicine database.

Two independent guards:
  * a static source scan (AST-based) — no runtime module contains a string
    literal naming a legacy database file; module docstrings and comments may
    document the retirement, code may not reference it;
  * a runtime test — the application runs correctly in a dataset directory
    that contains ONLY medicines.csv plus poisoned legacy decoys, and it
    provably follows changes to medicines.csv.
"""
import ast
import re
from pathlib import Path

import pytest

from config import Config
from src.pipeline import MedicineRecognizer
from tests.conftest import StubExtractor, blank_image, region, write_medicines_csv

LEGACY_FILES = ("labels.csv", "aliases.csv", "aliases_proposed.csv", "medicine_catalog.csv")
LEGACY_NAMES = re.compile(
    r"labels\.csv|aliases\.csv|aliases_proposed\.csv|medicine_catalog\.csv"
)
RUNTIME_ROOTS = ("src", "main.py", "config.py")


def _docstring_nodes(tree: ast.AST) -> set[int]:
    """AST node ids of module/class/function docstrings (prose, not code)."""
    docstrings: set[int] = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            body = getattr(node, "body", [])
            if body and isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant) \
                    and isinstance(body[0].value.value, str):
                docstrings.add(id(body[0].value))
    return docstrings


def offending_lines(path: Path):
    """String literals in CODE that name a legacy database file."""
    if not path.exists():
        return []
    tree = ast.parse(path.read_text(encoding="utf-8"))
    docstrings = _docstring_nodes(tree)
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str) \
                and id(node) not in docstrings and LEGACY_NAMES.search(node.value):
            yield f"line {node.lineno}: {node.value!r}"


# ------------------------------------------------------- 14. static source scan
def test_no_runtime_module_references_legacy_database_files():
    root = Config().root
    offenders = []
    for path in (root / "src").rglob("*.py"):
        offenders.extend((path.name, line) for line in offending_lines(path))
    offenders.extend((path.name, line) for line in offending_lines(root / "main.py"))
    offenders.extend((path.name, line) for line in offending_lines(root / "config.py"))
    assert offenders == [], f"legacy database files referenced at runtime: {offenders}"


def test_scan_rejects_real_references(tmp_path):
    """Sanity: the guard would catch an actual legacy read."""
    module = tmp_path / "rogue.py"
    module.write_text('DATABASE = "dataset/annotations/labels.csv"\n', encoding="utf-8")
    assert list(offending_lines(module))


def test_config_has_a_single_medicine_database_path():
    config = Config()
    assert config.medicines_path.name == "medicines.csv"
    for legacy in ("labels_path", "aliases_path", "catalog_path"):
        assert not hasattr(config, legacy), f"config still exposes legacy path: {legacy}"


# ------------------------------------------------------------ 15. runtime proof
def poisoned_dataset(tmp_path: Path) -> Path:
    """A dataset directory with medicines.csv and poisoned legacy decoys.

    The decoys would CRASH or corrupt recognition if anything ever loaded
    them: unparseable rows, bogus columns, contradictory medicines.
    """
    dataset = tmp_path / "annotations"
    medicines = write_medicines_csv(dataset / "medicines.csv", [
        ("AMOXICILLIN", "آموکسی سیلین", "500 mg"),
        ("IBUPROFEN", "", "400 mg"),
    ])
    (dataset / "labels.csv").write_text(
        "image_name,medicine_label\nx.jpg,WRONG Medicine From Legacy Labels\n", encoding="utf-8"
    )
    (dataset / "aliases.csv").write_text(
        "alias,medicine_label\nاسپرین,NOT IN LABELS\n", encoding="utf-8"
    )
    (dataset / "aliases_proposed.csv").write_text("alias,medicine_label\n!!!!,!!!!\n", encoding="utf-8")
    (dataset / "medicine_catalog.csv").write_text(
        "medicine_label,medicine_id,name_en,name_fa,strength_value,strength_unit,dosage_form\n"
        "GHOST,,Ghost,,,99,ZZ,\n",
        encoding="utf-8",
    )
    return medicines


def test_recognition_uses_only_medicines_csv(tmp_path):
    medicines = poisoned_dataset(tmp_path)
    config = Config(log_requests=False)
    config.medicines_path = medicines
    recognizer = MedicineRecognizer(
        config,
        extractor=StubExtractor([region("AMOXICILLIN"), region("500 MG")]),
    ).load()
    result = recognizer.recognize(blank_image())
    assert result["status"] == "MATCHED"
    assert result["name_en"] == "AMOXICILLIN"       # from medicines.csv, not the decoys
    assert result["dose"] == "500 mg"


def test_legacy_decoys_cannot_leak_into_results(tmp_path):
    medicines = poisoned_dataset(tmp_path)
    config = Config(log_requests=False)
    config.medicines_path = medicines
    recognizer = MedicineRecognizer(
        config,
        extractor=StubExtractor([region("WRONG"), region("Medicine"), region("From"), region("Legacy"), region("Labels")]),
    ).load()
    result = recognizer.recognize(blank_image())
    assert result["status"] == "UNKNOWN"  # the poisoned labels.csv row is invisible


def test_database_is_followed_exclusively(tmp_path):
    """Change medicines.csv -> the next recognition reflects ONLY that file."""
    medicines = poisoned_dataset(tmp_path)
    config = Config(log_requests=False)
    config.medicines_path = medicines
    recognizer = MedicineRecognizer(
        config,
        extractor=StubExtractor([region("IBUPROFEN"), region("400 MG")]),
    ).load()
    first = recognizer.recognize(blank_image())
    assert first == {"status": "MATCHED", "name_en": "IBUPROFEN", "name_fa": None, "dose": "400 mg"}

    # The owner edits medicines.csv (dose corrected, Persian name added):
    write_medicines_csv(medicines, [
        ("AMOXICILLIN", "آموکسی سیلین", "500 mg"),
        ("IBUPROFEN", "ایبوپروفن", "200 mg"),
    ])
    fresh = MedicineRecognizer(
        config,
        extractor=StubExtractor([region("ایبوپروفن"), region("200 MG")]),
    ).load()
    second = fresh.recognize(blank_image())
    assert second == {"status": "MATCHED", "name_en": "IBUPROFEN", "name_fa": "ایبوپروفن", "dose": "200 mg"}


def test_deleting_medicines_csv_fails_loudly(tmp_path):
    config = Config(log_requests=False)
    config.medicines_path = tmp_path / "absent" / "medicines.csv"
    with pytest.raises(Exception, match="Medicine database not found"):
        MedicineRecognizer(
            config, extractor=StubExtractor([region("AMOXICILLIN")])
        ).load()
