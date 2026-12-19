"""Find the food a person names and check it against their record (INC-07B).

The same knowledge graph and the same fixed rules as a recommendation decide; nothing here adds a rule of its own. A
name that does not match exactly one food is never guessed: the choices are offered instead.
"""

import difflib
import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import date
from typing import Any

from app.kg.bridge import KnowledgeGraph
from app.nutrition.names import normalize_name
from app.recommend.interfaces import Candidate, CandidateItem
from app.recommend.roles import ingredients
from app.safety import checks
from app.safety.checks import Check, Ingredient
from app.safety.evidence import KnowledgeEvidence

OPTIONS = 4


@dataclass(frozen=True)
class Food:
    asked: str
    items: tuple[Ingredient, ...]
    matched: str | None = None  # the catalogue name it was checked as; None: known to the graph only
    candidate: Candidate | None = None  # for the dietary rules


@dataclass(frozen=True)
class NotFound:
    asked: str
    why: str  # "unknown", "ambiguous", "offline", "medicine"
    options: tuple[str, ...] = ()


def _variants(name: str) -> list[str]:
    key = normalize_name(name)
    out = [key, key + "s"] + ([key[:-1]] if key.endswith("s") else []) + ([key[:-2]] if key.endswith("es") else [])
    if key.startswith("ال") and len(key) > 4:
        out.append(key[2:])
    return [k for k in out if k]


def _short(name: str) -> str:
    return re.sub(r"\(.*?\)", "", name).split(",")[0].strip()


Signature = tuple[str | None, tuple[tuple[str, str], ...]]


def _signature(item: CandidateItem) -> Signature:
    """Two catalogue foods with the same graph food and the same source ingredients get the same check result."""
    return item.kg_id, item.contains


