"""C3 profile (UC02, UC03, FR02-FR05, UI01). Every confirmed change goes through the twin (FR16).

Corrections keep history: removed allergies, conditions, preferences and goals get `valid_to`; a corrected lab
result points to its replacement. Nothing is overwritten silently (FR17).
"""

import asyncio
import uuid
from datetime import UTC, date, datetime
from typing import Any

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.deps import DB, Me
from app.common.errors import ApiError, ErrorBody
from app.common.idempotency import require_idempotency_key, run_once
from app.db.models import (
    Allergy,
    DailyRecord,
    Goal,
    HealthCondition,
    HealthProfile,
    LabResult,
    Preference,
    User,
)
from app.db.models.enums import PREFERENCE_TYPES
from app.kg.bridge import get_allergens, get_kg
from app.profile.schemas import (
    AllergyOut,
    ConditionOut,
    ConflictOut,
    DeclaredList,
    GoalIn,
    GoalOut,
    GoalSavedOut,
    LabIn,
    LabOut,
    LabSavedOut,
    PreferenceOut,
    ProfileIn,
    ProfileOut,
    SavedOut,
    TwinRef,
    WeightOut,
)
from app.safety.signature import mentions
from app.twin.service import Source, get_twin, latest_state, latest_weight, record_change

router = APIRouter(prefix="/api/v1/profile", tags=["profile"])
ERRORS: dict[int | str, dict[str, Any]] = {
    400: {"model": ErrorBody},
    401: {"model": ErrorBody},
    404: {"model": ErrorBody},
    409: {"model": ErrorBody},
    422: {"model": ErrorBody},
}


def _now() -> datetime:
    return datetime.now(UTC)


async def health_profile(db: AsyncSession, user_id: uuid.UUID) -> HealthProfile:
    profile = await db.scalar(select(HealthProfile).where(HealthProfile.user_id == user_id))
    if profile is None:
        profile = HealthProfile(profile_id=uuid.uuid4(), user_id=user_id)
        db.add(profile)
        await db.flush()
    return profile


def _num(value: Any) -> float | None:
    return None if value is None else float(value)


def _goal_out(g: Goal) -> GoalOut:
    return GoalOut(
        goal_id=g.goal_id,
        goal_type=g.goal_type,
        target_value=_num(g.target_value),
        target_unit=g.target_unit,
        effective_date=g.effective_date,
        target_date=g.target_date,
    )


def _lab_out(lab: LabResult) -> LabOut:
    return LabOut(
        lab_result_id=lab.lab_result_id,
        test_name=lab.test_name,
        value=float(lab.value),
        unit=lab.unit,
        test_date=lab.test_date,
    )


def _conflicts(likes: list[str], allergies: list[Allergy]) -> list[ConflictOut]:
    """Liked foods that match a recorded allergy, by name ("peanut butter") or in the knowledge graph ("shrimp")."""
    if not likes or not allergies:
        return []
    table, kg = get_allergens(), get_kg()
    words = {a.allergen: [a.allergen, *(w for w, g in table.aliases.items() if g == a.kg_group)] for a in allergies}
    linked: dict[str, set[str]] = {}
    groups = sorted({a.kg_group for a in allergies if a.kg_group})
    if kg.ok and groups:
        items = [{"name": x, "status": "predicted"} for x in likes]
        found = kg.check_meal({"person": {"allergies": groups}, "meal": {"items": items}})["allergy"]
        for m in found["potential_matches"] + found["confirmed_matches"]:
            linked.setdefault(likes[int(m["path"].split("[")[1].split("]")[0])], set()).add(m["id"])
    return [
        ConflictOut(food=food, allergen=a.allergen)
        for food in likes
        for a in allergies
        if a.kg_group in linked.get(food, ()) or any(mentions(w, [food]) for w in words[a.allergen])
    ]


