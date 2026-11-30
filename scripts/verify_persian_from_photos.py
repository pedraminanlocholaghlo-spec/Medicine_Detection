"""Crop Persian text areas from the two real repo photos and OCR them.

This is the machine verification behind the `verified=yes` rows in
dataset/annotations/aliases.csv: the alias is accepted only if the OCR of a
real photo actually produces that Persian spelling (or its Arabic-variant).

    python scripts/verify_persian_from_photos.py
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from config import Config  # noqa: E402
from src.ocr.text_extractor import PaddleOCRExtractor  # noqa: E402
from src.preprocessing import image_processor as ip  # noqa: E402

# (image, crop box x1,y1,x2,y2 in ORIGINAL pixels, upscale, tag)
CROPS = [
    ("dataset/images/test1.jpg", (30, 400, 460, 700), 2.0, "test1_persian_band"),
    ("dataset/images/test1.jpg", (60, 440, 430, 560), 2.0, "test1_name_area"),
    ("dataset/images/test2.jpg", (100, 380, 420, 540), 2.0, "test2_name_area"),
    ("dataset/images/test2.jpg", (0, 550, 320, 700), 2.0, "test2_lower_band"),
]


def main() -> int:
    config = Config()
    extractor = PaddleOCRExtractor(config.ocr_language, min_confidence=0.20, config=config).load()
    report = []
    for image_rel, (x1, y1, x2, y2), scale, tag in CROPS:
        image = ip.load_image(ROOT / image_rel)
        crop = image[y1:y2, x1:x2]
        crop = cv2.resize(crop, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)
        regions = extractor.extract(crop)
        texts = [(r.text, round(r.ocr_confidence, 3), r.script) for r in regions]
        report.append({"tag": tag, "crop": [x1, y1, x2, y2], "texts": texts})
        print(f"\n{tag} {image_rel} crop={x1,y1,x2,y2}")
        for text, conf, script in texts:
            print(f"   {conf:.3f} [{script}] {text!r}")

    out = ROOT / "outputs" / "persian_crops_verification.json"
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\nSaved: {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
