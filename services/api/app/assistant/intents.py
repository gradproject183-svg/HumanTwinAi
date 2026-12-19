"""What a message asks for (INC-07B): fixed patterns in English and Egyptian Arabic, plus common Arabic in Latin
letters. A message no pattern fits is "unclear"; the assistant then offers choices instead of guessing."""

import re
from dataclasses import dataclass
from typing import Literal

from app.assistant.quick_add import NOT_DONE, NOT_MINE, clean

Intent = Literal[
    "record", "can_i_eat", "what_to_eat", "why_blocked", "ate_today", "medicine_advice", "someone_else", "help",
    "general", "unclear",
]  # fmt: skip
MealType = Literal["breakfast", "lunch", "dinner", "snack"]

_EAT = r"(?:eat|have|drink|try|taste|eating|having|drinking)"
_WHY = re.compile(
    r"\bwhy\b.*\b(?:block(?:ed)?|withheld|held back|reject(?:ed)?|refused?|left out|not (?:shown|suggested|released|"
    r"allowed)|didn't you suggest|did you not suggest|no (?:meals?|suggestions?|recommendations?)|"
    r"(?:can't|cannot) i (?:eat|have) (?:this|that|it))\b|"
    r"(?<!\w)ليه(?!\w).*(?:اتمنع|ممنوع|اترفض|اتوقف|اتحجب|مفيش|مطلع|متقترح|مقترح|اتشال)|"
    r"(?:اتمنع|اترفض|اتشال|ممنوع)\w* ليه"
)
_WHY_WHAT = (
    re.compile(r"why (?:is|was|were|are|did you) (.+?) (?:block|withheld|held|reject|refuse|left|not )"),
    re.compile(r"why (?:block|reject|refuse|leave out) (.+)"),
    re.compile(r"ليه (.+?) (?:اتمنع|ممنوع|اترفض|اتوقف|اتحجب|اتشال)"),
    re.compile(r"ليه (?:اتمنع|ممنوع|اترفض|اتوقف|اتحجب|اتشال)\w* (.+)"),
)
_IT = re.compile(
    r"(?:(?:this|that|it|they|these|those|the|my|a|last|latest|meals?|suggestions?|recommendations?|request|food|one|"
    r"ده|دي|الوجبه|وجبه|وجبتي|الاقتراح|اقتراح|الاكل|الاكله|اخر)\s*)+"
)
_ATE = re.compile(
    r"\bwhat (?:did|have|had) i (?:eat|eaten|ate|had|have|drunk|drink)\b|\bwhat i ate\b|"
    r"\b(?:show|list) (?:me )?my meals\b|\b(?:how much|how many calories) (?:did|have) i\b|\bmy meals today\b|"
    r"(?:اكلت|شربت|كلت) (?:ايه|كام)|وجباتي|\b(?:akalt|kalt) (?:eh|eih)\b"
)
_WHAT = re.compile(
    r"\bwhat (?:should|can|could|do|shall|may|would) i (?:eat|have|cook|make)\b|\bwhat to (?:eat|cook)\b|"
    r"\b(?:suggest|recommend)\b|\bmeal ideas?\b|\b(?:i'm|im|i am) (?:so |very )?hungry\b|\bsomething to eat\b|"
    r"\bwhat's for (?:breakfast|lunch|dinner)\b|"
    r"(?<!\w)(?:اكل|ناكل|اتغدي|اتعشي|افطر|اطبخ) ايه|(?<!\w)ايه (?:اكل|اكله)(?!\w)|اقترح|رشح|(?<!\w)جعان|"
    r"\b(?:akol|akl|2akol) (?:eh|eih)\b|\bga3an"
)
_OTHERS = re.compile(
    rf"^(?:and |so )?(?:can|could|may|should|is it (?:ok|okay|fine|safe) for) (?:my \w+|he|she|they|a \w+|the \w+)"
    rf"(?: to)? {_EAT}\b|"
    r"(?:ينفع|ممكن|يقدر|تقدر|هل) (?:ابني|بنتي|امي|ابويا|بابا|ماما|اخويا|اختي|جوزي|مراتي|الطفل|البيبي|صاحبي)"
)
_FOOD = (
    re.compile(rf"^.*?\b(?:can|could|may|should|shall) i (?:please |still |also )?{_EAT} (.+)"),
    re.compile(
        r"\b(?:am i|is it|it's|its) (?:allowed|ok|okay|fine|safe|alright|all right)(?: for me)?(?: if i| to)? "
        rf"{_EAT} (.+)"
    ),
    re.compile(rf"\bwhy (?:can't|cannot|shouldn't|can not) i {_EAT} (.+)"),
    re.compile(rf"^(?:is|are) (.+?) (?:ok|okay|safe|fine|allowed|bad|dangerous|good)(?: for me| to {_EAT})?$"),
    re.compile(r"^(?:and )?(?:what|how) about (.+)"),
    re.compile(r"^check (.+)"),
    re.compile(
        r"(?:^|\s)(?:هو |هل )?(?:ينفع|ينفعلي|اقدر|ممكن|عادي|مسموح|يجوز|هينفع|يمكنني|يمكن|استطيع)"
        r"(?: ليا| لي)?(?: ان| اني)? (?:اكل|اشرب|اجرب|ادوق|اتناول) (.+)"
    ),
    re.compile(r"^(?:هو |هي |هل )?(\S.*?) (?:ينفع|تنفع|مسموح|ممنوع|عادي|مضر|كويس|امان|امن)\w*(?: ليا| لي| عليا)?$"),
    re.compile(r"^(?:طب |طيب )?و?(?:ايه رايك في|ماذا عن) (.+)"),
    re.compile(r"\b(?:yenfa3|ynfa3|yinfa3|momken|mumkin|a2dar|a'dar) (?:a?kol|2akol|akl|ashrab) (.+)"),
)
_MEDICINE = re.compile(
    r"\b(?:can|should|may|must|how|when|what|do|is)\b.*\b(?:take|taking|stop|skip|double|dose|dosage|medicines?|"
    r"medications?|pills?|tablets?)\b|"
    r"جرعه|(?:اخد|ااخد|اوقف|ابطل|اشيل) (?:ال)?(?:دوا|ادويه|علاج|حبايه|حبوب|برشام)|"
    r"(?:ينفع|ممكن|امتي|اقدر) (?:اخد|اوقف|ابطل) "
)
_HELP = re.compile(
    r"^(?:help|hi|hello|hey|good (?:morning|evening|afternoon)|thanks|thank you|start|menu|salam|ahlan|"
    r"what can you do|what do you do|who are you|how does this work|"
    r"مساعده|ساعدني|اهلا|اهلا وسهلا|السلام عليكم|سلام|مرحبا|ازيك|هاي|صباح الخير|مساء الخير|شكرا|بتعمل ايه|"
    r"تقدر تعمل ايه|انت مين)(?: (?:you|there|me|please))?$"
)
_MEAL = re.compile(
    r"^(?:today |just now |النهارده )?"
    r"(?:(?:and )?i (?:just |have |also )?(?:ate|had|eaten|drank)|i've (?:eaten|had)|just had|ate|"
    r"(?:for )?(?:my )?(?:breakfast|lunch|dinner|snack)(?: today)?(?: i (?:ate|had)| was|:| is)?|"
    r"(?:و)?(?:اكلت|كلت|فطرت|اتغديت|اتعشيت|شربت|تغديت|تعشيت)|"
    r"(?:ال)?(?:فطار|غدا|عشا)(?: كان|:)?|akalt|kalt|fetert|etghadeet|et3asheet) (.+)"
)
MEAL_TYPES: tuple[tuple[str, MealType], ...] = (
    (r"\bbreakfast\b|فطار|فطرت|افطر|\bfetert\b|\bfetar\b", "breakfast"),
    (r"\blunch\b|غدا|غديت|اتغدي|\betghadeet\b|\bghada\b", "lunch"),
    (r"\bdinner\b|\bsupper\b|عشا|عشيت|اتعشي|\bet3asheet\b|\b3asha\b", "dinner"),
    (r"\bsnack\b|سناك|تصبيره", "snack"),
)

