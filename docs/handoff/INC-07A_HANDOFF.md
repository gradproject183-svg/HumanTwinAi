# INC-07A Handoff report: Sharing with a dietitian, review and web portal

- **Date:** 2026-12-19
- **Author:** Claude Code session for Lina
- **Branch / remote:** `inc-07a-sharing-portal` on the `linaamohamed` fork, from the team's `main` (6a32539, after INC-05)
- **Status:** Built, tested, and checked live on the Docker stack in a browser. Not seen on a phone.

## 1. Summary
A user can share chosen parts of their record with a dietitian, see who has access, and stop at any time. The dietitian
works in a new web portal: shared records, a review queue, and approve / change / reject. A change goes through the same
fixed checks as any suggestion. A review never delays a suggestion and never alters the original.

## 2. Acceptance criteria
| Criterion | Result | Evidence |
|---|---|---|
| Unshared records are inaccessible | Met | `test_only_shared_parts_of_people_who_share_are_reachable` |
| Stopping works on the next request | Met | `test_revoking_works_on_the_next_request` (also a repeated old request); live |
| A change with the user's allergen is blocked | Met | `test_a_revision_with_the_users_allergen_is_blocked`; live: tahini with a sesame allergy failed on rule R1 |
| Original and decision both visible | Met | `test_review_is_optional_and_the_original_never_changes`; live in app and portal |
| Review never delays release | Met | Same test: the suggestion is released and readable before any review |
| A rejected meal is not offered again | Met | `test_a_rejected_meal_is_not_offered_again` |
| Deletion ends access at once (function for P8B) | Met | `test_account_deletion_can_end_all_access_at_once` |
| Portal runs with `npm --workspace portal run dev`, with component tests | Met | 10 tests in `apps/portal/src/__tests__` |
| Screenshots | Met | Section 12 |

Checks: 532 backend tests (512 + 20 new), 82 app tests (76 + 6), 10 portal tests, ruff, mypy, `alembic check`, migration
down and up, TypeScript, ESLint and Prettier all pass.

## 3. What was built
- **Dietitian account** (`/api/v1/dietitian/`): `register`, `login`, `refresh`, `logout`, `share-code`,
  `share-code/rotate`.
- **User side** (`/api/v1/sharing`): `POST /lookup` (who is this code?), `POST`, `GET`, `POST /{id}/revoke`.
- **Dietitian side:** `GET /dietitian/patients`, `/dietitian/patients/{id}/records?scope=`, `/dietitian/reviews/queue`,
  `/dietitian/recommendations/{id}`, `/dietitian/foods`, and `POST /recommendations/{id}/review`.
- **The user's view of a review:** `GET /recommendations/{id}/review`.
- **App:** Me > Sharing (list, add, stop), and a review card above the suggestion.
- **Portal:** sign-in, sign-up, share code, patients, shared records, review queue, review form.
- **Database:** migration `20261219_a7c1e07d4b52` (p7a). **ERD additions:**
  - `dietitian`: `user_id`, `share_code`
  - `sharing_permission`: `scopes`, and at most one active row for each user and dietitian
  - `professional_review`: `revision`, `revision_state_id`, `attempts`

## 4. How to run and test it
```bash
docker compose up -d --build
npm ci
npm --workspace portal run dev      # http://localhost:5173
npm --workspace portal test
cd services/api && uv run pytest tests/test_inc07a_api.py
```
Create a dietitian in the portal, then enter their code in the app under Me > Sharing. No test account is committed.

**On Windows:** use `127.0.0.1` instead of `localhost` in `DATABASE_URL` and `REDIS_URL`. `localhost` lost 1 to 2 seconds
on each connection on Lina's PC, which made the integration tests **skip themselves** while looking successful: check that
pytest reports no skips. The knowledge graph library did not load on that PC either, so the tests ran in a Linux container
made from the API image.

## 5. Tools installed
None for the project.

## 6. Dependencies added (portal only)
| Package | Why |
|---|---|
| `react`, `react-dom`, `@tanstack/react-query` | Same versions as the app |
| `@fontsource/inter`, `@fontsource/sora` | Brand fonts served by the portal itself, so nothing is requested from a font service |
| `vite`, `@vitejs/plugin-react`, `typescript` | Build |
| `vitest`, `jsdom`, `@testing-library/react`, `@testing-library/user-event` | Tests |
| `eslint`, `typescript-eslint`, `eslint-plugin-react-hooks`, `prettier` | Code checks |

