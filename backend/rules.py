"""Deterministic machine-to-manual routing. No AI, no guessing."""

import re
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


# AX-200 boundary: the drain assembly was swapped as a running cut-in during
# 2021. Rev B's year range therefore extends through 2021 (so both B and C
# claim 2021) and the SERIAL_SPLITS table below picks which one applies for
# any given 2021 unit: serial < 4400 -> Rev B, serial >= 4400 -> Rev C.
# A 2021 unit with no legible serial routes to AMBIGUOUS, by design.
# Years outside 2021 are decided by year alone, no serial required.
RULES: tuple[RevisionRule, ...] = (
    RevisionRule("ax200_rev_a", "AX-200", "A", RevisionStatus.SUPERSEDED, None, None),
    RevisionRule("ax200_rev_b", "AX-200", "B", RevisionStatus.APPROVED, None, 2021),
    RevisionRule("ax200_rev_c", "AX-200", "C", RevisionStatus.APPROVED, 2021, None),
)


# Serial-split table: {model: (year, threshold, below_revision, at_or_above_revision)}
# Consulted only when year-matching alone returns more than one candidate,
# i.e. at a running-cut-in boundary. Serial is parsed with _parse_serial.
SERIAL_SPLITS: dict[str, tuple[int, int, str, str]] = {
    "AX-200": (2021, 4400, "B", "C"),
}


_SERIAL_DIGITS = re.compile(r"(\d{3,})")


def _parse_serial(serial: Optional[str]) -> Optional[int]:
    """Extract the first run of 3+ digits from a serial string, as int.
    Returns None for None, empty, or no digit run — those all mean
    'unparseable', which escalates to AMBIGUOUS at a split boundary."""
    if serial is None:
        return None
    m = _SERIAL_DIGITS.search(serial)
    if m is None:
        return None
    try:
        return int(m.group(1))
    except ValueError:
        return None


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
    serial: Optional[str] = None,
    rules: tuple[RevisionRule, ...] = RULES,
    floors: dict[str, int] = PLAUSIBILITY_FLOORS,
    splits: dict[str, tuple[int, int, str, str]] = SERIAL_SPLITS,
) -> RouteResult:
    """Route (model, year, serial) to exactly one approved revision.

    MATCH      — one approved revision covers it.
    AMBIGUOUS  — two or more approved revisions cover it, and either no
                 serial-split rule applies or the serial is unparseable.
    ESCALATE   — year missing, year below the model's plausibility floor,
                 model unknown, or no approved revision covers the year.
                 Never guess.

    Serial is only consulted when the year alone yields more than one
    approved candidate (a production-cut-in boundary). All other years
    decide on year alone, so callers that don't know the serial still get
    a correct MATCH outside the boundary year.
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
        split = splits.get(model)
        if split is not None and split[0] == year:
            _, threshold, below_rev, atabove_rev = split
            serial_n = _parse_serial(serial)
            if serial_n is None:
                return RouteResult(
                    RouteStatus.AMBIGUOUS,
                    reason=f"serial_required_for_{year}",
                )
            target_rev = below_rev if serial_n < threshold else atabove_rev
            for r in candidates:
                if r.revision == target_rev:
                    return RouteResult(
                        RouteStatus.MATCH,
                        manual_id=r.manual_id,
                        revision=r.revision,
                    )
            # Only reachable if SERIAL_SPLITS and RULES disagree.
            return RouteResult(
                RouteStatus.AMBIGUOUS,
                reason=f"split_target_not_in_rules:{target_rev}",
            )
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
