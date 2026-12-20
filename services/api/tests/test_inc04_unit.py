"""INC-04 safety suite: the port against the legacy code's own decisions, every rule, every status, the DRI check,
dietary rules, ranking and the coordinator. Uses the real knowledge graph; no database.

tests/data/legacy_safety_golden.json was written by running the ORIGINAL legacy safety.py on KG v5 (190 cases).
"""

import json
import re
import uuid
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from app.kg.bridge import KnowledgeGraph, get_kg
from app.nutrition.calculator import Item, Total, totals
from app.nutrition.nutrients import CORE
from app.recommend import dietary, explain
from app.recommend.coordinator import Coordinator
from app.recommend.interfaces import Candidate, CandidateItem, Context
from app.recommend.roles import LifestyleContext, PreferenceRules, RuleSafetyChecker, budget_level
from app.safety import checks
from app.safety.checks import Check, Ingredient, try_next, verdict
from app.safety.dri import age_on, get_dri
from app.safety.evidence import KnowledgeEvidence
from app.safety.signature import changed_parts, mentions, version_check

DAY = date(2026, 12, 19)
GOLDEN = json.loads((Path(__file__).parent / "data" / "legacy_safety_golden.json").read_text())
SAFE_WORD = re.compile(r"\b(un)?safe\b", re.I)


@pytest.fixture(scope="module")
def evidence() -> KnowledgeEvidence:
    kg = get_kg()
    assert kg.ok, kg.error
    return KnowledgeEvidence(kg)


def set_id(drug: str) -> str:
    rows = get_kg().query("MATCH (d:Drug)-[:HAS_PRODUCT]->(p:Product) RETURN d.name AS d,p.set_id AS s ORDER BY s")
    return str(next(r["s"] for r in rows if r["d"].lower() == drug))


def twin(
    allergies: list[str] | None = None, meds: list[dict[str, Any]] | None = None, conditions: list[str] | None = None,
    goals: list[str] | None = None, prefs: dict[str, list[str]] | None = None, budget: str | None = None,
    **person: Any,
) -> dict[str, Any]:  # fmt: skip
    """A twin snapshot. allergies=None means blank (unknown); [] means an explicit "none"."""
    return {
        "person": {"date_of_birth": "1996-05-01", "sex": "female", "height_cm": "165", "weight_kg": "62"} | person,
        "context": {"budget": budget, "location": None},
        "allergies": {
            "declared": "unknown" if allergies is None else "listed" if allergies else "none",
            "items": [{"allergen": a} for a in allergies or []],
        },
        "conditions": {"declared": "listed" if conditions else "none", "items": conditions or []},
        "preferences": {"like": [], "dislike": [], "dietary_rule": [], "cuisine": [], "availability": []}
        | (prefs or {}),
        "goals": [{"goal_type": g} for g in goals or []],
        "medications": meds or [],
        "intake": {"days": {}},
    }


def med(name: str, route: str = "oral", product: str | None = None, **more: Any) -> dict[str, Any]:
    return {"name": name, "route": route, "product_set_id": product} | more


PER_100G = {k: Decimal(v) for k, v in {
    "energy_kcal": "150", "protein": "8", "carbohydrate": "18", "fat": "5", "saturated_fat": "1", "sugars": "2",
    "fibre": "3", "sodium": "200", "potassium": "200"}.items()}  # fmt: skip


def meal(
    name: str, foods: list[tuple[str, str, tuple[str, ...]]], category: str = "Vegetables and Vegetable Products",
    per: dict[str, Decimal] | None = None, **more: Any,
) -> Candidate:  # fmt: skip
    """foods: (shown name, exact graph name, contains)"""
    items = tuple(
        CandidateItem(n, Decimal(100), uuid.uuid4(), "1", n, category, kg, kg, tuple((c, c) for c in contains))
        for n, kg, contains in foods
    )
    defaults: dict[str, Any] = {
        "name_ar": None, "cuisine": "Egyptian", "meal_types": ("lunch",), "tags": (), "cost_level": "low",
        "reviewed": False, "source": "test",
    }  # fmt: skip
    calc = [Item(i.name, i.grams, PER_100G if per is None else per) for i in items]
    return Candidate(
        meal_id=uuid.uuid5(uuid.NAMESPACE_DNS, name), slug=name, name=name, items=items, totals=totals(calc, CORE),
        **(defaults | more),
    )  # fmt: skip


