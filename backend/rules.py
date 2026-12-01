"""Deterministic machine-to-manual routing. No AI, no guessing."""

from dataclasses import dataclass
from enum import Enum
from typing import Optional


class RouteStatus(Enum):
    MATCH = "MATCH"
    AMBIGUOUS = "AMBIGUOUS"
    ESCALATE = "ESCALATE"


class RevisionStatus(Enum):
    APPROVED = "approved"
    SUPERSEDED = "superseded"


@dataclass(frozen=True)
class RevisionRule:
    manual_id: str
    model: str
    revision: str
    status: RevisionStatus
    min_year: Optional[int]
    max_year: Optional[int]

    def applies_to(self, year: int) -> bool:
        if self.min_year is not None and year < self.min_year:
            return False
        if self.max_year is not None and year > self.max_year:
            return False
        return True


# Boundary rule for AX-200: Rev B's manual drain covers build years up to and
# including 2020; Rev C's electronic drain covers 2021 onward. The boundary
# falls BETWEEN 2020 and 2021 — no overlap, no gap — so a unit built in 2020
# routes to B and a unit built in 2021 routes to C, deterministically.
RULES: tuple[RevisionRule, ...] = (
    RevisionRule("ax200_rev_a", "AX-200", "A", RevisionStatus.SUPERSEDED, None, None),
    RevisionRule("ax200_rev_b", "AX-200", "B", RevisionStatus.APPROVED, None, 2020),
    RevisionRule("ax200_rev_c", "AX-200", "C", RevisionStatus.APPROVED, 2021, None),
)


# Plausibility floors sit on the MODEL, not any single revision. Rev B has no
# lower bound so a vision model that misreads "2020" as "1990" on a nameplate
# would otherwise route silently to Rev B. The floor is a sanity check on the
# physical machine's build year — AX-200 production began in 2015, so anything
# older than that is almost certainly an OCR error on the year digits and
# should go to a human, not to a revision lookup.
PLAUSIBILITY_FLOORS: dict[str, int] = {
    "AX-200": 2015,
}


@dataclass(frozen=True)
class RouteResult:
    status: RouteStatus
    manual_id: Optional[str] = None
    revision: Optional[str] = None
    reason: Optional[str] = None


def match(
    model: str,
    year: Optional[int],
    rules: tuple[RevisionRule, ...] = RULES,
    floors: dict[str, int] = PLAUSIBILITY_FLOORS,
) -> RouteResult:
    """Route (model, year) to exactly one approved revision.

    MATCH      — one approved revision covers (model, year).
    AMBIGUOUS  — two or more approved revisions cover it; rules table has an
                 overlap a human must resolve.
    ESCALATE   — year missing, year below the model's plausibility floor,
                 model unknown, or no approved revision covers the year.
                 Never guess.
    """
    if year is None:
        return RouteResult(RouteStatus.ESCALATE, reason="missing_build_year")

    model_rules = [r for r in rules if r.model == model]
    if not model_rules:
        return RouteResult(RouteStatus.ESCALATE, reason="unknown_model")

    # Plausibility floor is checked AFTER confirming the model is known (so an
    # unknown model still escalates as unknown_model) and BEFORE any revision
    # matching, so a misread year never silently matches an open-ended rev.
    floor = floors.get(model)
    if floor is not None and year < floor:
        return RouteResult(RouteStatus.ESCALATE, reason="implausible_build_year")

    # Drop superseded BEFORE matching the year. A superseded revision that
    # happens to cover the year must never be returned, even as a fallback.
    approved = [r for r in model_rules if r.status is RevisionStatus.APPROVED]
    if not approved:
        return RouteResult(RouteStatus.ESCALATE, reason="no_approved_revision")

    candidates = [r for r in approved if r.applies_to(year)]
    if not candidates:
        return RouteResult(RouteStatus.ESCALATE, reason="year_out_of_range")
    if len(candidates) > 1:
        overlap = ",".join(sorted(r.revision for r in candidates))
        return RouteResult(
            RouteStatus.AMBIGUOUS,
            reason=f"overlapping_revisions:{overlap}",
        )
    chosen = candidates[0]
    return RouteResult(
        RouteStatus.MATCH,
        manual_id=chosen.manual_id,
        revision=chosen.revision,
    )
