"""Save to and load from SQLite. Three tables, as in the plan."""
import sqlite3
from datetime import datetime, timezone

from app.importer import Email

SCHEMA = """
CREATE TABLE IF NOT EXISTS messages (
  id INTEGER PRIMARY KEY,
  message_key TEXT NOT NULL UNIQUE,   -- this is what blocks duplicates
  thread_key TEXT NOT NULL,
  refs TEXT NOT NULL DEFAULT '',
  sent_at_utc TEXT,
  sent_at_local TEXT,                 -- same moment, with the sender's own offset
  sender TEXT, subject TEXT, body TEXT, file_name TEXT,
  status TEXT NOT NULL                -- new, done, review, llm_failed
);
CREATE TABLE IF NOT EXISTS extractions (
  id INTEGER PRIMARY KEY,
  message_id INTEGER NOT NULL REFERENCES messages(id),
  extractor TEXT NOT NULL,            -- rules, llm or human
  company TEXT, role TEXT, event TEXT NOT NULL,
  deadline_text TEXT, deadline_utc TEXT, quote TEXT,
  passed INTEGER NOT NULL             -- 1 = passed every check, may become a task
);
CREATE TABLE IF NOT EXISTS reviews (
  id INTEGER PRIMARY KEY,
  message_id INTEGER NOT NULL REFERENCES messages(id),
  extraction_id INTEGER REFERENCES extractions(id),
  reason TEXT NOT NULL,
  resolved_at TEXT
);
"""


def connect(path) -> sqlite3.Connection:
    db = sqlite3.connect(str(path), check_same_thread=False, timeout=10)
    db.row_factory = sqlite3.Row
    db.executescript(SCHEMA)
    return db


def to_utc_text(moment: datetime) -> str:
    """One fixed format, so sorting the text also sorts by time."""
    return moment.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def from_utc_text(text: str) -> datetime:
    return datetime.strptime(text, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)


def save_message(db, email: Email) -> bool:
    """Returns False if we already had this email."""
    with db:
        cur = db.execute(
            "INSERT INTO messages (message_key, thread_key, refs, sent_at_utc, sent_at_local, "
            "sender, subject, body, file_name, status) VALUES (?,?,?,?,?,?,?,?,?,'new') "
            "ON CONFLICT(message_key) DO NOTHING",
            (email.key, email.key, " ".join(email.refs),
             to_utc_text(email.sent_at) if email.sent_at else None,
             email.sent_at.isoformat() if email.sent_at else None,
             email.sender, email.subject, email.body, email.file_name))
        if cur.rowcount != 1:
            return False
        _join_thread(db, email)
        return True


def _join_thread(db, email: Email) -> None:
    """Give all connected emails one thread_key, whatever order they arrived in."""
    ids = {email.key, *email.refs}
    linked = {row["thread_key"] for row in db.execute("SELECT message_key, thread_key, refs FROM messages")
              if ids & {row["message_key"], *row["refs"].split()}}
    main = min(linked)
    db.executemany("UPDATE messages SET thread_key=? WHERE thread_key=?", [(main, k) for k in linked])


def add_extraction(db, message_id, extractor, item: dict, deadline_utc, passed: bool) -> int:
    return db.execute(
        "INSERT INTO extractions (message_id, extractor, company, role, event, deadline_text, "
        "deadline_utc, quote, passed) VALUES (?,?,?,?,?,?,?,?,?)",
        (message_id, extractor, item["company"], item["role"], item["event"], item["deadline_text"],
         deadline_utc, item["quote"], int(passed))).lastrowid


def add_review(db, message_id, reason, extraction_id=None) -> None:
    db.execute("INSERT INTO reviews (message_id, extraction_id, reason) VALUES (?,?,?)",
               (message_id, extraction_id, reason))


def open_reviews(db):
    return db.execute(
        "SELECT r.id, r.message_id, r.extraction_id, r.reason, m.subject, m.sender, m.status, m.body, "
        "m.sent_at_utc, m.thread_key, e.company, e.role, e.event, e.deadline_text, e.deadline_utc, e.quote "
        "FROM reviews r JOIN messages m ON m.id = r.message_id "
        "LEFT JOIN extractions e ON e.id = r.extraction_id "
        "WHERE r.resolved_at IS NULL ORDER BY m.sent_at_utc, r.id").fetchall()


def resolve_review(db, review_id) -> None:
    now = to_utc_text(datetime.now(timezone.utc))
    db.execute("UPDATE reviews SET resolved_at=? WHERE id=?", (now, review_id))
    db.execute("UPDATE messages SET status='done' WHERE id=(SELECT message_id FROM reviews WHERE id=?) "
               "AND NOT EXISTS (SELECT 1 FROM reviews r WHERE r.message_id=messages.id "
               "AND r.resolved_at IS NULL)", (review_id,))
