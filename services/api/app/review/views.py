"""What a review and a shared suggestion look like, for the person and for the dietitian.

A check or a reason can name an allergy, a medicine or a logged meal. The person always sees everything. A dietitian
sees such a detail only when that part is shared too; the check and its result stay visible either way.
"""

import uuid
from collections.abc import Collection
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Dietitian, ProfessionalReview
from app.nutrition.schemas import TotalsOut
from app.recommend.router import CheckOut, RecommendationOut, SentenceOut, SuggestedItemOut, _rule_text
from app.review.service import outdated_reason

Decision = Literal["approve", "revise", "reject"]
RevisionStatus = Literal["RELEASED", "WITHHELD", "NEEDS_INFORMATION", "INCOMPLETE", "OUTDATED"]
NOT_SHARED = "The details rest on records that are not shared with you."
PERSONAL = ("profile", "meals", "daily_records", "medications")
_CHECK_NEEDS: dict[str, tuple[str, ...]] = {
    "foods_known": (),
    "twin_version": (),
    "allergies": ("profile",),
    "medicines": ("medications",),
    "clinical_limits": ("profile", "meals"),
}


class RevisedMealOut(BaseModel):
    name: str
    items: list[SuggestedItemOut]
    totals: TotalsOut


class RevisionOut(BaseModel):
    status: RevisionStatus
    message: str | None
    note: str | None
    outdated_reason: str | None
    twin_version: int
    meal: RevisedMealOut | None = Field(description="Left out for the person when the checks did not clear it")
    checks: list[CheckOut]


class ReviewOut(BaseModel):
    review_id: uuid.UUID
    recommendation_id: uuid.UUID
    decision: Decision
    reason: str
    reviewed_at: datetime
    reviewer_name: str
    reviewer_license: str | None = Field(description="As entered by the dietitian; not verified")
    revision: RevisionOut | None
    earlier_attempts: int = Field(description="Earlier revisions the checks did not clear")


def _check(c: dict[str, Any]) -> CheckOut:
    return CheckOut(
        check_type=c["check_type"],
        result=c["result"],
        text=" ".join([c["text"], *c["notes"]]),
        rule=c["rule"],
        rule_text=_rule_text(c["rule"]),
        sources=c["sources"],
        queries_run=len(c["trace"]),
    )


def _limited_check(c: CheckOut, scopes: Collection[str]) -> CheckOut:
    if all(s in scopes for s in _CHECK_NEEDS[c.check_type]):
        return c
    return c.model_copy(update={"text": NOT_SHARED, "rule": None, "rule_text": None, "sources": [], "queries_run": 0})


async def review_out(
    db: AsyncSession, r: ProfessionalReview, user_id: uuid.UUID, scopes: Collection[str] | None = None
) -> ReviewOut:
    """`scopes` is None for the person themself."""
    d = await db.get(Dietitian, r.dietitian_id)
    assert d is not None
    revision = None
    if r.revision is not None:
        late = await outdated_reason(db, r, user_id)
        checks, message, note = [_check(c) for c in r.revision["checks"]], r.revision["message"], r.revision["note"]
        if scopes is not None:
            checks = [_limited_check(c, scopes) for c in checks]
            if "profile" not in scopes:
                message, note = (NOT_SHARED if message else None), None
            if late and not all(s in scopes for s in PERSONAL):
                late = "Something this revision was checked against has changed."
        cleared = r.revision["status"] == "RELEASED"
        revision = RevisionOut(
            status="OUTDATED" if late else r.revision["status"],
            message=message,
            note=note,
            outdated_reason=late,
            twin_version=r.revision["twin_version"],
            checks=checks,
            meal=r.revision["meal"] if cleared or scopes is not None else None,
        )
    return ReviewOut(
        review_id=r.review_id,
        recommendation_id=r.recommendation_id,
        decision=r.decision,
        reason=r.reason,
        reviewed_at=r.reviewed_at,
        reviewer_name=d.name,
        reviewer_license=d.license_number,
        revision=revision,
        earlier_attempts=len(r.attempts or []),
    )


def basis_needs(basis: str) -> set[str]:
    """The shared parts a sentence rests on. An unknown basis needs every part, so nothing slips through."""
    needs: set[str] = set()
    for part in basis.split(";"):
        kind, _, name = part.partition(":")
        if kind in ("catalogue", "source") or part in ("calculation:totals", "calculation:energy"):
            continue
        if kind == "check" and name in _CHECK_NEEDS:
            needs.update(_CHECK_NEEDS[name])
        elif part in ("calculation:day", "calculation:fibre", "twin:intake"):
            needs.add("meals")
        elif part == "twin:medications":
            needs.add("medications")
        elif part == "twin:lifestyle":
            needs.add("daily_records")
        elif kind == "twin":
            needs.add("profile")
        else:
            needs.update(PERSONAL)
    return needs


def limited(rec: RecommendationOut, scopes: Collection[str]) -> RecommendationOut:
    """The suggestion as a dietitian may see it with these shared parts."""
    everything = all(s in scopes for s in PERSONAL)
    checks = [_limited_check(c, scopes) for c in rec.checks]
    references = [r for r in rec.references if "profile" in scopes and (r.kind != "EER" or "daily_records" in scopes)]
    hidden = {(s.name, s.url) for c, shown in zip(rec.checks, checks, strict=True) if c is not shown for s in c.sources}
    hidden |= {(r.source.name, r.source.url) for r in rec.references if r not in references}

    def allowed(rows: list[SentenceOut]) -> list[SentenceOut]:
        return [s for s in rows if all(n in scopes for n in basis_needs(s.basis))]

    changed = "Something this suggestion was checked against has changed."
    return rec.model_copy(
        update={
            "checks": checks,
            "references": references,
            "reasons": allowed(rec.reasons),
            "limitations": allowed(rec.limitations),
            "timing": rec.timing if "medications" in scopes else [],
            "lifestyle": rec.lifestyle if "daily_records" in scopes else None,
            "considered": rec.considered if everything else [],
            "message": rec.message if everything or rec.message is None else NOT_SHARED,
            "fix": None,
            "outdated_reason": rec.outdated_reason if everything or rec.outdated_reason is None else changed,
            "feedback": rec.feedback.model_copy(update={"comment": None}) if rec.feedback else None,
            "sources": [s for s in rec.sources if (s.name, s.url) not in hidden],
        }
    )
