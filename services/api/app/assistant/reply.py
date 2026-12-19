"""The assistant's answers (INC-07B). Everything comes from the user's record, the meal catalogue, the knowledge graph
and the fixed checks. Nothing is saved here: the app sends a proposal to the ordinary services once the user taps Save.
The message is neither stored nor logged."""

import asyncio
import re
import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import date, datetime, timedelta
from typing import Any, Literal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.assistant import llm
from app.assistant.foods import Answer, Food, FoodFinder, NotFound, check_food
from app.assistant.intents import Asked, Intent, Portion, as_written, read, split_foods
from app.assistant.quick_add import clean, days_back, language_of, parse
from app.assistant.texts import arabic, check_text, say
from app.assistant.understand import model_ready
from app.auth.deps import CurrentUser
from app.core.config import get_settings
from app.db.models import User
from app.kg.bridge import get_kg
from app.meals.router import list_meals, nutrition_days
from app.nutrition.service import fdc_url, search
from app.recommend.interfaces import Candidate, CandidateItem, Context
from app.recommend.roles import CataloguePlanner, PreferenceRules
from app.recommend.router import RecommendationOut, history
from app.recommend.service import load_context
from app.safety.dri import get_dri
from app.safety.evidence import KnowledgeEvidence
from app.twin.service import get_twin, latest_state

MAX_FOODS = 4
MAX_LEFT_OUT = 4
Screen = Literal["allergies", "medications", "about", "preferences", "suggest", "log", "add_meal", "add_record"]
QUICK = ("q_eat", "q_can", "q_ate", "q_why")


@dataclass
class Reply:
    language: str
    intent: Intent
    lines: list[str] = field(default_factory=list)
    records: list[dict[str, Any]] = field(default_factory=list)
    meal: dict[str, Any] | None = None
    actions: list[dict[str, str | None]] = field(default_factory=list)
    checks: list[dict[str, Any]] = field(default_factory=list)
    sources: list[dict[str, str]] = field(default_factory=list)
    suggestions: list[str] = field(default_factory=list)
    used_llm: bool = False
    twin_version: int | None = None

    def line(self, text: str) -> None:
        if text not in self.lines:
            self.lines.append(text)

    def add(self, name: str, /, **values: Any) -> None:
        text = say(name, self.language, **values)
        self.line(text[:1].upper() + text[1:])

    def open(self, screen: Screen) -> None:
        action: dict[str, str | None] = {
            "type": "open_screen",
            "target": screen,
            "label": say(f"b_{screen}", self.language),
        }
        if action not in self.actions:
            self.actions.append(action)

    def cite(self, sources: Sequence[Mapping[str, str]]) -> None:
        for s in sources:
            if s["url"] not in {x["url"] for x in self.sources}:
                self.sources.append({"name": s["name"], "url": s["url"]})

    def offer(self, *names: str) -> None:
        self.suggestions = [say(n, self.language) for n in names]


async def answer(db: AsyncSession, me: CurrentUser, text: str, now: datetime, lang: str | None) -> Reply:
    asked = read(text)
    out = Reply(lang or language_of(text), asked.intent)
    if asked.intent == "help" or asked.intent == "someone_else":
        out.add(asked.intent)
        out.offer(*QUICK)
    elif asked.intent == "can_i_eat":
        await _can_eat(db, me, asked, text, now.date(), out)
    elif asked.intent == "what_to_eat":
        await _what_to_eat(db, me, asked, out)
    elif asked.intent == "why_blocked":
        await _why(db, me, asked, text, now.date(), out)
    elif asked.intent == "ate_today":
        await _ate(db, me, text, now, out)
    elif asked.intent == "medicine_advice":
        out.add("medicine_advice")
        out.open("medications")
    else:
        await _record(db, me, asked, text, now, out)
    return out


# ---- can I eat this ------------------------------------------------------------------------------------------------


def _find(finder: FoodFinder, words: str) -> list[Food | NotFound]:
    """The whole name first ("chicken, rice and vegetables" is a dish), then each food in it."""
    whole = finder.find(words)
    parts = split_foods(words)
    if isinstance(whole, Food) or not parts:
        return [whole]
    return [whole if p.name == words else finder.find(p.name) for p in parts]


