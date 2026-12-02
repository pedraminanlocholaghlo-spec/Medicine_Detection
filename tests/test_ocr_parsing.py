"""L-08 OCR output parsing tests: numpy arrays and malformed engine output.

These exercise _parse_result directly with synthetic page dicts - no Paddle
model is loaded (the extractor only imports paddleocr inside _build_engine).
"""
import sys

import numpy as np
import pytest

from src.ocr.text_extractor import OcrEngineError, PaddleOCRExtractor


def make_extractor(min_confidence=0.30):
    return PaddleOCRExtractor(language="en", min_confidence=min_confidence)


def test_missing_engine_package_raises_actionable_error(monkeypatch):
    """A missing/broken paddleocr import surfaces as OcrEngineError with the
    install hint - never as a bare ModuleNotFoundError traceback."""
    monkeypatch.setitem(sys.modules, "paddleocr", None)  # forces ImportError
    extractor = make_extractor()
    with pytest.raises(OcrEngineError, match="paddleocr"):
        extractor.load()


def test_numpy_fields_parse_like_lists():
    page = {
        "res": {
            "rec_texts": np.array(["AMOXICILLIN", "500 MG"]),
            "rec_scores": np.array([0.95, 0.10]),
            "rec_boxes": np.array([[10, 10, 100, 40], [10, 50, 90, 80]]),
        }
    }
    extractor = make_extractor()
    regions, raw = extractor._parse_result([page])
    assert [r.text for r in regions] == ["AMOXICILLIN"]  # 0.10 < 0.30 filtered
    assert regions[0].bounding_box == [10, 10, 100, 40]
    assert raw[0]["rec_texts"] == ["AMOXICILLIN", "500 MG"]  # raw kept verbatim


def test_empty_and_missing_fields_do_not_crash():
    extractor = make_extractor()
    regions, raw = extractor._parse_result([{"res": {}}, {"res": {"rec_texts": [], "rec_scores": []}}])
    assert regions == []
    assert raw[0] == {}  # no fields at all
    assert raw[1] == {"rec_texts": [], "rec_scores": []}  # empty fields kept verbatim


def test_none_scores_default_to_zero_and_are_filtered():
    page = {"res": {"rec_texts": ["AMOXICILLIN"]}}
    extractor = make_extractor()
    regions, _ = extractor._parse_result([page])
    assert regions == []  # missing score -> 0.0 < min_confidence


def test_malformed_boxes_are_dropped_but_text_kept():
    page = {
        "res": {
            "rec_texts": ["AMOXICILLIN"],
            "rec_scores": [0.9],
            "rec_boxes": ["not-a-box"],
        }
    }
    extractor = make_extractor()
    regions, _ = extractor._parse_result([page])
    assert regions[0].text == "AMOXICILLIN"
    assert regions[0].bounding_box is None


def test_raw_page_is_json_safe_with_numpy_scalars():
    page = {
        "res": {
            "rec_texts": np.array(["X"]),
            "rec_scores": np.float32(0.9),
            "text_det_params": {"limit_side_len": np.int64(960)},
        }
    }
    extractor = make_extractor()
    _, raw = extractor._parse_result([page])
    import json

    serialized = json.dumps(raw, ensure_ascii=False)  # must not raise
    assert "960" in serialized
    assert any(0.89 < v < 0.91 for v in [raw[0]["rec_scores"]])
