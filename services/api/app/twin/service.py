"""C4 Digital Twin (FR16, FR17, UC12): one new version per confirmed change, never a silent overwrite.

`record_change` rebuilds the twin snapshot from the user's current records. If nothing the twin holds actually
changed (for example a replayed request), no version is created. Otherwise version n+1 is stored with the full
snapshot, the reason and links to the records that caused it. The twin row is locked for the duration, so two
changes from the same user can never get the same version number.
"""

import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import (
    Allergy,
    CatalogueMeal,
    DailyRecord,
    DigitalTwin,
    Feedback,
    Goal,
    HealthCondition,
    HealthProfile,
    LabResult,
    Medication,
    Preference,
    RecommendedItem,
    TwinState,
    TwinStateSource,
    User,
)
from app.db.models.enums import PREFERENCE_TYPES
from app.nutrition.intake import recent_intake
from app.records.lifestyle import LIFESTYLE_DAYS, recent_lifestyle

SNAPSHOT_SCHEMA = 4  # 2: adds "intake" (INC-02); 3: "lifestyle" and "feedback" (INC-05); 4: person.pregnancy (INC-06)
FEEDBACK_KEPT = 50  # the newest answers the twin keeps


def _s(value: Any) -> Any:
    """JSON-stable scalar: decimals as text (no float drift), dates as ISO strings, unknown stays None."""
    if value is None:
        return None
    if isinstance(value, Decimal):
        return format(value.normalize(), "f")
    if isinstance(
        value, datetime
    ):  # one moment, one text: a new row still has the phone's offset, a loaded one has UTC
        return (value.astimezone(UTC) if value.tzinfo else value).isoformat()
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, uuid.UUID):
        return str(value)
    return value


async def latest_weight(db: AsyncSession, user_id: uuid.UUID) -> DailyRecord | None:
    row: DailyRecord | None = await db.scalar(
        select(DailyRecord)
        .where(
            DailyRecord.user_id == user_id,
            DailyRecord.record_type == "weight",
            DailyRecord.replaced_by.is_(None),
            DailyRecord.deleted_at.is_(None),
            DailyRecord.confirmation_status == "confirmed",
        )
        .order_by(DailyRecord.event_time.desc(), DailyRecord.entry_time.desc())
        .limit(1)
    )
    return row


async def build_snapshot(db: AsyncSession, user_id: uuid.UUID) -> dict[str, Any]:
    user = await db.get(User, user_id)
    profile = await db.scalar(select(HealthProfile).where(HealthProfile.user_id == user_id))
    assert user is not None and profile is not None
    pid = profile.profile_id
    weight = await latest_weight(db, user_id)

    allergies = (await db.scalars(select(Allergy).where(Allergy.profile_id == pid, Allergy.valid_to.is_(None)))).all()
    conditions = (
        await db.scalars(
            select(HealthCondition).where(HealthCondition.profile_id == pid, HealthCondition.valid_to.is_(None))
        )
    ).all()
    prefs = (
        await db.scalars(select(Preference).where(Preference.profile_id == pid, Preference.valid_to.is_(None)))
    ).all()
    goals = (await db.scalars(select(Goal).where(Goal.profile_id == pid, Goal.valid_to.is_(None)))).all()
    labs = (
        await db.scalars(select(LabResult).where(LabResult.profile_id == pid, LabResult.replaced_by.is_(None)))
    ).all()
    meds = (
        await db.scalars(select(Medication).where(Medication.user_id == user_id, Medication.replaced_by.is_(None)))
    ).all()

    return {
        "schema": SNAPSHOT_SCHEMA,
        "person": {
            "date_of_birth": _s(user.date_of_birth),
            "sex": user.gender,
            "height_cm": _s(user.height_cm),
            "weight_kg": _s(weight.value) if weight else None,
            "weight_measured_at": _s(weight.event_time) if weight else None,
            "pregnancy": profile.pregnancy_status,
        },
        "context": {"budget": profile.budget, "location": profile.location},
        "allergies": {
            "declared": profile.allergies_declared,
            "items": sorted(
                ({"allergen": a.allergen, "kg_group": a.kg_group, "status": a.match_status} for a in allergies),
                key=lambda x: str(x["allergen"]).casefold(),
            ),
        },
        "conditions": {
            "declared": profile.conditions_declared,
            "items": sorted((c.name for c in conditions), key=str.casefold),
        },
        "preferences": {t: sorted((p.value for p in prefs if p.type == t), key=str.casefold) for t in PREFERENCE_TYPES},
        "goals": sorted(
            (
                {
                    "goal_type": g.goal_type,
                    "target_value": _s(g.target_value),
                    "target_unit": g.target_unit,
                    "effective_date": _s(g.effective_date),
                    "target_date": _s(g.target_date),
                }
                for g in goals
            ),
            key=lambda x: (str(x["goal_type"]), str(x["effective_date"])),
        ),
        "labs": sorted(
            (
                {"test_name": lab.test_name, "value": _s(lab.value), "unit": lab.unit, "test_date": _s(lab.test_date)}
                for lab in labs
            ),
            key=lambda x: (str(x["test_name"]).casefold(), str(x["test_date"])),
        ),
        "medications": sorted(
            (
                {
                    "name": m.drug_name,
                    "drug_id": m.drug_id,
                    "status": m.matching_status,
                    "route": m.route,
                    "product_set_id": m.product_set_id,
                    "product_title": m.product_title,
                    "formulation": m.formulation,
                    "strength": m.strength,
                    "schedule": m.schedule,
                    "food_instructions": m.food_instructions,
                    "start_date": _s(m.start_date),
                    "end_date": _s(m.end_date),
                }
                for m in meds
            ),
            key=lambda x: (str(x["name"]).casefold(), str(x["product_set_id"])),
        ),
        "intake": await recent_intake(db, user_id),
        "lifestyle": await recent_lifestyle(db, user_id),
        "feedback": await recent_feedback(db, user_id),
    }


