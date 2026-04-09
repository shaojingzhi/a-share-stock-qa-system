from __future__ import annotations

from pathlib import Path

from app.models.schemas import EvidenceItem


class KnowledgeBaseService:
    def __init__(self, vector_store_path: str) -> None:
        self.vector_store_path = Path(vector_store_path)
        self.vector_store_path.mkdir(parents=True, exist_ok=True)

    def retrieve(self, symbol: str, question: str, summaries: list[str]) -> list[EvidenceItem]:
        documents = [
            f"股票 {symbol} 基本面摘要：{summaries[0]}",
            f"股票 {symbol} 技术面摘要：{summaries[1]}",
            f"问题上下文：用户关注 {question}，回答需要兼顾机会与风险。",
        ]
        evidence: list[EvidenceItem] = []
        for index, content in enumerate(documents, start=1):
            evidence.append(
                EvidenceItem(
                    source=f"local-doc-{index}",
                    content=content,
                    relevance=round(0.92 - (index - 1) * 0.08, 2),
                    timestamp="latest",
                )
            )
        return evidence