def context(snapshot: dict[str, Any], today: dict[str, Total] | None = None, **more: Any) -> Context:
    return Context(
        user_id=uuid.uuid4(), state_id=uuid.uuid4(), version=4, snapshot=snapshot, local_date=DAY, meal_type="lunch",
        today=today or {}, today_meals=1 if today else 0, **more,
    )  # fmt: skip


def eaten(**amounts: float | None) -> dict[str, Total]:
    out = {k: Total(k, Decimal(0)) for k in CORE}
    for k, v in amounts.items():
        out[k] = Total(k, None if v is None else Decimal(str(v)), ["Koshari"] if v is None else [])
    return out


LENTILS = meal("a-lentils", [("Lentils", "lentil", ())])
RICE = meal("b-rice", [("White rice", "white rice", ())])
PEANUT = meal("c-peanut", [("Peanut dressing", "peanut butter", ("peanut",))])
GARLIC = meal("d-garlic", [("Garlic", "garlic", ())])


# ---- The port: identical decisions on the legacy cases ---------------------------------------------------------------


def _legacy_snapshot(t: dict[str, Any]) -> dict[str, Any]:
    declared = t["alState"]
    s = twin(
        None if declared == "unknown" else [a["raw"] for a in t.get("al", [])],
        [med(m["name"], m["route"], m.get("set_id")) for m in t.get("meds", [])],
        [t["cond"]] if t.get("cond") else [],
    )
    return s


@pytest.mark.parametrize("case", GOLDEN["cases"], ids=lambda c: f"{c['twin']}-{c['meal']}-{c['kg_down']}")
def test_the_port_decides_what_the_legacy_code_decided(case: dict[str, Any], evidence: KnowledgeEvidence) -> None:
    snapshot = _legacy_snapshot(GOLDEN["twins"][case["twin"]])
    items = []
    for food_id, _ in GOLDEN["meals"][case["meal"]]:
        food = GOLDEN["foods"].get(food_id)
        items.append(Ingredient(food["name"], food["kg"][0]) if food else Ingredient(food_id, None, has_fdc=False))
    meds = checks.active_medicines(snapshot, DAY)
    body, owner = checks.payload(items, snapshot, meds)
    source = KnowledgeEvidence(KnowledgeGraph(Path("/nowhere")).open()) if case["kg_down"] else evidence
    kg, error = source.ask(body)
    studies = source.name_studies(items, meds)[0] if kg else []
    got = [
        checks.foods_known(items, kg, error),
        checks.allergies(items, owner, snapshot, kg, error),
        checks.medicines(meds, kg, error, studies),
        checks.clinical_limits(snapshot, totals([Item("x", Decimal(100), PER_100G)]), {}, DAY, get_dri()),
    ]
    for mine, old in zip(got[:3], case["checks"][:3], strict=True):
        assert (mine.result, mine.ask) == (old["s"], old["ask"])
        # the port names the rule in every case the legacy code did
        assert old["rule"] is None or mine.rule == old["rule"]
    # check 4: a recorded condition is still UNRESOLVED; without one the legacy "not applicable" is now a real check
    assert got[3].result == {"UNRESOLVED": "UNRESOLVED", "NOT_APPLICABLE": "PASSED"}[case["checks"][3]["s"]]
    assert verdict(got) == case["verdict"]


# ---- Every rule ----------------------------------------------------------------------------------------------------


def run(c: Candidate, snapshot: dict[str, Any], evidence: KnowledgeEvidence, **kw: Any) -> dict[str, Check]:
    result = RuleSafetyChecker(evidence, get_dri()).check(c, context(snapshot, **kw))
    for check in result.checks:
        assert not SAFE_WORD.search(check.text), check.text
    return {c.check_type: c for c in result.checks}


