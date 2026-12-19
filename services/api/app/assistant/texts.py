"""Every sentence the assistant can say, in English and Egyptian Arabic (INC-07B).

A test scans this file: no sentence calls a food or a meal "safe" (product rule 2) and none promises an outcome.
"""

from typing import Any

from app.safety.checks import Check

TEXTS: dict[str, tuple[str, str]] = {
    "help": (
        "I can check a food against your allergies and medicines, find a meal, explain why a meal was held back, show "
        "what you ate, and add records. Nothing is saved until you tap Save.",
        "أقدر أراجع أكلة على حساسيتك وأدويتك، وأدورلك على وجبة، وأشرحلك ليه وجبة اتمنعت، وأوريك أكلت إيه، وأضيف "
        "تسجيلات. مفيش حاجة بتتحفظ غير لما تدوس Save.",
    ),
    "unclear": (
        "I am not sure what you mean, so I did nothing. Pick one of these, or say it another way.",
        "مش متأكد قصدك إيه، فمعملتش حاجة. اختار حاجة من دول، أو قولها بطريقة تانية.",
    ),
    "someone_else": (
        "I only know your own record, so I cannot check a food for someone else.",
        "أنا أعرف تسجيلاتك إنت بس، فمقدرش أراجع أكل لحد تاني.",
    ),
    "medicine_advice": (
        "I do not advise on taking, stopping or timing a medicine. Ask your pharmacist or doctor. The Medicines screen "
        "shows the label text for the products you confirmed.",
        "مقدرش أنصحك تاخد دوا أو توقفه أو تاخده إمتى. اسأل الصيدلي أو الدكتور. شاشة الأدوية فيها كلام النشرة للمنتجات "
        "اللي أكدتها.",
    ),
    # ---- can I eat this ----
    "refused": ("No to {food}: it does not fit your record.", "لأ: {food} مش مناسب لتسجيلاتك."),
    "not_cleared": ("I cannot clear {food} for you.", "مقدرش أأكد إن {food} مناسب ليك."),
    "not_finished": (
        "I could not finish checking {food}, so I have no answer. Try again in a moment.",
        "معرفتش أكمل مراجعة {food}، فمعنديش إجابة. جرب تاني كمان شوية.",
    ),
    "nothing_found": (
        "I found nothing in your record against {food}.",
        "ملقتش في تسجيلاتك حاجة ضد {food}.",
    ),
    "matched": ("I checked it as “{name}” from the meal catalogue.", "راجعته على إنه «{name}» من كتالوج الوجبات."),
    "kg_only": (
        "I do not have a full ingredient list for {food}: it is not in the meal catalogue.",
        "{food} مش في كتالوج الوجبات، فمعنديش مكوناته كاملة.",
    ),
    "scope": (
        "I checked your recorded allergies, medicines and food rules only, not the amount, your daily limits or your "
        "health conditions.",
        "راجعت الحساسية والأدوية وقواعد الأكل المسجلة عندك بس، مش الكمية ولا حدودك اليومية ولا حالتك الصحية.",
    ),
    "only_record": (
        "I use only what is saved in your record. If you just told me something new, add it there first.",
        "بستخدم بس اللي محفوظ في تسجيلاتك. لو قلتلي حاجة جديدة دلوقتي، ضيفها هناك الأول.",
    ),
    "medicine_not_saved": (
        "{name} is not among your current medicines, so I did not check it. Add it, then ask again.",
        "{name} مش من أدويتك الحالية، فمراجعتوش. ضيفه واسأل تاني.",
    ),
    "which_food": (
        "“{food}” can mean more than one food. Which one do you mean?",
        "«{food}» ممكن تكون أكتر من أكلة. تقصد أنهي واحدة؟",
    ),
    "unknown_food": (
        "I do not know “{food}”, and I do not guess a food. Try its simple name.",
        "معرفش «{food}»، ومش بخمن الأكل. جرب اسمه البسيط.",
    ),
    "unknown_options": (
        "I do not know “{food}”, and I do not guess a food. Did you mean one of these?",
        "معرفش «{food}»، ومش بخمن الأكل. تقصد حاجة من دول؟",
    ),
    "library_down": (
        "My food library is not available now, so I cannot check “{food}”. Try again in a moment.",
        "مكتبة الأكل مش متاحة دلوقتي، فمقدرش أراجع «{food}». جرب تاني كمان شوية.",
    ),
    "too_many_foods": ("I check up to {n} foods at a time.", "براجع لحد {n} أكلات في المرة."),
    "rule_broken": ("A dietary rule you recorded excludes {food}.", "{food} مش ماشي مع قاعدة أكل مسجلة عندك."),
    "disliked": ("You recorded that you do not like it.", "مسجل إنك مش بتحبه."),
    "dietitian_rejected": ("A dietitian rejected this meal for you.", "أخصائي تغذية رفض الوجبة دي ليك."),
    "rules_not_checked": (
        "I could not check it against your dietary rules.",
        "مقدرتش أراجعه على قواعد الأكل المسجلة عندك.",
    ),
    # ---- what should I eat ----
    "ask_meal": (
        "I can look for a catalogue meal and check it against your record. It opens in Suggest.",
        "أقدر أدورلك على وجبة من الكتالوج وأراجعها على تسجيلاتك. هتفتح في شاشة Suggest.",
    ),
    "need_profile": (
        "Your profile is empty, so there is nothing to check meals against. Fill it in first.",
        "ملفك فاضي، فمفيش حاجة أراجع عليها الوجبات. املاه الأول.",
    ),
    # ---- why was this blocked ----
    "why_none": (
        "You have not asked for a meal yet, so nothing was blocked.",
        "لسه مطلبتش وجبة، فمفيش حاجة اتمنعت.",
    ),
    "why_working": ("Your last request is still being checked.", "آخر طلب ليك لسه بيتراجع."),
    "why_held": ("Your last request ended without a meal.", "آخر طلب ليك خلص من غير وجبة."),
    "why_released": (
        "Your last request was not blocked: {meal} passed the checks.",
        "آخر طلب ليك متمنعش: {meal} عدت من المراجعات.",
    ),
    "why_outdated": (
        "Your last suggestion, {meal}, is outdated because your record changed. Ask again for a new check.",
        "آخر اقتراح ليك، {meal}، بقى قديم لأن تسجيلاتك اتغيرت. اطلب تاني عشان تتراجع من جديد.",
    ),
    "why_checks": ("Checks on {meal}:", "المراجعات على {meal}:"),
    "why_left_out": ("Meals left out:", "وجبات اتشالت:"),
    "why_one": ("{meal} was left out:", "{meal} اتشالت:"),
    "why_more": ("{n} more are listed in Suggest.", "وفيه {n} كمان في شاشة Suggest."),
    "RULE_EXCLUDED": ("{meal}: {reason}", "{meal}: مش ماشية مع قاعدة أكل مسجلة عندك."),
    "REJECTED": ("{meal}: {reason}", "{meal}: أخصائي تغذية رفضها ليك."),
    "RANKED_OUT": ("{meal}: {reason}", "{meal}: فيها حاجة مسجل إنك مش بتحبها."),
    "BLOCKED": ("{meal}: {reason}", "{meal}: مراجعة الحساسية أو الحدود اليومية منعتها."),
    "NOT_CLEARED": ("{meal}: {reason}", "{meal}: فيها مراجعة مقدرتش تتأكد."),
    # ---- what did I eat ----
    "ate_nothing": ("No meals are recorded for {day}.", "مفيش وجبات متسجلة {day}."),
    "ate_head": ("Recorded for {day}:", "المتسجل {day}:"),
    "ate_energy": ("Energy: {kcal} kcal.", "الطاقة: {kcal} سعر حراري."),
    "ate_energy_part": (
        "Energy: at least {kcal} kcal. Some foods have no value.",
        "الطاقة: على الأقل {kcal} سعر حراري. فيه أكل ملوش قيمة.",
    ),
    "ate_energy_unknown": ("Energy: unknown.", "الطاقة: غير معروفة."),
    "ate_other_day": (
        "I show today and yesterday. Older days are in the Log.",
        "بوريك النهارده وامبارح. الأقدم في السجل.",
    ),
    "today": ("today", "النهارده"),
    "yesterday": ("yesterday", "امبارح"),
    # ---- records ----
    "save_this": ("This is what I understood. Nothing is saved yet.", "ده اللي فهمته. لسه مفيش حاجة اتحفظت."),
    "save_meal": (
        "These are the foods I found. Set the amounts, then save. Nothing is saved yet.",
        "ده الأكل اللي لقيته. اظبط الكميات وبعدين احفظ. لسه مفيش حاجة اتحفظت.",
    ),
    "dish_portions": (
        "The amounts for {meal} are typical portions from the meal catalogue. Change them to what you ate.",
        "كميات {meal} دي حصة معتادة من كتالوج الوجبات. غيرها للي أكلته.",
    ),
    "meal_unknown": ("I did not find “{food}”, so I left it out.", "ملقتش «{food}»، فمحطتوش."),
    "meal_other_day": (
        "For a meal that was not today, use the form, so its time is right.",
        "لو الوجبة مش النهارده، استخدم النموذج عشان وقتها يبقى صح.",
    ),
    "meal_not_found": (
        "I did not find these foods. Search for them on the meal form.",
        "ملقتش الأكل ده. دور عليه في نموذج الوجبة.",
    ),
    "to_allergies": (
        "Allergies decide what can be suggested, so they are entered on their own screen.",
        "الحساسية بتحدد إيه اللي ممكن يتقترح، فبتتسجل في شاشتها.",
    ),
    "to_medicines": (
        "Medicines need the exact product, so they are entered on their own screen.",
        "الأدوية محتاجة المنتج بالظبط، فبتتسجل في شاشتها.",
    ),
    "record_unsure": (
        "I am not sure what to record. Say what you did and how much, or use the form.",
        "مش متأكد أسجل إيه. قول عملت إيه وقد إيه، أو استخدم النموذج.",
    ),
    # ---- general questions ----
    "general_label": ("General information, written by a language model:", "معلومات عامة، كتبها نموذج لغوي:"),
    "general_off": (
        "I do not answer general questions here. I can check foods against your record.",
        "مش بجاوب أسئلة عامة هنا. أقدر أراجع الأكل على تسجيلاتك.",
    ),
    "general_failed": ("I have no answer to that now.", "معنديش إجابة على ده دلوقتي."),
    # ---- buttons ----
    "b_allergies": ("Open allergies", "افتح الحساسية"),
    "b_medications": ("Open medicines", "افتح الأدوية"),
    "b_about": ("Open your profile", "افتح ملفك"),
    "b_preferences": ("Open food preferences", "افتح تفضيلات الأكل"),
    "b_suggest": ("Open Suggest", "افتح Suggest"),
    "b_log": ("Open the log", "افتح السجل"),
    "b_add_meal": ("Add a meal", "أضف وجبة"),
    "b_add_record": ("Use a form", "استخدم نموذج"),
    "b_ask": ("Find a meal", "دور على وجبة"),
    # ---- ready-made questions ----
    "q_eat": ("What should I eat?", "آكل إيه؟"),
    "q_can": ("Can I eat tahini?", "ينفع آكل طحينة؟"),
    "q_ate": ("What did I eat today?", "أكلت إيه النهارده؟"),
    "q_why": ("Why was this blocked?", "ليه اتمنعت؟"),
    "q_can_food": ("Can I eat {food}?", "ينفع آكل {food}؟"),
}