async def load_profile(db: AsyncSession, user_id: uuid.UUID) -> ProfileOut:
    user = await db.get(User, user_id)
    assert user is not None
    profile = await health_profile(db, user_id)
    pid = profile.profile_id
    allergens = get_allergens()
    allergies = (
        await db.scalars(
            select(Allergy).where(Allergy.profile_id == pid, Allergy.valid_to.is_(None)).order_by(Allergy.created_at)
        )
    ).all()
    conditions = (
        await db.scalars(
            select(HealthCondition)
            .where(HealthCondition.profile_id == pid, HealthCondition.valid_to.is_(None))
            .order_by(HealthCondition.created_at)
        )
    ).all()
    prefs = (
        await db.scalars(
            select(Preference)
            .where(Preference.profile_id == pid, Preference.valid_to.is_(None))
            .order_by(Preference.created_at)
        )
    ).all()
    goals = (
        await db.scalars(
            select(Goal).where(Goal.profile_id == pid, Goal.valid_to.is_(None)).order_by(Goal.effective_date)
        )
    ).all()
    labs = (
        await db.scalars(
            select(LabResult)
            .where(LabResult.profile_id == pid, LabResult.replaced_by.is_(None))
            .order_by(LabResult.test_date.desc())
        )
    ).all()
    weight = await latest_weight(db, user_id)
    twin = await get_twin(db, user_id)
    state = await latest_state(db, twin.twin_id)

    unknown = [
        label
        for label, value in (
            ("date_of_birth", user.date_of_birth),
            ("sex", user.gender),
            ("height_cm", user.height_cm),
            ("weight_kg", weight),
        )
        if value is None
    ]
    if profile.allergies_declared == "unknown":
        unknown.append("allergies")
    if profile.conditions_declared == "unknown":
        unknown.append("conditions")
    if not goals:
        unknown.append("goal")

    likes = [p.value for p in prefs if p.type == "like"]
    conflicts = await asyncio.to_thread(_conflicts, likes, list(allergies))

    return ProfileOut(
        user_id=user.user_id,
        name=user.name,
        email=user.email,
        date_of_birth=user.date_of_birth,
        sex=user.gender,
        pregnancy=profile.pregnancy_status,
        height_cm=_num(user.height_cm),
        weight=WeightOut(record_id=weight.record_id, value_kg=float(weight.value), measured_at=weight.event_time)
        if weight is not None and weight.value is not None
        else None,
        budget=profile.budget,
        location=profile.location,
        allergies_declared=profile.allergies_declared,
        allergies=[
            AllergyOut(
                allergy_id=a.allergy_id,
                allergen=a.allergen,
                kg_group=a.kg_group,
                kg_group_name=allergens.groups.get(a.kg_group) if a.kg_group else None,
                match_status=a.match_status,
                checkable=a.match_status == "MATCHED",
            )
            for a in allergies
        ],
        conditions_declared=profile.conditions_declared,
        conditions=[ConditionOut(condition_id=c.condition_id, name=c.name) for c in conditions],
        preferences={
            t: [
                PreferenceOut(preference_id=p.preference_id, value=p.value, is_mandatory=p.is_mandatory)
                for p in prefs
                if p.type == t
            ]
            for t in PREFERENCE_TYPES
        },
        goals=[_goal_out(g) for g in goals],
        labs=[_lab_out(lab) for lab in labs],
        conflicts=conflicts,
        unknown=unknown,
        twin=TwinRef(current_version=twin.current_version, updated_at=state.timestamp if state else None),
    )


class AllergenGroupOut(BaseModel):
    id: str
    name: str
    aliases: list[str] = Field(description="Names the knowledge graph matches to this group (normalised)")


@router.get("/allergens", response_model=list[AllergenGroupOut])
async def allergen_groups() -> list[AllergenGroupOut]:
    """The knowledge graph's 9 allergen groups. An allergy outside them is kept but cannot be checked (R10).
    Reference data, no personal content, so no sign-in needed."""
    table = get_allergens()
    names: dict[str, list[str]] = {g: [] for g in table.groups}
    for alias, group in table.aliases.items():
        names[group].append(alias)
    return [AllergenGroupOut(id=g, name=n, aliases=sorted(names[g])) for g, n in table.groups.items()]


