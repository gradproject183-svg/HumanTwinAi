# INC-06 Handoff report: Body simulation ("Twin Lab")

- **Date:** 2026-12-19
- **Author:** Claude Code session for Rawan
- **Branch:** `inc-06`, from the team's `main` with INC-05 merged. Pushed to the `rawanalalfy` fork; pull request to the team's `main`.
- **Status:** Built and tested; checked live through the API, the worker and the app in a browser. Rawan opened it on an iPhone on 2026-12-20 and found it looks right.

## 1. Summary
The user picks a meal and another to try instead. The app checks both, then shows three things: the day's totals, what the
weight model estimates over 4, 8 or 12 weeks, and the estimated blood-sugar load. Each part shows its model, who the model
was made for, what it assumed, its range and its sources. Comparing changes no meal and no twin version.

## 2. Acceptance criteria
| Criterion | Result | Evidence |
|---|---|---|
| Hand-calculated totals match; missing values shown as unknown | Met | `test_day_effect_adds_up_exactly`, `test_stored_input_keeps_unknown_nutrients_out` |
| Weight model within 0.1 kg a day of R `bw`, 365 days, 10 or more people | Met | 18 people, section 4 |
| Age 16, pregnancy and missing height block the weight model with a message | Met | `test_weight_model_is_refused_with_a_reason`, `test_outside_the_tested_population`; pregnancy and breastfeeding seen live |
| Load = index x available carbohydrate / 100; unknown index stays unknown | Met | `test_glycemic_load_by_hand`, `test_unknown_gi_stays_unknown_and_is_never_zero` |
| A meal with a recorded allergen is shown as failed and not simulated | Met | `test_alternative_with_a_recorded_allergen_is_not_simulated`; seen live with peanuts |
| Each run stores model, version, inputs, twin version and outputs; running it again gives the same numbers | Met | `test_stored_input_gives_the_same_output_again` |
| Every screen shows model, reference, population, assumptions and uncertainty, and never says "you will" | Met | App test on all three tabs; server test on the whole answer |
| Saving a comparison never changes the meal | Met | Simulating is tested against the meal and the twin; saving writes only the comparison |
| Reviewed on a real phone at normal and large text | **Partly met** | Rawan checked it on an iPhone (2026-12-20). Large text was confirmed only in a phone-sized browser window; Android was not tried |

Checks run: 572 backend tests, 88 app tests, ruff, mypy, `alembic check`, TypeScript, ESLint and Prettier. The migration
was run up, down and up. All 38 catalogue meals were simulated live for one person: about 0.5 s each, with the peanut meal
blocked.

## 3. Screens
| Choose | Checks first | Day | Weeks |
|---|---|---|---|
| ![](images/inc-06/1-choose.jpg) | ![](images/inc-06/2-checks.jpg) | ![](images/inc-06/3-day.jpg) | ![](images/inc-06/4-weeks.jpg) |

| Blood-sugar load | Blocked meal | Model refused | Large text |
|---|---|---|---|
| ![](images/inc-06/5-load.jpg) | ![](images/inc-06/6-blocked.jpg) | ![](images/inc-06/7-refused.jpg) | ![](images/inc-06/8-large-text.jpg) |

## 4. Weight model against R
Largest difference on any of 366 days. "Corrected" is the package's repository; "released" is version 1.0.0.

| # | Person | Energy change | Corrected (kg) | Released (kg) |
|---|---|---|---|---|
| 1 | Man, 70 kg | -500 kcal | 0.00000 | 0.039 |
| 2 | Woman, 62 kg | -300 | 0.00000 | 0.024 |
| 3 | Man, 95 kg | -750 | 0.00000 | 0.049 |
| 4 | Woman, 80 kg | -400, less sodium | 0.00000 | 0.031 |
| 5 | Man, 120 kg | -1,000 | 0.00000 | 0.051 |
| 6 | Woman, 54 kg | +200 | 0.00000 | 0.015 |
| 7 | Man, 75 kg | -250, less sodium | 0.00000 | 0.018 |
| 8 | Man, 88 kg | +300, more sodium | 0.00000 | 0.018 |
| 9 | Woman, 66 kg | 0 | 0.00000 | 0.000 |
| 10 | Woman, 101 kg | -600, 40% carbohydrate | 0.00000 | 0.063 |
| 11 | Woman, 59.5 kg | +450 | 0.00000 | 0.034 |
| 12 | Man, 83 kg | +500 | 0.00000 | 0.037 |
| 13 | Woman, 72 kg | -200 | 0.00000 | 0.017 |
| 14 | Man, 110 kg | -150, less sodium | 0.00000 | 0.024 |
| 15 | Man, 70 kg | -200, intake set | 0.00000 | 0.016 |
| 16 | Woman, 62 kg | 0, intake set | 0.00001 | 0.000 |
| 17 | Man, 95 kg | +250, intake set | 0.00001 | 0.015 |
| 18 | Woman, 101 kg | -300, intake set | 0.00000 | 0.017 |

**The R package has a story.** CRAN removed it in 2018 because reported errors were not corrected, and its release leaves
out one unit conversion. The package's repository and the paper's appendix agree on the correction, so the app follows it.
This shows the code copies the published model correctly. It does **not** show the model is right for each person.