async def _can_eat(db: AsyncSession, me: CurrentUser, asked: Asked, text: str, day: date, out: Reply) -> None:
    kg = get_kg()
    catalogue = await CataloguePlanner().candidates(db)
    state = await latest_state(db, (await get_twin(db, me.user_id)).twin_id)
    snapshot: Mapping[str, Any] = state.snapshot if state else {}
    ctx = await load_context(db, me.user_id, {"local_date": day.isoformat()}) if state else None
    out.twin_version = state.version if state else 0
    evidence = KnowledgeEvidence(kg)

    def work() -> list[Answer | NotFound]:
        finder = FoodFinder(catalogue, kg)
        done: list[Answer | NotFound] = []
        for f in _find(finder, asked.food or "")[: MAX_FOODS + 1]:
            f = replace(f, asked=as_written(f.asked, text))
            if isinstance(f, NotFound):
                done.append(f)
                continue
            if len(f.items) == 1 or f.matched is None:  # one food: the checks name it as the user did
                f = replace(f, items=tuple(replace(i, name=f.asked) for i in f.items))
            a = check_food(f, snapshot, day, evidence)
            a.forms = finder.forms(f.asked) if f.matched is None else ()
            done.append(a)
        return done

    results = await asyncio.to_thread(work)
    saved = {clean(str(m["name"])) for m in snapshot.get("medications", [])}
    for r in results[:MAX_FOODS]:
        if isinstance(r, NotFound):
            _not_found(r, saved, out)
        else:
            _food_answer(r, ctx, catalogue, out)
    if any(isinstance(r, Answer) for r in results):
        out.add("scope")
    elif not out.lines:  # only a medicine that is already in the record was named
        out.intent = "medicine_advice"
        out.add("medicine_advice")
        out.open("medications")
    if len(results) > MAX_FOODS:
        out.add("too_many_foods", n=MAX_FOODS)
    if asked.extra:
        out.add("only_record")
        out.open("allergies")


def _not_found(r: NotFound, saved: set[str], out: Reply) -> None:
    if r.why == "medicine":
        if clean(r.asked) not in saved:
            out.add("medicine_not_saved", name=r.asked)
            out.open("medications")
        return
    if r.why == "offline":
        out.add("library_down", food=r.asked)
        return
    name = "which_food" if r.why == "ambiguous" and r.options else "unknown_options" if r.options else "unknown_food"
    out.add(name, food=r.asked)
    out.suggestions += [say("q_can_food", out.language, food=o) for o in r.options]


def _food_answer(a: Answer, ctx: Context | None, catalogue: Sequence[Candidate], out: Reply) -> None:
    food = a.food.asked
    rules = _preferences(a.food, ctx, catalogue)
    outcome = a.outcome
    if "rule_broken" in rules or "dietitian_rejected" in rules:
        outcome = "refused"
    elif outcome == "nothing_found" and "rules_not_checked" in rules:
        outcome = "not_cleared"
    out.add(outcome, food=food)
    for name in rules:
        out.add(name, food=food)
        if name != "dietitian_rejected":
            out.open("preferences")
    for c in a.checks:
        text = check_text(c, out.language, food)
        out.checks.append({"food": food, "check_type": c.check_type, "result": c.result, "rule": c.rule, "text": text})
        out.line(text + (f" ({c.rule})" if c.rule else ""))
        out.cite(c.sources)
        if c.fix is not None:
            out.open(c.fix)
    if a.food.matched is None:
        out.add("kg_only", food=food)
        out.suggestions += [say("q_can_food", out.language, food=n) for n in a.forms]
    elif clean(a.food.matched) != clean(food):
        out.add("matched", name=a.food.matched)


def _preferences(food: Food, ctx: Context | None, catalogue: Sequence[Candidate]) -> list[str]:
    """The mandatory dietary rules and dislikes of a recommendation, applied to this food."""
    if ctx is None:
        return []
    advisor = PreferenceRules(get_dri())
    if food.candidate is None:
        return ["rules_not_checked"] if ctx.snapshot.get("preferences", {}).get("dietary_rule") else []
    _, excluded = advisor.exclude([food.candidate], ctx)
    names = {"RULE_EXCLUDED": "rule_broken", "REJECTED": "dietitian_rejected", "RANKED_OUT": "disliked"}
    found = [names[e.outcome] for e in excluded]
    if len(food.items) == 1 and "dietitian_rejected" in found:  # the review was about a whole meal, not this food
        found.remove("dietitian_rejected")
    if "rule_broken" not in found and advisor.unusable_rules(ctx, catalogue):
        found.append("rules_not_checked")
    return found


# ---- what should I eat, why was it blocked ---------------------------------------------------------------------------


async def _what_to_eat(db: AsyncSession, me: CurrentUser, asked: Asked, out: Reply) -> None:
    if await latest_state(db, (await get_twin(db, me.user_id)).twin_id) is None:
        out.add("need_profile")
        out.open("about")
        return
    out.add("ask_meal")
    out.actions.append({"type": "ask_recommendation", "target": asked.meal_type, "label": say("b_ask", out.language)})


