"""M-02 image validation tests: dimension limits, malformed and oversized files.

Oversized-dimension files are crafted by patching the PNG IHDR header, so the
tests prove the header is rejected BEFORE any full decode (no huge allocation).
"""
import struct
import zlib

import cv2
import numpy as np
import pytest

from config import Config
from src.preprocessing import image_processor as ip


def make_config(**overrides):
    cfg = Config(log_requests=False)
    for key, value in overrides.items():
        setattr(cfg, key, value)
    return cfg


def jpg_bytes(height=400, width=600):
    ok, buffer = cv2.imencode(".jpg", np.full((height, width, 3), 240, dtype=np.uint8))
    assert ok
    return buffer.tobytes()


def png_bytes(height=400, width=600):
    ok, buffer = cv2.imencode(".png", np.full((height, width, 3), 240, dtype=np.uint8))
    assert ok
    return buffer.tobytes()


def patched_png(width: int, height: int) -> bytes:
    """A real PNG whose IHDR width/height are patched to the given size.

    Only the header is present in decodable form; peek must read the size
    without decoding pixels. The IHDR CRC is recomputed after patching.
    """
    base = bytearray(png_bytes())
    struct.pack_into(">II", base, 16, width, height)
    ihdr = bytes(base[12:29])
    struct.pack_into(">I", base, 29, zlib.crc32(ihdr) & 0xFFFFFFFF)
    return bytes(base)


# ------------------------------------------------------------------ happy path

def test_valid_jpg_passes_all_gates():
    cfg = make_config()
    data = jpg_bytes()
    width, height = ip.peek_image_dimensions(data)
    ip.validate_dimensions(width, height, cfg)
    image = ip.decode_image_bytes(data)
    ip.validate_image(image, cfg.min_image_side, cfg.max_image_dimension, cfg.max_image_pixels)
    assert image.shape == (400, 600, 3)


def test_valid_png_passes_all_gates():
    cfg = make_config()
    data = png_bytes()
    width, height = ip.peek_image_dimensions(data)
    ip.validate_dimensions(width, height, cfg)
    assert ip.decode_image_bytes(data).shape == (400, 600, 3)


# ------------------------------------------------------------------- malformed

def test_empty_bytes_rejected_by_peek():
    with pytest.raises(ValueError):
        ip.peek_image_dimensions(b"")


def test_corrupted_jpeg_rejected():
    # Valid JPEG start marker followed by garbage: peek sees the marker but
    # no decodable frame; either stage may reject, both raise ValueError.
    data = b"\xff\xd8\xff\xe0" + b"garbage" * 32
    cfg = make_config()
    with pytest.raises(ValueError):
        width, height = ip.peek_image_dimensions(data)
        ip.validate_dimensions(width, height, cfg)
        ip.decode_image_bytes(data)


def test_truncated_png_rejected():
    full = png_bytes()
    with pytest.raises(ValueError):
        ip.peek_image_dimensions(full[:20])


def test_non_image_bytes_rejected():
    with pytest.raises(ValueError):
        ip.peek_image_dimensions(b"this is definitely not an image")


# ------------------------------------------------------------------ oversized

def test_oversized_dimension_rejected_before_decode():
    cfg = make_config(max_image_dimension=10000)
    # 12000x100: above our dimension cap, below PIL's own bomb guard, so the
    # CONFIG limit is what rejects it (proves the header gate works).
    data = patched_png(12000, 100)
    width, height = ip.peek_image_dimensions(data)
    with pytest.raises(ValueError, match="exceed the maximum"):
        ip.validate_dimensions(width, height, cfg)


def test_pil_bomb_guard_is_converted_to_valueerror():
    # 20000x20000 also exceeds PIL's internal decompression-bomb limit; the
    # peek must surface it as a plain ValueError (API 400), not the PIL type.
    with pytest.raises(ValueError, match="decodable pixel limit"):
        ip.peek_image_dimensions(patched_png(20000, 20000))


def test_pixel_count_limit_rejects_dimension_ok_image():
    # 8000x5000 = 40 MP > 30 MP default, but each side is under the dimension cap.
    cfg = make_config()
    data = patched_png(8000, 5000)
    width, height = ip.peek_image_dimensions(data)
    with pytest.raises(ValueError, match="pixels"):
        ip.validate_dimensions(width, height, cfg)


def test_oversized_upload_via_recognizer_rejected():
    """End-to-end: pipeline rejects the header-only oversized file.

    The stub overrides load() so NO Paddle engine is ever built (this stays a
    unit test: no OCR package or model download is required). The point of the
    test is the rejection ORDER: validate_dimensions must run before OCR.
    """
    from src.database.medicine_store import Medicine, MedicineStore
    from src.pipeline import MedicineRecognizer
    from src.ocr.text_extractor import PaddleOCRExtractor
    from src.text_processing.normalizer import compact_key, normalize_text

    class NoOcr(PaddleOCRExtractor):
        def load(self):
            self.model_load_ms = 1.0  # never builds an engine; loaded stays False
            return self

        def extract(self, image):  # never reached: image is rejected first
            raise AssertionError("OCR must not run on an oversized image")

    store = MedicineStore(
        medicines=[Medicine(
            name_en="AMOXICILLIN", name_fa=None, dose=None,
            norm_en=normalize_text("AMOXICILLIN"), norm_fa=None,
            key_en=compact_key("AMOXICILLIN"), key_fa=None,
            dose_value=None, dose_unit=None,
        )],
        warnings=[], path="memory",
    )
    recognizer = MedicineRecognizer(make_config(), extractor=NoOcr(), store=store).load()
    with pytest.raises(ValueError, match="exceed the maximum"):
        recognizer.recognize(patched_png(12000, 100))


# ---------------------------------------------------------------------- limits

def test_minimum_dimensions_enforced():
    cfg = make_config()
    image = ip.decode_image_bytes(jpg_bytes(height=50, width=50))
    with pytest.raises(ValueError, match="too small"):
        ip.validate_image(image, cfg.min_image_side)


def test_validate_image_max_checks_on_arrays():
    cfg = make_config(max_image_dimension=1000)
    image = np.zeros((1200, 500, 3), dtype=np.uint8)
    with pytest.raises(ValueError, match="exceed the maximum"):
        ip.validate_image(image, cfg.min_image_side, cfg.max_image_dimension)


def test_extension_validation():
    assert ip.validate_extension("a.JPG", (".jpg", ".png")) == ".jpg"
    with pytest.raises(ValueError):
        ip.validate_extension("notes.txt", (".jpg", ".png"))
    with pytest.raises(ValueError):
        ip.validate_extension(None, (".jpg", ".png"))


def test_config_rejects_invalid_values():
    from config import Config, ConfigError

    # kwargs are applied before __post_init__, so validation sees them
    with pytest.raises(ConfigError):
        Config(match_threshold=150)
    with pytest.raises(ConfigError):
        Config(max_upload_mb=-1)
    with pytest.raises(ConfigError):
        Config(min_image_side=10)
    # post-construction overrides are caught by the explicit validate()
    cfg = make_config()
    cfg.match_threshold = 150
    with pytest.raises(ConfigError):
        cfg.validate()


def test_load_image_missing_file():
    with pytest.raises(ValueError):
        ip.load_image("/nonexistent/path/photo.jpg")
