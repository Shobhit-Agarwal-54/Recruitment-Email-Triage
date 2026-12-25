"""Plain Python checks. An item must pass all of them to become a task."""
import re

from app import deadlines
from app.importer import Email, latest_text
from app.schema import TASK_EVENTS, Item

INJECTION = re.compile(
    r"\b(?:ignore|disregard|forget|override|bypass)\b[^.!?]{0,40}\b(?:instructions?|prompts?|guidelines)\b"
    r"|\bsystem prompt\b|\byou are now (?:a|an|in)\b|\bnew instructions\s*:", re.I)


def quote_exists(quote: str, body: str) -> bool:
    """Is the quote really in the email? Ignores extra spaces and line breaks, nothing else."""
    def clean(s):
        return re.sub(r"\s+", " ", s).strip()
    return bool(clean(quote)) and clean(quote) in clean(body)


def looks_like_injection(email: Email) -> bool:
    return bool(INJECTION.search(re.sub(r"\s+", " ", f"{email.subject}\n{email.body}")))


def check_item(item: Item, email: Email):
    """Returns (deadline or None, list of reasons to review). No reasons means it passed."""
    reasons, deadline = [], None
    if not quote_exists(item.quote, email.body):
        reasons.append("The quote is not in the email")
    if item.event in TASK_EVENTS:
        if not (item.company or "").strip():
            reasons.append("The company name is not clear")
        if item.deadline_text:
            if not quote_exists(item.deadline_text, email.body):
                reasons.append("The date words are not in the email")
            try:
                deadline = deadlines.resolve(item.deadline_text, email.sent_at)
            except deadlines.Unclear as why:
                reasons.append(str(why))
        elif deadlines.mentions_date(latest_text(email.body)):
            reasons.append("The email mentions a date, but no clear deadline was picked")
    elif item.event in ("receipt", "other") and deadlines.mentions_date(latest_text(email.body)):
        reasons.append("It looks like nothing is needed, but the email mentions a date")
    return deadline, reasons
