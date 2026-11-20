from calendar import Day
from datetime import UTC, time

import pytest
from pydantic import ValidationError

from hypergolic.config.models import ALL_DAYS, WEEKDAYS, WorkingHours


def test_days_default_to_every_day():
    assert WorkingHours(start=time(12), end=time(17)).days == ALL_DAYS


def test_weekdays_excludes_weekend():
    assert Day.SATURDAY not in WEEKDAYS
    assert Day.SUNDAY not in WEEKDAYS
    assert len(WEEKDAYS) == 5


def test_equal_bounds_rejected():
    with pytest.raises(ValidationError):
        WorkingHours(start=time(12), end=time(12))


def test_timezone_aware_bounds_rejected():
    with pytest.raises(ValidationError):
        WorkingHours(start=time(12, tzinfo=UTC), end=time(17))


def test_empty_days_rejected():
    with pytest.raises(ValidationError):
        WorkingHours(start=time(12), end=time(17), days=frozenset())


def test_unknown_fields_rejected():
    with pytest.raises(ValidationError):
        WorkingHours.model_validate({"start": time(12), "end": time(17), "message": "old api"})
