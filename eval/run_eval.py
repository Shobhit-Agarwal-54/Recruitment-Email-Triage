"""Score the extractors.

  python eval/run_eval.py                 rules on the 20 dev emails
  python eval/run_eval.py llm             LLM on the 20 dev emails (needs GEMINI_API_KEY)
  python eval/run_eval.py rules --final PATH/locked.zip    the one final run

Every run rebuilds eval/scorecard.md from the saved results.
"""
import argparse
import hashlib
import json
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from dotenv import load_dotenv  # noqa: E402

from app import config, db as store, pipeline  # noqa: E402
from app.schema import TASK_EVENTS  # noqa: E402

RESULTS = ROOT / "eval" / "results"
PRICE_IN, PRICE_OUT = 0.30, 2.50   # dollars per million tokens, from the build plan
# Everything that can change an answer. Web pages may still change after the freeze.
FROZEN = ["rules", "llm", "schema", "deadlines", "checks", "importer", "pipeline"]


def same(a, b):
    return " ".join((a or "").casefold().split()) == " ".join((b or "").casefold().split())


def score(extractor, labels, files) -> dict:
    db = store.connect(":memory:")
    pipeline.import_files(db, extractor, [(x["file"], files[x["file"]]) for x in labels])
    n = dict(emails=len(labels), need_action=0, missed=0, false_alarms=0, silent_guesses=0, reviews=0, llm_failed=0,
             deadlines=0, deadline_right=0, deadline_wrong=0, deadline_review=0, items=0, company=0, role=0, event=0)
    wrong = []
    for label in labels:
        name = label["file"]
        row = db.execute("SELECT * FROM messages WHERE file_name=?", (name,)).fetchone()
        found = [dict(e) for e in db.execute("SELECT * FROM extractions WHERE message_id=?", (row["id"],))]
        reasons = [r["reason"] for r in db.execute("SELECT reason FROM reviews WHERE message_id=?", (row["id"],))]
        in_review = bool(reasons)
        n["reviews"] += in_review
        n["llm_failed"] += row["status"] == "llm_failed"
        tasks = [e for e in found if e["passed"] and e["event"] in TASK_EVENTS]
        if in_review and not label["expect_review"]:
            wrong.append((name, "sent to review", "; ".join(reasons)))
        if tasks and label["expect_review"]:
            n["silent_guesses"] += 1
            wrong.append((name, "should be in review", f"made a task: {tasks[0]['quote']}"))
        if tasks and not any(i["event"] in TASK_EVENTS for i in label["items"]):
            n["false_alarms"] += len(tasks)
            wrong.append((name, "false alarm", tasks[0]["quote"]))
        left = list(found)
        for want in label["items"]:
            # Pair by role. With one item on each side there is nothing to mix up.
            got = next((e for e in left if same(e["role"], want["role"])), None)
            if got is None and len(left) == 1 and len(label["items"]) == 1:
                got = left[0]
            if got:
                left.remove(got)
            n["items"] += 1
            for field in ("company", "role", "event"):
                ok = bool(got) and same(got[field], want[field])
                n[field] += ok
                if got and not ok:
                    wrong.append((name, f"wrong {field}", f"got {got[field]!r}, want {want[field]!r}"))
            if want["event"] in TASK_EVENTS:
                n["need_action"] += 1
                if not in_review and not (got and got["passed"] and got["event"] in TASK_EVENTS):
                    n["missed"] += 1
                    wrong.append((name, "missed", f"{want['company']}, {want['role']}"))
            if want["deadline_utc"]:
                n["deadlines"] += 1
                if got and got["passed"] and got["deadline_utc"] == want["deadline_utc"]:
                    n["deadline_right"] += 1
                elif in_review and not (got and got["passed"]):
                    n["deadline_review"] += 1
                else:
                    n["deadline_wrong"] += 1
                    wrong.append((name, "wrong deadline",
                                  f"got {got and got['deadline_utc']}, want {want['deadline_utc']}"))
            if got is None and not in_review:
                wrong.append((name, "item not found", f"{want['company']}, {want['role']}, {want['event']}"))
    tokens = getattr(extractor, "input_tokens", 0) * PRICE_IN + getattr(extractor, "output_tokens", 0) * PRICE_OUT
    n["cost_per_100"] = round(tokens / 1e6 / len(labels) * 100, 4)
    return {"numbers": n, "wrong": wrong}