@router.get("", response_model=ProfileOut, responses=ERRORS)
async def get_profile(me: Me, db: DB) -> ProfileOut:
    """The signed-in user's profile. Fields not given yet are listed in `unknown`."""
    return await load_profile(db, me.user_id)


async def _replace_allergies(
    db: AsyncSession, profile: HealthProfile, body: DeclaredList, sources: list[Source]
) -> None:
    profile.allergies_declared = body.declared
    current = (
        await db.scalars(select(Allergy).where(Allergy.profile_id == profile.profile_id, Allergy.valid_to.is_(None)))
    ).all()
    wanted = {x.casefold(): x for x in body.items}
    for a in current:
        if a.allergen.casefold() not in wanted:
            a.valid_to = _now()
            sources.append(Source("allergy", a.allergy_id))
    have = {a.allergen.casefold() for a in current}
    table = get_allergens()
    for key, name in wanted.items():
        if key not in have:
            group = table.match(name)
            row = Allergy(
                allergy_id=uuid.uuid4(),
                profile_id=profile.profile_id,
                allergen=name,
                kg_group=group,
                match_status="MATCHED" if group else "UNSUPPORTED",
            )
            db.add(row)
            sources.append(Source("allergy", row.allergy_id))


async def _replace_conditions(
    db: AsyncSession, profile: HealthProfile, body: DeclaredList, sources: list[Source]
) -> None:
    profile.conditions_declared = body.declared
    current = (
        await db.scalars(
            select(HealthCondition).where(
                HealthCondition.profile_id == profile.profile_id, HealthCondition.valid_to.is_(None)
            )
        )
    ).all()
    wanted = {x.casefold(): x for x in body.items}
    for c in current:
        if c.name.casefold() not in wanted:
            c.valid_to = _now()
            sources.append(Source("health_condition", c.condition_id))
    have = {c.name.casefold() for c in current}
    for key, name in wanted.items():
        if key not in have:
            row = HealthCondition(condition_id=uuid.uuid4(), profile_id=profile.profile_id, name=name)
            db.add(row)
            sources.append(Source("health_condition", row.condition_id))


async def _replace_preferences(
    db: AsyncSession, profile: HealthProfile, given: dict[str, list[str]], sources: list[Source]
) -> None:
    current = (
        await db.scalars(
            select(Preference).where(Preference.profile_id == profile.profile_id, Preference.valid_to.is_(None))
        )
    ).all()
    for ptype, values in given.items():
        wanted = {v.casefold(): v for v in values}
        mine = [p for p in current if p.type == ptype]
        for p in mine:
            if p.value.casefold() not in wanted:
                p.valid_to = _now()
                sources.append(Source("preference", p.preference_id))
        have = {p.value.casefold() for p in mine}
        for key, value in wanted.items():
            if key not in have:
                row = Preference(
                    preference_id=uuid.uuid4(),
                    profile_id=profile.profile_id,
                    type=ptype,
                    value=value,
                    is_mandatory=ptype == "dietary_rule",
                )
                db.add(row)
                sources.append(Source("preference", row.preference_id))


