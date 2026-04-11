from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
from typing import Any, Literal, cast

from app.models.schemas import AgentEvaluatorDecision, AgentObservation, AgentStateTransition, AgentToolCall, AgentTraceRecord, AskRequest, AskResponse


class AgentMemoryService:
    def __init__(self, memory_path: str) -> None:
        self.memory_path = Path(memory_path)

    def persist(self, payload: AskRequest, trace: dict[str, Any], response: AskResponse) -> None:
        self.memory_path.parent.mkdir(parents=True, exist_ok=True)
        record = AgentTraceRecord(
            run_id=str(trace.get("run_id", "unknown-run")),
            recorded_at=datetime.now(timezone.utc).isoformat(),
            symbol=payload.symbol,
            question=payload.question,
            mode=str(trace.get("mode", "unknown")),
            intent=str(trace.get("intent", "unknown")),
            plan=[str(item) for item in trace.get("plan", [])],
            expected_tools=[str(item) for item in trace.get("expected_tools", [])],
            tool_calls=self._build_tool_calls(trace.get("tool_calls", [])),
            observations=self._build_observations(trace.get("observations", [])),
            evaluator_decisions=self._build_evaluator_decisions(trace.get("evaluator_decisions", [])),
            state_transitions=self._build_state_transitions(trace.get("state_transitions", [])),
            final_state=self._coerce_state(trace.get("final_state")),
            failure_reason=trace.get("failure_reason"),
            reflection=[str(item) for item in trace.get("reflection", [])],
            recommendation=response.recommendation.action,
            confidence=response.recommendation.confidence,
            evidence_sources=[item.source for item in response.evidence],
        )
        with self.memory_path.open("a", encoding="utf-8") as handle:
            handle.write(record.model_dump_json(ensure_ascii=False) + "\n")

    def persist_failure(self, payload: AskRequest, trace: dict[str, Any], reason: str) -> None:
        self.memory_path.parent.mkdir(parents=True, exist_ok=True)
        record = AgentTraceRecord(
            run_id=str(trace.get("run_id", "unknown-run")),
            recorded_at=datetime.now(timezone.utc).isoformat(),
            symbol=payload.symbol,
            question=payload.question,
            mode=str(trace.get("mode", "failed")),
            intent=str(trace.get("intent", "unknown")),
            plan=[str(item) for item in trace.get("plan", [])],
            expected_tools=[str(item) for item in trace.get("expected_tools", [])],
            tool_calls=self._build_tool_calls(trace.get("tool_calls", [])),
            observations=self._build_observations(trace.get("observations", [])),
            evaluator_decisions=self._build_evaluator_decisions(trace.get("evaluator_decisions", [])),
            state_transitions=self._build_state_transitions(trace.get("state_transitions", [])),
            final_state="failed",
            failure_reason=reason,
            reflection=[str(item) for item in trace.get("reflection", [])],
            recommendation="unknown",
            confidence=0.0,
            evidence_sources=[],
        )
        with self.memory_path.open("a", encoding="utf-8") as handle:
            handle.write(record.model_dump_json(ensure_ascii=False) + "\n")

    def get_latest(self, symbol: str, question: str | None = None) -> AgentTraceRecord | None:
        if not self.memory_path.exists():
            return None

        lines = self.memory_path.read_text(encoding="utf-8").splitlines()
        for line in reversed(lines):
            if not line.strip():
                continue
            try:
                payload = json.loads(line)
                if isinstance(payload, dict):
                    payload.setdefault("run_id", "unknown-run")
                    payload.setdefault("expected_tools", [])
                    payload.setdefault("evaluator_decisions", [])
                    payload.setdefault("state_transitions", [])
                    payload.setdefault("final_state", "completed")
                    payload.setdefault("failure_reason", None)
                record = AgentTraceRecord.model_validate(payload)
            except Exception:
                continue
            if record.symbol != symbol:
                continue
            if question is not None and record.question != question:
                continue
            return record
        return None

    @staticmethod
    def _build_tool_calls(raw_tool_calls: Any) -> list[AgentToolCall]:
        if not isinstance(raw_tool_calls, list):
            return []
        tool_calls: list[AgentToolCall] = []
        for item in raw_tool_calls:
            if not isinstance(item, dict):
                continue
            arguments = item.get("arguments", {})
            serialized_arguments: dict[str, str | int | float | bool | None] = {}
            if isinstance(arguments, dict):
                for key, value in arguments.items():
                    if isinstance(value, (str, int, float, bool)) or value is None:
                        serialized_arguments[str(key)] = value
                    else:
                        serialized_arguments[str(key)] = str(value)
            status = cast(Literal["completed", "skipped"], "skipped" if str(item.get("status", "completed")) == "skipped" else "completed")
            tool_calls.append(
                AgentToolCall(
                    name=str(item.get("name", item.get("tool", "unknown_tool"))),
                    arguments=serialized_arguments,
                    status=status,
                    summary=str(item.get("summary", "工具已执行")),
                )
            )
        return tool_calls

    @staticmethod
    def _build_observations(raw_observations: Any) -> list[AgentObservation]:
        if not isinstance(raw_observations, list):
            return []
        observations: list[AgentObservation] = []
        for item in raw_observations:
            if not isinstance(item, dict):
                continue
            observations.append(
                AgentObservation(
                    kind=str(item.get("kind", "note")),
                    summary=str(item.get("summary", "")),
                )
            )
        return observations

    @staticmethod
    def _build_evaluator_decisions(raw_decisions: Any) -> list[AgentEvaluatorDecision]:
        if not isinstance(raw_decisions, list):
            return []
        decisions: list[AgentEvaluatorDecision] = []
        for item in raw_decisions:
            if not isinstance(item, dict):
                continue
            try:
                decisions.append(AgentEvaluatorDecision.model_validate(item))
            except Exception:
                continue
        return decisions

    @staticmethod
    def _build_state_transitions(raw_transitions: Any) -> list[AgentStateTransition]:
        if not isinstance(raw_transitions, list):
            return []
        transitions: list[AgentStateTransition] = []
        for item in raw_transitions:
            if not isinstance(item, dict):
                continue
            try:
                transitions.append(AgentStateTransition.model_validate(item))
            except Exception:
                continue
        return transitions

    @staticmethod
    def _coerce_state(value: Any) -> Literal["planned", "executing", "evaluating", "completed", "failed"]:
        state = str(value or "completed")
        if state in {"planned", "executing", "evaluating", "failed"}:
            return cast(Literal["planned", "executing", "evaluating", "failed"], state)
        return "completed"