# Arabic wording of the check results. The checks write English; their result, rule and numbers stay the same.
CHECKS_AR: dict[tuple[str, str, str | None], str] = {
    ("allergies", "FAILED", "R1"): "{food} مرتبط بحساسية {allergen} المسجلة عندك.",
    ("allergies", "UNRESOLVED", None): "الحساسية عندك مش متسجلة. الخانة الفاضية معناها «غير معروف»، مش «مفيش».",
    (
        "allergies",
        "UNRESOLVED",
        "R10",
    ): "عندك حساسية مسجلة بره الـ٩ مجموعات اللي المكتبة بتغطيها، فمفيش أكل يتراجع عليها.",
    ("allergies", "UNRESOLVED", "R9"): "فيه مكون متوقع بس ومش مؤكد، وممكن يكون له علاقة بحساسية مسجلة.",
    ("allergies", "UNRESOLVED", "R2"): "{food} ممكن يكون فيه مسبب حساسية مش ظاهر، فمقدرش أستبعده.",
    ("allergies", "NOT_APPLICABLE", None): "إنت مسجل إن معندكش حساسية.",
    (
        "allergies",
        "PASSED",
        None,
    ): "مفيش مكون مرتبط في المكتبة بالحساسية المسجلة عندك. ده مبني على قائمة مكونات الكتالوج، "
    "واختلاط الأكل في المطبخ مش معروف.",
    ("medicines", "NOT_APPLICABLE", None): "مفيش دوا أو مكمل غذائي مسجل.",
    ("medicines", "NOT_APPLICABLE", "R12"): "الدوا المسجل مش بيتاخد بالفم، فأدلة الأكل مش بتنطبق عليه.",
    ("medicines", "UNRESOLVED", "R8"): "فيه دوا مسجل معرفتوش، ومش بخمن. اكتب المادة الفعالة.",
    ("medicines", "UNRESOLVED", "R6"): "اختار المنتج بالظبط لدواك. تعليمات النشرة بتختلف من منتج للتاني.",
    ("medicines", "UNRESOLVED", "R11"): "نشرة المنتج المختار مش بتاعة الدوا المسجل.",
    (
        "medicines",
        "UNRESOLVED",
        "R3",
    ): "فيه دراسات على البشر للأكل ده مع دوا من أدويتك ({records}). لازم صيدلي أو دكتور يراجعها.",
    ("medicines", "UNRESOLVED", None): "فيه دوا مسجل المكتبة مش بتغطيه (بتغطي ٨ أدوية)، فمينفعش أراجع الأكل عليه.",
    ("medicines", "PASSED", "R5"): "المكتبة مفيهاش دراسة على البشر لأدويتك مع المكونات دي. هي بتغطي ٨ أدوية وعينة من "
    "الدراسات بس، فده مش دليل إن مفيش تداخل.",
    ("clinical_limits", "FAILED", None): "مع أكل النهارده، الوجبة بتعدي حد يومي للصوديوم أو الطاقة.",
    ("clinical_limits", "UNRESOLVED", None): "فيه معلومة ناقصة أو حالة صحية مسجلة، فمقدرش أقارن بالحدود اليومية.",
    (
        "clinical_limits",
        "PASSED",
        None,
    ): "مع أكل النهارده، الوجبة جوه الحدود اليومية اللي اتراجعت. الملح المضاف مش محسوب.",
    ("foods_known", "PASSED", None): "كل المكونات معروفة.",
    ("foods_known", "UNRESOLVED", None): "فيه مكون مش معروف.",
    ("twin_version", "PASSED", None): "تسجيلاتك متغيرتش وقت المراجعة.",
    ("twin_version", "UNRESOLVED", None): "تسجيلاتك اتغيرت وقت المراجعة.",
}
CHECK_ERROR = "المراجعة دي مكملتش، فملهاش نتيجة."


