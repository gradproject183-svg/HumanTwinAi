"""The main journey, clicked through in a real browser against the running app (INC-08, P8B).

Start the backend (docker compose up -d) and the web app (npm --workspace mobile run web), then from the repo root:

    uv run --no-project --with playwright playwright install chromium     # once
    uv run --no-project --with playwright python scripts/e2e_journey.py

It signs up a throw-away account with a made-up person, uses every main screen, and deletes the account at the end,
which is itself a step. Nothing of other accounts is read or changed. On a failure it stops, saves a picture of the
screen and leaves with 1. `--report` also writes docs/evaluation/e2e_journey.md, `--show` opens a visible browser.

This is the web build of the app. The same steps still have to be done on a real Android phone and an iPhone.
"""

import argparse
import sys
import time
import uuid
from collections.abc import Callable
from datetime import date
from pathlib import Path

from playwright.sync_api import Browser, Page, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
REPORT = ROOT / "docs" / "evaluation" / "e2e_journey.md"
PASSWORD = "a long test password 1"  # noqa: S105 - throw-away account, deleted at the end
PEANUT_BUTTER = "172470"


class Journey:
    def __init__(self, page: Page, url: str) -> None:
        self.page, self.url = page, url
        self.email = f"e2e-{uuid.uuid4().hex[:10]}@example.com"
        self.meal = ""

    # ---- small helpers: screens stay mounted below the top one, so the last visible match is the current screen
    def see(self, test_id: str, timeout: float = 15000) -> None:
        self.page.locator(f'[data-testid="{test_id}"]:visible').last.wait_for(timeout=timeout)

    def tap(self, test_id: str) -> None:
        self.page.locator(f'[data-testid="{test_id}"]:visible').last.click()

    def type(self, test_id: str, text: str) -> None:
        self.page.locator(f'[data-testid="{test_id}"]:visible').last.fill(text)

    def label(self, name: str, text: str) -> None:
        self.page.get_by_label(name, exact=False).locator("visible=true").last.fill(text)

    def pick(self, text: str) -> None:
        self.page.get_by_role("radio", name=text, exact=True).locator("visible=true").last.click()

    def read(self, test_id: str) -> str:
        return self.page.locator(f'[data-testid="{test_id}"]:visible').last.inner_text()

    def reads(self, text: str, timeout: float = 15000) -> None:
        self.page.get_by_text(text).locator("visible=true").last.wait_for(timeout=timeout)

    def tab(self, name: str) -> None:
        """Go back to the tab bar and open a tab. Loading an address instead would sign the web preview out."""
        bar = self.page.get_by_role("tab", name=name).locator("visible=true")
        for _ in range(6):
            if bar.count():
                break
            self.page.go_back()
            self.page.wait_for_timeout(600)
        bar.last.click()
        self.page.wait_for_timeout(400)

    def count(self, test_id: str) -> int:
        return self.page.locator(f'[data-testid="{test_id}"]:visible').count()

    # ---- the steps
    def sign_up(self) -> None:
        self.page.goto(self.url, timeout=180000)  # the first load builds the app
        self.page.get_by_text("New here?").click(timeout=120000)
        self.see("privacy-link")
        self.type("name", "Test Person")
        self.type("email", self.email)
        self.type("password", PASSWORD)
        self.tap("sign-up")
        self.reads("Your digital twin")

    def onboarding_without_allergies_answered(self) -> None:
        self.tap("next")
        self.label("Date of birth", "1996-05-01")
        self.pick("Female")
        self.label("Height (cm)", "165")
        self.label("Weight (kg)", "62")
        self.tap("next")
        self.reads("Meals cannot pass the allergy check until you answer")
        self.tap("next")
        self.tap("next")
        self.tap("finish")
        self.reads("Your twin is ready")
        self.tap("go-today")
        self.see("twin-card")

    def suggestion(self) -> str:
        """Ask for lunch and return the state shown."""
        self.tab("Suggest")
        self.see("ask")
        self.pick("Lunch")
        self.tap("ask")
        end = time.monotonic() + 65
        while time.monotonic() < end:
            for state in ("recommendation", "state-WITHHELD", "state-NEEDS_INFORMATION", "state-INCOMPLETE"):
                if self.count(state) and not self.count("working") and not self.count("state-OUTDATED"):
                    return state
            self.page.wait_for_timeout(250)
        raise AssertionError("no answer within 65 s")

    def no_meal_before_allergies_are_known(self) -> None:
        assert self.suggestion() == "state-NEEDS_INFORMATION"
        assert "allergies" in self.read("state-NEEDS_INFORMATION").lower()

    def save_a_peanut_allergy(self) -> None:
        self.tap("fix")
        self.see("allergy-status")
        self.pick("I have allergies")
        self.type("allergies-input", "peanut")
        self.page.keyboard.press("Enter")
        self.reads("Checked as: peanut")
        self.tap("save")
        self.see("saved-note")

    def a_peanut_meal_asks_first(self) -> None:
        self.tab("Log")
        self.tap("add-meal")
        self.type("food-search", PEANUT_BUTTER)
        self.tap(f"hit-{PEANUT_BUTTER}")
        self.see("preview-totals")
        self.tap("save-meal")
        self.see("allergy-confirm")
        assert "peanut" in self.read("allergy-confirm").lower()
        assert self.count("open-meal") == 0  # nothing is saved before the answer

    def a_checked_suggestion_without_peanut(self) -> None:
        assert self.suggestion() == "recommendation"
        self.meal = self.read("recommendation")
        assert "peanut" not in self.meal.split("Considered")[0].split("Why")[0].lower()
        for check in ("foods_known", "allergies", "medicines", "clinical_limits", "twin_version"):
            self.see(f"check-{check}")
        self.see("recommendation-totals")
        self.see("limitations")

    def eat_it_and_find_it_in_the_log(self) -> None:
        self.tap("answer-followed")
        self.see("feedback-form")
        self.tap("send-feedback")  # "add it to today's meals" is already chosen
        self.see("logged-note")
        name = self.meal.splitlines()[0].strip()
        self.tab("Log")
        self.reads(name)
        self.tab("Today")
        self.see("today-totals")

    def record_a_walk(self) -> None:
        self.tab("Today")
        self.type("quick-text", "I walked 30 minutes")
        self.tap("quick-understand")
        self.see("proposal-0")
        self.tap("quick-save")
        self.page.locator('[data-testid="proposal-0"]').wait_for(state="detached")
        self.tab("Me")
        self.tap("row-progress")
        self.see("daily-card")

    def a_new_rule_outdates_the_suggestion(self) -> None:
        self.tab("Me")
        self.page.get_by_text("Food preferences").locator("visible=true").last.click()
        self.label("Rules", "vegetarian")
        self.page.keyboard.press("Enter")
        self.tap("save")
        self.see("saved-note")
        self.tab("Suggest")
        self.see("state-OUTDATED")

    def every_version_is_kept(self) -> None:
        self.tab("Me")
        self.tap("row-twin")
        self.see("version-1")

    def leave_without_a_trace(self) -> None:
        self.tab("Me")
        self.tap("row-privacy")
        self.tap("open-delete-account")
        self.type("delete-password", PASSWORD)
        self.tap("delete-continue")
        self.tap("delete-forever")
        self.see("account-deleted")
        self.type("email", self.email)
        self.type("password", PASSWORD)
        self.tap("sign-in")
        self.reads("Email or password is not correct")

    def steps(self) -> list[tuple[str, Callable[[], None]]]:
        return [
            ("Create an account; the privacy notice is one tap away", self.sign_up),
            ("Set up the twin and leave the allergies unanswered", self.onboarding_without_allergies_answered),
            ("Ask for lunch: no meal, the app asks for the allergies first", self.no_meal_before_allergies_are_known),
            ("Save a peanut allergy from that message", self.save_a_peanut_allergy),
            ("Log peanut butter: the app asks before it saves", self.a_peanut_meal_asks_first),
            (
                "Ask again: a meal without peanut, with its five checks and limits",
                self.a_checked_suggestion_without_peanut,
            ),
            ("Say that you ate it", self.eat_it_and_find_it_in_the_log),
            ("Record a walk in plain words and open the progress screen", self.record_a_walk),
            (
                "Add the rule vegetarian: the old suggestion is marked out of date",
                self.a_new_rule_outdates_the_suggestion,
            ),
            ("See every version of the twin", self.every_version_is_kept),
            ("Delete the account; the old login no longer works", self.leave_without_a_trace),
        ]


