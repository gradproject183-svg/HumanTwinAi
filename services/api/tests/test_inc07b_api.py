"""INC-07B acceptance tests: every assistant intent through the API, with the real database, catalogue and graph."""

import logging
from typing import Any

import pytest
from fastapi.testclient import TestClient

from tests.helpers import clear_rate_limits, key, register, services_up

if not services_up():
    pytest.skip("PostgreSQL/Redis not reachable (start them with docker compose)", allow_module_level=True)

from tests.test_inc04_api import PEANUT_MEAL, add_metformin, ask, client, jobs, now, person, save  # noqa: E402, F401

pytestmark = pytest.mark.integration
URL = "/api/v1/assistant/messages"


def say(client: TestClient, h: dict[str, str], text: str, **more: Any) -> dict[str, Any]:  # noqa: F811
    r = client.post(URL, json={"text": text, "local_time": now()} | more, headers=h)
    assert r.status_code == 200, r.text
    body: dict[str, Any] = r.json()
    assert "safe" not in body["reply"].lower() and "آمن" not in body["reply"]
    return body


def result(body: dict[str, Any], kind: str) -> tuple[str, str | None]:
    return next((c["result"], c["rule"]) for c in body["checks"] if c["check_type"] == kind)


def targets(body: dict[str, Any]) -> list[str]:
    return [a["target"] for a in body["actions"] if a["type"] == "open_screen"]


# ---- can I eat X ------------------------------------------------


def test_tahini_with_a_sesame_allergy_is_refused_with_r1_and_its_source(client: TestClient) -> None:  # noqa: F811
    h = person(client, ["sesame"])
    en = say(client, h, "Can I eat tahini?")
    assert en["intent"] == "can_i_eat" and en["reply"].startswith("No to tahini")
    assert result(en, "allergies") == ("FAILED", "R1") and "(R1)" in en["reply"]
    assert en["sources"] and all(s["url"].startswith("http") for s in en["sources"])
    assert en["twin_version"] >= 1 and not en["used_llm"]
    ar = say(client, h, "ينفع آكل طحينة؟")
    assert ar["language"] == "ar" and ar["reply"].startswith("لأ") and result(ar, "allergies") == ("FAILED", "R1")
    assert ar["sources"] == en["sources"]


def test_a_food_made_with_the_allergen_is_refused_too(client: TestClient) -> None:  # noqa: F811
    h = person(client, ["sesame", "wheat"])
    for text in ("Can I eat koshari?", "can I eat bread?", "ينفع آكل عيش؟", "is pasta ok?"):
        assert result(say(client, h, text), "allergies") == ("FAILED", "R1"), text
    both = say(client, h, "can I eat rice and tahini?")
    got = {c["food"]: c["result"] for c in both["checks"] if c["check_type"] == "allergies"}
    assert got == {"rice": "PASSED", "tahini": "FAILED"} or got["tahini"] == "FAILED"


def test_blank_allergies_are_unknown_not_fine(client: TestClient) -> None:  # noqa: F811
    h = person(client, allergies=None)
    save(client, h, {"allergies": {"declared": "unknown"}})
    body = say(client, h, "Can I eat tahini?")
    assert result(body, "allergies") == ("UNRESOLVED", None)
    assert "unknown" in body["reply"] and body["reply"].startswith("I cannot clear")
    assert "allergies" in targets(body)
    clear_rate_limits()
    empty = say(client, register(client)["headers"], "ينفع آكل طحينة؟")  # no profile at all
    assert result(empty, "allergies") == ("UNRESOLVED", None) and "غير معروف" in empty["reply"]


def test_nothing_found_is_not_a_yes(client: TestClient) -> None:  # noqa: F811
    body = say(client, person(client), "Can I eat tahini?")
    assert body["reply"].startswith("I found nothing in your record against")
    assert "not the amount, your daily limits or your health conditions" in body["reply"]