async def recent_feedback(db: AsyncSession, user_id: uuid.UUID) -> list[dict[str, Any]]:
    """The user's current answers on suggestions, newest first. The written comment stays out of the snapshot."""
    rows = await db.execute(
        select(Feedback, CatalogueMeal.catalogue_meal_id, CatalogueMeal.name)
        .join(RecommendedItem, RecommendedItem.recommendation_id == Feedback.recommendation_id)
        .join(CatalogueMeal, CatalogueMeal.catalogue_meal_id == RecommendedItem.catalogue_meal_id)
        .where(Feedback.user_id == user_id, Feedback.replaced_by.is_(None))
        .order_by(Feedback.event_time.desc(), Feedback.feedback_id)
        .limit(FEEDBACK_KEPT)
    )
    return [
        {
            "recommendation_id": str(f.recommendation_id),
            "catalogue_meal_id": str(meal_id),
            "meal": name,
            "answer": f.adherence_status,
            "reasons": f.reason.split(",") if f.reason else [],
            "rating": f.rating,
            "event_time": _s(f.event_time),
        }
        for f, meal_id, name in rows.all()
    ]


def _current_form(old: dict[str, Any]) -> dict[str, Any]:
    """An older snapshot in today's layout, so a section added later is not mistaken for a change of the user's."""
    empty = {"lifestyle": {"window_days": LIFESTYLE_DAYS, "days": {}}, "feedback": []}
    person = {"pregnancy": "unknown", **old.get("person", {})}
    return {**empty, **old, "person": person, "schema": SNAPSHOT_SCHEMA}


@dataclass(frozen=True)
class Source:
    record_type: str
    record_id: uuid.UUID


async def get_twin(db: AsyncSession, user_id: uuid.UUID, *, lock: bool = False) -> DigitalTwin:
    query = select(DigitalTwin).where(DigitalTwin.user_id == user_id)
    twin = await db.scalar(query.with_for_update() if lock else query)
    if twin is None:  # accounts made before INC-01 have no twin row yet
        twin = DigitalTwin(twin_id=uuid.uuid4(), user_id=user_id, current_version=0)
        db.add(twin)
        await db.flush()
    return twin


async def latest_state(db: AsyncSession, twin_id: uuid.UUID) -> TwinState | None:
    state: TwinState | None = await db.scalar(
        select(TwinState).where(TwinState.twin_id == twin_id).order_by(TwinState.version.desc()).limit(1)
    )
    return state


async def record_change(
    db: AsyncSession, user_id: uuid.UUID, reason: str, sources: list[Source], *, force: bool = False
) -> TwinState | None:
    """Create the next twin version if the user's records changed what the twin holds; else return None.

    `force` is for confirmed records that are a change by themselves even when the summary looks the same (a meal
    edited on a day older than the intake window). Replays never reach here: run_once returns the stored response.
    """
    twin = await get_twin(db, user_id, lock=True)
    await db.flush()  # make the records added in this transaction visible to the snapshot queries
    snapshot = await build_snapshot(db, user_id)
    previous = await latest_state(db, twin.twin_id)
    if previous is not None and _current_form(previous.snapshot) == snapshot and not force:
        return None
    state = TwinState(
        state_id=uuid.uuid4(),
        twin_id=twin.twin_id,
        version=twin.current_version + 1,
        snapshot=snapshot,
        reason=reason,
    )
    db.add(state)
    await db.flush()
    seen: set[tuple[str, uuid.UUID]] = set()
    for src in sources:
        if (src.record_type, src.record_id) not in seen:
            seen.add((src.record_type, src.record_id))
            db.add(TwinStateSource(state_id=state.state_id, record_type=src.record_type, record_id=src.record_id))
    twin.current_version = state.version
    await db.flush()
    from app.recommend.service import mark_outdated  # here, not at the top: that module reads the twin

    await mark_outdated(db, user_id, state)
    return state


# ---- "What changed" between two snapshots (twin history, FR35) -------------------------------------------------

LABELS = {
    "date_of_birth": "Date of birth",
    "sex": "Sex",
    "height_cm": "Height (cm)",
    "weight_kg": "Weight (kg)",
    "pregnancy": "Pregnancy or breastfeeding",
    "budget": "Budget",
    "location": "Location",
}