def run(browser: Browser, url: str, picture: Path) -> list[tuple[str, float, str]]:
    page = browser.new_page(viewport={"width": 420, "height": 900})
    page.set_default_timeout(15000)
    crashes: list[str] = []
    page.on("pageerror", lambda e: crashes.append(str(e)))
    out = []
    for name, step in Journey(page, url).steps():
        start = time.monotonic()
        try:
            step()
            error = f"the page crashed: {crashes[0]}" if crashes else ""
        except Exception as exc:  # any failure of a step is its result
            error = str(exc).splitlines()[0]
        out.append((name, time.monotonic() - start, error))
        print(f"{'FAILED ' if error else 'ok     '}{name}" + (f": {error}" if error else ""), flush=True)
        if error:
            page.screenshot(path=picture)
            print(f"Picture of the screen: {picture}")
            break
    return out


def report(results: list[tuple[str, float, str]], total: int, browser: str) -> str:
    ok = sum(not e for _, _, e in results)
    return "\n".join([
        "# Main journey in the browser", "",
        f"Written by `scripts/e2e_journey.py --report` on {date.today()}: {ok} of {total} steps passed ({browser}, "
        "420 x 900, web build).", "",
        "| Step | Result | Time |", "|---|---|---|",
        *[f"| {n} | {'passed' if not e else 'FAILED: ' + e} | {t:.1f} s |" for n, t, e in results], "",
        "The times include the browser and the waiting in the script; they are not the response times of NFR01.", "",
        "Not covered: the photo of a meal (needs a photo model), phone health data, and the app on a real Android "
        "phone and iPhone, which INC-08 also asks for.", "",
    ])  # fmt: skip


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--url", default="http://localhost:8081")
    parser.add_argument("--show", action="store_true")
    parser.add_argument("--report", action="store_true")
    parser.add_argument("--picture", type=Path, default=ROOT / "e2e-failure.png")
    args = parser.parse_args()
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=not args.show)
        results = run(browser, args.url.rstrip("/"), args.picture)
        version = f"Chromium {browser.version}"
        browser.close()
    total = len(Journey.steps(Journey(None, "")))  # type: ignore[arg-type]
    if args.report:
        REPORT.write_text(report(results, total, version), encoding="utf-8")
    failed = [r for r in results if r[2]]
    return 1 if failed or len(results) < total else 0


if __name__ == "__main__":
    sys.exit(main())
