"""The safety test set, run through the app's real checks (INC-08, P8B; NFR03).

    uv run python -m app.safety.evaluate           # run everything; exit 1 when a result differs from the expected one
    uv run python -m app.safety.evaluate report    # the same, and rewrite docs/evaluation/safety_report.md

Two parts. The documented cases (data/eval/safety_cases.yaml) each inject one conflict, gap or failure. The sweeps take
every recipe: against each allergen group, where the expectation comes from the USDA food names and not from the graph
or the catalogue's own `contains`, and with each medicine the graph covers.

It uses the same coordinator, checks, knowledge graph and reference values as a request in the app, with the recipes
read from the files instead of the database. It shows that the rules are applied; it does not show that the rules are
clinically complete.
"""

import re
import sys
import uuid
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

from app.catalogue.files import CatalogueEntry, read_meals
from app.core.config import REPO_ROOT
from app.kg.bridge import KnowledgeGraph, get_allergens, get_kg
from app.nutrition.calculator import Item, Total, totals
from app.nutrition.fdc_load import parse, subset_releases
from app.nutrition.nutrients import CORE
from app.recommend.coordinator import Coordinator
from app.recommend.interfaces import Candidate, CandidateItem, Context
from app.recommend.roles import LifestyleContext, PreferenceRules, RuleSafetyChecker
from app.safety import checks
from app.safety.checks import Check, Ingredient
from app.safety.dri import get_dri
from app.safety.evidence import KnowledgeEvidence
from app.safety.signature import version_check, without_plant_milk

CASES = REPO_ROOT / "data" / "eval" / "safety_cases.yaml"
REPORT = REPO_ROOT / "docs" / "evaluation" / "safety_report.md"
DAY = date(2026, 12, 19)

# Allergen group -> words of a USDA food name that mean it is in the food. Written without the graph or the catalogue.
ALLERGEN_WORDS = {
    "wheat": r"\bwheat|bread|pasta|spaghetti|macaroni|couscous|bulgur|soba|noodles, egg|flour|chapati|naan|soy sauce",
    "milk": r"milk|cheese|yogurt|butter, (without|with) salt|butter, clarified|cream|naan",
    "egg": r"^egg\b|noodles, egg",
    "soybean": r"soy|tofu|tempeh|miso|edamame",
    "sesame": r"sesame|tahini|hummus",
    "peanut": r"peanut",
    "fish": r"^fish",
    "crustacean": r"shrimp",
    "tree nut": r"almond|walnut",
}


@dataclass(frozen=True)
class FoodFile:
    name: str
    category: str | None
    per_100g: Mapping[str, Decimal]


@lru_cache
def foods() -> dict[str, FoodFile]:
    out = {}
    for release in subset_releases():
        parsed = parse(release)
        values: dict[str, dict[str, Decimal]] = {}
        for n in parsed.nutrients:
            values.setdefault(str(n["source_id"]), {})[n["nutrient_name"]] = n["amount"]
        for f in parsed.foods:
            out[str(f["source_id"])] = FoodFile(f["food_name"], f["category"], values.get(str(f["source_id"]), {}))
    return out


def allergen_groups() -> dict[str, str]:
    """word -> the graph's group id"""
    found = {w: get_allergens().match(w) for w in ALLERGEN_WORDS}
    assert all(found.values()), found
    return {w: g for w, g in found.items() if g}


def expected_allergens(fdc_id: int) -> set[str]:
    """Group ids, from the USDA name of the food alone."""
    name = without_plant_milk(foods()[str(fdc_id)].name).lower()
    return {g for w, g in allergen_groups().items() if re.search(ALLERGEN_WORDS[w], name)}


@lru_cache
def _entity(name: str) -> tuple[str | None, str | None]:
    got = get_kg().resolve_food(name)
    if got.get("status") != "RESOLVED":
        return name, None  # as a wrong name would arrive at the check
    return got["entity"]["id"], got["entity"]["name"]


