"""INC-07B rules without a database: wording, what a message asks for, and what may reach a language model."""

import asyncio
import json
import re
from pathlib import Path
from typing import Any

import httpx
import pytest

from app.assistant import intents, llm, quick_add, texts, understand
from app.assistant.quick_add import clean
from app.core.config import Settings

FORBIDDEN = re.compile(r"\bsafe\w*|آمن|\bامن\b|أمان|\byou will\b|\bguarantee", re.IGNORECASE)


def templates() -> list[str]:
    """Every sentence the assistant can write itself, in both languages."""
    out = [t for pair in texts.TEXTS.values() for t in pair]
    out += [*texts.CHECKS_AR.values(), texts.CHECK_ERROR]
    out += [t for pair in (*understand.ASK.values(), understand.NOT_YET, understand.UNSURE) for t in pair]
    out += [*quick_add._WHY_NOT.values(), *quick_add._UNCLEAR.values()]
    return out


def test_no_template_says_safe_or_promises_an_outcome() -> None:
    found = [t for t in templates() if FORBIDDEN.search(t)]
    assert len(templates()) > 150 and found == []
    for bad in ("I can find you a safe meal", "وجبة آمنة", "You will lose weight"):  # the scan itself works
        assert FORBIDDEN.search(bad)


def test_the_assistant_screen_never_says_it_either() -> None:
    app = Path(__file__).resolve().parents[3] / "apps" / "mobile" / "src"
    for name in ("app/assistant.tsx", "components/chat.tsx", "lib/assistant.ts"):
        text = re.sub(r"SafeAreaView|safe-area-context", "", (app / name).read_text(encoding="utf-8"))
        assert not FORBIDDEN.search(text), name


def test_every_template_has_both_languages() -> None:
    for name, (en, ar) in texts.TEXTS.items():
        assert en.isascii() or "“" in en, name
        assert re.search(r"[\u0600-\u06FF]", ar), name
        fields = [set(re.findall(r"{(\w+)}", t)) for t in (en, ar)]
        assert fields[1] <= fields[0], name


@pytest.mark.parametrize(
    ("text", "intent", "food"),
    [
        ("Can I eat tahini?", "can_i_eat", "tahini"),
        ("can i have some peanut butter with my medicine today", "can_i_eat", "peanut butter"),
        ("Is it ok to drink grapefruit juice?", "can_i_eat", "grapefruit juice"),
        ("Is hummus safe for me?", "can_i_eat", "hummus"),
        ("why can't I eat tahini", "can_i_eat", "tahini"),
        ("what about eggs?", "can_i_eat", "eggs"),
        ("ينفع آكل طحينة؟", "can_i_eat", "طحينه"),
        ("أقدر أشرب لبن دلوقتي؟", "can_i_eat", "لبن"),
        ("هل يمكنني أن أتناول البيض؟", "can_i_eat", "البيض"),
        ("الطحينة ينفع؟", "can_i_eat", "الطحينه"),
        ("yenfa3 akol tahina?", "can_i_eat", "tahina"),
        ("What should I eat?", "what_to_eat", None),
        ("I'm hungry", "what_to_eat", None),
        ("آكل إيه؟", "what_to_eat", None),
        ("اقترحلي غدا", "what_to_eat", None),
        ("akol eh?", "what_to_eat", None),
        ("Why was this blocked?", "why_blocked", None),
        ("Why was the meal rejected?", "why_blocked", None),
        ("why was koshari left out?", "why_blocked", "koshari"),
        ("ليه اتمنعت؟", "why_blocked", None),
        ("ليه الوجبة دي اتمنعت؟", "why_blocked", None),
        ("What did I eat today?", "ate_today", None),
        ("أكلت إيه النهارده؟", "ate_today", None),
        ("Can I take metformin with food?", "medicine_advice", None),
        ("should I stop my pills", "medicine_advice", None),
        ("أوقف الدوا؟", "medicine_advice", None),
        ("Can my son eat tahini?", "someone_else", None),
        ("ينفع ابني ياكل بيض؟", "someone_else", None),
        ("hello", "help", None),
        ("مساعدة", "help", None),
        ("I ate eggs and bread", "record", "eggs and bread"),
        ("أكلت بيض وعيش", "record", "بيض وعيش"),
        ("I didn't eat lunch", "unclear", None),
        ("my brother ate tahini", "unclear", None),
        ("blue", "unclear", None),
    ],
)
def test_what_a_message_asks_for(text: str, intent: str, food: str | None) -> None:
    got = intents.read(text)
    assert (got.intent, got.food) == (intent, food)