## 7. Decisions made (and why)
- **The licence number is not verified.** The app says so before sharing and beside each review.
- **One account has one role.** A dietitian account cannot use the app's endpoints, and a user cannot use the portal.
- **A share covers the last 30 days** of meals, daily records and suggestions. Profile and medicines have no period. Email,
  location, budget and meal photos are never shown.
- **Suggestions do not give away other parts.** A check always shows its result. Its details appear only if the part it
  rests on is shared too.
- **The answer is the same** for "never shared", "stopped" and "no such person".
- **Only current suggestions can be reviewed.** An outdated one is refused.
- **One review for each suggestion.** If the checks stop a change, the same dietitian can correct it. The stopped try is kept.
- **A dietitian cannot override anything:** allergies, medicines, limits and the user's own dietary rules all apply. A
  disliked food gives a note only.
- **A stopped change is not shown to the user as a meal,** only which check stopped it.
- **A cleared change becomes outdated** when the user's allergies, medicines or similar change later.
- **Portal sign-in:** the refresh token is an HttpOnly, SameSite=Strict cookie. The access token stays in memory.

## 8. Differences from the documentation
- Contract C2 gained `sharing/lookup`, `dietitian/recommendations/{id}`, `dietitian/foods`, the share code rotation and
  the user's `GET .../review`.
- `review` returns only ids and the result, so no patient details stay in the stored copy kept for retries.
- The files outside P7A's area that changed: `main.py` (router lines), `suggest.tsx` (the review card), `_layout.tsx`,
  the CI file (a portal job) and one README line. `app/safety` and `app/recommend` were not changed.

## 9. Known issues and limitations
| Issue | Impact | Suggested fix |
|---|---|---|
| A change can use only foods from the meal catalogue | About 57 foods; others are not in both FoodData Central and the graph mapping | Grows with the catalogue (P8A) |
| A failed allergy check beside the changed foods can hint at an allergy that is not shared | Small leak that the check result itself makes unavoidable | Tell users; decide whether to require Profile with Suggestions |
| Check texts say "your", also in the portal | Wording only; the portal explains it | Neutral texts in `app/safety` later |
| The portal and API must share one address in production | Otherwise the cookie is not sent | One web server in front of both |
| No password reset and no email | As planned for the MVP | After the MVP |
| Not tried on a phone | Layout checked at 375 px in a browser | Try it in Expo Go |

## 10. Metrics
Backend suite: 532 passed, 0 skipped, 80 s in the container. No timing target was measured for this part.

## 11. For the next person
- **P8B (account deletion):** call `app.sharing.access.end_access_for_account(db, user_id)` first, in the same transaction.
  It does not commit. `professional_review.dietitian_id` has no cascade: keep the dietitian row, without its account, so
  that users keep their reviews.
- **P8B (privacy notice):** audit rows record who viewed which part and when, without content. Say so.
- **P6 (simulation):** simulations are not shared. A new scope goes in `SHARING_SCOPES` and `app/sharing/access.py`.

## 12. Screenshots
Demo accounts on a local stack.

| App | |
|---|---|
| ![Nothing shared](screenshots/INC-07A/app-1-sharing-empty.jpg) | ![Who the code belongs to](screenshots/INC-07A/app-2-who-is-it.jpg) |
| ![Choosing parts](screenshots/INC-07A/app-3-choose-parts.jpg) | ![Active share](screenshots/INC-07A/app-4-active-share.jpg) |
| ![Stop sharing](screenshots/INC-07A/app-5-stop-sharing.jpg) | ![Review beside the original](screenshots/INC-07A/app-6-review-beside-original.jpg) |

| Portal | |
|---|---|
| ![Sign in](screenshots/INC-07A/portal-1-sign-in.jpg) | ![Sign up](screenshots/INC-07A/portal-2-sign-up.jpg) |
| ![Share code](screenshots/INC-07A/portal-3-share-code.jpg) | ![Patients](screenshots/INC-07A/portal-4-patients.jpg) |
| ![Shared profile](screenshots/INC-07A/portal-5-shared-profile.jpg) | ![Daily records](screenshots/INC-07A/portal-6-daily-records.jpg) |
| ![Review queue](screenshots/INC-07A/portal-7-review-queue.jpg) | ![Review form](screenshots/INC-07A/portal-8-review-form.jpg) |
| ![Change stopped by the allergy check](screenshots/INC-07A/portal-9-change-stopped.jpg) | ![After sharing stopped](screenshots/INC-07A/portal-10-after-stop.jpg) |

## 13. Questions for the team
- Should a real release verify licences, and who does it?
- Is 30 days the right period for a share?
