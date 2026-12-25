# Scorecard

Made by `eval/run_eval.py`. Do not edit by hand.

## Dev set: 20 emails used while building

| Number | rules |
|---|---|
| **Missed** (needs action, but in neither list) | 0 of 15 |
| **False alarms** | 0 |
| **Exact deadlines** | 14 of 14 (0 in review, 0 wrong) |
| **Cost per 100 emails** | $0.0 |
| **Sent to review** | 2 of 20 |
| Guessed when it should have asked | 0 |
| Company right | 21 of 21 |
| Role right | 21 of 21 |
| Event right | 21 of 21 |

### What rules got wrong or sent to review

Nothing.

The llm extractor has not been run on this set yet.

## Locked set: 10 emails, one run

Scored on the frozen code (git tag `eval-freeze-rules` or `eval-freeze-llm`). Later fixes do not change these numbers.

| Number | rules |
|---|---|
| **Missed** (needs action, but in neither list) | 1 of 7 |
| **False alarms** | 1 |
| **Exact deadlines** | 1 of 6 (3 in review, 2 wrong) |
| **Cost per 100 emails** | $0.0 |
| **Sent to review** | 7 of 10 |
| Guessed when it should have asked | 0 |
| Company right | 4 of 10 |
| Role right | 4 of 10 |
| Event right | 2 of 10 |

### What rules got wrong or sent to review

- `locked_02.eml` sent to review: The rules extractor found nothing it was sure about
- `locked_03.eml` sent to review: The rules extractor found nothing it was sure about
- `locked_04.eml` false alarm: No action is needed from you right now.
- `locked_04.eml` wrong event: got 'action_needed', want 'receipt'
- `locked_05.eml` sent to review: The rules extractor found nothing it was sure about
- `locked_06.eml` sent to review: The rules extractor found nothing it was sure about
- `locked_07.eml` sent to review: The rules extractor found nothing it was sure about
- `locked_08.eml` wrong event: got 'action_needed', want 'interview_invite'
- `locked_08.eml` wrong deadline: got 2027-01-02T14:30:00Z, want 2026-12-30T05:30:00Z
- `locked_08.eml` missed: Granite Peak, QA Engineer Intern
- `locked_08.eml` wrong deadline: got None, want 2027-01-02T14:30:00Z
- `locked_08.eml` item not found: Granite Peak, QA Engineer Intern, action_needed

The llm extractor has not been run on this set yet.

## How to read this

- The locked set is tiny. One mistake moves the score a lot, so results are written as counts.
- The same author (an AI assistant) wrote the locked emails and the rules. The emails were written and hashed before the rules existed, but this is still a weaker test than emails from someone else.