def test_r1_a_recorded_allergy_blocks_the_meal_with_its_source(evidence: KnowledgeEvidence) -> None:
    c = run(PEANUT, twin(["Peanuts"]), evidence)["allergies"]
    assert (c.result, c.rule) == ("FAILED", "R1")
    assert c.evidence[0]["food"] == "Peanut dressing" and c.sources[0]["url"].startswith("http")


def _allergy_check(items: list[Ingredient], snapshot: dict[str, Any], evidence: KnowledgeEvidence) -> Check:
    body, owner = checks.payload(items, snapshot, [])
    return checks.allergies(items, owner, snapshot, *evidence.ask(body))


def test_r2_an_unknown_food_cannot_be_cleared(evidence: KnowledgeEvidence) -> None:
    c = _allergy_check([Ingredient("house sauce", None)], twin(["milk"]), evidence)
    assert (c.result, c.rule, c.ask) == ("UNRESOLVED", "R2", False)


def test_r3_r4_human_studies_need_a_professional_and_no_effect_is_picked(evidence: KnowledgeEvidence) -> None:
    c = run(GARLIC, twin([], [med("warfarin", product=set_id("warfarin"))]), evidence)["medicines"]
    assert (c.result, c.rule, c.scope) == ("UNRESOLVED", "R3", "meal")
    assert c.evidence and c.sources and "pharmacist or doctor" in c.text
    conflicting = _food_drug([("Harmful", 1), ("No effect", 1)])
    r4 = checks.medicines([med("x")], conflicting, None)
    assert r4.result == "UNRESOLVED" and "none is picked" in r4.text


def _food_drug(effects: list[tuple[str, int]], status: str = "HUMAN_STUDY_EVIDENCE_FOUND") -> dict[str, Any]:
    records = [{"source_effect": e, "pmid": str(i), "title": "t", "publication_url": None} for e, i in effects]
    pair = {
        "status": status, "records": records, "matched_records": len(records), "food": {"input": "food"},
        "drug": {"input": "x", "status": "RESOLVED"},
    }  # fmt: skip
    return {"meal_timing": [], "food_drug": {"checks": [pair]}}


def test_studies_filed_under_the_plain_name_are_found(evidence: KnowledgeEvidence) -> None:
    """The graph does not return the orange studies when asked by the orange's id; the app must still see them."""
    orange = meal("orange", [("Orange", "FOODON_03309832", ())])
    cipro = [med("ciprofloxacin", product=set_id("ciprofloxacin"))]
    body, _ = checks.payload([Ingredient("Orange", "FOODON_03309832")], twin([], cipro), cipro)
    kg, _error = evidence.ask(body)
    assert kg is not None and all(c["status"] != "HUMAN_STUDY_EVIDENCE_FOUND" for c in kg["food_drug"]["checks"])
    c = run(orange, twin([], cipro), evidence)["medicines"]
    assert (c.result, c.rule) == ("UNRESOLVED", "R3") and c.text.startswith("Orange")
    assert c.trace  # the extra queries are recorded too


def test_r5_nothing_found_passes_only_with_its_limitation(evidence: KnowledgeEvidence) -> None:
    c = run(RICE, twin([], [med("metformin", product=set_id("metformin"))]), evidence)["medicines"]
    assert (c.result, c.rule, c.limited) == ("PASSED", "R5", True)
    assert "not proof that there is no interaction" in c.text


@pytest.mark.parametrize(
    ("medicine", "rule"),
    [
        (lambda: med("metformin"), "R6"),
        (lambda: med("not a medicine"), "R8"),
        (lambda: med("metformin", product=set_id("warfarin")), "R11"),
    ],
)
def test_r6_r8_r11_ask_for_the_medicine(medicine: Any, rule: str, evidence: KnowledgeEvidence) -> None:
    c = run(RICE, twin([], [medicine()]), evidence)["medicines"]
    assert (c.result, c.rule, c.ask, c.fix, c.scope) == ("UNRESOLVED", rule, True, "medications", "person")