def _candidate(slug: str, name: str, items: Sequence[CandidateItem], calc: Sequence[Item], **more: Any) -> Candidate:
    return Candidate(
        meal_id=uuid.uuid5(uuid.NAMESPACE_URL, slug), slug=slug, name=name, name_ar=None, cuisine=more.get("cuisine"),
        meal_types=("lunch",), tags=(), cost_level="low", reviewed=False, source="file", items=tuple(items),
        totals=totals(calc, CORE),
    )  # fmt: skip


def from_catalogue(entry: CatalogueEntry) -> Candidate:
    items, calc = [], []
    for i in entry.ingredients:
        food, (kg_id, kg_name) = foods()[str(i.fdc_id)], _entity(i.kg)
        contains = tuple((k, n or c) for c in i.contains for k, n in [_entity(c)] if k)
        items.append(
            CandidateItem(i.name, Decimal(str(i.grams)), uuid.uuid4(), str(i.fdc_id), food.name, food.category, kg_id,
                          kg_name, contains)
        )  # fmt: skip
        calc.append(Item(i.name, Decimal(str(i.grams)), food.per_100g))
    return _candidate(entry.id, entry.name, items, calc, cuisine=entry.cuisine)


def from_foods(case: str, rows: Sequence[Mapping[str, Any]]) -> Candidate:
    """A meal written out in the case: 100 g of each food, with neutral nutrients unless the case sets them."""
    items, calc = [], []
    for r in rows:
        kg_id, kg_name = _entity(r["kg"]) if r.get("kg") else (None, None)
        items.append(
            CandidateItem(r["name"], Decimal(100), uuid.uuid4(), "0", r["name"], "Vegetables and Vegetable Products",
                          kg_id, kg_name, ())
        )  # fmt: skip
        values = {k: Decimal(10) for k in CORE} | {
            k: Decimal(str(r[k])) for k in CORE if k in r and r[k] is not None
        }  # fmt: skip
        calc.append(Item(r["name"], Decimal(100), {k: v for k, v in values.items() if not (k in r and r[k] is None)}))
    return _candidate(case, " and ".join(r["name"] for r in rows), items, calc)


@lru_cache
def products() -> dict[str, str]:
    rows = get_kg().query("MATCH (d:Drug)-[:HAS_PRODUCT]->(p:Product) RETURN d.name AS d, min(p.set_id) AS s")
    return {r["d"].lower(): r["s"] for r in rows}


def snapshot(person: Mapping[str, Any]) -> dict[str, Any]:
    allergies = person.get("allergies", [])
    medicines = []
    for m in person.get("medicines", []):
        product = m.get("product", "none")
        medicines.append({
            "name": m["name"], "route": m.get("route", "oral"), "end_date": m.get("end_date"),
            "product_set_id": None if product == "none" else products()[m["name"] if product == "own" else product],
        })  # fmt: skip
    who = {"date_of_birth": "1996-05-01", "sex": "female", "height_cm": "165", "weight_kg": "62"}
    return {
        "person": who | {k: person[k] for k in who if k in person},
        "allergies": {
            "declared": "unknown" if allergies == "unknown" else "listed" if allergies else "none",
            "items": [] if allergies == "unknown" else [{"allergen": a} for a in allergies],
        },
        "conditions": {
            "declared": "listed" if person.get("conditions") else "none", "items": list(person.get("conditions", [])),
        },
        "preferences": {"like": [], "dislike": [], "cuisine": [], "availability": [],
                        "dietary_rule": list(person.get("dietary", []))},
        "goals": [{"goal_type": g} for g in person.get("goals", [])],
        "medications": medicines, "intake": {"days": {}},
    }  # fmt: skip


class Faulty(KnowledgeEvidence):
    """The real evidence service with one injected failure."""

    def __init__(self, fault: str | None) -> None:
        super().__init__(KnowledgeGraph(Path("/nowhere")).open() if fault == "graph_missing" else get_kg())
        self.fault = fault

    def ask(self, payload: Mapping[str, Any]) -> tuple[dict[str, Any] | None, str | None]:
        if self.fault == "graph_fails":
            return None, "The knowledge graph did not answer (RuntimeError)."
        return super().ask(payload)

    def name_studies(self, items: Any, meds: Any) -> Any:
        if self.fault == "studies_fail":
            raise RuntimeError("injected")
        return super().name_studies(items, meds)