@router.put("", response_model=SavedOut, responses=ERRORS)
async def save_profile(body: ProfileIn, me: Me, db: DB) -> SavedOut:
    """Save any part of the profile. One request makes at most one new twin version; sending the same values
    again makes none. Allergies: `unknown` (blank), `none` (explicit) or `listed` with names."""
    user = await db.get(User, me.user_id)
    assert user is not None
    profile = await health_profile(db, me.user_id)
    sent = body.model_fields_set
    sources: list[Source] = []

    basics = {"name": "name", "date_of_birth": "date_of_birth", "sex": "gender", "height_cm": "height_cm"}
    if any(f in sent for f in basics):
        for field, column in basics.items():
            if field in sent:
                setattr(user, column, getattr(body, field))
        sources.append(Source("user", user.user_id))
    for field in ("budget", "location"):
        if field in sent:
            value = getattr(body, field)
            setattr(profile, field, value.strip() or None if isinstance(value, str) else None)
            sources.append(Source("health_profile", profile.profile_id))
    if body.pregnancy is not None or body.sex == "male":
        profile.pregnancy_status = "unknown" if body.sex == "male" else body.pregnancy or "unknown"
        sources.append(Source("health_profile", profile.profile_id))
    if body.weight_kg is not None:
        last = await latest_weight(db, me.user_id)
        measured = body.weight_measured_at or _now()
        same = last is not None and last.value == body.weight_kg and body.weight_measured_at in (None, last.event_time)
        if not same:  # resending the same weight adds no measurement
            row = DailyRecord(
                record_id=uuid.uuid4(),
                user_id=me.user_id,
                record_type="weight",
                value=body.weight_kg,
                unit="kg",
                event_time=measured,
                local_date=measured.date(),
                source="manual",
                confirmation_status="confirmed",
            )
            db.add(row)
            sources.append(Source("daily_record", row.record_id))
    if body.allergies is not None:
        await _replace_allergies(db, profile, body.allergies, sources)
        sources.append(Source("health_profile", profile.profile_id))
    if body.conditions is not None:
        await _replace_conditions(db, profile, body.conditions, sources)
        sources.append(Source("health_profile", profile.profile_id))
    if body.preferences is not None:
        given = {k: v for k, v in body.preferences.model_dump().items() if v is not None}
        await _replace_preferences(db, profile, given, sources)

    state = await record_change(db, me.user_id, "Profile updated", sources)
    await db.commit()
    return SavedOut(twin_version=state.version if state else None, profile=await load_profile(db, me.user_id))


# ---- Goals (FR04): a revision ends the old goal and starts a new one, so history is kept ----------------------


async def _my_goal(db: AsyncSession, user_id: uuid.UUID, goal_id: uuid.UUID) -> Goal:
    profile = await health_profile(db, user_id)
    goal = await db.scalar(
        select(Goal).where(Goal.goal_id == goal_id, Goal.profile_id == profile.profile_id, Goal.valid_to.is_(None))
    )
    if goal is None:
        raise ApiError(404, "not_found", "No current goal with this ID.")
    return goal


def _new_goal(profile_id: uuid.UUID, body: GoalIn) -> Goal:
    return Goal(
        goal_id=uuid.uuid4(),
        profile_id=profile_id,
        goal_type=body.goal_type,
        target_value=body.target_value,
        target_unit=body.target_unit,
        effective_date=body.effective_date or date.today(),
        target_date=body.target_date,
    )


@router.post("/goals", status_code=201, response_model=GoalSavedOut, responses=ERRORS)
async def add_goal(body: GoalIn, me: Me, db: DB, key: str = Depends(require_idempotency_key)) -> GoalSavedOut:
    async def work() -> GoalSavedOut:
        profile = await health_profile(db, me.user_id)
        goal = _new_goal(profile.profile_id, body)
        db.add(goal)
        state = await record_change(db, me.user_id, "Goal added", [Source("goal", goal.goal_id)])
        return GoalSavedOut(
            twin_version=state.version if state else None,
            goal=_goal_out(goal),
            profile=await load_profile(db, me.user_id),
        )

    return await run_once(
        db, user_id=me.user_id, endpoint="POST /profile/goals", key=key,
        payload=body.model_dump(mode="json"), model=GoalSavedOut, work=work,
    )  # fmt: skip


