"""The one path every email takes: save, extract, check, then task list or Review Queue."""
from datetime import datetime

from app import checks, db as store
from app.importer import Email, parse_eml


class ExtractorFailed(Exception):
    """The LLM timed out, hit a limit or gave a bad reply."""


def import_files(db, extractor, files: list[tuple[str, bytes]]) -> dict:
    """files is a list of (name, bytes). Everything is saved before anything is read."""
    result = {"added": 0, "repeats": 0, "unreadable": []}
    for name, raw in files:
        try:
            email = parse_eml(raw, name)
        except Exception as error:
            result["unreadable"].append(f"{name} ({type(error).__name__})")
            continue
        result["added" if store.save_message(db, email) else "repeats"] += 1
    process_new(db, extractor)
    return result


def process_new(db, extractor) -> None:
    """Also picks up emails left as 'new' if the app was closed halfway."""
    for row in db.execute("SELECT * FROM messages WHERE status='new' ORDER BY id").fetchall():
        process(db, extractor, row)


def to_email(row) -> Email:
    return Email(key=row["message_key"], subject=row["subject"], sender=row["sender"], body=row["body"],
                 sent_at=datetime.fromisoformat(row["sent_at_local"]) if row["sent_at_local"] else None,
                 refs=row["refs"].split(), file_name=row["file_name"])


def process(db, extractor, row) -> None:
    email, message_id, status = to_email(row), row["id"], "done"
    items, problem = [], None
    if checks.looks_like_injection(email):
        status, problem = "review", "The email tries to give orders to an AI"
    else:
        try:
            items = extractor.extract(email)
            if not items:
                status, problem = "review", f"The {extractor.name} extractor found nothing it was sure about"
        except Exception as error:   # whatever goes wrong, the email must end up in review
            status = "llm_failed" if isinstance(error, ExtractorFailed) else "review"
            problem = f"The {extractor.name} extractor failed: {error}"
    with db:                         # all rows for this email are saved together, or none
        if problem:
            store.add_review(db, message_id, problem)
        for item in items:
            deadline, reasons = checks.check_item(item, email)
            if email.sent_at is None:
                reasons.append("The email has no sent date, so its order in the thread is unknown")
            extraction_id = store.add_extraction(
                db, message_id, extractor.name, item.model_dump(),
                store.to_utc_text(deadline) if deadline else None, passed=not reasons)
            if reasons:
                status = "review"
                store.add_review(db, message_id, "; ".join(reasons), extraction_id)
        db.execute("UPDATE messages SET status=? WHERE id=?", (status, message_id))


def retry(db, extractor, message_id) -> None:
    """Try a failed email again."""
    with db:
        changed = db.execute("UPDATE messages SET status='new' WHERE id=? AND status='llm_failed'",
                             (message_id,)).rowcount
        if changed:
            db.execute("DELETE FROM reviews WHERE message_id=? AND resolved_at IS NULL", (message_id,))
    process_new(db, extractor)