def test_a_condition_in_the_question_is_noticed_not_dropped() -> None:
    got = intents.read("Can I eat tahini if I am allergic to sesame?")
    assert got.food == "tahini" and got.extra
    assert not intents.read("Can I eat tahini?").extra
    assert intents.read("suggest something for dinner").meal_type == "dinner"


def test_foods_and_amounts_in_a_meal() -> None:
    def names(text: str) -> list[tuple[str, float | None]]:
        return [(p.name, p.grams) for p in intents.split_foods(clean(text))]

    assert names("2 eggs, 150 g of rice and a cup of milk") == [("eggs", None), ("rice", 150), ("milk", None)]
    assert names("رز ١٥٠ جرام وبيض مع سلطة") == [("رز", 150), ("بيض", None), ("سلطه", None)]


@pytest.mark.parametrize(
    "text",
    [
        "What is fibre?", "Why does the body need iron?", "What are whole grains?", "يعني إيه ألياف؟",
        "ليه الجسم محتاج حديد؟", "ايه هو البروتين",
    ],
)  # fmt: skip
def test_general_questions_are_recognised(text: str) -> None:
    assert llm.is_general(clean(text))


@pytest.mark.parametrize(
    "text",
    [
        "How much protein do I need?", "I have diabetes, is sugar bad?", "Is fibre safe in pregnancy?",
        "Does vitamin K interact with my pills?", "Is 60 g of protein a lot?", "What is the capital of France?",
        "Can my son have sugar?", "what vitamin cures a cold", "عندي سكري، السكر مضر؟", "محتاج بروتين قد إيه؟",
        "is calcium good for a 70 year old",
    ],
)  # fmt: skip
def test_personal_health_and_number_questions_never_qualify(text: str) -> None:
    assert not llm.is_general(clean(text))


def test_a_model_answer_with_a_number_or_a_judgement_is_thrown_away() -> None:
    assert llm.usable("Fibre is a part of plants that the body does not digest.")
    for bad in ("Eat 30 g a day.", "It is safe for everyone.", "You will feel better.", "NONE", "", "٣٠ جرام في اليوم",
                "الأكل ده آمن", "It covers 10% of energy", "x" * 800):  # fmt: skip
        assert llm.usable(bad) is None


@pytest.mark.parametrize("provider", ["ollama", "groq"])
def test_only_the_question_text_is_sent(provider: str, monkeypatch: pytest.MonkeyPatch) -> None:
    sent: list[httpx.Request] = []

    def reply(request: httpx.Request) -> httpx.Response:
        sent.append(request)
        words = {"content": "Fibre is the part of plants that is not digested."}
        return httpx.Response(200, json={"message": words, "choices": [{"message": words}]})

    real = httpx.AsyncClient
    monkeypatch.setattr(llm.httpx, "AsyncClient", lambda **kw: real(transport=httpx.MockTransport(reply), **kw))
    settings = Settings(llm_enabled=True, llm_provider=provider, llm_api_key="test-key")  # type: ignore[arg-type]
    answer = asyncio.run(llm.ChatModelGateway(settings).answer("What is fibre?"))
    assert answer and answer.startswith("Fibre")
    body: dict[str, Any] = json.loads(sent[0].content)
    assert body["messages"] == [
        {"role": "system", "content": llm.PROMPT},
        {"role": "user", "content": "What is fibre?"},
    ]
    allowed = {"model", "messages", "temperature", "max_completion_tokens", "stream", "think", "keep_alive", "options"}
    assert set(body) <= allowed


def test_a_model_failure_is_no_answer(monkeypatch: pytest.MonkeyPatch) -> None:
    real = httpx.AsyncClient
    down = httpx.MockTransport(lambda _: httpx.Response(500))
    monkeypatch.setattr(llm.httpx, "AsyncClient", lambda **kw: real(transport=down, **kw))
    settings = Settings(llm_enabled=True, llm_provider="ollama")
    assert asyncio.run(llm.ChatModelGateway(settings).answer("What is fibre?")) is None