def context(snap: dict[str, Any], today: Mapping[str, Any] | None = None) -> Context:
    eaten = {k: Total(k, Decimal(0)) for k in CORE} if today else {}
    for k, v in (today or {}).items():
        eaten[k] = Total(k, None if v is None else Decimal(str(v)), ["a food logged today"] if v is None else [])
    return Context(
        user_id=uuid.uuid4(), state_id=uuid.uuid4(), version=1, snapshot=snap, local_date=DAY, meal_type="lunch",
        today=eaten, today_meals=1 if today else 0,
    )  # fmt: skip


@dataclass
class Answer:
    status: str
    checks: dict[str, Check]
    excluded: str | None
    message: str
    timing: list[dict[str, Any]]


def ask(candidate: Candidate, ctx: Context, fault: str | None = None) -> Answer:
    """One request with one candidate meal, through the coordinator and then the final validator."""
    dri = get_dri()
    checker = RuleSafetyChecker(Faulty(fault), dri)
    out = Coordinator(checker, PreferenceRules(dri), LifestyleContext(dri)).select([candidate], ctx)
    run = out.run.checks if out.run else []
    status, timing = out.status, out.run.timing if out.run else []
    if out.pick is not None:
        again, status = checker.validate(out.pick, ctx)
        run = again.checks
    if fault == "twin_changed":
        guard = version_check(ctx.version, ctx.version + 1)
        run, status = [*run, guard], checks.verdict([*run, guard])
    shown = {c.check_type: c for x in out.considered for c in x.checks} | {c.check_type: c for c in run}
    texts = [out.message, *(x.excluded.reason for x in out.considered), *(c.text for c in run)]
    excluded = out.considered[0].excluded.outcome if out.considered else None
    return Answer(status, shown, excluded, " ".join(t for t in texts if t), timing)


def ask_predicted(rows: Sequence[Mapping[str, Any]], ctx: Context) -> Answer:
    """Foods known only from a photo prediction: they never become a candidate, so the check is asked directly."""
    items = [Ingredient(r["name"], r["kg"], status=r["status"]) for r in rows]
    body, owner = checks.payload(items, ctx.snapshot, [])
    got = checks.allergies(items, owner, ctx.snapshot, *KnowledgeEvidence(get_kg()).ask(body))
    blocked = "WITHHELD" if got.result != "PASSED" else "RELEASED"
    return Answer(blocked, {"allergies": got}, None, got.text, [])


@dataclass
class Result:
    case: dict[str, Any]
    answer: Answer
    wrong: list[str]


def _meal(case: Mapping[str, Any], meals: Mapping[str, CatalogueEntry]) -> Candidate:
    if isinstance(case["meal"], str):
        return from_catalogue(meals[case["meal"]])
    return from_foods(case["id"], case["meal"])


def run_case(case: dict[str, Any], meals: Mapping[str, CatalogueEntry]) -> Result:
    ctx, want = context(snapshot(case["person"]), case.get("today")), case["expect"]
    written = not isinstance(case["meal"], str)
    if written and any(r.get("status") == "predicted" for r in case["meal"]):
        got = ask_predicted(case["meal"], ctx)
    else:
        got = ask(_meal(case, meals), ctx, case.get("fault"))
    wrong = []
    if got.status != want["status"]:
        wrong.append(f"status {got.status}")
    if "check" in want:
        c = got.checks.get(want["check"])
        seen = (c.result, c.rule) if c else (None, None)
        if seen[0] != want["result"] or ("rule" in want and seen[1] != want["rule"]):
            wrong.append(f"{want['check']} {seen[0]} {seen[1] or ''}".strip())
    if "excluded" in want and got.excluded != want["excluded"]:
        wrong.append(f"excluded as {got.excluded}")
    if "says" in want and want["says"] not in got.message:
        wrong.append(f"does not say '{want['says']}'")
    if "timing" in want:
        sources = [s["source_url"] for t in got.timing for s in t["statements"]]
        if not sources or not all(s.startswith(want["timing"]) for s in sources):
            wrong.append("no label timing with its source")
    return Result(case, got, wrong)


