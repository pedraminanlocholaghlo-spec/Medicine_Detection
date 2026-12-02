"""End-to-end pipeline tests: image -> OCR regions -> three-field result.

The OCR engine is stubbed (no Paddle model download); image validation and
preprocessing run for real on a synthetic blank image.
"""
from config import Config
from src.pipeline import MedicineRecognizer
from tests.conftest import (
    StubExtractor,
    assert_three_field_shape,
    blank_image,
    make_store,
    region,
)


def recognizer_for(rows, regions):
    return MedicineRecognizer(
        Config(log_requests=False),
        extractor=StubExtractor(regions),
        store=make_store(rows),
    ).load()


def test_matched_result_has_exactly_three_fields():
    rec = recognizer_for(
        [("AMOXICILLIN", "آموکسی سیلین", "500 mg")],
        [region("AMOXICILLIN"), region("500 MG")],
    )
    result = rec.recognize(blank_image())
    assert_three_field_shape(result)
    assert result == {
        "status": "MATCHED",
        "name_en": "AMOXICILLIN",
        "name_fa": "آموکسی سیلین",
        "dose": "500 mg",
    }


def test_unknown_result_has_null_fields():
    rec = recognizer_for([("AMOXICILLIN", "", "")], [region("NOTHING KNOWN")])
    result = rec.recognize(blank_image())
    assert_three_field_shape(result)
    assert result["status"] == "UNKNOWN"
    assert result["name_en"] is None and result["name_fa"] is None and result["dose"] is None


def test_ambiguous_result_has_null_fields():
    rec = recognizer_for(
        [("Amoxicillin", "", "500 mg"), ("Amoxicillin", "", "250 mg")],
        [region("AMOXICILLIN")],
    )
    result = rec.recognize(blank_image())
    assert_three_field_shape(result)
    assert result["status"] == "AMBIGUOUS"
    assert result["name_en"] is None and result["dose"] is None


def test_debug_flag_adds_diagnostics_without_touching_medicine_fields():
    rec = recognizer_for(
        [("AMOXICILLIN", "", "")],
        [region("AMOXICILLIN"), region("500 MG")],
    )
    plain = rec.recognize(blank_image())
    debugged = rec.recognize(blank_image(), include_debug=True)
    assert "debug" not in plain
    assert set(debugged.keys()) == {"status", "name_en", "name_fa", "dose", "debug"}
    assert debugged["debug"]["detected_regions"][0]["text"] == "AMOXICILLIN"
    assert debugged["debug"]["dose_evidence"]["unit"] == "MG"
    assert debugged["debug"]["medicines_in_database"] == 1
    for key in ("status", "name_en", "name_fa", "dose"):
        assert debugged[key] == plain[key]


def test_ocr_regions_reach_the_matching_engine():
    # The OCR engine returns regions; the engine consumes exactly those texts.
    rec = recognizer_for([("IBUPROFEN", "", "")], [region("IBUPROFEN"), region("400 MG")])
    result = rec.recognize(blank_image())
    assert result["status"] == "MATCHED"
    assert result["name_en"] == "IBUPROFEN"


def test_store_warnings_surface_in_debug():
    store = make_store([("AMOXICILLIN", "", "")])
    store.warnings.append("test warning")
    rec = MedicineRecognizer(
        Config(log_requests=False),
        extractor=StubExtractor([region("AMOXICILLIN")]),
        store=store,
    ).load()
    result = rec.recognize(blank_image(), include_debug=True)
    assert result["debug"]["database_warnings"] == ["test warning"]