_EXTRA = re.compile(
    r"\s+(?:if|because|since|although|even though|while|when|as i|given|"
    r"لو|عشان|علشان|لان|لاني|وانا عندي|مع ان|رغم)(?:\s+|$).*$"
)
_TAIL = re.compile(
    r"\s+(?:today|tonight|now|please|tomorrow|again|too|at all|for (?:breakfast|lunch|dinner|a snack|me)|"
    r"(?:with|on|and) (?:my|the) (?:medicines?|medications?|pills?|meds|tablets?|allerg(?:y|ies))|"
    r"النهارده|دلوقتي|بليل|بكره|تاني|مع (?:ال)?(?:دوا|ادويه|علاج)\w*|مع ادويتي|لو سمحت|عادي|ولا لا|"
    r"(?:في|علي) (?:ال)?(?:فطار|غدا|عشا))$"
)
_HEAD = re.compile(
    r"^(?:some|a|an|the|any|more|few|little|bit of|lot of|of|eating|"
    r"(?:small |big |large )?(?:plate|cup|bowl|glass|slice|piece|handful|spoon)s? of|"
    r"شويه|حته|طبق|كوبايه|كوبايه من|قطعه|معلقه|واحد|اي)\s+"
)
_ANYTHING = re.compile(r"(?:any|some)thing(?: else)?|ايه|(?:اي )?حاجه")
_AMOUNT = re.compile(r"(?<![\w.])(\d+(?:\.\d+)?)\s*(g|gm|gr|grams?|جرام|جم|kg|كيلو|ml|مل)?(?:\s+of)?(?![\w.])")
_AND = re.compile(r"\s*(?:,|\+|&|/|;)\s*|\s+(?:and|with|or|plus|مع|او|وكمان)\s+|\s+و(?=[\u0600-\u06FF]{3,})\s*")