async def _why(db: AsyncSession, me: CurrentUser, asked: Asked, text: str, day: date, out: Reply) -> None:
    last = await history(me, db, limit=1)
    rec = last[0] if last else None
    if asked.food:
        named = clean(asked.food)
        hits = [c for c in rec.considered if named in clean(c.meal)] if rec else []
        if not hits:  # not a meal of the last request: answer for the food itself
            out.intent = "can_i_eat"
            await _can_eat(db, me, asked, text, day, out)
            return
        out.add("why_one", meal=hits[0].meal)
        out.add(hits[0].outcome, meal=hits[0].meal, reason=hits[0].reason)
        out.open("suggest")
        return
    if rec is None:
        out.add("why_none")
        out.offer("q_eat")
        return
    _explain(rec, out)
    out.open("suggest")


def _explain(rec: RecommendationOut, out: Reply) -> None:
    out.twin_version = rec.twin_version
    meal = rec.meal.name if rec.meal else rec.checked_meal
    if rec.status in ("REQUESTED", "CANDIDATE"):
        out.add("why_working")
        return
    if rec.status == "RELEASED":
        out.add("why_released", meal=meal)
    elif rec.status == "OUTDATED":
        out.add("why_outdated", meal=meal)
        if rec.outdated_reason and out.language == "en":
            out.line(rec.outdated_reason)
    else:
        _explain_held(rec, meal, out)
    left = [c for c in rec.considered if c.outcome != "RANKED_OUT"] or rec.considered
    if left:
        shown = left[:MAX_LEFT_OUT]
        out.add("why_left_out")
        for item in shown:
            out.add(item.outcome, meal=item.meal, reason=item.reason)
        if len(rec.considered) > len(shown):
            out.add("why_more", n=len(rec.considered) - len(shown))


def _explain_held(rec: RecommendationOut, meal: str | None, out: Reply) -> None:
    out.add("why_held")
    bad = [c for c in rec.checks if c.result not in ("PASSED", "NOT_APPLICABLE")]
    if bad and meal:
        out.add("why_checks", meal=meal)
    elif rec.message:
        out.line(rec.message)
    for c in bad:
        template = arabic(c.check_type, c.result, c.rule) if out.language == "ar" else None
        text = template.format(food=meal, allergen="", records="") if template else c.text
        out.checks.append({"food": meal, "check_type": c.check_type, "result": c.result, "rule": c.rule, "text": text})
        out.line(text + (f" ({c.rule})" if c.rule else ""))
        out.cite([s.model_dump() for s in c.sources])
    if rec.fix:
        out.open(rec.fix)


# ---- what did I eat --------------------------------------------------------------------------------------------------

_OLDER = re.compile(
    r"\b(?:last|week|month|monday|tuesday|wednesday|thursday|friday|saturday|sunday)\b|اسبوع|شهر|يوم ال|السبت|الحد|"
    r"الاتنين|التلات|الاربع|الخميس|الجمعه"
)


async def _ate(db: AsyncSession, me: CurrentUser, text: str, now: datetime, out: Reply) -> None:
    t = clean(text)
    back, _ = days_back(t)
    if back == 0 and re.search(r"yesterday|امبارح", t):
        back = 1
    if back > 1 or _OLDER.search(t):
        out.add("ate_other_day")
        out.open("log")
        return
    day = now.date() - timedelta(days=back)
    name = say("yesterday" if back else "today", out.language)
    meals = await list_meals(me, db, start=day, end=day)
    if not meals:
        out.add("ate_nothing", day=name)
        if not back:
            out.open("add_meal")
        return
    out.add("ate_head", day=name)
    for m in reversed(meals):
        clock = m.meal_time.astimezone(now.tzinfo).strftime("%H:%M")
        foods = "; ".join(f"{','.join(i.name.split(',')[:2])} ({i.grams:g} g)" for i in m.items)
        out.lines.append(f"{clock} · {foods}")
        out.cite([{"name": f"FoodData Central: {i.name}", "url": i.source_url} for i in m.items])
    totals = (await nutrition_days(me, db, start=day, end=day)).totals
    energy = next(n for n in totals.nutrients if n.key == "energy_kcal")
    if energy.value is None:
        out.add("ate_energy_unknown")
    else:
        out.add("ate_energy" if energy.complete else "ate_energy_part", kcal=f"{energy.value:,.0f}")
    out.open("log")


# ---- record something, general questions, everything else ------------------------------------------------------------