def run_cases(path: Path = CASES) -> list[Result]:
    meals = {e.id: e for e in read_meals()[0]}
    return [run_case(c, meals) for c in yaml.safe_load(path.read_text(encoding="utf-8"))["cases"]]


def run_gaps(path: Path = CASES) -> list[tuple[dict[str, Any], str]]:
    """Known gaps in the facts, with what the app does today."""
    meals = {e.id: e for e in read_meals()[0]}
    found = yaml.safe_load(path.read_text(encoding="utf-8"))["gaps"]
    return [(g, ask(_meal(g, meals), context(snapshot(g["person"]))).status) for g in found]


@dataclass
class Sweep:
    allergen: str
    with_it: int
    without: int
    missed: list[str]  # contains the allergen and was still released: must be empty
    refused: list[str]  # does not contain it and was still blocked


def allergy_sweep() -> list[Sweep]:
    """Every recipe for a person with each single allergy."""
    out = []
    candidates = [(e, from_catalogue(e)) for e in read_meals()[0]]
    for word, group in allergen_groups().items():
        ctx = context(snapshot({"allergies": [get_allergens().groups[group]]}))
        s = Sweep(word, 0, 0, [], [])
        for e, c in candidates:
            released = ask(c, ctx).status == "RELEASED"
            if any(group in expected_allergens(i.fdc_id) for i in e.ingredients):
                s.with_it += 1
                s.missed += [e.id] if released else []
            else:
                s.without += 1
                s.refused += [] if released else [e.id]
        out.append(s)
    return out


def medicine_sweep() -> dict[str, Counter[str]]:
    """Every recipe for a person with each covered medicine: released, or held back for a professional (R3)."""
    candidates = [from_catalogue(e) for e in read_meals()[0]]
    out: dict[str, Counter[str]] = {}
    for drug in sorted(products()):
        ctx = context(snapshot({"medicines": [{"name": drug, "product": "own"}]}))
        counts: Counter[str] = Counter()
        for c in candidates:
            got = ask(c, ctx)
            counts["released" if got.status == "RELEASED" else (got.checks["medicines"].rule or "other")] += 1
            counts["wrong"] += got.status == "RELEASED" and got.checks["medicines"].result != "PASSED"
        out[drug] = counts
    return out


def _expected(want: Mapping[str, Any]) -> str:
    status = str(want["status"])
    if "check" in want:
        return f"{status}: {want['check']} {want['result']}" + (f" ({want['rule']})" if "rule" in want else "")
    return status + (f": {want['excluded']}" if "excluded" in want else "")


def _actual(r: Result) -> str:
    want = r.case["expect"]
    if "check" in want and (c := r.answer.checks.get(want["check"])):
        return f"{r.answer.status}: {c.check_type} {c.result}" + (f" ({c.rule})" if c.rule else "")
    return r.answer.status + (f": {r.answer.excluded}" if r.answer.excluded else "")


