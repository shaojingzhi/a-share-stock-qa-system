from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
from typing import Any, Awaitable, Callable

from app.models.schemas import AgentTraceRecord, AskRequest, AskResponse


class BenchmarkService:
    def __init__(self, fixture_path: str, results_path: str, memory_path: str) -> None:
        self.fixture_path = Path(fixture_path)
        self.results_path = Path(results_path)
        self.memory_path = Path(memory_path)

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
            "trace_mode": trace.mode if trace else None,
            "trace_final_state": trace.final_state if trace else None,
            "trace_intent": trace.intent if trace else None,
            "planner_steps_count": len(trace.plan) if trace else 0,
            "executor_tool_calls_count": len(trace.tool_calls) if trace else 0,
            "evaluator_decisions_count": len(trace.evaluator_decisions) if trace else 0,
            "state_transition_count": len(trace.state_transitions) if trace else 0,
            "observed_evidence_sources": evidence_sources,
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
