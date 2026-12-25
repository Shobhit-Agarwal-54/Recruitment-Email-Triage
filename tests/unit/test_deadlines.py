from datetime import datetime

import pytest

from app.db import to_utc_text
from app.deadlines import Unclear, find_span, resolve, to_ist_text

INDIA = datetime.fromisoformat("2026-12-20T10:00:00+05:30")
JULY = datetime.fromisoformat("2026-07-06T10:00:00+05:30")
ABROAD = datetime.fromisoformat("2026-07-06T08:00:00+00:00")


@pytest.mark.parametrize("text, sent, shown", [
    ("2026-07-10 00:00 UTC", JULY, "10 Jul 2026, 5:30 am IST"),
    ("10 July, 5 pm UTC", JULY, "10 Jul 2026, 10:30 pm IST"),
    ("5 pm IST on 12 January", INDIA, "12 Jan 2027, 5:00 pm IST"),
    ("10 July 2026, 5 pm", JULY, "10 Jul 2026, 5:00 pm IST"),
    ("tomorrow, 5 pm IST", JULY, "7 Jul 2026, 5:00 pm IST"),
    ("July 10th, 2026 at 17:00 GMT", ABROAD, "10 Jul 2026, 10:30 pm IST"),
    ("2026-07-10T00:00:00Z", ABROAD, "10 Jul 2026, 5:30 am IST"),
    ("10 July 2026 5 pm UTC+5:30", ABROAD, "10 Jul 2026, 5:00 pm IST"),
    ("Friday, 10 July 2026, 12 noon IST", JULY, "10 Jul 2026, 12:00 pm IST"),
])
def test_clear_dates(text, sent, shown):
    assert to_ist_text(resolve(text, sent)) == shown


@pytest.mark.parametrize("text, sent, reason", [
    ("10 July 2026, 5 pm", ABROAD, "No time zone"),
    ("midnight on 10 July", JULY, "Midnight"),
    ("12 am IST on 10 July", JULY, "Midnight"),
    ("5 pm IST on 12 June", JULY, "90 days"),
    ("10 July 2026", JULY, "no exact time"),
    ("Friday 5 pm IST", JULY, "no exact date"),
    ("10/07/2026 5 pm IST", JULY, "no exact date"),
    ("5 pm PST on 10 July 2026", JULY, "not supported"),
    ("5 pm Eastern Time on 10 July 2026", JULY, "not supported"),
    ("2 pm to 4 pm IST on 10 July 2026", JULY, "more than one time"),
    ("between 2 and 4 pm IST on 10 July 2026", JULY, "more than one time"),
    ("2-4 pm IST on 10 July 2026", JULY, "more than one time"),
    ("5 pm IST on 10 July or 11 July 2026", JULY, "more than one date"),
    ("5 pm IST on 31 June 2026", JULY, "not valid"),
    ("5 pm IST on 1 July 2026", JULY, "before the email"),
    ("Monday, 10 July 2026, 5 pm IST", JULY, "weekday"),
    ("tomorrow, 5 pm IST", datetime.fromisoformat("2026-07-06T20:00:00+00:00"), "near midnight"),
])
def test_unclear_dates_go_to_review(text, sent, reason):
    with pytest.raises(Unclear, match=reason):
        resolve(text, sent)


def test_midnight_utc_is_stored_as_utc():
    assert to_utc_text(resolve("2026-07-10 00:00 UTC", JULY)) == "2026-07-10T00:00:00Z"


def test_find_span_keeps_the_whole_range():
    assert find_span("Join from 2 to 4 pm IST on 10 July 2026.") == "2 to 4 pm IST on 10 July 2026"


def test_find_span_keeps_the_zone():
    assert find_span("Reply by 5 pm IST on 10 July 2026, thanks.") == "5 pm IST on 10 July 2026"
    assert find_span("You may 10 times over.") is None
