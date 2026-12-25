"""The web pages. Start with:  python -m app.web   then open http://127.0.0.1:8000"""
import re
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Annotated, get_args
from urllib.parse import urlencode, urlsplit

from fastapi import Depends, FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import HTMLResponse, PlainTextResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from starlette.middleware.trustedhost import TrustedHostMiddleware

from app import checks, db as store, pipeline
from app.deadlines import IST, to_ist_text
from app.schema import Event
from app.state import current_tasks

MAX_BYTES = 10_000_000
EVENT_NAMES = {"interview_invite": "Interview invite", "action_needed": "Action needed",
               "reschedule": "Rescheduled", "withdrawn": "Withdrawn", "receipt": "Receipt", "other": "Nothing needed"}
STATUS_NAMES = {"new": "Not read yet", "done": "Read", "review": "In review", "llm_failed": "LLM failed"}

templates = Jinja2Templates(directory=Path(__file__).parent / "templates")
templates.env.filters["ist"] = lambda text: to_ist_text(store.from_utc_text(text)) if text else ""
templates.env.filters["is_past"] = lambda text: bool(text) and store.from_utc_text(text) < datetime.now(timezone.utc)
templates.env.filters["event_name"] = lambda e: EVENT_NAMES.get(e, e)
templates.env.filters["status_name"] = lambda s: STATUS_NAMES.get(s, s)
templates.env.filters["ist_input"] = (
    lambda text: store.from_utc_text(text).astimezone(IST).strftime("%Y-%m-%dT%H:%M") if text else "")


def split_at_quote(body: str, quote: str | None):
    """(before, quote, after) so the page can highlight the quote. Line breaks may differ."""
    words = (quote or "").split()
    found = re.search(r"\s+".join(map(re.escape, words)), body) if words else None
    if not found:
        return body, "", ""
    return body[:found.start()], found[0], body[found.end():]


