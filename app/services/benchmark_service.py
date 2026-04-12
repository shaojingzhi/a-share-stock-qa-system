from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
from typing import Any, Awaitable, Callable

from app.models.schemas import AgentTraceRecord, AskRequest, AskResponse
from app.services.agent_run_store import AgentRunStore


class BenchmarkService:
    def __init__(self, fixture_path: str, results_path: str, memory_path: str, agent_run_store: AgentRunStore | None = None) -> None:
        self.fixture_path = Path(fixture_path)
        self.results_path = Path(results_path)
        self.memory_path = Path(memory_path)
        self.agent_run_store = agent_run_store

    async def run(self, runner: Callable[[AskRequest], Awaitable[AskResponse]]) -> dict[str, Any]:
        cases = self._load_cases()
        self._reset_trace_file()
        results = []
        for case in cases:
            try:
                payload = AskRequest(symbol=str(case["symbol"]), question=str(case["question"]))
                response = await runner(payload)
                trace = self._get_latest_trace(str(case["symbol"]), str(case["question"]))
                results.append(self._evaluate_case(case, response, trace))
            except Exception as exc:
                trace = self._get_latest_trace(str(case.get("symbol")), str(case.get("question")))
                runtime_metadata = self._build_runtime_metadata(trace)
                results.append(
                    {
                        "case_id": case.get("id"),
                        "symbol": case.get("symbol"),
                        "question": case.get("question"),
                        "error": str(exc),
                        "section_score": 0.0,
                        "evidence_coverage_score": 0.0,
                        "evidence_count_pass": False,
                        "answer_relevance": 0.0,
                        "answer_groundedness": 0.0,
                        "recommendation_quality": 0.0,
                        "run_id": runtime_metadata["run_id"],
                        "trace_mode": runtime_metadata["trace_mode"],
                        "trace_final_state": runtime_metadata["trace_final_state"],
                        "trace_intent": runtime_metadata["trace_intent"],
                        "durable_run_status": runtime_metadata["durable_run_status"],
                        "durable_run_step_count": runtime_metadata["durable_run_step_count"],
                        "planner_steps_count": runtime_metadata["planner_steps_count"],
                        "executor_tool_calls_count": runtime_metadata["executor_tool_calls_count"],
                        "evaluator_decisions_count": runtime_metadata["evaluator_decisions_count"],
                        "state_transition_count": runtime_metadata["state_transition_count"],
                        "observed_evidence_sources": [],
                    }
                )

        summary = self._summarize(results)
        report = {
            "recorded_at": datetime.now(timezone.utc).isoformat(),
            "summary": summary,
            "results": results,
        }
        self.results_path.parent.mkdir(parents=True, exist_ok=True)
        self.results_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        return report

    def _load_cases(self) -> list[dict[str, Any]]:
        if not self.fixture_path.exists():
            return []
        payload = json.loads(self.fixture_path.read_text(encoding="utf-8"))
        cases = payload.get("cases", [])
        return [item for item in cases if isinstance(item, dict)]

    def _evaluate_case(self, case: dict[str, Any], response: AskResponse, trace: AgentTraceRecord | None) -> dict[str, Any]:
        expected_sections = [str(item) for item in case.get("expected_sections", [])]
        expected_sources = [str(item) for item in case.get("expected_evidence_prefixes", [])]
        min_evidence_count = int(case.get("min_evidence_count", 1))
        runtime_metadata = self._build_runtime_metadata(trace)

        section_hits = sum(1 for item in expected_sections if item in response.answer)
        evidence_sources = [item.source for item in response.evidence]
        source_hits = sum(
            1 for prefix in expected_sources if any(str(source).startswith(prefix) for source in evidence_sources)
        )
        evidence_count_pass = len(response.evidence) >= min_evidence_count

        return {
            "case_id": case.get("id"),
            "symbol": response.symbol,
            "question": case.get("question"),
            "section_score": round(section_hits / max(1, len(expected_sections)), 4),
            "evidence_coverage_score": round(source_hits / max(1, len(expected_sources)), 4) if expected_sources else 1.0,
            "evidence_count_pass": evidence_count_pass,
            "answer_relevance": response.evaluation.answer_relevance,
            "answer_groundedness": response.evaluation.answer_groundedness,
            "recommendation_quality": response.evaluation.recommendation_quality,
            "run_id": runtime_metadata["run_id"],
            "trace_mode": runtime_metadata["trace_mode"],
            "trace_final_state": runtime_metadata["trace_final_state"],
            "trace_intent": runtime_metadata["trace_intent"],
            "durable_run_status": runtime_metadata["durable_run_status"],
            "durable_run_step_count": runtime_metadata["durable_run_step_count"],
            "planner_steps_count": runtime_metadata["planner_steps_count"],
            "executor_tool_calls_count": runtime_metadata["executor_tool_calls_count"],
            "evaluator_decisions_count": runtime_metadata["evaluator_decisions_count"],
            "state_transition_count": runtime_metadata["state_transition_count"],
            "observed_evidence_sources": evidence_sources,
        }

    def _build_runtime_metadata(self, trace: AgentTraceRecord | None) -> dict[str, Any]:
        durable_run = self.agent_run_store.get_run(trace.run_id) if trace is not None and self.agent_run_store is not None else None
        return {
            "run_id": trace.run_id if trace else None,
            "trace_mode": trace.mode if trace else None,
            "trace_final_state": trace.final_state if trace else None,
            "trace_intent": trace.intent if trace else None,
            "durable_run_status": durable_run.status if durable_run else None,
            "durable_run_step_count": len(durable_run.steps) if durable_run else 0,
            "planner_steps_count": len(trace.plan) if trace else 0,
            "executor_tool_calls_count": len(trace.tool_calls) if trace else 0,
            "evaluator_decisions_count": len(trace.evaluator_decisions) if trace else 0,
            "state_transition_count": len(trace.state_transitions) if trace else 0,
        }

    def _summarize(self, results: list[dict[str, Any]]) -> dict[str, Any]:
        if not results:
            return {
                "status": "empty",
                "sample_size": 0,
                "average_section_score": 0.0,
                "average_evidence_coverage": 0.0,
            "average_answer_relevance": 0.0,
            "average_groundedness": 0.0,
            "average_recommendation_quality": 0.0,
            "durable_run_statuses": {},
        }

        def avg(key: str) -> float:
            return round(sum(float(item[key]) for item in results) / len(results), 4)

        return {
            "status": "ok",
            "sample_size": len(results),
            "average_section_score": avg("section_score"),
            "average_evidence_coverage": avg("evidence_coverage_score"),
            "average_answer_relevance": avg("answer_relevance"),
            "average_groundedness": avg("answer_groundedness"),
            "average_recommendation_quality": avg("recommendation_quality"),
            "trace_modes": self._count_by_key(results, "trace_mode"),
            "final_states": self._count_by_key(results, "trace_final_state"),
            "durable_run_statuses": self._count_by_key(results, "durable_run_status"),
        }

    def _get_latest_trace(self, symbol: str, question: str) -> AgentTraceRecord | None:
        if not self.memory_path.exists():
            return None
        for line in reversed(self.memory_path.read_text(encoding="utf-8").splitlines()):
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
            if record.symbol == symbol and record.question == question:
                return record
        return None

    def _reset_trace_file(self) -> None:
        self.memory_path.parent.mkdir(parents=True, exist_ok=True)
        self.memory_path.write_text("", encoding="utf-8")

    @staticmethod
    def _count_by_key(results: list[dict[str, Any]], key: str) -> dict[str, int]:
        counts: dict[str, int] = {}
        for item in results:
            value = item.get(key)
            if value is None:
                continue
            counts[str(value)] = counts.get(str(value), 0) + 1
        return counts
