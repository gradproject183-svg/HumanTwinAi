"""Mandatory dietary rules as fixed food-group exclusions (FR28). They are applied before any ranking.

The groups are FoodData Central categories plus exact words. A rule the app does not know is never ignored: the user is
asked to reword it, and nothing is suggested until then.
"""

import re
from collections.abc import Sequence

from app.recommend.interfaces import Candidate, CandidateItem
from app.safety.signature import mentions, without_plant_milk

POULTRY = {"Poultry Products"}
RED_MEAT = {"Beef Products", "Pork Products", "Lamb, Veal, and Game Products"}
MEAT = POULTRY | RED_MEAT | {"Sausages and Luncheon Meats"}
FISH = {"Finfish and Shellfish Products"}
DAIRY_EGG = {"Dairy and Egg Products"}
# Categories of mixed dishes: their ingredients are not listed, so they can never satisfy a mandatory rule
MIXED = {"Soups, Sauces, and Gravies", "Fast Foods", "Meals, Entrees, and Side Dishes", "Restaurant Foods",
         "Baby Foods", "Snacks"}  # fmt: skip
ANIMAL_WORDS = ("lard", "tallow", "gelatin", "chicken fat", "meat", "broth", "bacon", "ham")
PORK_WORDS = ("pork", "ham", "bacon", "lard")

Rule = tuple[set[str], tuple[str, ...]]  # excluded categories, excluded words
VEGETARIAN: Rule = (MEAT | FISH, ANIMAL_WORDS)
VEGAN: Rule = (MEAT | FISH | DAIRY_EGG, (*ANIMAL_WORDS, "honey", "milk", "egg", "ghee", "cheese", "yogurt"))
NO_PORK: Rule = ({"Pork Products", "Sausages and Luncheon Meats"}, PORK_WORDS)
HALAL: Rule = (NO_PORK[0], (*PORK_WORDS, "wine", "beer", "alcohol", "rum"))
RULES: dict[str, Rule] = {
    "vegetarian": VEGETARIAN,
    "vegan": VEGAN,
    "plant based": VEGAN,
    "siyami": VEGAN,
    "pescatarian": (MEAT, ANIMAL_WORDS),
    "halal": HALAL,
    "no pork": NO_PORK,
    "no meat": (MEAT, ANIMAL_WORDS),
    "no red meat": (RED_MEAT | {"Sausages and Luncheon Meats"}, ("beef", "lamb", "veal", *PORK_WORDS)),
    "no beef": ({"Sausages and Luncheon Meats"}, ("beef", "veal", "tallow")),
    "no chicken": (set(), ("chicken",)),
    "no fish": (FISH, ("fish",)),
    "no seafood": (FISH, ("fish", "shrimp")),
    "no eggs": (set(), ("egg",)),
    "no egg": (set(), ("egg",)),
}
# Words that name a component, not a food: matching food names for them would silently let meals through
NOT_A_FOOD = ("gluten", "dairy", "lactose", "nuts", "sugar", "salt", "oil", "carbs", "carb", "caffeine", "alcohol")


def normalise(rule: str) -> str:
    text = " ".join(re.findall(r"\w+", rule.casefold()))
    text = re.sub(r"^(i am|i m|im|only|strictly|strict)\s+", "", text)
    text = re.sub(r"\s+(only|diet|food|foods)$", "", text)
    return re.sub(r"^(without|never|do not eat|don t eat|i don t eat)\s+", "no ", text)


def parse(rule: str, candidates: Sequence[Candidate]) -> Rule | None:
    """The exclusions for one recorded rule, or None when the app cannot apply it."""
    key = normalise(rule)
    if key in RULES:
        return RULES[key]
    if key.startswith("no "):
        term = key[3:]
        if term and not any(mentions(w, [term]) for w in NOT_A_FOOD):
            if any(mentions(term, i.names) for c in candidates for i in c.items):
                return (set(), (term,))
    return None


def breaks(item: CandidateItem, rule: Rule) -> bool:
    categories, words = rule
    if item.category is None or item.category in MIXED:
        return True  # cannot be verified against a mandatory rule
    plant = [without_plant_milk(n) for n in item.names]
    return item.category in categories or any(
        mentions(w, plant if w in ("milk", "meat") else item.names) for w in words
    )


def violation(candidate: Candidate, rules: dict[str, Rule]) -> str | None:
    for text, rule in rules.items():
        for item in candidate.items:
            if breaks(item, rule):
                return f'{item.name} does not fit your rule "{text}".'
    return None