def test_r7_label_timing_is_shown_as_source_text(evidence: KnowledgeEvidence) -> None:
    snapshot = twin([], [med("metformin", product=set_id("metformin"))])
    timing = RuleSafetyChecker(evidence, get_dri()).check(RICE, context(snapshot)).timing
    statement = timing[0]["statements"][0]
    assert "meals" in statement["text"] and statement["source_url"].startswith("https://dailymed.nlm.nih.gov/")


def test_r9_a_predicted_ingredient_never_clears_an_allergy(evidence: KnowledgeEvidence) -> None:
    c = _allergy_check([Ingredient("peanut", "peanut", status="predicted")], twin(["peanut"]), evidence)
    assert (c.result, c.rule, c.ask) == ("UNRESOLVED", "R9", True)


def test_r10_an_allergy_outside_the_nine_groups_is_never_cleared(evidence: KnowledgeEvidence) -> None:
    c = run(RICE, twin(["kiwi"]), evidence)["allergies"]
    assert (c.result, c.rule, c.ask, c.scope) == ("UNRESOLVED", "R10", False, "person")


def test_r12_eye_drops_are_out_of_scope(evidence: KnowledgeEvidence) -> None:
    c = run(RICE, twin([], [med("ciprofloxacin", "ophthalmic")]), evidence)["medicines"]
    assert (c.result, c.rule) == ("NOT_APPLICABLE", "R12")


def test_blank_allergies_are_unknown_and_ended_medicines_do_not_count(evidence: KnowledgeEvidence) -> None:
    got = run(RICE, twin(None, [med("metformin", end_date="2026-12-01")]), evidence)
    assert (got["allergies"].result, got["allergies"].ask) == ("UNRESOLVED", True)
    assert got["medicines"].result == "NOT_APPLICABLE"
    assert run(RICE, twin([], [med("metformin", end_date="2026-12-19")]), evidence)["medicines"].rule == "R6"


def test_more_medicines_than_the_graph_accepts_is_unresolved(evidence: KnowledgeEvidence) -> None:
    got = run(RICE, twin([], [med(f"m{i}") for i in range(11)]), evidence)["medicines"]
    assert (got.result, got.scope) == ("UNRESOLVED", "person")


def test_a_graph_that_fails_is_an_error_never_a_pass(evidence: KnowledgeEvidence, monkeypatch: Any) -> None:
    def broken(*_: Any) -> None:
        raise RuntimeError("boom")

    monkeypatch.setattr(evidence.kg, "check_meal", broken)
    got = run(RICE, twin(["milk"], [med("metformin")]), evidence)
    assert {got[k].result for k in ("foods_known", "allergies", "medicines")} == {"ERROR"}


# ---- Check 4: Dietary Reference Intakes ----------------------------------------------------------------------------


def limits(snapshot: dict[str, Any], today: dict[str, Total] | None = None, per: Any = None) -> Check:
    return checks.clinical_limits(snapshot, meal("m", [("x", "x", ())], per=per).totals, today, DAY, get_dri())


def test_every_reference_value_names_its_source() -> None:
    dri = get_dri()
    assert len(dri.values) == 27 and len(dri.equations) == 8
    for row in [*dri.values, *dri.equations]:
        assert row.report.startswith("Dietary Reference Intakes") and row.table and row.url.startswith("https://")


def test_sodium_counts_what_was_logged_today() -> None:
    assert limits(twin([]), eaten(sodium=2100)).result == "PASSED"  # 2,100 + 200 = 2,300, the level itself
    over = limits(twin([]), eaten(sodium=2101))
    assert over.result == "FAILED" and over.numbers["sodium"]["total"] == 2301
    alone = limits(twin([]))
    assert alone.result == "PASSED" and "salt in this recipe is an estimate" in alone.notes[0]


def test_unknown_sodium_is_not_zero() -> None:
    no_sodium = {k: v for k, v in PER_100G.items() if k != "sodium"}
    m = limits(twin([]), per=no_sodium)
    assert (m.result, m.scope) == ("UNRESOLVED", "meal")
    d = limits(twin([]), eaten(sodium=None))
    assert (d.result, d.scope) == ("UNRESOLVED", "person")


