"""CLI tests: main.py prints exactly the three medicine fields as UTF-8 JSON."""
import json

import numpy as np
import pytest

from config import Config
from main import main
from src.pipeline import MedicineRecognizer
from tests.conftest import StubExtractor, make_store, region


@pytest.fixture
def cli_recognizer(monkeypatch):
    recognizer = MedicineRecognizer(
        Config(log_requests=False),
        extractor=StubExtractor([region("AMOXICILLIN"), region("500 MG")]),
        store=make_store([("AMOXICILLIN", "آموکسی سیلین", "500 mg")]),
    ).load()
    monkeypatch.setattr("main.get_recognizer", lambda config=None: recognizer)
    return recognizer


def run_cli(monkeypatch, capsys, argv):
    monkeypatch.setattr("sys.argv", ["main.py", *argv])
    return main()


@pytest.fixture
def fake_image(monkeypatch):
    """A valid image array for the pipeline (no real file is decoded)."""
    array = np.full((400, 600, 3), 235, dtype=np.uint8)
    monkeypatch.setattr(
        "src.pipeline.MedicineRecognizer._read_image", lambda self, image: array
    )


def test_cli_prints_exactly_three_fields(monkeypatch, capsys, cli_recognizer, fake_image):
    assert run_cli(monkeypatch, capsys, ["dataset/images/test1.jpg"]) == 0
    result = json.loads(capsys.readouterr().out)
    assert set(result.keys()) == {"status", "name_en", "name_fa", "dose"}
    assert result == {
        "status": "MATCHED",
        "name_en": "AMOXICILLIN",
        "name_fa": "آموکسی سیلین",
        "dose": "500 mg",
    }


def test_cli_output_is_real_utf8_persian(monkeypatch, capsys, cli_recognizer, fake_image):
    assert run_cli(monkeypatch, capsys, ["dataset/images/test1.jpg"]) == 0
    out = capsys.readouterr().out
    assert "آموکسی سیلین" in out                      # real Persian characters
    assert "\\u" not in out                            # no ASCII escapes
    json.loads(out)                                    # still valid JSON


def test_cli_debug_flag_keeps_medicine_fields_clean(monkeypatch, capsys, cli_recognizer, fake_image):
    assert run_cli(monkeypatch, capsys, ["dataset/images/test1.jpg", "--debug"]) == 0
    result = json.loads(capsys.readouterr().out)
    assert set(result.keys()) == {"status", "name_en", "name_fa", "dose", "debug"}


def test_cli_missing_image_is_controlled_error(monkeypatch, capsys):
    # The recognizer stub raises the same ValueError the real pipeline raises
    # for a missing/unreadable image file; no OCR model is ever built.
    def broken(config=None):
        rec = MedicineRecognizer(Config(log_requests=False))
        monkeypatch.setattr(rec, "recognize", lambda *a, **k: (_ for _ in ()).throw(ValueError("file not found")))
        return rec

    monkeypatch.setattr("main.get_recognizer", broken)
    assert run_cli(monkeypatch, capsys, ["no-such-file.jpg"]) == 2
    err = capsys.readouterr().err
    assert err.startswith("Error:")
    assert "Traceback" not in err


def test_cli_serve_starts_uvicorn(monkeypatch, capsys):
    calls = {}
    monkeypatch.setitem(__import__("sys").modules, "uvicorn", type("M", (), {"run": lambda *a, **k: calls.update(a=a, k=k)})())
    assert run_cli(monkeypatch, capsys, ["--serve", "--port", "9001"]) == 0
    assert calls["k"]["port"] == 9001
