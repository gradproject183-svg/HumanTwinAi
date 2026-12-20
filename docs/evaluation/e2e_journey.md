# Main journey in the browser

Written by `scripts/e2e_journey.py --report` on 2026-12-20: 11 of 11 steps passed (Chromium 158.0.8127.107, 420 x 900, web build).

| Step | Result | Time |
|---|---|---|
| Create an account; the privacy notice is one tap away | passed | 1.2 s |
| Set up the twin and leave the allergies unanswered | passed | 0.5 s |
| Ask for lunch: no meal, the app asks for the allergies first | passed | 1.6 s |
| Save a peanut allergy from that message | passed | 0.3 s |
| Log peanut butter: the app asks before it saves | passed | 2.1 s |
| Ask again: a meal without peanut, with its five checks and limits | passed | 3.2 s |
| Say that you ate it | passed | 1.1 s |
| Record a walk in plain words and open the progress screen | passed | 1.4 s |
| Add the rule vegetarian: the old suggestion is marked out of date | passed | 2.4 s |
| See every version of the twin | passed | 0.6 s |
| Delete the account; the old login no longer works | passed | 1.7 s |

The times include the browser and the waiting in the script; they are not the response times of NFR01.

Not covered: the photo of a meal (needs a photo model), phone health data, and the app on a real Android phone and iPhone, which INC-08 also asks for.
