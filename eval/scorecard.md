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

Not run yet.

## How to read this

- The locked set is tiny. One mistake moves the score a lot, so results are written as counts.
- The same author (an AI assistant) wrote the locked emails and the rules. The emails were written and hashed before the rules existed, but this is still a weaker test than emails from someone else.
