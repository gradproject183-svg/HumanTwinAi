"""Quick add and the assistant: understand a sentence. Nothing is saved here; the text is never stored or logged."""

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any, Literal

from fastapi import APIRouter
from pydantic import AwareDatetime, BaseModel, Field, TypeAdapter, ValidationError

from app.assistant.intents import Intent
from app.assistant.reply import answer
from app.assistant.understand import understand
from app.auth import ratelimit
from app.auth.deps import DB, Me
from app.common.errors import ApiError, ErrorBody
from app.records.daily import RecordIn

router = APIRouter(prefix="/api/v1/assistant", tags=["assistant"])
ERRORS: dict[int | str, dict[str, Any]] = {401: {"model": ErrorBody}, 422: {"model": ErrorBody}}
_RECORDS: TypeAdapter[list[RecordIn]] = TypeAdapter(list[RecordIn])


class QuickAddIn(BaseModel):
    text: str = Field(min_length=1, max_length=300, examples=["I slept 6 hours", "مشيت ٣٠ دقيقة"])
    local_time: AwareDatetime = Field(description="The phone's clock with its UTC offset")


class QuickAddOut(BaseModel):
    language: Literal["en", "ar"]
    records: list[RecordIn] = Field(description="A proposal. Send it to POST /daily-records once the user agrees")
    hint: Literal["meal", "allergy", "medicine"] | None = Field(description="The screen this belongs to instead")
    read_by: Literal["rules", "model"] = Field(description="Whether a language model read the sentence")
    message: str | None = Field(description="Why nothing is proposed, in the language of the sentence")


@router.post("/quick-add", response_model=QuickAddOut, responses=ERRORS)
async def quick_add(body: QuickAddIn, me: Me) -> QuickAddOut:
    """Understand a sentence: fixed rules, then the language model if one is set up. Saves nothing.

    The model gets only the sentence. Every number it returns must be in the sentence, or nothing is proposed.
    """
    if abs(body.local_time - datetime.now(UTC)) > timedelta(days=1):
        raise ApiError(422, "validation_error", "The device clock differs too much from the server.", "local_time")
    await ratelimit.limit_quick_add(me.user_id)
    found = await understand(body.text, body.local_time)
    try:
        records = _RECORDS.validate_python(found.records)
    except ValidationError as exc:
        reason = str(exc.errors()[0]["msg"]).removeprefix("Value error, ")
        return QuickAddOut(language=found.language, records=[], hint=None, read_by=found.read_by, message=reason)
    return QuickAddOut(
        language=found.language, records=records, hint=found.hint, read_by=found.read_by, message=found.reason
    )


# ---- the assistant (contract C3, INC-07B) -------------------------------------------------------------------------


class MessageIn(BaseModel):
    text: str = Field(min_length=1, max_length=300, examples=["Can I eat tahini?", "آكل إيه؟"])
    lang: Literal["en", "ar"] | None = Field(None, description="Language of the answer; default: that of the text")
    local_time: AwareDatetime = Field(description="The phone's clock with its UTC offset")


class ActionOut(BaseModel):
    type: Literal["open_screen", "ask_recommendation"]
    target: str | None = Field(
        description="open_screen: allergies, medications, about, preferences, suggest, log, add_meal or add_record. "
        "ask_recommendation: the meal type for POST /recommendations, or null when none was named"
    )
    label: str


class AnswerSourceOut(BaseModel):
    name: str
    url: str


class FoodCheckOut(BaseModel):
    food: str | None
    check_type: Literal["foods_known", "allergies", "medicines", "clinical_limits", "twin_version"]
    result: Literal["PASSED", "FAILED", "UNRESOLVED", "NOT_APPLICABLE", "ERROR"]
    rule: str | None = Field(description="Knowledge graph rule (R1-R12), when one decided")
    text: str


class MealFoodOut(BaseModel):
    food_id: uuid.UUID
    fdc_id: str
    name: str
    source_url: str


class MealProposalItemOut(BaseModel):
    said: str = Field(description="The user's words")
    grams: float | None = Field(description="Null when no amount is known: the user sets it")
    grams_from: Literal["user", "catalogue"] | None = Field(
        description="Said by the user, or a typical catalogue portion"
    )
    food: MealFoodOut | None = Field(description="Filled only when the words name exactly one food")
    options: list[MealFoodOut]


class MealProposalOut(BaseModel):
    meal_type: Literal["breakfast", "lunch", "dinner", "snack"] | None
    items: list[MealProposalItemOut]


class MessageOut(BaseModel):
    reply: str
    language: Literal["en", "ar"]
    intent: Intent
    proposals: list[RecordIn] = Field(description="Send to POST /daily-records once the user taps Save")
    meal: MealProposalOut | None = Field(description="Send to POST /meals once the user set the amounts and taps Save")
    actions: list[ActionOut]
    checks: list[FoodCheckOut] = Field(description="The fixed checks the answer rests on")
    sources: list[AnswerSourceOut]
    suggestions: list[str] = Field(description="Messages to offer as buttons")
    used_llm: bool = Field(description="True only for a general answer written by a language model")
    twin_version: int | None = Field(description="The twin version the answer was checked against")


@router.post("/messages", response_model=MessageOut, responses=ERRORS)
async def message(body: MessageIn, me: Me, db: DB) -> MessageOut:
    """One message, one answer from the user's record, the knowledge graph and the fixed checks. Saves nothing."""
    if abs(body.local_time - datetime.now(UTC)) > timedelta(days=1):
        raise ApiError(422, "validation_error", "The device clock differs too much from the server.", "local_time")
    await ratelimit.limit_quick_add(me.user_id)
    r = await answer(db, me, body.text, body.local_time, body.lang)
    try:
        proposals = _RECORDS.validate_python(r.records)
    except ValidationError as exc:
        proposals, r.lines, r.meal = [], [str(exc.errors()[0]["msg"]).removeprefix("Value error, ")], None
    return MessageOut.model_validate(
        {
            "reply": "\n".join(r.lines), "language": r.language, "intent": r.intent, "proposals": proposals,
            "meal": r.meal, "actions": r.actions, "checks": r.checks, "sources": r.sources,
            "suggestions": r.suggestions, "used_llm": r.used_llm, "twin_version": r.twin_version,
        }
    )  # fmt: skip