def test_energy_blocks_only_above_the_highest_need_and_only_for_weight_goals() -> None:
    need = 511.83 - 7.01 * 30 + 9.07 * 165 + 12.56 * 62  # very active woman, 30 y
    today = eaten(energy_kcal=need - 100)
    assert limits(twin([]), today).result == "PASSED"
    c = limits(twin([], goals=["weight_loss"]), today)
    assert c.result == "FAILED" and c.numbers["energy_kcal"]["limit"] == round(need, 1)
    assert limits(twin([], goals=["weight_gain"]), today).result == "PASSED"
    assert limits(twin([], goals=["weight_loss"]), eaten(energy_kcal=need - 200)).result == "PASSED"


def test_missing_person_data_is_asked_for_and_unsourced_cases_are_refused() -> None:
    no_birth = limits(twin([], date_of_birth=None))
    assert (no_birth.result, no_birth.ask, no_birth.fix) == ("UNRESOLVED", True, "about")
    assert limits(twin([], goals=["weight_loss"], weight_kg=None)).fix == "about"
    child = limits(twin([], date_of_birth="2016-01-01"))
    assert (child.result, child.ask) == ("UNRESOLVED", False)
    teen = limits(twin([], goals=["weight_loss"], date_of_birth="2010-01-01"))
    assert teen.result == "PASSED" and "not compared" in " ".join(teen.notes)
    assert limits(twin([], conditions=["hypertension"])).result == "UNRESOLVED"


def test_ages_and_reference_rows() -> None:
    assert age_on("1996-12-20", DAY) == 29 and age_on("1996-12-19", DAY) == 30 and age_on(None, DAY) is None
    dri = get_dri()
    assert dri.find("fibre", "AI", 30, None) is None  # the sexes differ, so nothing is assumed
    both = dri.find("sodium", "CDRR", 30, None)
    assert both is not None and both.upper == 2300
    fibre = dri.find("fibre", "AI", 60, "male")
    assert fibre is not None and fibre.lower == 30


def test_macronutrient_shares_are_information_only() -> None:
    refs = {r["nutrient"] + r["kind"]: r for r in checks.references(RICE.totals, twin([]), DAY, get_dri())}
    whole = 8 * 4 + 18 * 4 + 5 * 9
    assert refs["fatAMDR"]["value"] == round(100 * 45 / whole) and refs["fatAMDR"]["status"] == "within"
    assert refs["fibreAI"]["status"] == "part_of_day"


# ---- Verdict and version guard -------------------------------------------------------------------------------------


def C(result: Any, ask: bool = False, scope: Any = "meal") -> Check:
    return Check("allergies", result, "", ask=ask, scope=scope)


@pytest.mark.parametrize(
    ("given", "expected", "another"),
    [
        ([C("PASSED"), C("NOT_APPLICABLE")], "RELEASED", False),
        ([C("FAILED"), C("ERROR")], "WITHHELD", False),
        ([C("FAILED"), C("UNRESOLVED", True, "person")], "WITHHELD", True),
        ([C("ERROR"), C("UNRESOLVED", True)], "INCOMPLETE", False),
        ([C("UNRESOLVED", True, "person")], "NEEDS_INFORMATION", False),
        ([C("UNRESOLVED", True, "person"), C("UNRESOLVED")], "WITHHELD", True),
        ([C("UNRESOLVED", False, "person")], "WITHHELD", False),
    ],
)
def test_verdict(given: list[Check], expected: str, another: bool) -> None:
    assert verdict(given) == expected
    assert try_next(given) is another


def test_nothing_is_released_unless_every_check_passed_or_does_not_apply() -> None:
    from itertools import product

    results = ("PASSED", "FAILED", "UNRESOLVED", "NOT_APPLICABLE", "ERROR")
    for combo in product(results, (True, False), results, results):
        given = [C(combo[0], combo[1]), C(combo[2]), C(combo[3])]
        ok = all(c.result in ("PASSED", "NOT_APPLICABLE") for c in given)
        assert (verdict(given) == "RELEASED") is ok


