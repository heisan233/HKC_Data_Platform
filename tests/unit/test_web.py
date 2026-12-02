"""User-facing timestamp formatting tests."""

from app.web import local_datetime


def test_local_datetime_uses_shanghai_across_calendar_day() -> None:
    assert local_datetime("2026-12-01T16:30:00+00:00") == "2026-12-02 00:30"
    assert local_datetime("2026-12-02T00:43:28+00:00") == "2026-12-02 08:43"


def test_local_datetime_handles_empty_and_naive_utc_values() -> None:
    assert local_datetime(None) == "—"
    assert local_datetime("") == "—"
    assert local_datetime("2026-12-02T00:43:28") == "2026-12-02 08:43"
