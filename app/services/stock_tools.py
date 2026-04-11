from __future__ import annotations

import json
from typing import Any

from app.models.schemas import EvidenceItem
from app.services.data_provider import AkshareStockDataProvider, StockSnapshot
from app.services.knowledge_base import KnowledgeBaseService


class StockToolExecutor:
    def __init__(self, data_provider: AkshareStockDataProvider, knowledge_base: KnowledgeBaseService, request_symbol: str | None = None) -> None:
        self.data_provider = data_provider
        self.knowledge_base = knowledge_base
        self.request_symbol = request_symbol
        self.reset()

    def reset(self) -> None:
        self._snapshot_cache: dict[str, StockSnapshot] = {}
        self._fundamental_cache: dict[str, str] = {}
        self._technical_cache: dict[str, str] = {}
        self._evidence_cache: dict[tuple[str, str, str], list[EvidenceItem]] = {}

    def tool_definitions(self) -> list[dict[str, Any]]:
        return [
            {
                "type": "function",
                "function": {
                    "name": "get_stock_snapshot",
                    "description": "Get the latest stock snapshot, valuation, growth, and technical indicators for an A-share stock.",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "symbol": {"type": "string", "description": "6-digit A-share stock code"},
                        },
                        "required": ["symbol"],
                    },
                },
            },
            {
                "type": "function",
                "function": {
                    "name": "get_fundamental_summary",
                    "description": "Get the fundamental summary for an A-share stock.",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "symbol": {"type": "string", "description": "6-digit A-share stock code"},
                        },
                        "required": ["symbol"],
                    },
                },
            },
            {
                "type": "function",
                "function": {
                    "name": "get_technical_summary",
                    "description": "Get the technical summary for an A-share stock.",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "symbol": {"type": "string", "description": "6-digit A-share stock code"},
                        },
                        "required": ["symbol"],
                    },
                },
            },
            {
                "type": "function",
                "function": {
                    "name": "retrieve_evidence",
                    "description": "Retrieve local evidence snippets for a stock question and optional focus.",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "symbol": {"type": "string", "description": "6-digit A-share stock code"},
                            "question": {"type": "string", "description": "User question"},
                            "focus": {"type": "string", "description": "Optional retrieval focus such as fundamentals, technicals, risk, or trading"},
                        },
                        "required": ["symbol", "question"],
                    },
                },
            },
        ]

    def execute(self, name: str, arguments: dict[str, Any]) -> str:
        self._validate_symbol(arguments)
        handlers = {
            "get_stock_snapshot": self.get_stock_snapshot,
            "get_fundamental_summary": self.get_fundamental_summary,
            "get_technical_summary": self.get_technical_summary,
            "retrieve_evidence": self.retrieve_evidence,
        }
        handler = handlers.get(name)
        if handler is None:
            raise ValueError(f"Unsupported tool: {name}")
        return handler(**arguments)

    def _validate_symbol(self, arguments: dict[str, Any]) -> None:
        if self.request_symbol is None:
            return
        symbol = arguments.get("symbol")
        if symbol is None:
            raise ValueError("Tool call missing required symbol")
        if str(symbol) != self.request_symbol:
            raise ValueError(f"Tool call symbol mismatch: expected {self.request_symbol}, got {symbol}")

    def get_snapshot_model(self, symbol: str) -> StockSnapshot:
        if symbol not in self._snapshot_cache:
            self._snapshot_cache[symbol] = self.data_provider.get_snapshot(symbol)
        return self._snapshot_cache[symbol]

    def get_fundamental_summary_text(self, symbol: str) -> str:
        return self._get_fundamental_summary_text(symbol)

    def get_technical_summary_text(self, symbol: str) -> str:
        return self._get_technical_summary_text(symbol)

    def get_evidence_items(self, symbol: str, question: str, focus: str = "") -> list[EvidenceItem]:
        key = (symbol, question, focus)
        if key not in self._evidence_cache:
            snapshot = self.get_snapshot_model(symbol)
            fundamental = self._get_fundamental_summary_text(symbol)
            technical = self._get_technical_summary_text(symbol)
            query = question if not focus else f"{question}；请重点关注{focus}"
            self._evidence_cache[key] = self.knowledge_base.retrieve(symbol, query, [fundamental, technical], snapshot.timestamp)
        return self._evidence_cache[key]

    def get_cached_evidence_items(self, symbol: str, question: str, focus: str = "") -> list[EvidenceItem] | None:
        return self._evidence_cache.get((symbol, question, focus))

    def get_stock_snapshot(self, symbol: str) -> str:
        snapshot = self.get_snapshot_model(symbol)
        return json.dumps(
            {
                "symbol": snapshot.symbol,
                "company_name": snapshot.company_name,
                "price": snapshot.price,
                "change_pct": snapshot.change_pct,
                "pe_ratio": snapshot.pe_ratio,
                "pb_ratio": snapshot.pb_ratio,
                "roe": snapshot.roe,
                "revenue_growth": snapshot.revenue_growth,
                "ma5": snapshot.ma5,
                "ma20": snapshot.ma20,
                "rsi": snapshot.rsi,
                "timestamp": snapshot.timestamp,
            },
            ensure_ascii=False,
        )

    def get_fundamental_summary(self, symbol: str) -> str:
        return json.dumps({"summary": self._get_fundamental_summary_text(symbol)}, ensure_ascii=False)

    def get_technical_summary(self, symbol: str) -> str:
        return json.dumps({"summary": self._get_technical_summary_text(symbol)}, ensure_ascii=False)

    def retrieve_evidence(self, symbol: str, question: str, focus: str = "") -> str:
        evidence = self.get_evidence_items(symbol, question, focus)
        return json.dumps(
            {
                "items": [
                    {
                        "source": item.source,
                        "content": item.content,
                        "relevance": item.relevance,
                        "timestamp": item.timestamp,
                    }
                    for item in evidence
                ]
            },
            ensure_ascii=False,
        )

    def _get_fundamental_summary_text(self, symbol: str) -> str:
        if symbol not in self._fundamental_cache:
            self._fundamental_cache[symbol] = self.data_provider.build_fundamental_summary(self.get_snapshot_model(symbol))
        return self._fundamental_cache[symbol]

    def _get_technical_summary_text(self, symbol: str) -> str:
        if symbol not in self._technical_cache:
            self._technical_cache[symbol] = self.data_provider.build_technical_summary(self.get_snapshot_model(symbol))
        return self._technical_cache[symbol]
