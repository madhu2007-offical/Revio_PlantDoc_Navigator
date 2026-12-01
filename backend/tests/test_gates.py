import pytest

from backend.gates import GateMachine, GateState, GateError


def make_checklist(n: int) -> list[dict]:
    return [{"text": f"step {i}", "page": i, "quote": f"q{i}"} for i in range(1, n + 1)]


def _advance_to_steps(gm: GateMachine) -> None:
    gm.arm()
    gm.confirm_isolation("LOTO applied, disconnect open")
    gm.confirm_release("blowdown open, gauge at 0 psig")
    gm.confirm_zero_energy("voltmeter 0 VDC at motor terminals")


def test_initial_state_is_locked():
    gm = GateMachine(steps_total=3)
    assert gm.state is GateState.LOCKED
    assert gm.steps_completed == 0


def test_cannot_complete_step_from_locked():
    gm = GateMachine(steps_total=3)
    with pytest.raises(GateError):
        gm.complete_step()


def test_cannot_confirm_release_before_isolation():
    gm = GateMachine(steps_total=3)
    gm.arm()
    with pytest.raises(GateError):
        gm.confirm_release("x")


def test_full_gate_progression_unlocks_steps():
    gm = GateMachine(steps_total=2)
    _advance_to_steps(gm)
    assert gm.state is GateState.STEPS_UNLOCKED


def test_payload_hides_steps_before_unlock():
    gm = GateMachine(steps_total=3)
    checklist = make_checklist(3)
    for _ in range(4):
        payload = gm.accessible_payload(checklist)
        assert "steps" not in payload
        # move one gate forward each loop
        if gm.state is GateState.LOCKED:
            gm.arm()
        elif gm.state is GateState.GATE1_ISOLATE:
            gm.confirm_isolation("ok")
        elif gm.state is GateState.GATE2_RELEASE:
            gm.confirm_release("ok")
        elif gm.state is GateState.VERIFY_ZERO_ENERGY:
            gm.confirm_zero_energy("ok")


def test_payload_exposes_only_next_step_until_confirmed():
    gm = GateMachine(steps_total=3)
    checklist = make_checklist(3)
    _advance_to_steps(gm)

    p1 = gm.accessible_payload(checklist)
    assert [s["text"] for s in p1["steps"]] == ["step 1"]

    gm.complete_step()
    p2 = gm.accessible_payload(checklist)
    assert [s["text"] for s in p2["steps"]] == ["step 1", "step 2"]

    gm.complete_step()
    p3 = gm.accessible_payload(checklist)
    assert [s["text"] for s in p3["steps"]] == ["step 1", "step 2", "step 3"]


def test_cannot_overshoot_completed_steps():
    gm = GateMachine(steps_total=1)
    _advance_to_steps(gm)
    gm.complete_step()
    with pytest.raises(GateError):
        gm.complete_step()


def test_finish_requires_all_steps_done():
    gm = GateMachine(steps_total=2)
    _advance_to_steps(gm)
    gm.complete_step()
    with pytest.raises(GateError):
        gm.finish()
    gm.complete_step()
    gm.finish()
    assert gm.state is GateState.COMPLETED


def test_pause_from_steps_and_resume():
    gm = GateMachine(steps_total=2)
    _advance_to_steps(gm)
    gm.complete_step()
    gm.pause("machine does not match manual: nameplate reads AX-201")
    assert gm.state is GateState.PAUSED
    payload = gm.accessible_payload(make_checklist(2))
    assert "steps" not in payload
    assert payload["pause_reason"].startswith("machine does not match manual")
    gm.resume()
    assert gm.state is GateState.STEPS_UNLOCKED
    # Resumed state keeps progress; step 2 is next.
    p = gm.accessible_payload(make_checklist(2))
    assert len(p["steps"]) == 2


def test_pause_mid_gate_and_resume_returns_to_same_gate():
    gm = GateMachine(steps_total=1)
    gm.arm()
    gm.confirm_isolation("ok")
    assert gm.state is GateState.GATE2_RELEASE
    gm.pause("mismatch")
    gm.resume()
    assert gm.state is GateState.GATE2_RELEASE


def test_cannot_resume_when_not_paused():
    gm = GateMachine(steps_total=1)
    with pytest.raises(GateError):
        gm.resume()


def test_cannot_pause_when_completed():
    gm = GateMachine(steps_total=1)
    _advance_to_steps(gm)
    gm.complete_step()
    gm.finish()
    with pytest.raises(GateError):
        gm.pause("too late")
