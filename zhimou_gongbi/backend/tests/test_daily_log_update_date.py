"""Mobile saving an existing draft must accept a calendar date, not only null."""
from datetime import date

import pytest
from pydantic import ValidationError

from app.schemas.daily_log import DailyLogUpdate, ConvertIssueRequest


def test_update_accepts_date_and_serializes_calendar_value():
    patch = DailyLogUpdate.model_validate({'date': '2026-10-07', 'process': '人工记录'})
    assert patch.date == date(2026, 10, 7)
    assert patch.model_dump(mode='json', exclude_unset=True) == {'date': '2026-10-07', 'process': '人工记录'}


def test_update_keeps_omitted_date_distinct_from_explicit_null():
    assert 'date' not in DailyLogUpdate(process='不改日期').model_dump(exclude_unset=True)
    assert DailyLogUpdate(date=None).model_dump(exclude_unset=True) == {'date': None}


@pytest.mark.parametrize('value', ['2026-02-30', 'not-a-date'])
def test_update_rejects_invalid_calendar_date(value):
    with pytest.raises(ValidationError):
        DailyLogUpdate(date=value)


def test_issue_conversion_deadline_uses_the_same_date_type():
    assert ConvertIssueRequest(deadline='2026-10-07').deadline == date(2026, 10, 7)
