# INC-08 Handoff report: quality and evaluation (tracks P8A and P8B)

- **Date:** 2026-12-20
- **Author:** Claude Code session for Ahmed
- **Branch / remote:** Ahmed's fork, branch `inc-08-quality`, pull request to `main`
- **Status:** Done with open issues. It covers P8A (data and science) and P8B (quality and evidence). UI polish, usability tasks, simulation validation and the demo kit belong to other tracks.

## 1. Summary
The catalogue holds 111 meals from many countries, each with salt from a written source and checked allergens. A dietitian can review it in one Excel sheet. The reference values agree with the National Academies' tables. The safety set runs 52 documented cases and every recipe against every allergy, with no release that should not happen. Account deletion, the privacy notice and the allergy question for typed meals are in. Saving and suggesting are measured on Ahmed's laptop; food analysis and the Groq model are still open.

## 2. Acceptance criteria
| Criterion (INC-08) | Result | Evidence |
|---|---|---|
| Safety set for every rule and status, report published | Done | `data/eval/safety_cases.yaml`, `docs/evaluation/safety_report.md`, `test_inc08_safety_set.py` |
| p95 of record save and food analysis | Save: met (0.13 s). Food analysis: not yet measured | `docs/evaluation/speed.md`, written by `scripts/measure_speed.py` |
| Photo model, final run (Groq) | Open: needs a key | section 4 |
| Privacy notice; account and data deletion | Done; the contact address is missing | `test_inc08_account.py`, `privacy.test.tsx` |
| End-to-end test of the main journey | Done in the browser (11 steps). Android, iPhone and Maestro are open | `scripts/e2e_journey.py`, `docs/evaluation/e2e_journey.md` |
| No open critical or high issue | Not met | section 9, the first two issues |

## 3. What was built
- **Catalogue:** 111 meals in 25 cuisines; no pork or alcohol. The dishes that `docs/plan/02` names are kept. Nine Egyptian recipes were taken out. A meal that leaves `meals.yaml` is now *retired*: it is never listed or suggested again, but old suggestions and logs keep it.
- **Salt:** `salt_plan.csv` and `salt_basis.csv` say why every gram is there; no meal is above 2,300 mg of sodium.
- **Review:** `python -m app.catalogue.review sheet | check | record | status`. An approval names a person, a role and a date, is stored in `data/catalogue/reviews.csv`, and ends when the recipe changes. No recipe is approved yet.
- **Reference values:** `python -m app.safety.dri_check` compares 55 values and 8 equations with the National Academies; 0 differences (`docs/evaluation/dri_check.md`).
- **Safety set:** `python -m app.safety.evaluate [report]` (about 3 minutes).
- **Allergy question for typed meals, `GET /api/v1/privacy`, `POST /api/v1/account/delete`**, with their screens.
- **Database:** no migration. `catalogue_meal.tags` can hold `retired: true`.

## 4. How to run and test it
```
docker compose up -d --build
docker compose run --rm -v "<repo>/data:/data:ro" api python -m app.nutrition.fdc_load load --subset
docker compose run --rm -v "<repo>/data:/data:ro" api python -m app.catalogue.loader --strict
```
- **Review sheet:** `docker compose run --rm -v "<repo>/data:/data" -v "<folder>:/out" api python -m app.catalogue.review sheet /out/recipes.xlsx`. When it comes back: `check`, then `record`, then load the catalogue again.
- **Speed:** `python scripts/measure_speed.py --photos <folder with at least 20 meal photos>`
- **Journey:** start the web app, then `python scripts/e2e_journey.py --report` (needs `pip install playwright` and `playwright install chromium`).
- **Groq:** set `MEAL_ANALYZER=groq` and `GROQ_API_KEY` in `.env` (never in chat or git) and restart. Then:
```
docker compose run --rm -v "<photos>:/photos" api python -m app.analyzer.evaluate fetch-nutrition5k --out /photos --count 100
docker compose run --rm -v "<photos>:/photos" -v "<repo>/docs/evaluation:/out" api python -m app.analyzer.evaluate --photos /photos --adapters groq --out /out --name groq
```

