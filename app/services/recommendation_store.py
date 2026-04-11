from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
from typing import Any

from app.models.schemas import AskResponse


class RecommendationStoreService:
    def __init__(self, store_path: str) -> None:
        self.store_path = Path(store_path)

    def persist(self, question: str, response: AskResponse, *, entry_price: float, market_timestamp: str) -> None:
        self.store_path.parent.mkdir(parents=True, exist_ok=True)
        record = {
            "recorded_at": datetime.now(timezone.utc).isoformat(),
            "symbol": response.symbol,
            "company_name": response.company_name,
            "question": question,
            "recommendation": response.recommendation.action,
            "confidence": response.recommendation.confidence,
            "recommendation_rationale": response.recommendation.rationale,
            "entry_price": entry_price,
            "market_timestamp": market_timestamp,
            "evaluation": self._serialize_evaluation(response),
        }
        with self.store_path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(record, ensure_ascii=False) + "\n")

    @staticmethod
    def _serialize_evaluation(response: AskResponse) -> dict[str, Any]:
        evaluation = response.evaluation
        return {
            "answer_relevance": evaluation.answer_relevance,
            "answer_groundedness": evaluation.answer_groundedness,
            "timeliness": evaluation.timeliness,
            "recommendation_quality": evaluation.recommendation_quality,
            "notes": evaluation.notes,
        }
