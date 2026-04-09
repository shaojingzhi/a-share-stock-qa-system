from __future__ import annotations

import hashlib
import re
from pathlib import Path

try:
    import chromadb
except Exception:
    chromadb = None

import numpy as np

from app.models.schemas import EvidenceItem


class LocalEmbeddingFunction:
    def __init__(self, dimensions: int = 64) -> None:
        self.dimensions = dimensions

    def name(self) -> str:
        return "local-hash-embedding"

    def __call__(self, input: list[str]) -> list[list[float]]:
        return [self._embed_text(text) for text in input]

    def embed_documents(self, input: list[str]) -> list[list[float]]:
        return self(input)

    def embed_query(self, input: list[str]) -> list[list[float]]:
        return self(input)

    def _embed_text(self, text: str) -> list[float]:
        vector = np.zeros(self.dimensions, dtype=float)
        tokens = self._tokenize(text)
        if not tokens:
            vector[0] = 1.0
            return vector.tolist()

        for token in tokens:
            digest = hashlib.sha256(token.encode("utf-8")).digest()
            index = int.from_bytes(digest[:4], "big") % self.dimensions
            sign = 1.0 if digest[4] % 2 == 0 else -1.0
            vector[index] += sign

        norm = float(np.linalg.norm(vector))
        if norm > 0:
            vector /= norm
        return vector.tolist()

    @staticmethod
    def _tokenize(text: str) -> list[str]:
        normalized = text.strip().lower()
        if not normalized:
            return []

        word_tokens = re.findall(r"[\w\.%-]+", normalized)
        char_tokens = [char for char in normalized if not char.isspace()]
        return word_tokens + char_tokens


class KnowledgeBaseService:
    def __init__(self, vector_store_path: str) -> None:
        if chromadb is None:
            raise RuntimeError("ChromaDB 不可用，请先安装 requirements.txt 中的依赖。")

        self.vector_store_path = Path(vector_store_path)
        self.vector_store_path.mkdir(parents=True, exist_ok=True)
        self.client = chromadb.PersistentClient(path=str(self.vector_store_path))
        self.collection = self.client.get_or_create_collection(
            name="stock-qa-evidence",
            embedding_function=LocalEmbeddingFunction(),
            metadata={"hnsw:space": "cosine"},
        )

    def retrieve(self, symbol: str, question: str, summaries: list[str], timestamp: str) -> list[EvidenceItem]:
        snippets = [
            {
                "source": "fundamental-summary",
                "content": f"股票 {symbol} 基本面摘要：{summaries[0]}",
            },
            {
                "source": "technical-summary",
                "content": f"股票 {symbol} 技术面摘要：{summaries[1]}",
            },
            {
                "source": "question-context",
                "content": f"问题上下文：用户关注 {question}，回答需要兼顾机会与风险。",
            },
        ]

        self.collection.upsert(
            ids=[self._build_document_id(symbol, item["source"], item["content"]) for item in snippets],
            documents=[item["content"] for item in snippets],
            metadatas=[
                {
                    "symbol": symbol,
                    "source": item["source"],
                    "timestamp": timestamp,
                }
                for item in snippets
            ],
        )

        results = self.collection.query(
            query_texts=[f"股票 {symbol} {question}"],
            n_results=3,
            where={"symbol": symbol},
            include=["documents", "metadatas", "distances"],
        )

        evidence: list[EvidenceItem] = []
        documents = results.get("documents", [[]])[0]
        metadatas = results.get("metadatas", [[]])[0]
        distances = results.get("distances", [[]])[0]

        for content, metadata, distance in zip(documents, metadatas, distances):
            evidence.append(
                EvidenceItem(
                    source=str(metadata.get("source", "local-doc")),
                    content=content,
                    relevance=self._distance_to_relevance(distance),
                    timestamp=str(metadata.get("timestamp", timestamp)),
                )
            )
        return evidence

    @staticmethod
    def _build_document_id(symbol: str, source: str, content: str) -> str:
        digest = hashlib.sha256(content.encode("utf-8")).hexdigest()[:12]
        return f"{symbol}-{source}-{digest}"

    @staticmethod
    def _distance_to_relevance(distance: float | None) -> float:
        if distance is None:
            return 0.0
        return round(1.0 / (1.0 + float(distance)), 2)
