"""Response times of the running app, as a user's phone sees them (INC-08, P8B; NFR01 and NFR02).

Only Python is needed. With the backend running (docker compose up -d), from the repo root:

    python scripts/measure_speed.py                              # saving records and meals, and suggestions
    python scripts/measure_speed.py --photos D:\\my-meal-photos   # also the food analysis, one run per photo (JPEG)

It writes docs/evaluation/speed.md. It signs up a throw-away account and deletes it at the end; nothing of other
accounts is read or changed. Targets (SRS): 95 % of normal saves within 2 s and of food analyses within 10 s; timeouts
of 30 s for an analysis and 60 s for a suggestion. Photos are sent to the photo model set in .env: with Groq they leave
this computer, so use your own photos of food without people in them.
"""

import argparse
import json
import math
import os
import platform
import statistics
import subprocess
import sys
import time
import urllib.error
import urllib.request
import uuid
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
REPORT = ROOT / "docs" / "evaluation" / "speed.md"
PASSWORD = "a long test password 1"  # noqa: S105 - throw-away account, deleted at the end
DONE = ("RELEASED", "WITHHELD", "NEEDS_INFORMATION", "INCOMPLETE", "OUTDATED")
OPEN = urllib.request.build_opener(urllib.request.ProxyHandler({}))  # the app is local: never through a proxy


class Client:
    def __init__(self, url: str) -> None:
        self.url, self.token = url.rstrip("/") + "/api/v1", ""

    def call(self, method: str, path: str, body: Any = None, key: bool = False) -> Any:
        headers = {"Content-Type": "application/json"}
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        if key:
            headers["Idempotency-Key"] = uuid.uuid4().hex
        data = None if body is None else json.dumps(body).encode()
        request = urllib.request.Request(self.url + path, data, headers, method=method)  # noqa: S310
        try:
            with OPEN.open(request, timeout=90) as r:
                raw = r.read()
        except urllib.error.HTTPError as e:
            raise RuntimeError(f"{method} {path}: {e.code} {e.read().decode()[:300]}") from e
        return json.loads(raw) if raw else None


def p95(values: list[float]) -> float:
    """Nearest rank: the smallest time that at least 95 % of the runs did not exceed."""
    return sorted(values)[math.ceil(0.95 * len(values)) - 1]


def timed(times: list[float], call: Any) -> Any:
    start = time.perf_counter()
    out = call()
    times.append(time.perf_counter() - start)
    return out


def wait(poll: Any, done: Any, limit: float) -> Any:
    end = time.perf_counter() + limit
    while True:
        got = poll()
        if done(got) or time.perf_counter() > end:
            return got
        time.sleep(0.1)


def computer() -> str:
    cpu = platform.processor() or platform.machine()
    memory = ""
    if sys.platform == "win32":
        ask = "(Get-CimInstance Win32_Processor).Name; [math]::Round((Get-CimInstance Win32_ComputerSystem)" \
              ".TotalPhysicalMemory/1GB)"  # fmt: skip
        got = subprocess.run(["powershell", "-NoProfile", "-Command", ask], capture_output=True, text=True,  # noqa: S603, S607
                             check=False).stdout.split("\n")  # fmt: skip
        if len(got) >= 2 and got[0].strip():
            cpu, memory = got[0].strip(), f", {got[1].strip()} GB of memory"
    return f"{cpu}, {os.cpu_count()} threads{memory}, {platform.system()} {platform.release()}"