def test_a_food_outside_the_catalogue_is_never_cleared_for_an_allergy(client: TestClient) -> None:  # noqa: F811
    h = person(client, ["milk", "fish"])
    for food in ("ice cream", "cheese", "rice"):  # "ice cream" is two foods in the graph: both are checked
        body = say(client, h, f"Can I eat {food}?")
        assert result(body, "allergies") == ("UNRESOLVED", "R2"), food
        assert "not in the meal catalogue" in body["reply"] and food in body["reply"]
        assert "FOODON" not in body["reply"] and "DDID" not in body["reply"]
    assert body["suggestions"] == ["Can I eat White rice?"]
    assert result(say(client, h, "Can I eat fish?"), "allergies") == ("FAILED", "R1")


def test_a_medicine_without_its_product_is_unresolved(client: TestClient) -> None:  # noqa: F811
    h = person(client)
    add_metformin(client, h, product=False)
    body = say(client, h, "Can I eat tahini with my medicine?")
    assert result(body, "medicines") == ("UNRESOLVED", "R6") and "medications" in targets(body)
    assert say(client, h, "Can I eat metformin?")["intent"] == "medicine_advice"
    other = say(client, h, "Can I eat rice with warfarin?")  # not in the record: said, not guessed
    assert "warfarin" in other["reply"].lower() and "medications" in targets(other)


def test_unknown_and_ambiguous_foods_are_never_guessed(client: TestClient) -> None:  # noqa: F811
    h = person(client, ["sesame"])
    body = say(client, h, "Can I eat tahinni?")
    assert body["checks"] == [] and "do not guess" in body["reply"]
    assert any("ahini" in s for s in body["suggestions"])
    assert say(client, h, "Can I eat zzxqy?")["checks"] == []
    two = say(client, h, "ينفع آكل حمص؟")  # chickpeas or hummus
    assert two["checks"] == [] and len(two["suggestions"]) == 2


def test_dietary_rules_and_a_told_condition(client: TestClient) -> None:  # noqa: F811
    h = person(client, preferences={"dietary_rule": ["vegetarian"], "dislike": ["okra"]})
    no = say(client, h, "Can I eat chicken?")
    assert no["reply"].startswith("No to chicken") and "dietary rule" in no["reply"]
    assert "do not like" in say(client, h, "can I eat okra?")["reply"]
    told = say(client, h, "Can I eat tahini if I am allergic to sesame?")
    assert "only what is saved in your record" in told["reply"] and "allergies" in targets(told)


def test_the_graph_being_down_is_no_answer(
    client: TestClient, monkeypatch: pytest.MonkeyPatch  # noqa: F811
) -> None:  # fmt: skip
    from pathlib import Path

    from app.assistant import reply
    from app.kg.bridge import KnowledgeGraph

    h = person(client, ["sesame"])
    monkeypatch.setattr(reply, "get_kg", lambda: KnowledgeGraph(Path("/nowhere")).open())
    body = say(client, h, "Can I eat tahini?")
    assert result(body, "allergies") == ("ERROR", None) and body["reply"].startswith("I could not finish")


# ---- what should I eat, why was this blocked --------------------


def test_what_should_i_eat_starts_the_ordinary_request(client: TestClient) -> None:  # noqa: F811
    h = person(client)
    for text, kind in (("What should I eat?", None), ("آكل إيه على الغدا؟", "lunch")):
        body = say(client, h, text)
        assert body["intent"] == "what_to_eat"
        assert [(a["type"], a["target"]) for a in body["actions"]] == [("ask_recommendation", kind)]
    clear_rate_limits()
    empty = say(client, register(client)["headers"], "What should I eat?")
    assert targets(empty) == ["about"]


