"""Turn date words into one exact UTC time, or give a reason to review.

How it works:
  1. Find every date, time and time zone in the words.
  2. If there is not exactly one clear date and one clear time, stop and give a reason.
  3. Join them, convert to UTC. IST is only used when showing the time.
"""
import re
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

IST = ZoneInfo("Asia/Kolkata")
MAX_DAYS_WITHOUT_YEAR = 90

MONTHS = {m: i for i, m in enumerate(
    "jan feb mar apr may jun jul aug sep oct nov dec".split(), start=1)}
MONTH = (r"(?P<month>jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|(?-i:May|MAY)|june?|july?|aug(?:ust)?"
         r"|sept?(?:ember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\b\.?")
YEAR = r"(?:,?\s+(?P<year>20\d\d)\b)?"
DAY = r"(?<!\d)(?P<day>\d{1,2})(?:st|nd|rd|th)?"

DATE_PATTERNS = [re.compile(p, re.I) for p in (
    r"(?<!\d)(?P<year>20\d\d)-(?P<month>\d\d)-(?P<day>\d\d)(?!\d)",      # 2026-07-10
    DAY + r"\s+(?:of\s+)?" + MONTH + YEAR,                               # 10 July 2026
    r"\b" + MONTH + r"\s+" + DAY + r"\b(?!:)" + YEAR,                    # July 10, 2026
    r"\b(?P<relative>today|tonight|tomorrow)\b",
)]
TIME = re.compile(
    r"(?<![\d:.+-])(?:(?P<range>\d{1,2}(?::\d\d)?\s*(?:-|–|—|to|and|or)\s*)?(?P<h12>\d{1,2})(?:[:.](?P<m12>\d\d))?\s*(?P<half>[ap])\.?m\b\.?"
    r"|(?P<h24>\d{1,2}):(?P<m24>\d\d)(?::\d\d)?(?![\d:])"
    r"|(?P<noon>(?:12\s+)?noon)\b|(?P<midnight>(?:12\s+)?midnight)\b)", re.I)

UTC_ZONE = re.compile(r"\b(?:UTC|GMT)\b(?!\s?[+-]\d)|(?<=\d)Z\b")
IST_ZONE = re.compile(r"\bIST\b|\bIndian?(?: Standard)? Time\b", re.I)
OFFSET_ZONE = re.compile(r"(?:\b(?:UTC|GMT)\s?|(?<=:\d\d)\s?)([+-])(\d{1,2})(?::?(\d\d))?(?!\d)")
OTHER_ZONE = re.compile(
    r"\b(?:[ECMP][SD]?T|CES?T|EES?T|BST|SGT|HKT|JST|KST|AE[SD]T|GST|PKT)\b|\b(?!(?:IST|GMT)\b)[A-Z]{2,3}T\b"
    r"|(?i:\b(?:eastern|pacific|central|mountain|local|your|our|london|singapore|dubai|new york)"
    r"(?: standard| daylight)? time\b)")

# Words that hint at a deadline but are not exact. They always end in review.
VAGUE = re.compile(
    r"\b(?:(?:mon|tues|wednes|thurs|fri|satur|sun)day|next week|this week|end of (?:the )?(?:day|week|month)"
    r"|EOD|COB|EOW|within (?:the next )?\w+ (?:hours?|days?|weeks?))\b"
    r"|(?<!\d)\d{1,2}[/.]\d{1,2}[/.]\d{2,4}(?!\d)", re.I)
WEEKDAY = re.compile(r"\b(mon|tues|wednes|thurs|fri|satur|sun)day\b", re.I)
WEEKDAYS = ["mon", "tues", "wednes", "thurs", "fri", "satur", "sun"]


class Unclear(Exception):
    """The words cannot be turned into one exact time. The message says why."""


def _date_matches(text):
    found = []
    for pattern in DATE_PATTERNS:
        for match in pattern.finditer(text):
            if not any(match.start() < f.end() and f.start() < match.end() for f in found):
                found.append(match)
    return found


def mentions_date(text: str) -> bool:
    return bool(_date_matches(text) or VAGUE.search(text))


def find_span(sentence: str) -> str | None:
    """The part of a sentence from its first date/time/zone word to its last."""
    if not mentions_date(sentence):
        return None
    marks = _date_matches(sentence) + list(VAGUE.finditer(sentence)) + list(TIME.finditer(sentence))
    for zone in (UTC_ZONE, IST_ZONE, OFFSET_ZONE, OTHER_ZONE):
        marks += zone.finditer(sentence)
    return sentence[min(m.start() for m in marks):max(m.end() for m in marks)].strip()


