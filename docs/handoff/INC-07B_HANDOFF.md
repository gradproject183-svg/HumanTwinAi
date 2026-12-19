# INC-07B Handoff report: Assistant

- **Date:** 2026-12-20
- **Author:** Claude Code session for Lina
- **Branch / remote:** `inc-07b-assistant` on the `linaamohamed` fork, from the team's `main` (6a32539, after INC-05)
- **Status:** Built, tested, and checked live on the Docker stack in a browser. Not seen on a phone. No real language
  model was tested.

## 1. Summary
A chat screen where a user asks "Can I eat this?", "What should I eat?", "What did I eat today?" or "Why was this
refused?", and records meals and activities in their own words, in English, Egyptian Arabic or Arabizi. Every answer about
the user comes from fixed code, their record, the food catalogue and the knowledge graph, with the rule and its sources.
The assistant saves nothing by itself: the user taps Save.

## 2. Acceptance criteria
| Criterion | Result | Evidence |
|---|---|---|
| "Can I eat tahini?" with a sesame allergy is refused, with the rule and a source, in both languages | Met | `tests/test_inc07b_api.py`; live in English |
| With no allergies recorded, the answer says they are unknown | Met | `tests/test_inc07b_api.py` |
| Records and meals become proposals; nothing is saved before Save | Met | API tests count saved rows; app tests; live |
| An unknown food is never guessed | Met | API tests; a food known only to the knowledge graph is never cleared |
| No medicine, dose or diagnosis advice | Met | Unit and API tests |
| Works with the language model off | Met | It is off in every test except those with a fake model |
| The model never sees personal data and never writes a number or a judgement | Met, with a fake model | Unit and API tests |
| No "safe", "آمن" or "you will" | Met | Wording tests over every template, the replies, and the app's own text |
| Message text is not logged | Met | API test; live: the server log holds only route, status and time |
| Screenshots | Met | Section 13 |

Checks: 597 backend tests, none skipped; 83 app tests; ruff, mypy, `alembic check`, TypeScript, ESLint and
Prettier all pass.

## 3. What was built
- **Endpoint:** `POST /api/v1/assistant/messages`. The INC-05 `quick-add` endpoint is unchanged.
- **Backend** (`services/api/app/assistant/`): `intents.py` (what is asked), `foods.py` (which food, and the checks),
  `reply.py` (the answers), `texts.py` (every sentence, in both languages), `llm.py` (the optional model).
- **App:** the Assistant screen, opened from a card on Today. It shows the answer, the checks, the sources, Save cards for
  records and meals, and buttons that open the right screen or ask for a suggestion.
- **Database:** no migration. Messages are not stored.

## 4. How to run and test it
```bash
docker compose up -d --build
npm ci && npm --workspace mobile run start
npm --workspace mobile test
cd services/api && uv run pytest tests/test_inc07b_unit.py tests/test_inc07b_api.py
```
Sign up, add a sesame allergy, then Today > Open the assistant > "Can I eat tahini?". No test account is committed.

**If you also have the INC-07A branch:** its migration is unknown on this branch until both are merged, so use a separate
database for each branch. On Windows, use `127.0.0.1` instead of `localhost` in `DATABASE_URL` and `REDIS_URL`, and check
that pytest reports no skips (see the INC-07A handoff).

## 5. Tools installed
None.

## 6. Dependencies added
None.

## 7. Decisions made (and why)
- **Fixed rules read every message, the model reads none of them first.** The model is used only for a general nutrition
  question, only when `LLM_ENABLED` is on, and receives only the question. Questions with personal, health, medicine or
  number words are never sent. An answer that contains a number or a judgement is dropped. The app labels what remains
  "General information".
- **"Can I eat X?" runs the existing allergy and medicine checks** (`app/safety`, unchanged), plus the recorded dietary
  rules, dislikes and dietitian rejections. Each answer says that the amount, daily limits and conditions were not checked.
- **A food outside the catalogue is never cleared**, because its ingredients are not known. If its name means several foods
  in the knowledge graph, all of them are checked.
- **No amount is invented.** If the user gave none, the form starts at 100 g and says this is only a starting value. A
  catalogue dish such as koshari starts with the catalogue's own portions, and the answer says so.
- **The chat is not stored**, on the phone or the server. Leaving the screen clears it.

## 8. Differences from the documentation
Contract C3 has additions the team should copy into `CONTRACTS.md`:
- Request: `local_time` is required, so that "today" is the user's day.
- Response: `language`, `meal`, `checks`, `suggestions` and `twin_version`, and a `label` on each action.
- `ask_recommendation` has the meal type as its target. The app sends the normal request and opens Suggest.

## 9. Known issues and limitations
| Issue | Impact | Suggested fix | Severity |
|---|---|---|---|
| The catalogue has 61 foods | Many common foods get "I cannot clear this" | Add foods and aliases | Medium |
| Fixed phrases read the message | An unusual sentence gets "I am not sure" with example questions | Add phrases from user testing | Medium |
| Arabic replies use the masculine form | Less natural for some users | Review the wording with the team | Low |
| Arabic replies keep English catalogue names, and the check labels are in English | Mixed languages | Add Arabic names to the catalogue and labels to the app | Low |
| No real language model was tested | Its answers are unproven | Test with Ollama or a key, or leave it off | Medium |
| Not seen on a phone | The keyboard and layout are unproven there | Check on iOS and Android | Medium |

## 10. Metrics
- Backend: 85 new tests, 597 in total. App: 7 new tests, 83 in total. Coverage was not measured.
- Live answers took 66 to 124 ms on the server (the last three messages of one session, not a benchmark).
- The live suggestion asked from the chat took 14 s in a worker that had just started.

## 11. Next increment: what the next person needs to know
- **P8:** the model sends text to an outside service when a remote provider is set, so the privacy notice must say so. The
  account export has nothing to add for the assistant, because it stores nothing.
- **Merging with INC-07A:** both regenerate `packages/api-client` and add a line to the app's `_layout.tsx`. Run
  `npm run generate:api` after the second merge instead of merging those files by hand.
- The message limit (20 a minute) is shared with quick add.

## 12. Questions for the team
1. Should the language model stay off for the demo? It is off now.
2. Can someone who speaks Egyptian Arabic review the sentences in `texts.py`?

## 13. Screenshots
From the live check with a demo account (sesame allergy, metformin).

| | |
|---|---|
| Today | ![Today](screenshots/INC-07B/01-today.jpg) |
| Start | ![Start](screenshots/INC-07B/02-start.jpg) |
| Refused, with rule and sources | ![Tahini](screenshots/INC-07B/03-tahini-refused.jpg) |
| Arabic | ![Koshari](screenshots/INC-07B/04-arabic.jpg) |
| A record and a meal, before Save | ![Proposal](screenshots/INC-07B/05-before-save.jpg) |
| The missing amount | ![Amounts](screenshots/INC-07B/06-amounts.jpg) |
| Saved, and what was eaten today | ![Today's meals](screenshots/INC-07B/07-eaten-today.jpg) |
| Asking for a meal | ![Find a meal](screenshots/INC-07B/08-find-a-meal.jpg) |
| The checked suggestion | ![Suggest](screenshots/INC-07B/09-suggest.jpg) |