def test_version_guard_and_signature() -> None:
    assert version_check(3, 3).result == "PASSED"
    changed = version_check(3, 4)
    assert changed.result == "UNRESOLVED" and changed.numbers["changed"]
    assert changed_parts(twin([]), twin(["milk"])) == ["your allergies"]
    assert changed_parts(twin(None), twin([])) == ["your allergies"]  # blank is not "none"
    assert changed_parts(twin([]), twin([], prefs={"dietary_rule": ["vegan"]})) == ["your dietary rules"]
    assert changed_parts(twin([]), twin([], prefs={"like": ["rice"]}, weight_kg="61")) == []


# ---- Words, dietary rules, ranking ---------------------------------------------------------------------------------


def test_words_match_whole_foods_only() -> None:
    assert mentions("egg", ["Eggs, cooked"]) and mentions("tomatoes", ["Tomato sauce"]) and mentions("بيض", ["بيض"])
    assert not mentions("egg", ["Eggplant, cooked"]) and not mentions("", ["x"]) and not mentions("ham", ["Hamburger"])


def test_dietary_rules() -> None:
    beef = meal("beef", [("Ground beef", "beef", ())], "Beef Products")
    fish = meal("fish", [("Tilapia", "tilapia", ("fish",))], "Finfish and Shellfish Products")
    egg = meal("egg", [("Boiled egg", "egg", ())], "Dairy and Egg Products")
    soup = meal("soup", [("Soup", "soup", ())], "Soups, Sauces, and Gravies")
    every = [beef, fish, egg, RICE, soup]

    def left(rule: str) -> list[str]:
        parsed = dietary.parse(rule, every)
        assert parsed is not None, rule
        return [c.name for c in every if dietary.violation(c, {rule: parsed}) is None]

    assert left("Vegetarian") == ["egg", "b-rice"]
    assert left("I am vegan") == ["b-rice"]
    assert left("pescatarian") == ["fish", "egg", "b-rice"]
    assert left("Halal only") == ["beef", "fish", "egg", "b-rice"]  # a mixed dish cannot be verified
    assert left("no beef") == ["fish", "egg", "b-rice"]
    assert left("no tilapia") == ["beef", "egg", "b-rice"]
    for unknown in ("no gluten", "keto", "kosher", "no unicorn", "low salt"):
        assert dietary.parse(unknown, every) is None


def test_ranking_is_deterministic_and_explained() -> None:
    rules = PreferenceRules(get_dri())
    plain = rules.rank([LENTILS, RICE], context(twin([])))
    assert [r.candidate.slug for r in plain] == ["a-lentils", "b-rice"]
    ctx = context(twin([], prefs={"like": ["rice"], "cuisine": ["egyptian"]}, budget="low budget"))
    ranked = rules.rank([LENTILS, RICE], ctx)
    assert ranked[0].candidate is RICE and all(x.basis for x in ranked[0].reasons)
    assert {x.basis for x in ranked[0].reasons} >= {"twin:preferences.like", "twin:preferences.cuisine"}
    again = rules.rank([LENTILS, RICE], context(twin([]), recent=frozenset({LENTILS.meal_id})))
    assert again[0].candidate is RICE
    assert budget_level("around 100 EGP a day") is None and budget_level("tight") == "low"


# ---- Coordinator ---------------------------------------------------------------------------------------------------


def choose(snapshot: dict[str, Any], evidence: KnowledgeEvidence, meals: list[Candidate], **kw: Any) -> Any:
    dri = get_dri()
    c = Coordinator(RuleSafetyChecker(evidence, dri), PreferenceRules(dri), LifestyleContext(get_dri()))
    out = c.select(meals, context(snapshot, **kw))
    assert not SAFE_WORD.search(out.message)
    return out


def test_the_first_meal_that_passes_is_chosen_and_blocked_ones_are_listed(evidence: KnowledgeEvidence) -> None:
    out = choose(twin(["peanut"], prefs={"like": ["peanut"]}), evidence, [PEANUT, RICE])
    assert out.status == "RELEASED" and out.pick is RICE
    assert [(x.excluded.outcome, x.checks[0].rule) for x in out.considered] == [("BLOCKED", "R1")]