ALLERGENS_AR = {
    "milk": "اللبن", "egg": "البيض", "fish": "السمك", "shellfish": "المحار والجمبري", "crustacean": "الجمبري والقشريات",
    "tree nut": "المكسرات", "peanut": "الفول السوداني", "wheat": "القمح", "soy": "الصويا", "sesame": "السمسم",
}  # fmt: skip


def allergen_ar(name: str) -> str:
    """The 9 groups of the graph in Arabic; another name stays as it is."""
    key = name.casefold()
    return next((ar for en, ar in ALLERGENS_AR.items() if key.startswith(en)), name)


def say(name: str, language: str, /, **values: Any) -> str:
    return TEXTS[name][language == "ar"].format(**values)


def check_text(check: Check, language: str, food: str) -> str:
    """The check's own words in English; the same result in Arabic."""
    if language != "ar":
        return check.text[:1].upper() + check.text[1:]
    template = arabic(check.check_type, check.result, check.rule)
    if template is None:
        return check.text
    allergens = " و".join(dict.fromkeys(allergen_ar(e["allergen"]) for e in check.evidence if "allergen" in e))
    return template.format(food=food, allergen=allergens, records=len(check.evidence))


def arabic(check_type: str, result: str, rule: str | None) -> str | None:
    if result == "ERROR":
        return CHECK_ERROR
    return CHECKS_AR.get((check_type, result, rule)) or CHECKS_AR.get((check_type, result, None))