async def _record(db: AsyncSession, me: CurrentUser, asked: Asked, text: str, now: datetime, out: Reply) -> None:
    found = parse(text, now)  # the fixed rules of quick add; no language model reads records here
    if found.sure and found.records:
        out.intent, out.records = "record", found.records
        out.add("save_this")
        return
    if asked.food:
        await _meal(db, asked, text, now, out)
        return
    if found.hint == "allergy" or found.hint == "medicine":
        out.intent = "record"
        out.add("to_allergies" if found.hint == "allergy" else "to_medicines")
        out.open("allergies" if found.hint == "allergy" else "medications")
        return
    t = clean(text)
    if llm.is_general(t):
        await _general(db, me, text, t, out)
        return
    if found.records:  # a record was seen, but the rules did not account for the whole sentence
        out.intent = "record"
        out.add("record_unsure")
        out.open("add_record")
        return
    out.intent = "unclear"
    out.add("unclear")
    out.offer(*QUICK)
    out.open("add_record")


async def _meal(db: AsyncSession, asked: Asked, text: str, now: datetime, out: Reply) -> None:
    out.intent = "record"
    t = clean(text)
    if days_back(t)[0] or re.search(r"yesterday|last night|امبارح", t):
        out.add("meal_other_day")
        out.open("add_meal")
        return
    items: list[dict[str, Any]] = []
    left_out, dishes = [], []
    finder = FoodFinder(await CataloguePlanner().candidates(db), get_kg())
    for p in split_foods(asked.food or "")[:30]:
        other = parse(p.words, now)  # "I ate rice and walked 30 minutes"
        if other.sure and other.records:
            out.records += other.records
            continue
        name = as_written(p.name, text)
        item = await _match(db, p, name)
        dish = finder.dish(p.name) if item is None or item["food"] is None else None
        if dish is not None and p.grams is None:
            dishes.append(dish.name)
            items += [_from_dish(i) for i in dish.items]
        elif item is not None:
            items.append(item)
        else:
            left_out.append(name)
    if not items:
        out.records = []
        ate = not re.match(r"^(?:and )?(?:i (?:just |have |also )?had|i've had|just had) ", t)
        out.add("meal_not_found" if ate else "record_unsure")  # "I had a headache" is not a meal
        out.open("add_meal" if ate else "add_record")
        return
    items = items[:30]
    out.add("save_meal")
    for name in dishes:
        out.add("dish_portions", meal=name)
    for name in left_out:
        out.add("meal_unknown", food=name)
    out.meal = {"meal_type": asked.meal_type, "items": items}


def _from_dish(i: CandidateItem) -> dict[str, Any]:
    """One food of a catalogue dish, with the portion the catalogue gives (the user can change it)."""
    food = {"food_id": i.food_id, "fdc_id": i.fdc_id, "name": i.fdc_name, "source_url": fdc_url(i.fdc_id)}
    return {"said": i.name, "grams": float(i.grams), "grams_from": "catalogue", "food": food, "options": [food]}


async def _match(db: AsyncSession, p: Portion, said: str) -> dict[str, Any] | None:
    """One exact alias is filled in. Several, or names that contain the words, are offered; similar ones are not."""
    rows = [r for r in await search(db, p.name, 8) if r["tier"] < 4]
    exact = [r for r in rows if r["tier"] == 0]
    options = [
        {"food_id": r["food_id"], "fdc_id": r["source_id"], "name": r["food_name"],
         "source_url": fdc_url(r["source_id"])}
        for r in (exact or rows)[:4]
    ]  # fmt: skip
    if not options:
        return None
    food = options[0] if len(exact) == 1 else None
    return {
        "said": said, "grams": p.grams, "grams_from": "user" if p.grams else None, "food": food, "options": options,
    }  # fmt: skip


async def _names(db: AsyncSession, user_id: uuid.UUID) -> set[str]:
    name = await db.scalar(select(User.name).where(User.user_id == user_id))
    return set(clean(name or "").split())


async def _general(db: AsyncSession, me: CurrentUser, text: str, t: str, out: Reply) -> None:
    out.intent = "general"
    settings = get_settings()
    words = llm.other_words(t)
    kg = get_kg()

    def names_a_medicine() -> bool:
        try:  # without the graph a medicine name cannot be ruled out, so the question stays here
            return any(kg.run(kg.graph.resolve, w, "drug")["status"] != "UNKNOWN_ENTITY" for w in words)
        except Exception:
            return True

    if (
        not model_ready(settings)
        or (await _names(db, me.user_id)) & set(re.findall(r"\w+", t))
        or await asyncio.to_thread(names_a_medicine)
    ):
        out.add("general_off")
        out.offer(*QUICK)
        return
    words_back = await llm.ChatModelGateway(settings).answer(text.strip())
    if words_back is None:
        out.add("general_failed")
        out.offer(*QUICK)
        return
    out.used_llm = True
    out.add("general_label")
    out.lines.append(words_back)