@router.put("/goals/{goal_id}", response_model=GoalSavedOut, responses=ERRORS)
async def revise_goal(goal_id: uuid.UUID, body: GoalIn, me: Me, db: DB) -> GoalSavedOut:
    """Revise a goal: the old one is kept in history (ended now) and the new one applies from its date."""
    old = await _my_goal(db, me.user_id, goal_id)
    new = _new_goal(old.profile_id, body)
    if (new.goal_type, new.target_value, new.target_unit, new.target_date) == (
        old.goal_type, old.target_value, old.target_unit, old.target_date
    ):  # fmt: skip
        return GoalSavedOut(twin_version=None, goal=_goal_out(old), profile=await load_profile(db, me.user_id))
    old.valid_to = _now()
    db.add(new)
    state = await record_change(
        db, me.user_id, "Goal revised", [Source("goal", old.goal_id), Source("goal", new.goal_id)]
    )
    await db.commit()
    return GoalSavedOut(
        twin_version=state.version if state else None, goal=_goal_out(new), profile=await load_profile(db, me.user_id)
    )


@router.delete("/goals/{goal_id}", response_model=SavedOut, responses=ERRORS)
async def end_goal(goal_id: uuid.UUID, me: Me, db: DB) -> SavedOut:
    """End a goal. It stays in history."""
    goal = await _my_goal(db, me.user_id, goal_id)
    goal.valid_to = _now()
    state = await record_change(db, me.user_id, "Goal ended", [Source("goal", goal.goal_id)])
    await db.commit()
    return SavedOut(twin_version=state.version if state else None, profile=await load_profile(db, me.user_id))


# ---- Lab results (FR02): value, unit and date always together; a correction keeps the old row -------------------


@router.post("/labs", status_code=201, response_model=LabSavedOut, responses=ERRORS)
async def add_lab(body: LabIn, me: Me, db: DB, key: str = Depends(require_idempotency_key)) -> LabSavedOut:
    async def work() -> LabSavedOut:
        profile = await health_profile(db, me.user_id)
        lab = LabResult(lab_result_id=uuid.uuid4(), profile_id=profile.profile_id, **body.model_dump())
        db.add(lab)
        state = await record_change(db, me.user_id, "Lab result added", [Source("lab_result", lab.lab_result_id)])
        return LabSavedOut(
            twin_version=state.version if state else None, lab=_lab_out(lab), profile=await load_profile(db, me.user_id)
        )

    return await run_once(
        db, user_id=me.user_id, endpoint="POST /profile/labs", key=key,
        payload=body.model_dump(mode="json"), model=LabSavedOut, work=work,
    )  # fmt: skip


@router.put("/labs/{lab_result_id}", response_model=LabSavedOut, responses=ERRORS)
async def correct_lab(lab_result_id: uuid.UUID, body: LabIn, me: Me, db: DB) -> LabSavedOut:
    """Correct a lab result. The old value is kept and points to the correction."""
    profile = await health_profile(db, me.user_id)
    old = await db.scalar(
        select(LabResult).where(
            LabResult.lab_result_id == lab_result_id,
            LabResult.profile_id == profile.profile_id,
            LabResult.replaced_by.is_(None),
        )
    )
    if old is None:
        raise ApiError(404, "not_found", "No current lab result with this ID.")
    if (old.test_name, old.value, old.unit, old.test_date) == (body.test_name, body.value, body.unit, body.test_date):
        return LabSavedOut(twin_version=None, lab=_lab_out(old), profile=await load_profile(db, me.user_id))
    new = LabResult(lab_result_id=uuid.uuid4(), profile_id=profile.profile_id, **body.model_dump())
    db.add(new)
    await db.flush()
    old.replaced_by = new.lab_result_id
    state = await record_change(
        db,
        me.user_id,
        "Lab result corrected",
        [Source("lab_result", old.lab_result_id), Source("lab_result", new.lab_result_id)],
    )
    await db.commit()
    return LabSavedOut(
        twin_version=state.version if state else None, lab=_lab_out(new), profile=await load_profile(db, me.user_id)
    )
