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
        parent_run_id: str | None,
        resumed_from_run_id: str | None,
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
            parent_run_id=parent_run_id,
            resumed_from_run_id=resumed_from_run_id,
            symbol=symbol,
            question=question,
            status=normalized_status,
            created_at=created_at,
            updated_at=now,
            failure_reason=failure_reason,
            resume_attempt_count=self._compute_resume_attempt_count(existing, resumed_from_run_id),
            steps=self._build_steps(planner_steps, state_transitions, created_at),
        )
        self._persist_locked(record)

    def get_run(self, run_id: str) -> AgentRunRecord | None:
        for item in self._load_all_runs():
            if item.run_id == run_id:
                return item
        return None

    def delete_run(self, run_id: str) -> None:
        self.store_path.parent.mkdir(parents=True, exist_ok=True)
        lock_path = self.store_path.with_suffix(self.store_path.suffix + ".lock")
        with lock_path.open("w", encoding="utf-8") as lock_handle:
            fcntl.flock(lock_handle.fileno(), fcntl.LOCK_EX)
            runs, raw_lines = self._read_runs_unlocked()
            runs = [item for item in runs if item.run_id != run_id]
            self._write_runs_unlocked(runs, raw_lines)
            fcntl.flock(lock_handle.fileno(), fcntl.LOCK_UN)

    def update_status(self, run_id: str, status: str, *, failure_reason: str | None = None, summary: str | None = None) -> AgentRunRecord | None:
        existing = self.get_run(run_id)
        if existing is None:
            return None
        now = datetime.now(timezone.utc).isoformat()
        steps = list(existing.steps)
        if summary:
            steps.append(
                AgentRunStep(
                    phase="finalization",
                    status=self._coerce_status(status),
                    summary=summary,
                    timestamp=now,
                )
            )
        updated = AgentRunRecord(
            run_id=existing.run_id,
            parent_run_id=existing.parent_run_id,
            resumed_from_run_id=existing.resumed_from_run_id,
            symbol=existing.symbol,
            question=existing.question,
            status=self._coerce_status(status),
            created_at=existing.created_at,
            updated_at=now,
            failure_reason=failure_reason,
            resume_attempt_count=existing.resume_attempt_count,
            steps=steps,
        )
        self._persist_locked(updated)
        return updated

    def record_resume_attempt(self, run_id: str, child_run_id: str) -> AgentRunRecord | None:
        self.store_path.parent.mkdir(parents=True, exist_ok=True)
        lock_path = self.store_path.with_suffix(self.store_path.suffix + ".lock")
        with lock_path.open("w", encoding="utf-8") as lock_handle:
            fcntl.flock(lock_handle.fileno(), fcntl.LOCK_EX)
            runs, raw_lines = self._read_runs_unlocked()
            existing = next((item for item in runs if item.run_id == run_id), None)
            if existing is None or existing.status != "failed" or existing.resume_attempt_count >= 1:
                fcntl.flock(lock_handle.fileno(), fcntl.LOCK_UN)
                return None
            now = datetime.now(timezone.utc).isoformat()
            steps = list(existing.steps)
            steps.append(
                AgentRunStep(
                    phase="finalization",
                    status=existing.status,
                    summary=f"Resume attempt created child run {child_run_id}.",
                    timestamp=now,
                )
            )
            updated = AgentRunRecord(
                run_id=existing.run_id,
                parent_run_id=existing.parent_run_id,
                resumed_from_run_id=existing.resumed_from_run_id,
                symbol=existing.symbol,
                question=existing.question,
                status=existing.status,
                created_at=existing.created_at,
                updated_at=now,
                failure_reason=existing.failure_reason,
                resume_attempt_count=existing.resume_attempt_count + 1,
                steps=steps,
            )
            runs = [item for item in runs if item.run_id != updated.run_id]
            runs.append(updated)
            self._write_runs_unlocked(runs, raw_lines)
            fcntl.flock(lock_handle.fileno(), fcntl.LOCK_UN)
            return updated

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
            runs, raw_lines_to_preserve = self._read_runs_unlocked()
            runs = [item for item in runs if item.run_id != record.run_id]
            runs.append(record)
            self._write_runs_unlocked(runs, raw_lines_to_preserve)
            fcntl.flock(lock_handle.fileno(), fcntl.LOCK_UN)

    def _read_runs_unlocked(self) -> tuple[list[AgentRunRecord], list[str]]:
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
        return runs, raw_lines_to_preserve

    def _write_runs_unlocked(self, runs: list[AgentRunRecord], raw_lines_to_preserve: list[str]) -> None:
        structured_lines = [item.model_dump_json(ensure_ascii=False) for item in runs]
        content = "\n".join(raw_lines_to_preserve + structured_lines)
        if content:
            content += "\n"
        tmp_path = self.store_path.with_suffix(self.store_path.suffix + ".tmp")
        tmp_path.write_text(content, encoding="utf-8")
        tmp_path.replace(self.store_path)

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

    def _compute_resume_attempt_count(self, existing: AgentRunRecord | None, resumed_from_run_id: str | None) -> int:
        if existing is not None:
            return existing.resume_attempt_count
        if resumed_from_run_id is not None:
            source_run = self.get_run(resumed_from_run_id)
            return max(1, source_run.resume_attempt_count if source_run is not None else 1)
        return 0
