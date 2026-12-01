import pytest

from backend.rules import (
    RouteStatus,
    RevisionRule,
    RevisionStatus,
    match,
)


def test_year_2019_matches_rev_b():
    r = match("AX-200", 2019)
    assert r.status is RouteStatus.MATCH
    assert r.revision == "B"
    assert r.manual_id == "ax200_rev_b"


def test_year_2018_matches_rev_b_above_floor():
    # 2018 is above the AX-200 plausibility floor (2015) and within Rev B's
    # applicability — must still route cleanly.
    r = match("AX-200", 2018)
    assert r.status is RouteStatus.MATCH
    assert r.revision == "B"
    assert r.manual_id == "ax200_rev_b"


def test_year_1990_escalates_implausible():
    # Misread nameplate year — below the AX-200 plausibility floor. Rev B has
    # no lower bound so without the floor this would silently route to B.
    r = match("AX-200", 1990)
    assert r.status is RouteStatus.ESCALATE
    assert r.reason == "implausible_build_year"
    assert r.manual_id is None


def test_year_2022_matches_rev_c():
    r = match("AX-200", 2022)
    assert r.status is RouteStatus.MATCH
    assert r.revision == "C"
    assert r.manual_id == "ax200_rev_c"


def test_floor_exactly_at_boundary_is_allowed():
    # The floor is inclusive — a unit built in exactly 2015 is on the edge of
    # plausibility but not below it, so it must route (to Rev B here).
    r = match("AX-200", 2015)
    assert r.status is RouteStatus.MATCH
    assert r.revision == "B"


def test_unknown_model_wins_over_floor():
    # Floor is only consulted after the model is confirmed known, so an
    # unknown model still escalates as unknown_model, not implausible year.
    r = match("MX-999", 1800)
    assert r.status is RouteStatus.ESCALATE
    assert r.reason == "unknown_model"


def test_boundary_year_2020_matches_rev_b():
    r = match("AX-200", 2020)
    assert r.status is RouteStatus.MATCH
    assert r.revision == "B"


def test_year_2021_without_serial_is_ambiguous():
    # Running cut-in boundary: without a serial, we can't tell B from C.
    r = match("AX-200", 2021)
    assert r.status is RouteStatus.AMBIGUOUS
    assert r.reason == "serial_required_for_2021"
    assert r.manual_id is None


def test_year_2021_with_serial_below_4400_matches_rev_b():
    r = match("AX-200", 2021, serial="SN-4399")
    assert r.status is RouteStatus.MATCH
    assert r.revision == "B"
    assert r.manual_id == "ax200_rev_b"


def test_year_2021_with_serial_at_threshold_matches_rev_c():
    # 4400 is inclusive on the "at or above" side.
    r = match("AX-200", 2021, serial="SN-4400")
    assert r.status is RouteStatus.MATCH
    assert r.revision == "C"
    assert r.manual_id == "ax200_rev_c"


def test_year_2021_with_serial_above_threshold_matches_rev_c():
    r = match("AX-200", 2021, serial="SN-4471-C")
    assert r.status is RouteStatus.MATCH
    assert r.revision == "C"


def test_year_2021_with_unparseable_serial_is_ambiguous():
    # Serial exists as a string but contains no readable number — treated
    # same as a missing serial, so the operator sees the same escalation.
    r = match("AX-200", 2021, serial="SN-illegible")
    assert r.status is RouteStatus.AMBIGUOUS
    assert r.reason == "serial_required_for_2021"


def test_year_2020_still_matches_rev_b_without_serial():
    r = match("AX-200", 2020)
    assert r.status is RouteStatus.MATCH
    assert r.revision == "B"


def test_year_2022_still_matches_rev_c_without_serial():
    r = match("AX-200", 2022)
    assert r.status is RouteStatus.MATCH
    assert r.revision == "C"


def test_missing_year_escalates():
    r = match("AX-200", None)
    assert r.status is RouteStatus.ESCALATE
    assert r.reason == "missing_build_year"
    assert r.manual_id is None
    assert r.revision is None


def test_unknown_model_escalates():
    r = match("MX-999", 2022)
    assert r.status is RouteStatus.ESCALATE
    assert r.reason == "unknown_model"


def test_superseded_revision_is_never_returned():
    # Rev A is superseded with open-ended applicability; the only way it could
    # be returned is if we failed to drop superseded before matching year.
    superseded_only = (
        RevisionRule("ax200_rev_a", "AX-200", "A", RevisionStatus.SUPERSEDED, None, None),
    )
    r = match("AX-200", 2015, rules=superseded_only)
    assert r.status is RouteStatus.ESCALATE
    assert r.reason == "no_approved_revision"


def test_superseded_not_used_as_fallback_when_approved_covers_nothing():
    # Approved rev covers 2030+ only; superseded covers everything. Year 2015
    # must NOT fall back to the superseded revision.
    rules = (
        RevisionRule("m", "M", "A", RevisionStatus.SUPERSEDED, None, None),
        RevisionRule("m", "M", "B", RevisionStatus.APPROVED, 2030, None),
    )
    r = match("M", 2015, rules=rules)
    assert r.status is RouteStatus.ESCALATE
    assert r.reason == "year_out_of_range"


def test_ambiguous_when_two_approved_revisions_overlap():
    rules = (
        RevisionRule("m_x", "M", "X", RevisionStatus.APPROVED, 2020, 2025),
        RevisionRule("m_y", "M", "Y", RevisionStatus.APPROVED, 2022, 2028),
    )
    r = match("M", 2023, rules=rules)
    assert r.status is RouteStatus.AMBIGUOUS
    assert r.reason is not None
    assert "X" in r.reason and "Y" in r.reason


def test_year_before_all_approved_ranges_escalates():
    # AX-200 Rev B has no lower bound so 1990 legitimately matches it; use a
    # synthetic ruleset with a real lower bound to exercise year_out_of_range.
    rules = (
        RevisionRule("m_a", "M", "A", RevisionStatus.APPROVED, 2010, 2015),
        RevisionRule("m_b", "M", "B", RevisionStatus.APPROVED, 2016, 2025),
    )
    r = match("M", 1990, rules=rules)
    assert r.status is RouteStatus.ESCALATE
    assert r.reason == "year_out_of_range"
