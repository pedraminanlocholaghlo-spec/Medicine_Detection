"""Confirmation and manual-input handling.

Manually entered names are acknowledged for the current request only. They are
never written to the dataset; dataset updates require a separate validation
process.

v2.1.0 (audit M-06): the store is guarded by a lock and every request moves
through an explicit state machine:

    PENDING -> CONFIRMED | REJECTED | MANUAL_ACCEPTED
    REJECTED -> MANUAL_ACCEPTED          (user rejected the suggestion and
                                          typed the real name instead)

Repeating the SAME final action is idempotent (safe against network retries).
A CONTRADICTORY action raises ValueError, e.g. confirming a suggestion after
the user already rejected it, or accepting it after manual input. No automatic
dataset learning happens and no uploaded image is ever stored.
"""
from __future__ import annotations

import re
import threading
import time
from dataclasses import dataclass, field

from src.text_processing.normalizer import normalize_text

TERMINAL_STATUSES = ("CONFIRMED", "REJECTED", "MANUAL_ACCEPTED")


class UnknownRequestError(KeyError):
    pass


@dataclass
class PendingResult:
    request_id: str
    status: str
    suggested_medicine: str | None
    match_score: float | None
    created_at: float
    final_result: dict | None = field(default=None)


class ConfirmationService:
    """In-memory store of recent recognition results (thread-safe)."""

    def __init__(self, max_pending: int = 500):
        self._pending: dict[str, PendingResult] = {}
        self._max_pending = max_pending
        self._lock = threading.Lock()

    def remember(self, request_id: str, result: dict) -> None:
        with self._lock:
            if len(self._pending) >= self._max_pending:
                oldest = min(self._pending, key=lambda key: self._pending[key].created_at)
                self._pending.pop(oldest, None)
            self._pending[request_id] = PendingResult(
                request_id=request_id,
                status=result.get("status", "UNKNOWN"),
                suggested_medicine=result.get("suggested_medicine"),
                match_score=result.get("match_score"),
                created_at=time.time(),
            )

    def confirm(self, request_id: str, accepted: bool, medicine_name: str | None = None) -> dict:
        with self._lock:
            pending = self._pending.get(request_id)
            if pending is None:
                raise UnknownRequestError(request_id)

            final = pending.final_result
            if final is not None:
                return self._revisit(pending, final, accepted, medicine_name)

            if accepted:
                if not pending.suggested_medicine:
                    raise ValueError("No medicine was suggested for this request")
                result = {
                    "request_id": request_id,
                    "status": "CONFIRMED",
                    "medicine_name": pending.suggested_medicine,
                    "source": "SUGGESTION",
                    "match_score": pending.match_score,
                    "user_confirmation_required": False,
                    "manual_input_required": False,
                    "dataset_updated": False,
                }
                pending.final_result = result
                return result

            if medicine_name is not None and medicine_name.strip():
                return self._manual_input_locked(pending, medicine_name)

            result = {
                "request_id": request_id,
                "status": "REJECTED",
                "medicine_name": None,
                "source": "USER_REJECTED",
                "match_score": pending.match_score,
                "user_confirmation_required": False,
                "manual_input_required": True,
                "dataset_updated": False,
            }
            pending.final_result = result
            return result

    def manual_input(self, request_id: str, medicine_name: str) -> dict:
        with self._lock:
            pending = self._pending.get(request_id)
            if pending is None:
                raise UnknownRequestError(request_id)
            if pending.final_result is not None:
                return self._revisit(pending, pending.final_result, accepted=False, medicine_name=medicine_name)
            return self._manual_input_locked(pending, medicine_name)

    # ------------------------------------------------------------ internals

    def _revisit(self, pending: PendingResult, final: dict, accepted: bool, medicine_name: str | None) -> dict:
        """Second action on an already-finalized request.

        Idempotent for the same outcome; ValueError for contradictory ones.
        The only allowed transition is REJECTED -> MANUAL_ACCEPTED.
        """
        status = final["status"]
        if accepted and medicine_name is None:
            if status == "CONFIRMED":
                return final  # idempotent retry
            raise ValueError(f"Request already finalized as {status}; confirming now is contradictory")
        if accepted and medicine_name is not None:
            raise ValueError(f"Request already finalized as {status}; manual input now is contradictory")
        if medicine_name is not None and medicine_name.strip():
            if status == "MANUAL_ACCEPTED":
                if _validate_manual_name(medicine_name) == final["medicine_name"]:
                    return final  # idempotent retry
                raise ValueError("Request already finalized with a different manual name")
            if status == "REJECTED":
                return self._manual_input_locked(pending, medicine_name)  # allowed transition
            raise ValueError(f"Request already finalized as {status}; manual input now is contradictory")
        # plain reject (no name)
        if status == "REJECTED":
            return final  # idempotent retry
        raise ValueError(f"Request already finalized as {status}; rejecting now is contradictory")

    def _manual_input_locked(self, pending: PendingResult, medicine_name: str) -> dict:
        cleaned = _validate_manual_name(medicine_name)
        result = {
            "request_id": pending.request_id,
            "status": "MANUAL_ACCEPTED",
            "medicine_name": cleaned,
            "source": "MANUAL_INPUT",
            "match_score": None,
            "user_confirmation_required": False,
            "manual_input_required": False,
            "dataset_updated": False,
        }
        pending.final_result = result
        return result


def _validate_manual_name(medicine_name: str) -> str:
    normalized = normalize_text(medicine_name)
    if len(normalized) < 2:
        raise ValueError("Medicine name must contain at least 2 letters")
    if len(normalized) > 120:
        raise ValueError("Medicine name is too long (maximum 120 characters)")
    # English or Persian letters are both fine; digits-only names are not.
    if not re.search(r"[A-Z\u0621-\u064A\u066E-\u06D5]", normalized):
        raise ValueError("Medicine name must contain letters (English or Persian)")
    return normalized
