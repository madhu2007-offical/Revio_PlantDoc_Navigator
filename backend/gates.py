"""Safety-gate state machine. Step N+1 does not exist in the payload until
step N has been confirmed — the backend withholds it, the UI does not just
hide it."""

from dataclasses import dataclass, field
from enum import Enum
from typing import Optional


class GateState(Enum):
    LOCKED = "Locked"
    GATE1_ISOLATE = "Gate1Isolate"
    GATE2_RELEASE = "Gate2Release"
    VERIFY_ZERO_ENERGY = "VerifyZeroEnergy"
    STEPS_UNLOCKED = "StepsUnlocked"
    COMPLETED = "Completed"
    PAUSED = "Paused"


class GateError(Exception):
    """Illegal transition requested for the current state."""


@dataclass
class GateMachine:
    steps_total: int
    state: GateState = GateState.LOCKED
    steps_completed: int = 0
    paused_from: Optional[GateState] = None
    pause_reason: Optional[str] = None
    history: list[tuple[GateState, GateState, Optional[str]]] = field(default_factory=list)

    def _transition(self, expected: GateState, to: GateState, attestation: Optional[str] = None) -> None:
        if self.state is not expected:
            raise GateError(
                f"cannot transition from {self.state.value} to {to.value}; "
                f"expected current state {expected.value}"
            )
        self.history.append((self.state, to, attestation))
        self.state = to

    def arm(self) -> None:
        self._transition(GateState.LOCKED, GateState.GATE1_ISOLATE)

    def confirm_isolation(self, attestation: str) -> None:
        self._transition(GateState.GATE1_ISOLATE, GateState.GATE2_RELEASE, attestation)

    def confirm_release(self, attestation: str) -> None:
        self._transition(GateState.GATE2_RELEASE, GateState.VERIFY_ZERO_ENERGY, attestation)

    def confirm_zero_energy(self, attestation: str) -> None:
        self._transition(GateState.VERIFY_ZERO_ENERGY, GateState.STEPS_UNLOCKED, attestation)

    def complete_step(self) -> None:
        if self.state is not GateState.STEPS_UNLOCKED:
            raise GateError(f"cannot complete a step while {self.state.value}")
        if self.steps_completed >= self.steps_total:
            raise GateError("all steps already completed")
        self.steps_completed += 1

    def finish(self) -> None:
        if self.state is not GateState.STEPS_UNLOCKED:
            raise GateError(f"cannot finish from {self.state.value}")
        if self.steps_completed != self.steps_total:
            raise GateError(
                f"cannot finish: {self.steps_completed}/{self.steps_total} steps complete"
            )
        self.history.append((self.state, GateState.COMPLETED, None))
        self.state = GateState.COMPLETED

    def pause(self, reason: str) -> None:
        if self.state in (GateState.PAUSED, GateState.COMPLETED):
            raise GateError(f"cannot pause from {self.state.value}")
        self.paused_from = self.state
        self.pause_reason = reason
        self.history.append((self.state, GateState.PAUSED, reason))
        self.state = GateState.PAUSED

    def resume(self) -> None:
        if self.state is not GateState.PAUSED or self.paused_from is None:
            raise GateError("cannot resume: not paused")
        prior = self.paused_from
        self.history.append((self.state, prior, None))
        self.state = prior
        self.paused_from = None
        self.pause_reason = None

    def accessible_payload(self, checklist: list[dict]) -> dict:
        """Return only what the technician may currently see.

        Before STEPS_UNLOCKED: the steps list is absent entirely. After, only
        confirmed steps plus the single current one are included; step N+1 is
        not in the payload until step N is confirmed."""
        base: dict = {"state": self.state.value}
        if self.state is GateState.PAUSED:
            base["paused_from"] = self.paused_from.value if self.paused_from else None
            base["pause_reason"] = self.pause_reason
            return base
        if self.state is GateState.STEPS_UNLOCKED:
            visible = min(self.steps_completed + 1, self.steps_total)
            base["steps"] = checklist[:visible]
            base["steps_completed"] = self.steps_completed
            base["steps_total"] = self.steps_total
            return base
        if self.state is GateState.COMPLETED:
            base["steps"] = checklist[: self.steps_total]
            base["steps_completed"] = self.steps_completed
            base["steps_total"] = self.steps_total
            return base
        return base