def _change(section: str, kind: str, label: str, before: Any = None, after: Any = None) -> dict[str, Any]:
    return {"section": section, "change": kind, "label": label, "before": before, "after": after}


def _keyed(
    section: str, old: list[dict[str, Any]], new: list[dict[str, Any]], key: tuple[str, ...], label: str
) -> list[dict[str, Any]]:
    def k(x: dict[str, Any]) -> tuple[Any, ...]:
        return tuple(x.get(f) for f in key)

    o, n = {k(x): x for x in old}, {k(x): x for x in new}
    out = []
    for kk in n.keys() - o.keys():
        out.append(_change(section, "added", str(n[kk][label]), after=n[kk]))
    for kk in o.keys() - n.keys():
        out.append(_change(section, "removed", str(o[kk][label]), before=o[kk]))
    for kk in n.keys() & o.keys():
        if n[kk] != o[kk]:
            out.append(_change(section, "changed", str(n[kk][label]), before=o[kk], after=n[kk]))
    return sorted(out, key=lambda c: (c["change"], c["label"]))


def diff(old: dict[str, Any] | None, new: dict[str, Any]) -> list[dict[str, Any]]:
    """Readable list of what differs. The first version lists what it was created with."""
    old = old or {}
    out: list[dict[str, Any]] = []
    for section in ("person", "context"):
        before, after = old.get(section, {}), new.get(section, {})
        for field in LABELS:
            if field == "pregnancy" and (before.get(field) or "unknown") == after.get(field, "unknown"):
                continue  # not asked before INC-06: "not recorded" and "unknown" are the same answer
            if field in after and before.get(field) != after.get(field):
                out.append(_change(section, "changed", LABELS[field], before.get(field), after.get(field)))
    for section in ("allergies", "conditions"):
        before, after = old.get(section, {}), new.get(section, {})
        # a section not yet in the twin counts as "unknown", so a first version made by a meal lists no
        # "unknown -> unknown" allergy or condition change
        if before.get("declared", "unknown") != after.get("declared", "unknown"):
            out.append(_change(section, "changed", "Declared", before.get("declared"), after.get("declared")))
        if section == "allergies":
            out += _keyed(section, before.get("items", []), after.get("items", []), ("allergen",), "allergen")
        else:
            b, a = set(before.get("items", [])), set(after.get("items", []))
            out += [_change(section, "added", x, after=x) for x in sorted(a - b)]
            out += [_change(section, "removed", x, before=x) for x in sorted(b - a)]
    before_p, after_p = old.get("preferences", {}), new.get("preferences", {})
    for t in PREFERENCE_TYPES:
        b, a = set(before_p.get(t, [])), set(after_p.get(t, []))
        out += [_change("preferences", "added", f"{t}: {x}", after=x) for x in sorted(a - b)]
        out += [_change("preferences", "removed", f"{t}: {x}", before=x) for x in sorted(b - a)]
    out += _keyed("goals", old.get("goals", []), new.get("goals", []), ("goal_type", "effective_date"), "goal_type")
    out += _keyed("labs", old.get("labs", []), new.get("labs", []), ("test_name", "test_date"), "test_name")
    out += _keyed("medications", old.get("medications", []), new.get("medications", []), ("name", "start_date"), "name")
    out += _intake_diff(old.get("intake", {}), new.get("intake", {}))
    out += _days_diff("lifestyle", old.get("lifestyle", {}), new.get("lifestyle", {}), lambda day: day)
    out += _feedback_diff(old.get("feedback", []), new.get("feedback", []))
    return out


def _feedback_diff(old: list[dict[str, Any]], new: list[dict[str, Any]]) -> list[dict[str, Any]]:
    before = {f["recommendation_id"]: f for f in old}
    return [
        _change("feedback", "changed" if f["recommendation_id"] in before else "added", f["meal"],
                before.get(f["recommendation_id"]), f)
        for f in new
        if before.get(f["recommendation_id"]) != f
    ]  # fmt: skip


def _intake_diff(old: dict[str, Any], new: dict[str, Any]) -> list[dict[str, Any]]:
    def brief(day: dict[str, Any] | None) -> dict[str, Any] | None:
        if day is None:
            return None
        return {"meals": day["meals"], "energy_kcal": day["nutrients"].get("energy_kcal"), "complete": day["complete"]}

    return _days_diff("intake", old, new, brief)


def _days_diff(
    section: str, old: dict[str, Any], new: dict[str, Any],
    brief: Callable[[dict[str, Any] | None], dict[str, Any] | None],
) -> list[dict[str, Any]]:  # fmt: skip
    before, after = old.get("days", {}), new.get("days", {})
    out = []
    for d in sorted(set(before) | set(after), reverse=True):
        b, a = before.get(d), after.get(d)
        if b == a:
            continue
        if b is None and a is not None and d < min(before, default=d):
            continue  # an older day re-entering the window is not a change
        if a is None and b is not None and d < min(after, default=d):
            continue  # a day leaving the window is not a change
        kind = "added" if b is None else "removed" if a is None else "changed"
        out.append(_change(section, kind, d, brief(b), brief(a)))
    return out