def _read_time(text) -> tuple[int, int]:
    times = set()
    for m in TIME.finditer(text):
        if m["range"]:                          # "2 to 4 pm"
            raise Unclear("There is more than one time")
        if m["midnight"]:
            raise Unclear("Midnight could mean the start or the end of the day")
        if m["noon"]:
            hour, minute = 12, 0
        elif m["half"]:
            hour, minute = int(m["h12"]), int(m["m12"] or 0)
            if not 1 <= hour <= 12:
                raise Unclear("The time is not valid")
            if hour == 12 and minute == 0 and m["half"].lower() == "a":
                raise Unclear("Midnight could mean the start or the end of the day")
            hour = hour % 12 + (12 if m["half"].lower() == "p" else 0)
        else:
            hour, minute = int(m["h24"]), int(m["m24"])
        if hour > 23 or minute > 59:
            raise Unclear("The time is not valid")
        times.add((hour, minute))
    if not times:
        raise Unclear("The deadline has no exact time")
    if len(times) > 1:
        raise Unclear("There is more than one time")
    return times.pop()


def _read_zone(text, sent_at):
    zones = set()
    for m in OFFSET_ZONE.finditer(text):
        minutes = int(m[2]) * 60 + int(m[3] or 0)
        if minutes > 14 * 60:
            raise Unclear("The time zone is not valid")
        zones.add(timedelta(minutes=minutes if m[1] == "+" else -minutes))
    if UTC_ZONE.search(text):
        zones.add(timedelta(0))
    if IST_ZONE.search(text):
        zones.add(timedelta(hours=5, minutes=30))
    other = OTHER_ZONE.search(text)
    if other:
        raise Unclear(f"Time zone not supported: {other[0]}")
    if len(zones) > 1:
        raise Unclear("There is more than one time zone")
    if zones:
        return timezone(zones.pop())
    if sent_at is not None and sent_at.utcoffset() == timedelta(hours=5, minutes=30):
        return IST
    raise Unclear("No time zone is given")


def _read_date(text, zone, sent_at) -> tuple[date, bool]:
    """Returns the date, and whether we had to work out the year."""
    results = set()
    for m in _date_matches(text):
        parts = m.groupdict()
        if sent_at is None and not parts.get("year"):
            raise Unclear("The email has no sent date to count from")
        if parts.get("relative"):
            if sent_at.date() != sent_at.astimezone(zone).date():
                raise Unclear("It was sent near midnight, so today and tomorrow are unclear")
            days = 1 if parts["relative"].lower() == "tomorrow" else 0
            results.add((sent_at.date() + timedelta(days=days), False))
            continue
        month = int(parts["month"]) if parts["month"].isdigit() else MONTHS[parts["month"][:3].lower()]
        day = int(parts["day"])
        if parts["year"]:
            years = [int(parts["year"])]
        else:
            sent_day = sent_at.astimezone(zone).date()
            years = [sent_day.year, sent_day.year + 1]
        for year in years:
            try:
                candidate = date(year, month, day)
            except ValueError:                      # such as 31 June, or 29 Feb in a normal year
                continue
            if parts["year"] or candidate >= sent_day:
                results.add((candidate, not parts["year"]))
                break
        else:
            raise Unclear("The date is not valid")
    if not results:
        raise Unclear("There is no exact date")
    if len({d for d, _ in results}) > 1:
        raise Unclear("There is more than one date")
    return min(results)


def resolve(text: str, sent_at: datetime | None) -> datetime:
    """Date words -> exact UTC time. Raises Unclear when a person should decide."""
    hour, minute = _read_time(text)
    zone = _read_zone(text, sent_at)
    day, guessed_year = _read_date(text, zone, sent_at)
    if re.search(r"(?<!\d)\d{1,2}[/.]\d{1,2}[/.]\d{2,4}(?!\d)", text):
        raise Unclear("A date like 10/07 could be 10 July or 7 October")
    weekday = WEEKDAY.search(text)
    if weekday and WEEKDAYS[day.weekday()] != weekday[1].lower():
        raise Unclear("The weekday does not match the date")
    result = datetime(day.year, day.month, day.day, hour, minute, tzinfo=zone).astimezone(timezone.utc)
    if sent_at is not None:
        if result < sent_at:
            raise Unclear("The deadline is before the email was sent")
        if guessed_year and result - sent_at > timedelta(days=MAX_DAYS_WITHOUT_YEAR):
            raise Unclear("No year is given and the date is more than 90 days away")
    return result


def to_ist_text(moment: datetime) -> str:
    t = moment.astimezone(IST)
    return f"{t.day} {t:%b %Y}, {t.hour % 12 or 12}:{t:%M} {'am' if t.hour < 12 else 'pm'} IST"