@dataclass(frozen=True)
class Asked:
    intent: Intent
    food: str | None = None  # the words that name the food, the meal, or what was eaten
    extra: bool = False  # the sentence also told something about the person ("... if I am allergic to sesame")
    meal_type: MealType | None = None


@dataclass(frozen=True)
class Portion:
    """One food named in a meal. `grams` only when the person said grams."""

    name: str
    grams: float | None = None
    words: str = ""  # the part as it was said, with its numbers


def tidy(name: str) -> str:
    """ "some tahini with my medicine today" -> "tahini"."""
    name = name.strip(" ?!.,:;\"'«»“”")
    before = None
    while before != name:
        before = name
        name = _HEAD.sub("", _TAIL.sub("", name)).strip(" ?!.,")
    return name


def split_foods(text: str) -> list[Portion]:
    out = []
    for part in _AND.split(text):
        if not part or not part.strip():
            continue
        grams, words = None, part.strip()
        m = _AMOUNT.search(part)
        if m:
            if m[2] in ("g", "gm", "gr", "gram", "grams", "جرام", "جم"):
                grams = float(m[1])
            part = f"{part[: m.start()]} {part[m.end() :]}"
        name = tidy(" ".join(part.split()))
        if name:
            out.append(Portion(name, grams if grams and 0 < grams <= 5000 else None, words))
    return out


def as_written(name: str, text: str) -> str:
    """The user's own spelling of a cleaned name: "طحينه" -> "طحينة"."""
    written: dict[str, str] = {}
    for token in re.findall(r"[^\s،,;:?؟!.\"«»“”]+", text):
        written.setdefault(clean(token), token)
        if token.startswith("و") and len(token) > 3:
            written.setdefault(clean(token[1:]), token[1:])
    return " ".join(written.get(w, w) for w in name.split())


def meal_type_of(t: str) -> MealType | None:
    return next((kind for words, kind in MEAL_TYPES if re.search(words, t)), None)


def read(text: str) -> Asked:
    """The first pattern that fits. Order matters: "why can't I eat tahini" is a question about tahini."""
    t = clean(text).strip(" ?!.")
    if not t or _HELP.match(t):
        return Asked("help")
    if _OTHERS.search(t):
        return Asked("someone_else")
    if _WHY.search(t):
        for pattern in _WHY_WHAT:
            m = pattern.search(t)
            if m and not _IT.fullmatch(m[1].strip()):
                return Asked("why_blocked", food=tidy(m[1]))
        return Asked("why_blocked")
    if _ATE.search(t):
        return Asked("ate_today")
    if _WHAT.search(t):
        return Asked("what_to_eat", meal_type=meal_type_of(t))
    if not NOT_MINE.search(t) and not NOT_DONE.search(t):
        meal = _MEAL.match(t)
        if meal and not text.strip().endswith(("?", "؟")):
            return Asked("record", food=meal[1], meal_type=meal_type_of(t))
    for pattern in _FOOD:
        m = pattern.search(t)
        if m:
            rest = _EXTRA.sub("", m[1])
            food = tidy(rest)
            if _ANYTHING.fullmatch(food):
                return Asked("what_to_eat", meal_type=meal_type_of(t))
            if food:
                return Asked("can_i_eat", food=food, extra=rest != m[1])
    if _MEDICINE.search(t):
        return Asked("medicine_advice")
    return Asked("unclear")
