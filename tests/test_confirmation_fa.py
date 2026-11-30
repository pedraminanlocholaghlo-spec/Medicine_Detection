"""Manual-input tests for Persian medicine names (suggestion flow unchanged)."""
import pytest

from src.decision.confirmation import ConfirmationService


def make_service_with_suggestion():
    service = ConfirmationService()
    service.remember(
        "req-fa-1",
        {"status": "SUGGESTED", "suggested_medicine": "AMOXICILLIN", "match_score": 88.0},
    )
    return service


def make_service_unknown():
    service = ConfirmationService()
    service.remember("req-fa-2", {"status": "UNKNOWN", "suggested_medicine": None})
    return service


def test_manual_persian_name_is_accepted():
    service = make_service_with_suggestion()
    result = service.manual_input("req-fa-1", "آموکسی سیلین")
    assert result["status"] == "MANUAL_ACCEPTED"
    assert result["medicine_name"] == "آموکسی سیلین"
    assert result["dataset_updated"] is False


def test_manual_persian_name_normalized_diacritics_unified():
    service = make_service_with_suggestion()
    result = service.manual_input("req-fa-1", "آموكسي سيلين")  # Arabic Yeh/Kaf
    assert result["medicine_name"] == "آموکسی سیلین"


def test_manual_mixed_script_name_is_accepted():
    service = make_service_with_suggestion()
    result = service.manual_input("req-fa-1", "Ciprofloxacin 500")
    assert result["status"] == "MANUAL_ACCEPTED"
    assert result["medicine_name"] == "CIPROFLOXACIN 500"


def test_manual_persian_name_after_rejection():
    service = make_service_with_suggestion()
    result = service.confirm("req-fa-1", accepted=False, medicine_name="مترونیدازول")
    assert result["status"] == "MANUAL_ACCEPTED"
    assert result["medicine_name"] == "مترونیدازول"
    assert result["dataset_updated"] is False


def test_manual_digits_only_is_rejected():
    service = make_service_with_suggestion()
    with pytest.raises(ValueError):
        service.manual_input("req-fa-1", "۵۰۰ ۲۵۰")


def test_manual_too_short_persian_is_rejected():
    service = make_service_with_suggestion()
    with pytest.raises(ValueError):
        service.manual_input("req-fa-1", "ژ")


def test_manual_empty_is_rejected():
    service = make_service_with_suggestion()
    with pytest.raises(ValueError):
        service.manual_input("req-fa-1", "   ")


def test_manual_name_never_updates_dataset():
    service = make_service_with_suggestion()
    result = service.manual_input("req-fa-1", "داروی جدید آزمایشی")
    assert result["dataset_updated"] is False


def test_unknown_request_still_404_equivalent():
    service = make_service_unknown()
    with pytest.raises(KeyError):
        service.manual_input("missing", "آموکسی سیلین")