def test_a_meal_that_cannot_be_cleared_is_skipped_for_the_next(evidence: KnowledgeEvidence) -> None:
    snapshot = twin([], [med("warfarin", product=set_id("warfarin"))], prefs={"like": ["garlic"]})
    out = choose(snapshot, evidence, [GARLIC, RICE])
    assert out.pick is RICE and out.considered[0].excluded.outcome == "NOT_CLEARED"
    alone = choose(snapshot, evidence, [GARLIC])
    assert alone.status == "WITHHELD" and alone.pick is None and "passed every check" in alone.message


def test_a_gap_in_the_person_s_record_stops_the_search(evidence: KnowledgeEvidence) -> None:
    out = choose(twin([], [med("metformin")]), evidence, [LENTILS, RICE])
    assert (out.status, out.fix, out.considered) == ("NEEDS_INFORMATION", "medications", [])
    assert choose(twin([], conditions=["kidney disease"]), evidence, [RICE]).status == "WITHHELD"


def test_endings_without_a_meal(evidence: KnowledgeEvidence) -> None:
    assert "never relaxed" in choose(twin(["peanut"]), evidence, [PEANUT]).message
    assert (
        choose(twin([], prefs={"dislike": ["rice"]}), evidence, [RICE]).considered[0].excluded.outcome == "RANKED_OUT"
    )
    rule = choose(twin([], prefs={"dietary_rule": ["keto"]}), evidence, [RICE])
    assert (rule.status, rule.fix) == ("NEEDS_INFORMATION", "preferences")
    seen = choose(twin([]), evidence, [RICE], offered=frozenset({RICE.meal_id}))
    assert seen.status == "WITHHELD" and "no other meal" in seen.message
    full = choose(twin([]), evidence, [RICE], today=eaten(sodium=2400))
    assert full.status == "WITHHELD" and "already logged 2,400 mg" in full.message
    rejected = choose(twin([]), evidence, [RICE], rejected=frozenset({RICE.meal_id}))
    assert rejected.status == "WITHHELD" and rejected.considered[0].excluded.outcome == "REJECTED"


def test_the_graph_switched_off_ends_incomplete() -> None:
    off = KnowledgeEvidence(KnowledgeGraph(Path("/nowhere")).open())
    for allergies in ([], ["peanut"]):
        out = choose(twin(allergies), off, [RICE])
        assert out.status == "INCOMPLETE" and out.pick is None


def test_every_explanation_sentence_has_a_basis(evidence: KnowledgeEvidence) -> None:
    snapshot = twin(
        ["milk"], [med("metformin", product=set_id("metformin"))], prefs={"like": ["rice"]}, budget="90 EGP"
    )
    ctx = context(snapshot)
    out = choose(snapshot, evidence, [RICE])
    sentences = explain.reasons(out.run, out.reasons) + explain.limitations(
        RICE, out.run, ctx, LifestyleContext(get_dri()).context(ctx)
    )
    assert len(sentences) >= 6
    for s in sentences:
        assert re.match(r"(twin|check|calculation|catalogue|source):", s.basis), s
        assert not SAFE_WORD.search(s.text)


def test_no_language_model_is_reachable_from_the_safety_code() -> None:
    root = Path(checks.__file__).parents[1]
    for file in [*(root / "safety").glob("*.py"), *(root / "recommend").glob("*.py")]:
        text = file.read_text()
        assert not re.search(r"app\.analyzer|groq|ollama|openai|httpx|llm_", text, re.I), file.name


def test_no_rule_text_shown_to_the_user_uses_the_forbidden_word() -> None:
    from rules import RULES  # type: ignore[import-not-found]

    from app.recommend.router import _rule_text

    assert list(RULES) == [f"R{i}" for i in range(1, 13)]
    for rule in RULES:
        text = _rule_text(rule)
        assert text and not SAFE_WORD.search(text)
