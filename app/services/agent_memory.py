from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
from typing import Any

from app.models.schemas import AskRequest, AskResponse


class AgentMemoryService:
    def __init__(self, memory_path: str) -> None:
        self.memory_path = Path(memory_path)

    def persist(self, payload: AskRequest, trace: dict[str, Any], response: AskResponse) -> None:
        self.memory_path.parent.mkdir(parents=True, exist_ok=True)
        record = {
            "recorded_at": datetime.now(timezone.utc).isoformat(),
            "symbol": payload.symbol,
            "question": payload.question,
            "intent": trace.get("intent"),
            "plan": trace.get("plan", []),
            "tools": trace.get("tools", []),
            "reflection": trace.get("reflection", []),
            "recommendation": response.recommendation.action,
            "confidence": response.recommendation.confidence,
            "evidence_sources": [item.source for item in response.evidence],
        }
        with self.memory_path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(record, ensure_ascii=False) + "\n")