## 5. Tools installed in this increment
None in the product. The journey script uses Playwright, installed by whoever runs it.

## 6. Dependencies added
| Package | Version | Why |
|---|---|---|
| openpyxl | 3.1.5 | The review sheet goes to a dietitian as an Excel file |
| types-openpyxl | 3.1.5 | Type checks only |

## 7. Decisions made (and why)
- **International catalogue.** Ahmed's decision: the product is not for one country.
- **No tree nuts other than almond and walnut, no shellfish other than shrimp, no fish or oyster sauce.** The graph does not link the others to an allergen, so the app could not warn.
- **Studies under botanical names** (`app/safety/evidence.py`). The graph files papaya as *Carica papaya*, beans as *Common bean* and walnut as *Semen Juglandis*, so warfarin with papaya was released. An exact list of seven names fixes it; it can only hold more meals back. **Rawan, please review this change to the safety code.**
- **Plant milks.** "Coconut milk" no longer counts as milk for an allergy or a vegan rule.
- **Deletion** is explicit and in order, because a plain cascade fails on a recommendation that a dietitian reviewed.

## 8. Differences from the documentation
- Chapter 3 has no role for a recipe reviewer. Suggested sentence: "Recipes are reviewed outside the application in a spreadsheet; the decision is recorded with the reviewer, role, date and recipe version."
- The plan asks for Maestro. The journey here runs in a browser; the phone run is open.

## 9. Known issues and limitations
| Issue | Impact | Suggested fix | Severity |
|---|---|---|---|
| The graph has no fact on warfarin and foods rich in vitamin K (spinach, kale), although the label warns about them | A spinach meal can be released to a person on warfarin, with a general note only | Add label-based food warnings to the graph, with a pharmacist; until then, say so in the demo | **High** |
| No recipe is reviewed by a person | Portions and salt are estimates; the app says so on every meal | A dietitian fills the review sheet | **High** |
| The levothyroxine label names soybean flour, walnuts and fibre; the graph has no study of them | Same as the first issue | Same | Medium |
| `test_a_changed_phone_value_is_a_correction_with_history` fails in the first hours after midnight UTC, on `main` too | A red test run at night | Use a time in the past in that test (INC-05) | Low |
| 86 of the USDA foods came from a copy of SR Legacy, because the USDA site was not reachable here | 1,509 of 1,509 values that could be compared were equal; household portions ("1 cup") are missing for the new foods, so they are logged in grams | Run `python -m app.nutrition.fdc_load subset` where the USDA files are | Low |
| A suggestion takes about 10 s on Ahmed's laptop (p95 10.7 s; the limit is 60 s) | Slow for a demo. Every meal is checked against the allergies one at a time, and there are now 111 | Find the cause, for example keep the graph's answers per recipe | Medium |
| `PRIVACY_CONTACT` is empty | The notice says that no contact is set | The team chooses an address | Medium |

## 10. Metrics
- Tests: backend 723 passed, 1 failed (the night-time test above); app 82 passed. `ruff`, `mypy`, `alembic check`, ESLint, TypeScript and Prettier are clean.
- Safety: 52 of 52 cases; 0 of 136 recipe and allergy pairs released with the allergen in the food.
- On Ahmed's laptop (`docs/evaluation/speed.md`): p95 of 0.13 s to save a meal, 0.11 s for a daily record and 10.7 s for a suggestion. On a small cloud machine a suggestion took 1.9 s.

## 11. Next increment: what the next person needs to know
- **Lina (sharing):** `POST /api/v1/account/delete` must also end dietitian access. When that code is in, call `end_access_for_account` there and update the privacy notice and its test.
- Change a recipe only together with its salt plan; `test_inc08_salt.py` and `test_inc08_catalogue.py` say what is missing.

## 12. Questions for the team
1. Who is the dietitian that reviews the recipes?
2. Should the medicine check hold back meals on the strength of a label warning alone (warfarin and vitamin K)?
3. Which contact address goes into the privacy notice?