def table(results: dict) -> str:
    names = list(results)
    get = {k: r["numbers"] for k, r in results.items()}
    rows = [
        ("**Missed** (needs action, but in neither list)", lambda n: f"{n['missed']} of {n['need_action']}"),
        ("**False alarms**", lambda n: n["false_alarms"]),
        ("**Exact deadlines**", lambda n: f"{n['deadline_right']} of {n['deadlines']} "
                                          f"({n['deadline_review']} in review, {n['deadline_wrong']} wrong)"),
        ("**Cost per 100 emails**", lambda n: f"${n['cost_per_100']}"),
        ("**Sent to review**", lambda n: f"{n['reviews']} of {n['emails']}"),
        ("Guessed when it should have asked", lambda n: n["silent_guesses"]),
        ("Company right", lambda n: f"{n['company']} of {n['items']}"),
        ("Role right", lambda n: f"{n['role']} of {n['items']}"),
        ("Event right", lambda n: f"{n['event']} of {n['items']}"),
    ]
    out = ["| Number | " + " | ".join(names) + " |", "|---" * (len(names) + 1) + "|"]
    return "\n".join(out + [f"| {title} | " + " | ".join(str(f(get[k])) for k in names) + " |" for title, f in rows])


def write_scorecard() -> str:
    text = ["# Scorecard", "", "Made by `eval/run_eval.py`. Do not edit by hand."]
    for part, title in (("dev", "Dev set: 20 emails used while building"), ("final", "Locked set: 10 emails, one run")):
        results = {p.stem.split("_")[1]: json.loads(p.read_text(encoding="utf-8"))
                   for p in sorted(RESULTS.glob(f"{part}_*.json"), reverse=True)}
        text += ["", f"## {title}", ""]
        if not results:
            text.append("Not run yet.")
            continue
        if part == "final":
            text += ["Scored on the frozen code (git tag `eval-freeze-rules` or `eval-freeze-llm`). "
                     "Later fixes do not change these numbers.", ""]
        text.append(table(results))
        for name in ("rules", "llm"):
            if name not in results:
                text += ["", f"The {name} extractor has not been run on this set yet."]
                continue
            text += ["", f"### What {name} got wrong or sent to review", ""]
            text += [f"- `{f}` {kind}: {detail}" for f, kind, detail in results[name]["wrong"]] or ["Nothing."]
    text += ["", "## How to read this", "",
             "- The locked set is tiny. One mistake moves the score a lot, so results are written as counts.",
             "- The same author (an AI assistant) wrote the locked emails and the rules. The emails were written and "
             "hashed before the rules existed, but this is still a weaker test than emails from someone else.", ""]
    result = "\n".join(text)
    (ROOT / "eval" / "scorecard.md").write_text(result, encoding="utf-8")
    return result


def load_locked(path, name):
    raw = Path(path).read_bytes()
    if hashlib.sha256(raw).hexdigest() != (ROOT / "eval" / "locked.sha256").read_text().strip():
        raise SystemExit("The locked emails have changed: the hash does not match.")
    tag = f"eval-freeze-{name}"
    if subprocess.run(["git", "diff", "--quiet", tag, "--", *(f"app/{f}.py" for f in FROZEN)],
                      cwd=ROOT, capture_output=True).returncode:
        raise SystemExit(f"Extractor code differs from the git tag {tag}, or the tag is missing. Freeze first.")
    if (RESULTS / f"final_{name}.json").exists():
        raise SystemExit("The final run was already done. It only counts once.")
    with zipfile.ZipFile(path) as z:
        files = {n: z.read(n) for n in z.namelist()}
    return json.loads(files["labels.json"]), files


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("extractor", nargs="?", default="rules", choices=["rules", "llm"])
    parser.add_argument("--final", metavar="LOCKED_ZIP")
    args = parser.parse_args()
    load_dotenv(ROOT / ".env")
    extractor = config.make_extractor("demo", args.extractor)   # only made-up emails are scored here
    if args.final:
        labels, files = load_locked(args.final, args.extractor)
    else:
        folder = ROOT / "data" / "dev"
        labels = json.loads((folder / "labels.json").read_text(encoding="utf-8"))
        files = {p.name: p.read_bytes() for p in folder.glob("*.eml")}
    result = score(extractor, labels, files)
    if result["numbers"]["llm_failed"]:
        raise SystemExit(f"{result['numbers']['llm_failed']} LLM calls failed, so nothing was saved. "
                         "Good replies are kept. Run the same command again in a minute.")
    RESULTS.mkdir(exist_ok=True)
    out = RESULTS / f"{'final' if args.final else 'dev'}_{args.extractor}.json"
    out.write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(write_scorecard())


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
