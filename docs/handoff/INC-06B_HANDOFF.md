# INC-06B — Twin Lab UI handoff

- Date: 2026-12-19
- Branch: `inc-06b-twin-lab-ui`, based on team main `6a32539a8cfe964a77a7b510ebe27bd6d22351e2`
- Contract: C1 and the INC-06A API stub at `d693b8e` (PR #4).
- Status: frontend implementation and automated tests completed in an isolated source snapshot; live integration and phone review remain pending. This is not a completed scientific simulation feature.

## What changed

- Twin Lab is now a working comparison screen, rather than a placeholder. Choose catalogue or recent logged meals, construct a hypothetical meal using the existing FDC picker and portion editor, and swap A/B by button or horizontal touch gesture.
- Released recommendations and current logged meals open Twin Lab with the original ID. The app resolves that record using its existing protected GET endpoint. Historical or withdrawn entries are not silently accepted.
- Today: two scenarios, nutrient totals, reference ranges, unknowns and animated bars. Weeks: 4/8/12-week horizon, 1–21 times/week adjustable tap control with accessible +/- buttons, dual trajectories and uncertainty bands, dated observations and reported MAE. Blood sugar load: per-meal value and categorical indicator, food-level GI/available carbohydrate/GL and reference rows.
- Server eligibility, run states, and five check results are shown explicitly. A failed check, incomplete real checks or non-terminal run cannot display its numerical output. Missing values are kept unknown. The model identity, version, population, twin version, assumptions/uncertainty, source links and exact returned inputs are visible. Stale twin versions are labelled.
- C1 authenticated requests create, poll and save server-side runs with idempotency keys retained on failed retries. Saved comparisons are loaded separately from meals. No simulated inputs or comparisons write to meal or twin endpoints.
- No new dependencies, no backend or KG changes, no changes to shared generated client files, and no changes to LATEST.md.

## Development-only fixture handling

The INC-06A backend currently returns synthetic data and reports Level 2 as not assessed. No preview is presented as a personal prediction. A developer build may inspect the synthetic Level 2 fixture only when the server explicitly marks the response mock and the sole refusal reason is `not_assessed`; genuine population refusals are never overridden. Release builds disable mock previews. If endpoints are unavailable, the UI reports that state with retry; there is no silent client-side invented-data fallback.

C1 is described in `apps/mobile/src/lib/simulation.ts` with a temporary typed adapter using the existing authenticated fetch helper. Main's OpenAPI client does not include the simulation routes yet. After INC-06A is integrated, regenerate the shared API client from the actual backend and replace the local temporary contract types with the generated route types. Keep the auth and idempotency behavior. No generator files were manually merged.

## Verification (scratch copy)

The attached source snapshot was extracted and the existing declared npm workspace dependencies installed with scripts disabled. The scratch workspace used a minimal temporary root workspace manifest; neither that manifest nor node_modules is included in the patch. All of the following passed:

| Check | Result |
|---|---|
| TypeScript (`npm run typecheck`) | Pass |
| ESLint (`npm run lint`) | Pass |
| Prettier check of changed frontend files | Pass |
| Jest full mobile suite (`npm test -- --runInBand`) | 17 suites, 98 tests passed |
| Expo production web export (`expo export --platform web`) | Pass |
| Patch whitespace check and independent apply check against base archive | Pass |

Tests include existing regression coverage plus C1 request shape/idempotency, separate save endpoint, unavailable server, model gating including age/pregnancy/height, synthetic labeling, missing values, failed checks withholding results, all run states, uncertainty chart data, GL caveat, stale twin version, selection/swap, saving, and recommendation entry navigation. They use test fixtures and mocked transport; they do not constitute end-to-end or scientific validation.

## Remaining acceptance / integration work

1. Run the app on a real Android phone and an iOS simulator/device at normal and large text sizes; capture screenshots of the three tabs and states and verify the touch slider, swipe, reduced motion, labels, wrapping, accessible chart summaries and contrast. No physical device or manual visual review was available in the scratch environment.
2. Run against the actual INC-06A development stub on a sign-in-enabled local backend while keeping the two branches separate (e.g. use a second checkout/worktree for backend; coordinate port with EXPO_PUBLIC_API_URL). Verify all five C1 routes, saved comparison persistence and that the actual twin version/meal history are unchanged. On upstream main without 6A, the unavailable message is expected.
3. After the real models arrive, rerun all states against the final backend. Review whether the exact input key for trajectory start date is `date` or `request.date`; if absent, results still list observations and explicitly cannot align them on the chart. Verify documented uncertainty and model references. No real weight, nutrient or glycemic predictions have been validated in this frontend branch.
4. Rebase on the updated upstream main when team merges require it, regenerate API types, rerun checks, and receive teammate review before merging. Do not claim FR19 is enabled until the evaluated models and their integration are proven.

## Suggested next commands (repository root)

```sh
git apply --check ~/Downloads/HumanTwin_INC06B_Twin_Lab.patch
git apply ~/Downloads/HumanTwin_INC06B_Twin_Lab.patch
git status --short
cd apps/mobile
npm run typecheck
npm run lint
npm test -- --runInBand
```

This handoff deliberately records incomplete live/device acceptance. Do not merge the branch as a scientifically validated simulation feature. The frontend code is ready for branch-level review after the owner's local check.
