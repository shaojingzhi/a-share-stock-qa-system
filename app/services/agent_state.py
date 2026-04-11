from __future__ import annotations

from datetime import datetime, timezone

from app.models.schemas import AgentStateTransition


class AgentStateMachine:
    def __init__(self) -> None:
        self.transitions: list[AgentStateTransition] = []
        self.final_state = "planned"
        self.failure_reason: str | None = None

    def transition(self, state: str, summary: str) -> None:
        self.final_state = state
        self.transitions.append(
            AgentStateTransition(
                state=state,
                summary=summary,
                timestamp=datetime.now(timezone.utc).isoformat(),
            )
        )

    def fail(self, reason: str) -> None:
        self.failure_reason = reason
        self.transition("failed", reason)
