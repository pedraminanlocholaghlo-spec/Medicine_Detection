"""End-to-end recognition pipeline: image -> OCR -> match -> decision.

The OCR side (image validation, preprocessing, PaddleOCR extraction, region
handling) is unchanged. The database side is simplified to ONE file with THREE
columns (dataset/annotations/medicines.csv: name_en, name_fa, dose), and the
matching engine compares the OCR text against those three fields only.

`recognize()` returns the medicine information and nothing else:

    {"status": "MATCHED"|"AMBIGUOUS"|"UNKNOWN",
     "name_en": ..., "name_fa": ..., "dose": ...}

Diagnostics (raw OCR text, stage timings, dose evidence, database warnings)
are excluded by default; pass include_debug=True to attach them under
"debug" (CLI --debug flag) without ever changing the medicine fields.
"""
from __future__ import annotations

import time
from pathlib import Path

from config import Config
from src.database.medicine_store import MedicineStore
from src.decision.decision_engine import decide
from src.evaluation.performance import StageTimer
from src.matching.medicine_matcher import MedicineMatcher
from src.ocr.text_extractor import PaddleOCRExtractor
from src.preprocessing import image_processor as ip


class MedicineRecognizer:
    """Holds the OCR model and the medicine store for the lifetime of the process."""

    def __init__(self, config: Config | None = None, extractor=None, store: MedicineStore | None = None):
        self.config = config or Config()
        self.extractor = extractor or PaddleOCRExtractor(
            language=self.config.ocr_language,
            min_confidence=self.config.ocr_min_confidence,
            config=self.config,
        )
        self._store = store
        self._matcher: MedicineMatcher | None = None
        self.model_load_ms: float | None = None

    # ---------------------------------------------------------------- setup
    def load(self) -> "MedicineRecognizer":
        started = time.perf_counter()
        if self._store is None:
            self._store = MedicineStore.load(self.config.medicines_path)
        if hasattr(self.extractor, "load"):
            self.extractor.load()
            self.model_load_ms = getattr(self.extractor, "model_load_ms", None)
        self._matcher = MedicineMatcher(self._store, self.config)
        self.dataset_load_ms = (time.perf_counter() - started) * 1000
        return self

    @property
    def store(self) -> MedicineStore:
        if self._store is None:
            self.load()
        return self._store

    @property
    def matcher(self) -> MedicineMatcher:
        if self._matcher is None:
            self.load()
        return self._matcher

    # ---------------------------------------------------------------- run
    def recognize(self, image, include_debug: bool = False) -> dict:
        if self._matcher is None:
            self.load()

        timer = StageTimer()
        with timer.stage("image_loading"):
            array = self._read_image(image)

        with timer.stage("preprocessing"):
            processed, applied_ops = ip.preprocess(array, self.config)

        with timer.stage("ocr"):
            regions = self.extractor.extract(processed)

        outcome = self.matcher.match(regions)
        for stage in ("normalization", "exact_matching", "fuzzy_matching", "dose_extraction"):
            timer.add(stage, outcome.timings_ms.get(stage, 0.0))

        with timer.stage("decision"):
            decision = decide(outcome)

        result = decision.to_dict()
        if include_debug:
            result["debug"] = {
                "detected_regions": [region.to_dict() for region in regions],
                "detected_scripts": sorted({region.script for region in regions}),
                "queries": outcome.queries,
                "dose_evidence": None if outcome.dose is None
                else {"value": str(outcome.dose.value), "unit": outcome.dose.unit, "raw": outcome.dose.raw},
                "dose_unreliable": outcome.dose_unreliable,
                "name_matches": [
                    {"name_en": match.medicine.name_en, "method": match.method,
                     "score": round(match.score, 1), "language": match.language}
                    for match in outcome.matches
                ],
                "database_warnings": list(self.store.warnings),
                "medicines_in_database": len(self.store),
                "preprocess_ops": applied_ops,
                "timings_ms": timer.snapshot(),
                "ocr_model_load_ms": round(self.model_load_ms, 1) if self.model_load_ms else None,
            }
        return result

    def _read_image(self, image):
        if isinstance(image, (bytes, bytearray)):
            payload = bytes(image)
            # M-02: reject oversized files from the header, before decoding.
            width, height = ip.peek_image_dimensions(payload)
            ip.validate_dimensions(width, height, self.config)
            array = ip.decode_image_bytes(payload)
        elif isinstance(image, (str, Path)):
            array = ip.load_image(image)
            ip.validate_dimensions(array.shape[1], array.shape[0], self.config)
        else:
            array = image
        ip.validate_image(
            array,
            self.config.min_image_side,
            self.config.max_image_dimension,
            self.config.max_image_pixels,
        )
        return array