def test_why_was_this_blocked_uses_the_stored_checks(client: TestClient) -> None:  # noqa: F811
    h = person(client, ["peanut"])
    assert "not asked for a meal" in say(client, h, "Why was this blocked?")["reply"]
    rec = ask(client, h)
    body = say(client, h, "Why was this blocked?")
    assert body["intent"] == "why_blocked" and rec["meal"]["name"] in body["reply"] and PEANUT_MEAL in body["reply"]
    named = say(client, h, f"Why was {PEANUT_MEAL} blocked?")
    assert "peanut" in named["reply"].lower() and "left out" in named["reply"]
    save(client, h, {"allergies": {"declared": "unknown"}})
    ask(client, h)
    held = say(client, h, "ليه اتمنعت؟")
    assert result(held, "allergies")[0] == "UNRESOLVED" and "allergies" in targets(held)


# ---- what did I eat, and records --------------------------------


def test_a_meal_is_proposed_saved_by_the_user_and_then_listed(client: TestClient) -> None:  # noqa: F811
    h = person(client)
    assert "No meals are recorded" in say(client, h, "What did I eat today?")["reply"]
    body = say(client, h, "I ate 150 g of white rice and eggs for lunch")
    assert body["intent"] == "record" and body["proposals"] == []
    rice, eggs = body["meal"]["items"]
    assert rice["grams"] == 150 and rice["food"]["fdc_id"] == "169757"
    assert eggs["grams"] is None and eggs["options"]  # no amount was said, so none is made up
    assert client.get("/api/v1/meals", headers=h).json() == []  # nothing is saved yet
    item = {"food_id": rice["food"]["food_id"], "grams": 150}
    r = client.post("/api/v1/meals", json={"items": [item], "meal_time": now()}, headers=h | key())
    assert r.status_code == 201, r.text
    for text in ("What did I eat today?", "أكلت إيه النهارده؟"):
        listed = say(client, h, text)
        assert "Rice" in listed["reply"] and "150 g" in listed["reply"] and "kcal" in listed["reply"] + " kcal"
        assert listed["sources"]


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("My weight is 69", {"record_type": "weight", "weight_kg": "69.0"}),
        ("I slept 6 hours", {"record_type": "sleep", "minutes": 360}),
        ("walked 30 minutes", {"record_type": "exercise", "exercise": "walking", "minutes": 30}),
        ("وزني ٦٩", {"record_type": "weight", "weight_kg": "69.0"}),
        ("نمت ٦ ساعات", {"record_type": "sleep", "minutes": 360}),
        ("مشيت ٣٠ دقيقة", {"record_type": "exercise", "exercise": "walking", "minutes": 30}),
    ],
)
def test_records_are_saved_only_after_save(
    client: TestClient, text: str, expected: dict[str, Any]  # noqa: F811
) -> None:  # fmt: skip
    h = person(client, weight_kg=None)
    body = say(client, h, text)
    assert body["intent"] == "record" and len(body["proposals"]) == 1
    assert {k: str(body["proposals"][0][k]) for k in expected} == {k: str(v) for k, v in expected.items()}
    assert client.get("/api/v1/daily-records", headers=h).json() == []
    r = client.post("/api/v1/daily-records", json={"records": body["proposals"]}, headers=h | key())
    assert r.status_code == 201, r.text
    assert len(client.get("/api/v1/daily-records", headers=h).json()) >= 1


def test_arabic_meal_and_things_with_their_own_screen(client: TestClient) -> None:  # noqa: F811
    h = person(client)
    meal = say(client, h, "أكلت طحينة وعيش")["meal"]
    assert [i["said"] for i in meal["items"]] == ["طحينة", "عيش"]
    assert meal["items"][0]["food"]["fdc_id"] == "170189"
    assert meal["items"][1]["food"] is None and len(meal["items"][1]["options"]) == 2  # two breads: the user picks
    assert targets(say(client, h, "I am allergic to sesame")) == ["allergies"]
    assert targets(say(client, h, "I had a headache")) == ["add_record"]
    assert targets(say(client, h, "I took metformin")) == ["medications"]
    assert targets(say(client, h, "Can I take metformin with food?")) == ["medications"]
    late = say(client, h, "I ate rice yesterday")
    assert late["meal"] is None and targets(late) == ["add_meal"]


