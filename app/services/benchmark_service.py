from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
from typing import Any, Awaitable, Callable

from app.models.schemas import AskRequest, AskResponse


class BenchmarkService:
    def __init__(self, fixture_path: str, results_path: str) -> None:
        self.fixture_path = Path(fixture_path)
        self.results_path = Path(results_path)

    async def run(self, runner: Callable[[AskRequest], Awaitable[AskResponse]]) -> dict[str, Any]:
        cases = self._load_cases()
        results = []
        for case in cases:
            try:
                payload = AskRequest(symbol=str(case["symbol"]), question=str(case["question"]))
                response = await runner(payload)
                results.append(self._evaluate_case(case, response))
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

    def _evaluate_case(self, case: dict[str, Any], response: AskResponse) -> dict[str, Any]:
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
        }
