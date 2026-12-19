"""A language model for general nutrition questions only (INC-07B). Off by default (LLM_ENABLED=false).

It receives the question text and nothing else: no name, id, record or earlier message. A question that mentions the
person, a health matter, a medicine or a number is not sent. An answer that holds a number or a judgement is thrown
away. Nothing it says is saved or reaches a check, and neither the question nor the answer is logged.
"""

import logging
import re
from typing import Protocol

import httpx

from app.core.config import Settings

log = logging.getLogger("humantwin.assistant")

_TOPIC = re.compile(
    r"\b(?:fib(?:re|er)|proteins?|carbs?|carbohydrates?|fats?|vitamins?|minerals?|iron|calcium|sodium|salt|sugars?|"
    r"potassium|magnesium|zinc|calories?|kcal|nutrients?|nutrition|antioxidants?|omega|cholesterol|whole ?grains?|"
    r"legumes?|probiotics?|hydration|starch|digestion|balanced diet|mediterranean diet)\b|"
    r"الياف|بروتين|كربوهيدرات|نشويات|دهون|فيتامين|معادن|حديد|كالسيوم|صوديوم|الملح|سكريات|السكر|بوتاسيوم|سعرات|"
    r"سعر حراري|مضادات الاكسده|اوميجا|كوليسترول|حبوب كامله|بقوليات|قيمه غذائيه|عناصر غذائيه"
)
_QUESTION = re.compile(
    r"\?|^(?:what|why|how|which|where|when|is|are|do|does|explain|tell me)\b|"
    r"^(?:ايه|يعني ايه|ليه|ازاي|هل|فين|امتي|اشرح|قولي)(?!\w)|(?:يعني ايه|ايه هو|ايه هي)"
)
# Anything about a person, a health matter, a medicine or an amount stays with the fixed rules
_PERSONAL = re.compile(
    r"[0-9@]|\b(?:i|i'm|im|i've|me|my|mine|we|our|us|he|she|his|her|him|they|their|son|daughter|child(?:ren)?|kids?|baby|"
    r"mother|father|mom|mum|dad|wife|husband|brother|sister|friend|pregnan\w*|breastfeed\w*|allerg\w*|intoleran\w*|"
    r"medic\w*|drugs?|pills?|tablets?|dos(?:e|es|age)|insulin|diabet\w*|cancer|kidney|liver|heart|blood|pressure|disease|"
    r"disorder|syndrome|symptoms?|pain|sick|ill|illness|treat\w*|cures?|heal\w*|interact\w*|safe\w*|danger\w*|harm\w*|"
    r"toxic|how much|how many|lose weight|weight loss)\b|"
    r"(?<!\w)(?:انا|عندي|ليا|عليا|بتاعي|بتاعتي|اقدر|ينفع|اكل|اشرب|اخد|وزني|جسمي|ابني|بنتي|امي|ابويا|مراتي|جوزي|اخويا|اختي|"
    r"كام|قد ايه|الم)(?!\w)|حامل|رضاع|حساسي|دوا|ادويه|حبوب منع|جرعه|انسولين|سكري|سرطان|كلي|كبد|قلب|ضغط|مرض|اعراض|وجع|"
    r"علاج|امان|امن|خطر|مضر|تخسيس"
)
_NOT_ALLOWED = re.compile(
    r"[0-9٠-٩۰-۹%٪]|\bsafe\w*|\byou will\b|\byou should\b|\bguarantee\w*|\bcures?\b|\bdos(?:e|es|age)\b|"
    r"آمن|امان|أمان|هتخس|لازم",
    re.IGNORECASE,
)
MAX_ANSWER = 700

PROMPT = """You answer one general question about nutrition in two or three short sentences of plain text. \
Reply in the language of the question; for Arabic use simple Egyptian Arabic. Explain only what a nutrient or food \
group is or does. Never give a number, amount, percentage, dose, diagnosis, treatment or personal advice. Never call a \
food safe or unsafe and never promise a result. If the question asks for any of these, or is not about nutrition, \
reply only: NONE"""


def is_general(cleaned: str) -> bool:
    """`cleaned` is the sentence after quick_add.clean()."""
    return bool(_QUESTION.search(cleaned) and _TOPIC.search(cleaned) and not _PERSONAL.search(cleaned))


def other_words(cleaned: str) -> list[str]:
    """Words that are not a nutrition topic: the caller makes sure none of them is a medicine."""
    return [w for w in re.findall(r"[^\W\d_]{4,}", cleaned) if not _TOPIC.fullmatch(w)]


def usable(answer: str) -> str | None:
    text = " ".join(answer.split())
    if not text or text.strip(".").upper() == "NONE" or len(text) > MAX_ANSWER or _NOT_ALLOWED.search(text):
        return None
    return text


class ILanguageModelGateway(Protocol):
    async def answer(self, question: str) -> str | None: ...


class ChatModelGateway:
    """The provider and model set for the assistant: ollama (this computer) or groq (free tier, cloud)."""

    def __init__(self, settings: Settings) -> None:
        self.s = settings

    async def answer(self, question: str) -> str | None:
        """The model's words, or None when there is no usable answer. Never raises."""
        s = self.s
        messages = [{"role": "system", "content": PROMPT}, {"role": "user", "content": question}]
        try:
            async with httpx.AsyncClient(timeout=s.assistant_timeout_s) as http:
                if s.llm_provider == "groq":
                    r = await http.post(
                        f"{s.groq_base_url.rstrip('/')}/chat/completions",
                        headers={"Authorization": f"Bearer {s.llm_api_key or s.groq_api_key}"},
                        json={
                            "model": s.llm_model or s.groq_model, "temperature": 0, "max_completion_tokens": 400,
                            "messages": messages,
                        },
                    )  # fmt: skip
                    r.raise_for_status()
                    return usable(str(r.json()["choices"][0]["message"]["content"]))
                r = await http.post(
                    f"{(s.ollama_url or 'http://localhost:11434').rstrip('/')}/api/chat",
                    json={
                        "model": s.llm_model or s.ollama_model, "messages": messages, "stream": False, "think": False,
                        "keep_alive": "30m", "options": {"temperature": 0, "num_predict": 400},
                    },
                )  # fmt: skip
                r.raise_for_status()
                return usable(str(r.json()["message"]["content"]))
        except (httpx.HTTPError, ValueError, KeyError, IndexError, TypeError) as exc:
            log.warning("assistant model failed", extra={"event": "assistant_model_failed", "why": type(exc).__name__})
            return None