def food_analysis(c: Client, photo: Path, times: list[float]) -> str:
    data = photo.read_bytes()

    def run() -> Any:
        draft = c.call("POST", "/photo-meals", {}, key=True)
        put = urllib.request.Request(draft["upload_url"], data, {"Content-Type": "image/jpeg"}, method="PUT")  # noqa: S310
        with OPEN.open(put, timeout=60):
            pass
        path = f"/photo-meals/{draft['draft_id']}"
        c.call("POST", path + "/analyze", {}, key=True)
        return wait(lambda: c.call("GET", path), lambda d: d["status"] != "analysing", 60)

    got = timed(times, run)
    if got["status"] == "ready":
        return "ready"
    return str((got.get("analysis") or {}).get("reason") or got["status"])


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--url", default="http://localhost:8000")
    parser.add_argument("--runs", type=int, default=40, help="saves of each kind (at least 20 for a 95th percentile)")
    parser.add_argument("--suggestions", type=int, default=20)
    parser.add_argument("--photos", type=Path, help="a folder with JPEG photos of meals")
    parser.add_argument("--out", type=Path, default=REPORT)
    args = parser.parse_args()
    if args.runs < 20 or args.suggestions < 20:
        parser.error("a 95th percentile needs at least 20 runs")
    photos = sorted(p for p in args.photos.iterdir() if p.suffix.lower() in (".jpg", ".jpeg")) if args.photos else []
    if args.photos and not photos:
        parser.error(f"no .jpg photo in {args.photos}")

    c = Client(args.url)
    account = {"name": "Speed Test", "email": f"speed-{uuid.uuid4().hex[:10]}@example.com", "password": PASSWORD}
    c.token = c.call("POST", "/auth/register", account)["access_token"]
    meals: list[float] = []
    records: list[float] = []
    suggestions: list[float] = []
    analyses: list[float] = []
    ends: dict[str, int] = {}
    try:
        c.call("PUT", "/profile", {
            "date_of_birth": "1996-05-01", "sex": "female", "height_cm": 165, "allergies": {"declared": "listed",
            "items": ["peanut"]}, "conditions": {"declared": "none", "items": []},
        })  # fmt: skip
        foods = []
        for fdc_id, grams in (("171477", 120), ("169757", 150), ("170472", 150)):  # chicken, rice, vegetables
            hits = c.call("GET", f"/foods/search?q={fdc_id}")
            food = (hits if isinstance(hits, list) else hits["results"])[0]
            foods.append({"food_id": food["food_id"], "grams": grams})
        now = datetime.now().astimezone()
        for n in range(args.runs):
            at = (now - timedelta(days=1 + n % 5, minutes=10 * n)).isoformat()
            body = {"meal_time": at, "items": foods, "confirm_new": True, "allergy_confirmed": True}
            timed(meals, lambda body=body: c.call("POST", "/meals", body, key=True))
            row = {"record_type": "stress", "score": 1 + n % 9, "at": at}
            timed(records, lambda row=row: c.call("POST", "/daily-records", {"records": [row]}, key=True))

        def suggest() -> Any:
            body = {"meal_type": "lunch", "local_time": datetime.now().astimezone().isoformat()}
            rid = c.call("POST", "/recommendations", body, key=True)["recommendation_id"]
            return wait(lambda: c.call("GET", f"/recommendations/{rid}"), lambda r: r["status"] in DONE, 75)

        outcomes: dict[str, int] = {}
        for _ in range(args.suggestions):
            status = timed(suggestions, suggest)["status"]
            outcomes[status] = outcomes.get(status, 0) + 1
        analyzer = c.call("GET", "/photo-meals/analyzer")
        for photo in photos:
            end = food_analysis(c, photo, analyses)
            ends[end] = ends.get(end, 0) + 1
            print(f"{photo.name}: {end}, {analyses[-1]:.1f} s", flush=True)
    finally:
        c.call("POST", "/account/delete", {"password": PASSWORD})

    rows = []
    good = True
    for name, values, limit in (("Save a meal", meals, 2.0), ("Save a daily record", records, 2.0),
                                ("Suggest a meal, all checks", suggestions, 60.0),
                                ("Food analysis: upload, model, matching", analyses, 10.0)):  # fmt: skip
        if not values:
            rows.append(f"| {name} | not measured | | | | {limit:g} s | |")
            continue
        enough = len(values) >= 20
        met = p95(values) <= limit
        verdict = "met" if met else "NOT met"
        if values is analyses and (failed := len(values) - ends.get("ready", 0)):
            met = False  # a quick refusal is not a fast analysis
            verdict = f"not shown: {failed} of {len(values)} photos gave no result"
        good &= met
        rows.append(f"| {name} | {len(values)} | {statistics.median(values):.2f} s | {p95(values):.2f} s | "
                    f"{max(values):.2f} s | {limit:g} s | {verdict}"
                    f"{'' if enough else ' (fewer than 20 runs, so only an indication)'} |")  # fmt: skip
    text = "\n".join([
        "# Response times (NFR01, NFR02)", "",
        f"Written by `scripts/measure_speed.py` on {datetime.now():%Y-%m-%d %H:%M}.", "",
        f"- Computer: {computer()}", "- Network: the script ran on the same computer as the backend, so the time a "
        "phone needs over Wi-Fi is not included.",
        f"- Workload: one user, one request after the other; {args.runs} meals of 3 foods and {args.runs} daily "
        "records with their history and twin version.",
        f"- Photo model: {analyzer['analyzer']} {analyzer['model_id'] or ''}".rstrip()
        + ("" if photos else " (no photos were given)"),
        f"- Suggestions ended: {', '.join(f'{k} {v}' for k, v in sorted(outcomes.items()))}",
        *([f"- Photo analyses ended: {', '.join(f'{k} {v}' for k, v in sorted(ends.items()))}"] if ends else []), "",
        "| What | Runs | Median | 95th percentile | Slowest | Target | |", "|---|---|---|---|---|---|---|", *rows, "",
        "The target of a suggestion is its timeout; the SRS sets no other one. A failed photo analysis counts with its "
        "full time, and the target is only met when every photo gave a result.", "",
    ])  # fmt: skip
    args.out.write_text(text, encoding="utf-8")
    print("\n".join(rows))
    print(f"Wrote {args.out}")
    return 0 if good else 1


if __name__ == "__main__":
    sys.exit(main())
