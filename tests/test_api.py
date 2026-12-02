"""API tests: /api/recognize returns EXACTLY the three medicine fields.

The recognizer is built with a stubbed OCR extractor, so no Paddle model is
downloaded; image size/extension validation runs for real. TestClient runs as
a context manager so the lifespan (recognizer load) executes.
"""
import cv2
import json
import numpy as np

from fastapi.testclient import TestClient

from config import Config
from src.api import create_app
from src.pipeline import MedicineRecognizer
from tests.conftest import StubExtractor, make_store, region


def real_jpeg(width=400, height=300):
    ok, buffer = cv2.imencode(".jpg", np.full((height, width, 3), 240, dtype=np.uint8))
    assert ok
    return buffer.tobytes()


def client_for(rows, regions, **config_overrides):
    config = Config(log_requests=False, **config_overrides)
    recognizer = MedicineRecognizer(
        config, extractor=StubExtractor(regions), store=make_store(rows)
    ).load()
    return TestClient(create_app(config, recognizer=recognizer))


UPLOAD = {"file": ("box.jpg", real_jpeg(), "image/jpeg")}


def test_health_reports_database_state():
    with client_for([("AMOXICILLIN", "", "")], []) as client:
        data = client.get("/api/health").json()
    assert data["status"] == "ok"
    assert data["medicines_in_database"] == 1
    assert data["ocr_loaded"] is True
    assert "database_warnings" in data


def test_recognize_returns_exactly_three_fields():
    with client_for(
        [("AMOXICILLIN", "آموکسی سیلین", "500 mg")],
        [region("AMOXICILLIN"), region("500 MG")],
    ) as client:
        response = client.post("/api/recognize", files=UPLOAD)
    assert response.status_code == 200
    data = response.json()
    assert set(data.keys()) == {"status", "name_en", "name_fa", "dose"}
    assert data == {"status": "MATCHED", "name_en": "AMOXICILLIN", "name_fa": "آموکسی سیلین", "dose": "500 mg"}


def test_recognize_persian_utf8_roundtrip():
    with client_for([("AMOXICILLIN", "آموکسی سیلین", "")], [region("آموکسی سیلین")]) as client:
        response = client.post("/api/recognize", files=UPLOAD)
    assert response.status_code == 200
    raw = response.content.decode("utf-8")
    assert "آموکسی سیلین" in raw          # real UTF-8, not \uXXXX escapes
    assert json.loads(raw)["name_fa"] == "آموکسی سیلین"


def test_recognize_unknown_shape():
    with client_for([("AMOXICILLIN", "", "")], [region("NOTHING KNOWN")]) as client:
        response = client.post("/api/recognize", files=UPLOAD)
    assert response.status_code == 200
    assert response.json() == {"status": "UNKNOWN", "name_en": None, "name_fa": None, "dose": None}


def test_recognize_ambiguous_shape():
    with client_for(
        [("Amoxicillin", "", "500 mg"), ("Amoxicillin", "", "250 mg")],
        [region("AMOXICILLIN")],
    ) as client:
        response = client.post("/api/recognize", files=UPLOAD)
    assert response.status_code == 200
    assert response.json() == {"status": "AMBIGUOUS", "name_en": None, "name_fa": None, "dose": None}


def test_unsupported_extension_415():
    with client_for([("AMOXICILLIN", "", "")], []) as client:
        response = client.post("/api/recognize", files={"file": ("box.gif", b"GIF89a", "image/gif")})
    assert response.status_code == 415


def test_oversized_upload_413():
    with client_for([("AMOXICILLIN", "", "")], [], max_upload_mb=0.001) as client:
        payload = b"x" * (int(0.001 * 1024 * 1024) + 2)
        response = client.post("/api/recognize", files={"file": ("box.jpg", payload, "image/jpeg")})
    assert response.status_code == 413


def test_internal_error_is_generic_500():
    class BrokenExtractor(StubExtractor):
        def extract(self, image):
            raise RuntimeError("paddle exploded with internal path details")
    config = Config(log_requests=False)
    recognizer = MedicineRecognizer(
        config, extractor=BrokenExtractor([]), store=make_store([("AMOXICILLIN", "", "")])
    ).load()
    with TestClient(create_app(config, recognizer=recognizer)) as client:
        response = client.post("/api/recognize", files=UPLOAD)
    assert response.status_code == 500
    assert response.json()["detail"] == "Recognition failed due to an internal error"
    assert "paddle" not in response.text.lower()


def test_confirm_and_manual_input_endpoints_are_gone():
    with client_for([("AMOXICILLIN", "", "")], []) as client:
        confirmed = client.post("/api/confirm", json={"request_id": "x", "accepted": True})
        manual = client.post("/api/manual-input", json={"request_id": "x", "medicine_name": "Aspirin"})
    assert confirmed.status_code == 404
    assert manual.status_code == 404
