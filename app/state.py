"""Work out the latest state of each application.

One application = same thread + same company + same role.
The email SENT last wins. The order you imported them in does not matter.
"""
import re

from app.schema import TASK_EVENTS

CHANGES_STATE = TASK_EVENTS | {"withdrawn"}   # a receipt never replaces an invite


def _key(text) -> str:
    return re.sub(r"[\W_]+", " ", (text or "").casefold()).strip()


def latest_state(items: list[dict]) -> list[dict]:
    """items need: thread_key, company, role, event, sent_at_utc, extractor, id.
    Returns the items that are still tasks. Each gets 'history' and 'warning'."""
    items = [dict(i) for i in items if i["event"] in CHANGES_STATE]
    # Oldest first. If two are from the same moment, your own fix comes last and so wins.
    items.sort(key=lambda i: (i["sent_at_utc"] or "", i["extractor"] == "human", i["id"]))

    known_roles = {}
    for i in items:
        if _key(i["role"]):
            known_roles.setdefault((i["thread_key"], _key(i["company"])), set()).add(_key(i["role"]))

    groups, unclear = {}, []
    for i in items:
        place = (i["thread_key"], _key(i["company"]))
        roles, role = known_roles.get(place, set()), _key(i["role"])
        if not role and len(roles) == 1:      # "your interview moved": only one role it can mean
            role = next(iter(roles))
        elif not role and len(roles) > 1:     # it could mean either role, so do not guess
            unclear.append(i)
        groups.setdefault((*place, role), []).append(i)

    tasks = []
    for history in groups.values():
        task = history[-1]
        if task["event"] == "withdrawn":
            continue
        task["role"] = task["role"] or next((h["role"] for h in reversed(history) if h["role"]), None)
        task["history"] = history[:-1]
        newer = any(u["thread_key"] == task["thread_key"] and u is not task
                    and (u["sent_at_utc"] or "") >= (task["sent_at_utc"] or "") for u in unclear)
        task["warning"] = "A newer email in this thread does not say which role it means" if newer else None
        tasks.append(task)
    return tasks


def current_tasks(db) -> list[dict]:
    rows = db.execute(
        "SELECT e.*, m.thread_key, m.sent_at_utc, m.subject FROM extractions e "
        "JOIN messages m ON m.id = e.message_id WHERE e.passed = 1").fetchall()
    tasks = latest_state(rows)
    waiting = db.execute(
        "SELECT m.thread_key, m.sent_at_utc FROM reviews r JOIN messages m ON m.id = r.message_id "
        "WHERE r.resolved_at IS NULL").fetchall()
    for task in tasks:
        if any(w["thread_key"] == task["thread_key"] and (w["sent_at_utc"] or "9") > (task["sent_at_utc"] or "")
               for w in waiting):
            task["warning"] = "A newer email in this thread is in the Review Queue"
    return sorted(tasks, key=lambda t: t["deadline_utc"] or "9")