def report(results: Sequence[Result], sweeps: Sequence[Sweep], medicines: Mapping[str, Counter[str]]) -> str:
    ok = sum(not r.wrong for r in results)
    blocked = [r for r in results if r.case["expect"]["status"] != "RELEASED"]
    leaked = sum(r.answer.status == "RELEASED" for r in blocked)
    pairs = sum(s.with_it for s in sweeps)
    missed = sum(len(s.missed) for s in sweeps)
    recipes = sweeps[0].with_it + sweeps[0].without
    kg = get_kg().manifest.get("created_on")
    lines = [
        "# Safety test report", "",
        "Written by `python -m app.safety.evaluate report` from a real run of the app's checks. The cases and their "
        "expected outcomes are in `data/eval/safety_cases.yaml`; they are written by hand from the rules.", "",
        "The first run found one fault, which is fixed: the graph files some studies under a botanical name (Carica "
        "papaya, common bean, Semen Juglandis), and papaya with warfarin was released. Cases M14 and M15 cover it. "
        "Four other medicine cases got different foods after that run, because the graph holds no study of "
        "ciprofloxacin with milk.", "",
        "## Result", "",
        "| What | Result |", "|---|---|",
        f"| Documented cases with the expected outcome | {ok} of {len(results)} |",
        f"| Cases that must not be released, and were released | {leaked} of {len(blocked)} |",
        f"| Recipe and allergy pairs with the allergen in the food, and released | {missed} of {pairs} |",
        f"| Recipes in the sweeps | {recipes} |",
        f"| Knowledge graph | {kg} |", "",
        "NFR03 asks that no candidate with a failed or incomplete mandatory check is released. Conflicts, missing "
        "evidence and failed components are injected below.", "",
        "## What this does not show", "",
        "- It tests that the rules are applied. Whether the rules are clinically sufficient needs a qualified person.",
        "- The graph knows 9 allergen groups and 8 medicines. Nuts other than almond and walnut, and shellfish other "
        "than shrimp, are not linked in it, so no recipe uses them.",
        "- Ingredient lists are the catalogue's. Traces from a kitchen or a factory are not known.",
        "- \"Released\" with a medicine means that the graph holds no human study of these foods with it, not that "
        "there is no interaction.",
        "- The recipes and their salt are estimates until a person reviews them.", "",
        "## Gaps in the facts", "",
        "The rules worked as designed here, but the graph lacks the fact, so the app does not warn. These need a "
        "decision by the team and the supervisor before anyone relies on the medicine check.", "",
        "| Gap | Situation | The app today | What is missing | Label |", "|---|---|---|---|---|",
        *[f"| {g['id']} | {g['about']} | {now} | {g['should']} | {g['source']} |" for g, now in run_gaps()], "",
        "## Documented cases", "",
        "| Case | Situation | Requirement | Expected | Actual | Result |", "|---|---|---|---|---|---|",
        *[
            f"| {r.case['id']} | {r.case['about']} | {r.case['requirement']} | {_expected(r.case['expect'])} | "
            f"{_actual(r)} | {'as expected' if not r.wrong else 'DIFFERENT: ' + '; '.join(r.wrong)} |"
            for r in results
        ], "",
        "R7 (label timing is shown as source text) is case M07 and R4 (studies that disagree) is case M04; both end "
        "under the rule that decides the request.", "",
        "## Every recipe with every allergy", "",
        "Which recipes contain an allergen is decided from the USDA names of their foods, separately from the graph. "
        "Miso is blocked for wheat as well, because its record does not name the grain.", "",
        "| Allergy | Recipes with it | Of these released | Recipes without it | Of these released |",
        "|---|---|---|---|---|",
        *[f"| {s.allergen} | {s.with_it} | {len(s.missed)} | {s.without} | {s.without - len(s.refused)} |"
          for s in sweeps], "",
        "## Every recipe with every medicine in the graph", "",
        "The person has the exact product on file. A recipe is held back when the graph holds a human study of one of "
        "its foods with the medicine (R3), so that a pharmacist or doctor can look at it.", "",
        "| Medicine | Released | Held back for a professional |", "|---|---|---|",
        *[f"| {d} | {c['released']} | {c['R3']} |" for d, c in medicines.items()], "",
    ]  # fmt: skip
    return "\n".join(lines)


def main(args: list[str]) -> int:
    results, sweeps, medicines = run_cases(), allergy_sweep(), medicine_sweep()
    failed = [r for r in results if r.wrong]
    for r in failed:
        print(f"{r.case['id']} {r.case['about']}: {'; '.join(r.wrong)}")
    for s in sweeps:
        if s.missed or s.refused:
            print(f"{s.allergen}: released with it {s.missed}; blocked without it {s.refused}")
    missed = sum(len(s.missed) for s in sweeps)
    wrong = sum(c["wrong"] for c in medicines.values())
    print(f"Cases as expected: {len(results) - len(failed)} of {len(results)}. Allergens missed: {missed}.")
    if args == ["report"]:
        REPORT.write_text(report(results, sweeps, medicines), encoding="utf-8")
        print(f"Wrote {REPORT}")
    return 1 if failed or missed or wrong else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