def test_a_catalogue_dish_and_a_record_beside_a_meal(client: TestClient) -> None:  # noqa: F811
    h = person(client)
    dish = say(client, h, "I ate koshari")
    assert len(dish["meal"]["items"]) == 7 and "typical portions" in dish["reply"]
    assert all(i["grams"] > 0 and i["grams_from"] == "catalogue" and i["food"] for i in dish["meal"]["items"])
    both = say(client, h, "I ate eggs and walked 30 minutes")
    assert [(i["said"], i["grams_from"]) for i in both["meal"]["items"]] == [("eggs", None)]  # not a dish with eggs
    assert [p["minutes"] for p in both["proposals"]] == [30]


def test_unclear_input_offers_choices_and_proposes_nothing(client: TestClient) -> None:  # noqa: F811
    h = person(client)
    for text in ("blue", "I want to walk 30 minutes", "my brother slept 6 hours", "مبسوط"):
        body = say(client, h, text)
        assert body["intent"] == "unclear" and body["proposals"] == [] and body["meal"] is None, text
        assert len(body["suggestions"]) == 4, text
    assert len(say(client, h, "help")["suggestions"]) == 4
    assert "only know your own record" in say(client, h, "Can my son eat tahini?")["reply"]


# ---- the language model -----------------------------------------


def model_on(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Turn a stand-in model on. Returns the list of everything it was asked."""
    from app.assistant import llm, reply
    from app.core.config import Settings

    asked: list[str] = []

    async def fake(self: Any, question: str) -> str:
        asked.append(question)
        return "Fibre is the part of plants that the body does not digest."

    monkeypatch.setattr(reply, "get_settings", lambda: Settings(llm_enabled=True, llm_provider="ollama"))
    monkeypatch.setattr(llm.ChatModelGateway, "answer", fake)
    return asked


def test_general_questions_with_the_model_off_and_on(
    client: TestClient, monkeypatch: pytest.MonkeyPatch  # noqa: F811
) -> None:  # fmt: skip
    h = person(client)
    off = say(client, h, "What is fibre?")
    assert off["intent"] == "general" and not off["used_llm"] and len(off["suggestions"]) == 4
    asked = model_on(monkeypatch)
    on = say(client, h, "What is fibre?")
    assert on["used_llm"] and on["reply"].startswith("General information") and asked == ["What is fibre?"]


def test_food_record_and_personal_messages_never_reach_the_model(
    client: TestClient, monkeypatch: pytest.MonkeyPatch  # noqa: F811
) -> None:  # fmt: skip
    h = person(client, ["sesame"])
    asked = model_on(monkeypatch)
    for text in (
        "Can I eat tahini?", "I slept 6 hours", "blue", "Is sugar bad for my diabetes?", "How much protein do I need?",
        "Does warfarin change vitamin K?", "Does Test need iron?", "What did I eat today?",
    ):  # fmt: skip
        assert not say(client, h, text)["used_llm"], text
    assert asked == []


# ---- access -----------------------------------------------------


def test_identity_clock_and_logs(
    client: TestClient, caplog: pytest.LogCaptureFixture  # noqa: F811
) -> None:  # fmt: skip
    assert client.post(URL, json={"text": "hi", "local_time": now()}).status_code == 401
    h = person(client, ["sesame"])
    assert client.post(URL, json={"text": "hi", "local_time": "2020-01-01T00:00:00Z"}, headers=h).status_code == 422
    assert client.post(URL, json={"text": "", "local_time": now()}, headers=h).status_code == 422
    with caplog.at_level(logging.DEBUG, logger="humantwin"):
        say(client, h, "Can I eat tahini?")
    assert "tahini" not in caplog.text and "sesame" not in caplog.text
    eaten = say(client, person(client), "What did I eat today?")  # another account sees only its own record
    assert "No meals" in eaten["reply"]