class FoodFinder:
    def __init__(self, catalogue: Sequence[Candidate], kg: KnowledgeGraph) -> None:
        self.kg = kg
        self.dishes: dict[str, Candidate] = {}
        self.foods: dict[str, dict[Signature, tuple[CandidateItem, Candidate]]] = {}
        self.by_kg: dict[str, dict[Signature, tuple[CandidateItem, Candidate]]] = {}
        self.names: dict[str, str] = {}  # key -> a name to offer
        for c in catalogue:
            for dish in (c.name, re.sub(r"\(.*?\)", "", c.name), c.name_ar):  # not cut at a comma: "Eggs, bread…"
                if dish:
                    self.dishes.setdefault(normalize_name(dish), c)
                    self.names.setdefault(normalize_name(dish), dish)
            for i in c.items:
                for name in {i.name, _short(i.name), *i.aliases, *([i.kg_name] if i.kg_name else [])}:
                    self.foods.setdefault(normalize_name(name), {}).setdefault(_signature(i), (i, c))
                    self.names.setdefault(normalize_name(name), name)
                if i.kg_id:
                    self.by_kg.setdefault(i.kg_id, {}).setdefault(_signature(i), (i, c))

    def find(self, asked: str) -> Food | NotFound:
        for key in _variants(asked):
            if key in self.foods:
                return self._choose(asked, self.foods[key].values())
            if key in self.dishes:
                dish = self.dishes[key]
                return Food(asked, tuple(ingredients(dish)), dish.name, dish)
        return self._in_graph(asked)

    def dish(self, name: str) -> Candidate | None:
        return next((self.dishes[k] for k in _variants(name) if k in self.dishes), None)

    def _choose(self, asked: str, hits: Iterable[tuple[CandidateItem, Candidate]]) -> Food | NotFound:
        hits = list(hits)
        if len(hits) > 1:
            return NotFound(asked, "ambiguous", tuple(_short(i.name) for i, _ in hits[:OPTIONS]))
        item, dish = hits[0]
        names = tuple(n for n in (item.kg_name, _short(item.name), *item.aliases) if n)
        return Food(
            asked, (Ingredient(asked, item.kg_id, tuple(c[0] for c in item.contains), names=names),), item.name,
            replace(dish, items=(item,)),
        )  # fmt: skip

    def _in_graph(self, asked: str) -> Food | NotFound:
        if not self.kg.ok:
            return NotFound(asked, "offline")
        try:
            hit = self.kg.resolve_food(asked[:200])
            if hit["status"] == "RESOLVED":
                entity = hit["entity"]
                if entity["id"] in self.by_kg:
                    return self._choose(asked, self.by_kg[entity["id"]].values())
                return Food(asked, (Ingredient(asked, entity["id"], names=(entity["name"],), has_fdc=False),))
            if hit["status"] == "AMBIGUOUS_ENTITY":  # no pick: checked as every food the name can mean
                return Food(
                    asked,
                    tuple(
                        Ingredient(asked, c["id"], self._sources(c["id"]), names=(c["name"],), has_fdc=False)
                        for c in hit["candidates"]
                    ),
                )
            if self.kg.run(self.kg.graph.resolve, asked[:200], "drug")["status"] == "RESOLVED":
                return NotFound(asked, "medicine")
        except Exception:  # a graph failure is never a result
            return NotFound(asked, "offline")
        return NotFound(asked, "unknown", self.similar(asked))

    def _sources(self, kg_id: str) -> tuple[str, ...]:
        """Source ingredients the catalogue declares for a graph food, over every form of it."""
        return tuple(sorted({c[0] for _, contains in self.by_kg.get(kg_id, {}) for c in contains}))

    def forms(self, asked: str) -> tuple[str, ...]:
        """Catalogue foods whose name holds the asked word: "rice" -> "White rice"."""
        word = re.compile(rf"\b{re.escape(normalize_name(asked))}\b")
        hits = {_short(i.name): None for d in self.foods.values() for i, _ in d.values()}
        return tuple(sorted(n for n in hits if word.search(normalize_name(n))))[:OPTIONS]

    def similar(self, asked: str) -> tuple[str, ...]:
        close = difflib.get_close_matches(normalize_name(asked), list(self.names), n=OPTIONS, cutoff=0.75)
        return tuple(dict.fromkeys(self.names[k] for k in close))


@dataclass
class Answer:
    food: Food
    checks: list[Check] = field(default_factory=list)
    forms: tuple[str, ...] = ()  # catalogue foods to ask about instead, when this one is not in it

    @property
    def outcome(self) -> str:
        results = {c.result for c in self.checks}
        for result, name in (("FAILED", "refused"), ("ERROR", "not_finished"), ("UNRESOLVED", "not_cleared")):
            if result in results:
                return name
        return "nothing_found"


def check_food(food: Food, snapshot: Mapping[str, Any], day: date, evidence: KnowledgeEvidence) -> Answer:
    """The allergy and the medicine check of a recommendation, for one food."""
    meds = checks.active_medicines(snapshot, day)
    body, owner = checks.payload(food.items, snapshot, meds[: checks.MAX_KG_MEDICINES])
    if food.matched is None:  # known by name only: its ingredients are not listed, so it can never be cleared (R2)
        for item in body["meal"]["items"]:
            item["ingredients_complete"] = False
    kg, error = evidence.ask(body)
    studies: list[dict[str, Any]] = []
    if kg is not None and meds:
        try:
            studies, _ = evidence.name_studies(food.items, meds[: checks.MAX_KG_MEDICINES])
        except Exception as exc:
            kg, error = None, f"The knowledge graph did not answer ({type(exc).__name__})."
    results = [checks.allergies(food.items, owner, snapshot, kg, error), checks.medicines(meds, kg, error, studies)]
    for check in results:
        for item in food.items:
            for graph_id in filter(None, (item.kg, *item.contains)):
                check.text = check.text.replace(graph_id, item.name)
        check.text = check.text.replace(f"{food.asked}, {food.asked}", food.asked)
    return Answer(food, results)
