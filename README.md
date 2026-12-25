# Recruitment email triage

Recruiter emails hide what matters: what does the company want, and by when? This app runs on your laptop. You upload
`.eml` files and it lists each task, its deadline in IST, and the exact sentence that proves it. Anything it is unsure
about goes to a Review Queue instead of being guessed.

```mermaid
flowchart LR
  A[Import .eml] --> B[Save to SQLite] --> C[Extract: rules or LLM] --> D{Checks}
  C -- LLM fails --> R[Review Queue]
  D -- pass --> T[Task list]
  D -- any check fails --> R
  R -- you fix it --> T
```

## Run it

You need Python 3.12 or newer. In PowerShell, from this folder:

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python -m app.web
```

Open http://127.0.0.1:8000. To get an `.eml` file from Gmail: open the email, three dots, Download message.

The app starts in **private mode**: rules only, and nothing leaves your laptop. To try the 20 made-up emails instead,
run this first, then upload the files in `data/dev`:

```powershell
$env:APP_MODE = "demo"
```

Each mode has its own database, so real emails cannot reach the LLM by switching modes.

There is also a terminal version: `.venv\Scripts\python -m app.cli import data/dev`

## Tests

```powershell
.venv\Scripts\python -m playwright install chromium
.venv\Scripts\python -m pytest
```

## Scorecard

Full results: [eval/scorecard.md](eval/scorecard.md).

| Rules extractor | Dev, 20 emails | Locked, 10 emails |
|---|---|---|
| Missed | 0 of 15 | 1 of 7 |
| False alarms | 0 | 1 |
| Exact deadlines | 14 of 14 | 1 of 6 (3 in review, 2 wrong) |
| Sent to review | 2 of 20 | 7 of 10 |

The rules were built against the dev emails, so that column is flattering. The locked column is the fair one, and it
is small. The locked emails and the rules have the same author (an AI assistant). The emails were written and hashed
before the rules, but emails from a classmate would be a stronger test. The LLM has not been scored yet.

**How the winner is picked** (decided before the LLM was run): for each field, use the LLM only if it beats the rules
on missed invites or exact deadlines, without adding false alarms. On a tie, ship the rules.

## What fails, and why

- **New wording.** The rules only know their keywords. "Will now take place on" or "calling off the chat" match
  nothing, so those emails go to review. This is the main weakness and the reason to try an LLM.
- **Two bugs found by the locked set, fixed afterwards:** "No action is needed" became a task, and one role was given
  another role's deadline. The locked score above is from before those fixes.
- **Dates left to you on purpose:** no time, no time zone, "Friday", 10/07/2026, midnight, time ranges, and time zones
  other than IST, UTC, GMT or a UTC offset.
- **Newest email wins.** If a request for documents follows an invite in the same thread and role, it replaces the
  invite. The task shows a "Replaces" link to the older one.
- **New thread, same interview.** If a company reschedules in a brand new email thread, you will see two tasks.
- **Prompt injection** is caught by known phrases, plus fixed fields and the quote check. New phrasing could slip by.

## Adding the LLM

1. Copy `.env.example` to `.env`. Set `APP_MODE=demo`, `EXTRACTOR=llm` and your `GEMINI_API_KEY`.
   Use made-up emails only: the free Gemini API is not for personal information.
2. Score it on the dev emails: `.venv\Scripts\python eval/run_eval.py llm`
3. Improve the prompt in `app/llm.py` using dev emails only, then commit and freeze: `git tag eval-freeze-llm`
4. Run it once on the locked emails:
   `.venv\Scripts\python eval/run_eval.py llm --final "..\Project 1 Email - locked\locked.zip"`

## Time saved

| Person | By hand, 30 emails | With the app |
|---|---|---|
| Me | to be measured | to be measured |
| Classmate 1 | to be measured | to be measured |
| Classmate 2 | to be measured | to be measured |