def create_app(db_path, extractor, mode: str = "private") -> FastAPI:
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    # Your emails are private, so only pages opened on this laptop may talk to the app.
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost", "testserver"])
    writing = threading.Lock()   # one import at a time

    @app.middleware("http")
    async def same_site_only(request: Request, call_next):
        origin = request.headers.get("origin")
        if request.method == "POST" and origin and urlsplit(origin).netloc != request.headers.get("host"):
            return PlainTextResponse("Blocked: this form was sent by another site", status_code=403)
        return await call_next(request)

    def get_db():
        db = store.connect(db_path)
        try:
            yield db
        finally:
            db.close()

    Db = Annotated[object, Depends(get_db)]

    def page(request, name, db, **values):
        count = db.execute("SELECT COUNT(*) FROM reviews WHERE resolved_at IS NULL").fetchone()[0]
        return templates.TemplateResponse(
            request, name, {"mode": mode, "extractor": extractor.name, "review_count": count, **values})

    def go(path, **query):
        return RedirectResponse(path + ("?" + urlencode(query) if query else ""), status_code=303)

    def find_review(db, review_id):
        row = db.execute("SELECT * FROM reviews WHERE id=? AND resolved_at IS NULL", (review_id,)).fetchone()
        if row is None:
            raise HTTPException(404, "This review item is already done or does not exist")
        return row

    @app.get("/", response_class=HTMLResponse)
    def tasks(request: Request, db: Db, note: str = ""):
        return page(request, "tasks.html", db, tasks=current_tasks(db), note=note)

    @app.post("/upload")
    def upload(db: Db, files: Annotated[list[UploadFile], File()]):
        good, skipped = [], []
        for f in files:
            raw = f.file.read(MAX_BYTES + 1)
            if not (f.filename or "").lower().endswith(".eml") or len(raw) > MAX_BYTES:
                skipped.append(f.filename or "no file chosen")
            else:
                good.append((f.filename, raw))
        with writing:
            result = pipeline.import_files(db, extractor, good)
        note = f"Added {result['added']} new. Already had {result['repeats']}."
        skipped += result["unreadable"]
        if skipped:
            note += " Not imported: " + ", ".join(skipped[:10]) + "."
        return go("/", note=note)

    @app.get("/messages", response_class=HTMLResponse)
    def messages(request: Request, db: Db):
        rows = db.execute(
            "SELECT m.*, (SELECT GROUP_CONCAT(e.event) FROM extractions e WHERE e.message_id=m.id AND e.passed=1) "
            "AS events FROM messages m ORDER BY sent_at_utc DESC").fetchall()
        return page(request, "messages.html", db, messages=rows)

    @app.get("/messages/{message_id}", response_class=HTMLResponse)
    def message(request: Request, db: Db, message_id: int, item: int | None = None):
        row = db.execute("SELECT * FROM messages WHERE id=?", (message_id,)).fetchone()
        if row is None:
            raise HTTPException(404, "No such email")
        items = db.execute("SELECT * FROM extractions WHERE message_id=? AND passed=1", (message_id,)).fetchall()
        chosen = next((i for i in items if i["id"] == item), items[0] if items else None)
        before, quote, after = split_at_quote(row["body"], chosen["quote"] if chosen else None)
        return page(request, "message.html", db, m=row, items=items, before=before, quote=quote, after=after)

    @app.post("/items/{item_id}/wrong")
    def wrong(db: Db, item_id: int):
        """You spotted a mistake: take the item off the list and put it in review."""
        with db:
            row = db.execute("SELECT * FROM extractions WHERE id=? AND passed=1", (item_id,)).fetchone()
            if row is None:
                raise HTTPException(404, "No such item")
            db.execute("UPDATE extractions SET passed=0 WHERE id=?", (item_id,))
            db.execute("UPDATE messages SET status='review' WHERE id=?", (row["message_id"],))
            store.add_review(db, row["message_id"], "You marked this as wrong", item_id)
        return go("/review")

    @app.get("/review", response_class=HTMLResponse)
    def review(request: Request, db: Db, error: str = ""):
        return page(request, "review.html", db, reviews=store.open_reviews(db), events=get_args(Event), error=error)

    @app.post("/review/{review_id}")
    def fix(db: Db, review_id: int, action: Annotated[str, Form()], event: Annotated[Event, Form()] = "other",
            company: Annotated[str, Form()] = "", role: Annotated[str, Form()] = "",
            deadline_ist: Annotated[str, Form()] = "", quote: Annotated[str, Form()] = ""):
        row = find_review(db, review_id)
        body = db.execute("SELECT body FROM messages WHERE id=?", (row["message_id"],)).fetchone()["body"]
        if action == "dismiss":
            event, deadline_ist, quote = "other", "", ""
        elif action not in ("save", "save_more"):
            raise HTTPException(400, "Unknown action")
        elif not company.strip():
            return go("/review", error="Please fill in the company.")
        elif not checks.quote_exists(quote, body):
            return go("/review", error="The quote must be copied exactly from the email.")
        try:
            deadline = (store.to_utc_text(datetime.fromisoformat(deadline_ist).replace(tzinfo=IST))
                        if deadline_ist else None)
        except ValueError:
            return go("/review", error="The deadline is not a valid date and time.")
        item = {"company": company.strip() or None, "role": role.strip() or None, "event": event,
                "deadline_text": None, "quote": quote.strip()}
        with db:
            store.add_extraction(db, row["message_id"], "human", item, deadline, passed=True)
            if action != "save_more":       # "save_more" keeps it open to add a second role
                store.resolve_review(db, review_id)
        return go("/review")

    @app.post("/review/{review_id}/retry")
    def retry(db: Db, review_id: int):
        row = find_review(db, review_id)
        with writing:
            pipeline.retry(db, extractor, row["message_id"])
        return go("/review")

    return app


if __name__ == "__main__":
    import uvicorn

    from app import config
    settings = config.load()
    uvicorn.run(create_app(settings.db_path, config.make_extractor(settings.mode, settings.extractor_name),
                           settings.mode), host="127.0.0.1", port=8000)
