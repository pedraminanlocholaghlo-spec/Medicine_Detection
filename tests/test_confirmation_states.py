"""M-06 confirmation state machine tests: thread safety, terminal outcomes."""
import threading

import pytest

from src.decision.confirmation import ConfirmationService, UnknownRequestError


def service_with_suggestion():
    service = ConfirmationService()
    service.remember(
        "req-1",
        {"status": "SUGGESTED", "suggested_medicine": "AMOXICILLIN", "match_score": 88.0},
    )
    return service


def service_with_unknown():
    service = ConfirmationService()
    service.remember("req-2", {"status": "UNKNOWN", "suggested_medicine": None})
    return service


# ------------------------------------------------------------------ happy path

def test_confirm_then_idempotent_retry():
    service = service_with_suggestion()
    first = service.confirm("req-1", accepted=True)
    retry = service.confirm("req-1", accepted=True)
    assert retry == first
    assert retry["status"] == "CONFIRMED"


def test_reject_then_idempotent_retry():
    service = service_with_suggestion()
    first = service.confirm("req-1", accepted=False)
    retry = service.confirm("req-1", accepted=False)
    assert retry == first
    assert retry["status"] == "REJECTED"


def test_rejected_then_manual_input_is_allowed():
    service = service_with_suggestion()
    rejected = service.confirm("req-1", accepted=False)
    assert rejected["status"] == "REJECTED"
    manual = service.manual_input("req-1", "AMOXICILLIN 500")
    assert manual["status"] == "MANUAL_ACCEPTED"
    assert manual["medicine_name"] == "AMOXICILLIN 500"


def test_manual_then_idempotent_same_name():
    service = service_with_suggestion()
    manual = service.manual_input("req-1", "METRONIDAZOLE")
    retry = service.manual_input("req-1", "metronidazole")  # same name, other case
    assert retry == manual


# --------------------------------------------------------- contradictory paths

def test_confirm_after_reject_is_contradictory():
    service = service_with_suggestion()
    service.confirm("req-1", accepted=False)
    with pytest.raises(ValueError, match="contradictory"):
        service.confirm("req-1", accepted=True)


def test_confirm_after_manual_input_is_contradictory():
    service = service_with_suggestion()
    service.manual_input("req-1", "METRONIDAZOLE")
    with pytest.raises(ValueError, match="contradictory"):
        service.confirm("req-1", accepted=True)


def test_manual_after_confirm_is_contradictory():
    service = service_with_suggestion()
    service.confirm("req-1", accepted=True)
    with pytest.raises(ValueError):
        service.manual_input("req-1", "METRONIDAZOLE")


def test_manual_with_different_name_after_finalized_raises():
    service = service_with_suggestion()
    service.manual_input("req-1", "METRONIDAZOLE")
    with pytest.raises(ValueError, match="different manual name"):
        service.manual_input("req-1", "IBUPROFEN")


def test_reject_with_name_then_plain_reject_is_contradictory():
    service = service_with_suggestion()
    service.confirm("req-1", accepted=False, medicine_name="METRONIDAZOLE")
    with pytest.raises(ValueError):
        service.confirm("req-1", accepted=False)


def test_confirm_unknown_request_still_unknown():
    service = service_with_unknown()
    with pytest.raises(ValueError, match="No medicine was suggested"):
        service.confirm("req-2", accepted=True)
    # The request stays pending: the user may still reject/manual it.
    result = service.confirm("req-2", accepted=False)
    assert result["status"] == "REJECTED"


def test_unknown_request_id_raises():
    with pytest.raises(UnknownRequestError):
        service_with_suggestion().confirm("missing", accepted=True)


def test_dataset_never_updated_in_any_outcome():
    confirmed = service_with_suggestion().confirm("req-1", accepted=True)
    assert confirmed["dataset_updated"] is False

    service = service_with_suggestion()
    assert service.confirm("req-1", accepted=False)["dataset_updated"] is False
    manual = service.manual_input("req-1", "METRONIDAZOLE")
    assert manual["dataset_updated"] is False
    assert manual["status"] == "MANUAL_ACCEPTED"


# ------------------------------------------------------------------ threading

def test_concurrent_finalization_never_contradicts():
    """Many threads racing on one request end in exactly ONE terminal state."""
    service = service_with_suggestion()
    results = []
    errors = []

    def worker(accepted, name=None):
        try:
            results.append(service.confirm("req-1", accepted=accepted, medicine_name=name))
        except ValueError as error:
            errors.append(str(error))

    threads = [
        threading.Thread(target=worker, args=(True, None)),
        threading.Thread(target=worker, args=(False, None)),
        threading.Thread(target=worker, args=(True, None)),
        threading.Thread(target=worker, args=(False, "METRONIDAZOLE")),
        threading.Thread(target=worker, args=(True, None)),
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    statuses = {result["status"] for result in results}
    # One terminal state wins; contradictory attempts raised. The only legal
    # two-state outcome is the REJECTED -> MANUAL_ACCEPTED transition.
    if "CONFIRMED" in statuses:
        assert statuses == {"CONFIRMED"}
    else:
        assert statuses <= {"REJECTED", "MANUAL_ACCEPTED"}
    assert len(errors) >= 1  # at least the contradictory race lost


def test_remember_is_thread_safe_and_bounded():
    service = ConfirmationService(max_pending=10)
    threads = [
        threading.Thread(target=lambda index=index: service.remember(f"r{index}", {"status": "UNKNOWN"}))
        for index in range(50)
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert len(service._pending) <= 10