## 5. Choices to know about
- **Pregnancy question (new).** "About you" asks women whether they are pregnant or breastfeeding. Blank means unknown, and
  the weight model waits for an answer. For pregnant or breastfeeding people the daily references are also hidden, and the
  nutrition-limit check is unresolved, so **no meal is suggested to them**: the values on file do not cover them.
- **Other refusals:** under 18, missing sex, height, weight or date of birth, sex "other" (the model has only female and
  male equations), and a recorded eating disorder.
- **Warnings, but it still runs:** body mass index under 18.5 or from 40, any recorded condition, any medicine, age over 78.
- **Starting point.** Usual energy is the average of 7 or more complete logged days from the last 14 if it fits the body
  size; otherwise the official equation. Activity is 1.6 (low active) when nothing is recorded. The screen says which.
- **The range** comes from 10% more and less food, activity 0.1 up and down, and the meal's energy 10% up and down. These
  steps are our choice, as the plan asked. It is not a measured confidence interval.
- **The difference has a narrower range than each line**, because both lines share the same doubts about the person.
- **Salt is left out of the weight model**, because kitchen salt is not recorded.
- **Blood-sugar load** has an index for 24 foods. Others stay unknown, and the total says "at least". The marks at 10 and
  20 were set for one serving of one food, so whole meals often pass 20; the screen says so.
- **A meal already eaten** can be compared even if it fails a check, with its result shown. A meal to try that fails is
  never simulated.

## 6. Data model and API
- New table `simulation_scenario`. `simulation_run` and `meal_comparison` point to it; `meal_comparison.settings` keeps the
  chosen swaps and weeks. `health_profile.pregnancy_status`. Twin snapshot version 4 adds `person.pregnancy`; older
  versions are not rewritten. Migration `20261219_478108075563`.
- `POST /api/v1/simulations`, `GET /{id}`, `POST /{id}/save`, `GET /comparisons`. It runs in the worker and stops after
  `SIMULATION_TIMEOUT_S` (30).
- **New app or server dependencies:** none. **Tools:** the Docker image `rocker/r-ver:4.5.2`, used once to make test data.

## 7. Text the team must change in the report
The report still says this is out of scope. Suggested wording:

**Section 1.8.6**, after "supports scenario comparison":
> The twin also runs three published, fixed models on a scenario: day totals against the Dietary Reference Intakes, the
> NIH dynamic adult body-weight model [Hall et al., 2011], and glycemic load from the 2021 international tables [Atkinson
> et al., 2021]. Each result shows its model, supported population, assumptions and range. Weights recorded later are shown
> against the estimate. The models are not fitted to the individual, so the twin is not presented as a validated predictor
> of that person's future.

**Section 1.9.3**, replace the bullet on future physiological outcomes with:
> Prediction of blood glucose values, disease or any clinical outcome. Body weight is only estimated with a published model,
> for adults it covers, as described in Section 1.8.6.

**FR19**, replace "Conditional: if ... is available" with:
> For adults covered by the published body-weight model, the system shall show the estimated weight over 4, 8 or 12 weeks,
> with the model, horizon, assumptions and range, and compare it with weights recorded later. For anyone else it shall
> report that the estimate is unavailable, and why.

Also change the sentence that keeps FR19 outside the baseline (below Table 3-14) and Table 3-14's "Conditional" mark, and
add the two references. Please check the wording with your supervisor.

## 8. Known issues and limitations
- **Not tried on Android,** and large text is not confirmed on a real phone.
- **Two design details differ from the plan:** the meals are swapped with a button, not a gesture; see also the next points.
- **Overlaps with pull requests 4 and 8** (Twin Lab contract with example data, and another screen). This one has the models and uses
  `/api/v1/simulations`; theirs uses `/api/v1/simulation`. The team should agree on one before merging either.
- **With pull request 7:** 78 of its 111 meals have a main carbohydrate food without an index here, so their load would be "at
  least". Its account-deletion test must also cover `simulation_scenario`.
- **Whole meals only.** A logged meal or a catalogue meal can be compared; changing one food inside a meal is not built.
- **Seven buttons replace the planned slider** for swaps per week: easier to hit and to read aloud.
- **Most home dishes have foods without a tested index**, such as fava beans and vegetables.
- **Added sugar has no reference**, because the food records do not separate it.
- **The optional intake estimate** from weight history (Hall and Chow 2011) was skipped.
- **The glycemic tables have no open licence that we found.** Only the 24 values used are stored. See
  `data/science/README.md`.
- **The energy equations:** one of the eight is now confirmed by the report's own example; the others still need a look.
- Unchanged from before: 39 catalogue meals are not reviewed by a dietitian, photo reading is slower than its target, and
  the phone health import has never run on a phone.

## 9. Fixed on the way
A storage test rewrote the photo link it was testing, so it failed whenever the phone address was set. It now uses the link
as the phone gets it. A phone-import test from INC-05 used noon UTC of the same day, so it failed on every run before 14:00 in
Cairo, also on other people's pull requests; it now uses a time that has passed. On a new Wi-Fi network, `S3_PUBLIC_ENDPOINT` in `.env` must be changed to the Mac's new address.

## 10. How to run and test it
```bash
docker compose up -d --build
cd services/api && uv run alembic upgrade head && uv run pytest
cd apps/mobile && npx jest
```
