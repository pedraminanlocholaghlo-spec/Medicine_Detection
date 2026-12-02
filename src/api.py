"""FastAPI backend for the medicine recognition mobile app.

The app uploads a medicine photograph and receives the recognition result —
and nothing beyond it:

    {"status": "MATCHED"|"AMBIGUOUS"|"UNKNOWN",
     "name_en": "..." | null, "name_fa": "..." | null, "dose": "..." | null}

There is no confirmation or manual-input workflow: the database is the
owner's medicines.csv, and the API never writes to it.

Run:
    uvicorn src.api:app --host 127.0.0.1 --port 8000

Reliability notes (unchanged from the previous architecture):
  * PaddleOCR inference blocks; /api/recognize runs it in the FastAPI
    threadpool (run_in_threadpool) while an inference lock serializes the
    OCR engine itself. Health endpoints stay responsive during recognition.
  * 500 responses never contain internal exception text; details go to the
    server log only.
  * The request log is size-rotated and written under a lock.
"""
from __future__ import annotations

import json
import logging
import threading
import time

from contextlib import asynccontextmanager

from fastapi import FastAPI, File, HTTPException, UploadFile
from starlette.concurrency import run_in_threadpool

from config import Config
from src.pipeline import MedicineRecognizer
from src.preprocessing import image_processor as ip

logger = logging.getLogger("src.api")


def create_app(config: Config | None = None, recognizer: MedicineRecognizer | None = None) -> FastAPI:
    cfg = config or Config()
    inference_lock = threading.Lock()
    # Bound the multipart body read from memory to slightly more than the
    # configured upload limit: anything larger is rejected with 413 after
    # reading exactly max_upload_mb + 1 byte (never the whole stream).
    read_cap_bytes = int(cfg.max_upload_mb * 1024 * 1024)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        rec = recognizer or MedicineRecognizer(cfg)
        rec.load()  # OCR model + medicines.csv loaded exactly once
        app.state.recognizer = rec
        yield

    app = FastAPI(
        title=cfg.service_title,
        version=cfg.service_version,
        lifespan=lifespan,
        docs_url=None,
        redoc_url=None,
    )

    _log_lock = threading.Lock()

    def _log(entry: dict) -> None:
        """Append one JSON line, size-rotated and serialized by a lock (L-09).

        The entry never contains raw OCR output or internal exception text.
        """
        if not cfg.log_requests:
            return
        path = cfg.outputs_dir / "requests.jsonl"
        try:
            with _log_lock:
                cfg.outputs_dir.mkdir(parents=True, exist_ok=True)
                if (
                    cfg.log_max_mb > 0
                    and path.exists()
                    and path.stat().st_size > cfg.log_max_mb * 1024 * 1024
                ):
                    path.replace(path.with_suffix(".jsonl.1"))
                with open(path, "a", encoding="utf-8") as handle:
                    handle.write(json.dumps(entry, ensure_ascii=False) + "\n")
        except OSError:  # logging must never break recognition
            logger.warning("Could not write request log", exc_info=True)

    @app.get("/api/health")
    def health():
        rec = getattr(app.state, "recognizer", None)
        return {
            "status": "ok",
            "service_version": cfg.service_version,
            "ocr_loaded": bool(rec and getattr(rec.extractor, "loaded", False)),
            "medicines_in_database": len(rec.store) if rec else 0,
            "database_warnings": len(rec.store.warnings) if rec else 0,
            "ocr_model_load_ms": round(rec.model_load_ms, 1) if rec and rec.model_load_ms else None,
        }

    @app.post("/api/recognize")
    async def recognize(file: UploadFile = File(...)):
        started = time.perf_counter()
        try:
            ip.validate_extension(file.filename, cfg.allowed_extensions)
        except ValueError as error:
            raise HTTPException(status_code=415, detail=str(error))

        payload = await file.read(read_cap_bytes + 1)
        try:
            ip.validate_size(payload, cfg.max_upload_mb)
        except ValueError as error:
            raise HTTPException(status_code=413, detail=str(error))

        rec = app.state.recognizer

        def _recognize_locked(image_bytes: bytes) -> dict:
            # H-05: PaddleOCR inference is blocking and NOT re-entrant. The
            # call runs in the FastAPI worker threadpool (via
            # run_in_threadpool below) so the event loop stays free, and the
            # lock serializes the OCR engine itself.
            with inference_lock:
                return rec.recognize(image_bytes)

        try:
            result = await run_in_threadpool(_recognize_locked, payload)
        except HTTPException:
            raise
        except ValueError as error:
            raise HTTPException(status_code=400, detail=str(error))
        except Exception:  # OCR failure is a server-side problem
            # L-03: internal details (paths, model errors) go to the log only.
            logger.exception("Recognition failed (internal error)")
            raise HTTPException(status_code=500, detail="Recognition failed due to an internal error")

        _log(
            {
                "image_name": file.filename,
                "status": result["status"],
                "name_en": result["name_en"],
                "elapsed_ms": round((time.perf_counter() - started) * 1000, 1),
            }
        )
        return result

    return app


app = create_app()
