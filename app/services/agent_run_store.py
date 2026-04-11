from __future__ import annotations

from datetime import datetime, timezone
import fcntl
import json
from pathlib import Path
from typing import Any, Literal, cast

from app.models.schemas import AgentRunRecord, AgentRunStep


class AgentRunStore:
    def __init__(self, store_path: str) -> None:
        self.store_path = Path(store_path)

    def persist_run(
        self,
        *,
        run_id: str,
        symbol: str,
        question: str,
        status: str,
        failure_reason: str | None,
        planner_steps: list[str],
        state_transitions: list[dict[str, Any]],
    ) -> None:
        now = datetime.now(timezone.utc).isoformat()
        existing = self.get_run(run_id)
        created_at = existing.created_at if existing is not None else now
        normalized_status = self._coerce_status(status)
        record = AgentRunRecord(
            run_id=run_id,
            symbol=symbol,
            question=question,
            status=normalized_status,
            created_at=created_at,
            updated_at=now,
            failure_reason=failure_reason,
            steps=self._build_steps(planner_steps, state_transitions, created_at),
        )
        self._persist_locked(record)

    def get_run(self, run_id: str) -> AgentRunRecord | None:
        for item in self._load_all_runs():
            if item.run_id == run_id:
                return item
        return None

    def _load_all_runs(self) -> list[AgentRunRecord]:
        if not self.store_path.exists():
            return []
        with self.store_path.open("a+", encoding="utf-8") as handle:
            fcntl.flock(handle.fileno(), fcntl.LOCK_SH)
            handle.seek(0)
            lines = handle.read().splitlines()
            fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
        runs: list[AgentRunRecord] = []
        for line in lines:
            if not line.strip():
                continue
            try:
                payload = json.loads(line)
                runs.append(AgentRunRecord.model_validate(payload))
            except Exception:
                continue
        return runs

    def _write_all_runs(self, runs: list[AgentRunRecord]) -> None:
        self.store_path.parent.mkdir(parents=True, exist_ok=True)
        content = "\n".join(item.model_dump_json(ensure_ascii=False) for item in runs)
        if content:
            content += "\n"
        self.store_path.write_text(content, encoding="utf-8")

    def _persist_locked(self, record: AgentRunRecord) -> None:
        self.store_path.parent.mkdir(parents=True, exist_ok=True)
        lock_path = self.store_path.with_suffix(self.store_path.suffix + ".lock")
        with lock_path.open("w", encoding="utf-8") as lock_handle:
            fcntl.flock(lock_handle.fileno(), fcntl.LOCK_EX)
            runs: list[AgentRunRecord] = []
            raw_lines_to_preserve: list[str] = []
            if self.store_path.exists():
                for line in self.store_path.read_text(encoding="utf-8").splitlines():
                    if not line.strip():
                        continue
                    try:
                        runs.append(AgentRunRecord.model_validate(json.loads(line)))
                    except Exception:
                        raw_lines_to_preserve.append(line)
            runs = [item for item in runs if item.run_id != record.run_id]
            runs.append(record)
            structured_lines = [item.model_dump_json(ensure_ascii=False) for item in runs]
            content = "\n".join(raw_lines_to_preserve + structured_lines)
            if content:
                content += "\n"
            tmp_path = self.store_path.with_suffix(self.store_path.suffix + ".tmp")
            tmp_path.write_text(content, encoding="utf-8")
            tmp_path.replace(self.store_path)
            fcntl.flock(lock_handle.fileno(), fcntl.LOCK_UN)

    def _build_steps(self, planner_steps: list[str], state_transitions: list[dict[str, Any]], created_at: str) -> list[AgentRunStep]:
        steps: list[AgentRunStep] = []
        planner_timestamp = created_at
        if state_transitions:
            planner_timestamp = str(state_transitions[0].get("timestamp", created_at))
        for summary in planner_steps:
            steps.append(
                AgentRunStep(
                    phase="planner",
                    status="planned",
                    summary=summary,
                    timestamp=planner_timestamp,
                )
            )
        for transition in state_transitions:
            state = self._coerce_status(transition.get("state"))
            phase = self._phase_from_state(state)
            normalized_phase = cast(Literal["planner", "executor", "evaluator", "finalization"], phase)
            normalized_state = cast(Literal["planned", "executing", "evaluating", "completed", "failed"], state)
            steps.append(
                AgentRunStep(
                    phase=normalized_phase,
                    status=normalized_state,
                    summary=str(transition.get("summary", "")),
                    timestamp=str(transition.get("timestamp", datetime.now(timezone.utc).isoformat())),
                )
            )
        return steps

    @staticmethod
    def _phase_from_state(state: Literal["planned", "executing", "evaluating", "completed", "failed"]) -> Literal["planner", "executor", "evaluator", "finalization"]:
        if state == "planned":
            return "planner"
        if state == "executing":
            return "executor"
        if state == "evaluating":
            return "evaluator"
        return "finalization"

    @staticmethod
    def _coerce_status(value: Any) -> Literal["planned", "executing", "evaluating", "completed", "failed"]:
        status = str(value or "planned")
        if status in {"planned", "executing", "evaluating", "completed", "failed"}:
            return cast(Literal["planned", "executing", "evaluating", "completed", "failed"], status)
        return "planned"
