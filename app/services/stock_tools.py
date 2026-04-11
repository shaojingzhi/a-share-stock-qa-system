from __future__ import annotations

import json
from typing import Any

from app.models.schemas import EvidenceItem
from app.services.data_provider import AkshareStockDataProvider, StockSnapshot
from app.services.knowledge_base import KnowledgeBaseService


class StockToolExecutor:
    DEFAULT_SCREEN_UNIVERSE = ["600519", "000858", "600036", "300750", "000333", "601318"]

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
        self._news_cache: dict[tuple[str, int], list[dict[str, str]]] = {}
        self._announcement_cache: dict[tuple[str, int], list[dict[str, str]]] = {}
        self._screen_cache: dict[tuple[int, float, float, bool], list[dict[str, str | float]]] = {}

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
                    "name": "get_recent_news",
                    "description": "Get recent stock-related news headlines and snippets for an A-share stock.",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "symbol": {"type": "string", "description": "6-digit A-share stock code"},
                            "limit": {"type": "integer", "description": "Maximum number of news items", "default": 3},
                        },
                        "required": ["symbol"],
                    },
                },
            },
            {
                "type": "function",
                "function": {
                    "name": "get_recent_announcements",
                    "description": "Get recent company announcements for an A-share stock.",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "symbol": {"type": "string", "description": "6-digit A-share stock code"},
                            "limit": {"type": "integer", "description": "Maximum number of announcement items", "default": 3},
                        },
                        "required": ["symbol"],
                    },
                },
            },
            {
                "type": "function",
                "function": {
                    "name": "screen_candidate_stocks",
                    "description": "Screen a small deterministic universe of A-share stocks by valuation, growth, and trend rules.",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "limit": {"type": "integer", "description": "Maximum number of returned candidates", "default": 3},
                            "max_pe": {"type": "number", "description": "Maximum PE ratio", "default": 30},
                            "min_revenue_growth": {"type": "number", "description": "Minimum revenue growth percentage", "default": 5},
                            "require_positive_trend": {"type": "boolean", "description": "Require MA5 >= MA20", "default": True},
                        },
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
        self._validate_symbol(name, arguments)
        handlers = {
            "get_stock_snapshot": self.get_stock_snapshot,
            "get_fundamental_summary": self.get_fundamental_summary,
            "get_technical_summary": self.get_technical_summary,
            "get_recent_news": self.get_recent_news,
            "get_recent_announcements": self.get_recent_announcements,
            "screen_candidate_stocks": self.screen_candidate_stocks,
            "retrieve_evidence": self.retrieve_evidence,
        }
        handler = handlers.get(name)
        if handler is None:
            raise ValueError(f"Unsupported tool: {name}")
        return handler(**arguments)

    def _validate_symbol(self, name: str, arguments: dict[str, Any]) -> None:
        if name == "screen_candidate_stocks":
            return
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

    def get_news_items(self, symbol: str, limit: int = 3) -> list[dict[str, str]]:
        safe_limit = self._coerce_limit(limit)
        key = (symbol, safe_limit)
        if key not in self._news_cache:
            self._news_cache[key] = self.data_provider.get_recent_news(symbol, limit=safe_limit)
        return self._news_cache[key]

    def get_cached_news_items(self, symbol: str, limit: int = 3) -> list[dict[str, str]] | None:
        return self._news_cache.get((symbol, self._coerce_limit(limit)))

    def get_announcement_items(self, symbol: str, limit: int = 3) -> list[dict[str, str]]:
        safe_limit = self._coerce_limit(limit)
        key = (symbol, safe_limit)
        if key not in self._announcement_cache:
            self._announcement_cache[key] = self.data_provider.get_recent_announcements(symbol, limit=safe_limit)
        return self._announcement_cache[key]

    def get_cached_announcement_items(self, symbol: str, limit: int = 3) -> list[dict[str, str]] | None:
        return self._announcement_cache.get((symbol, self._coerce_limit(limit)))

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

    def get_recent_news(self, symbol: str, limit: int = 3) -> str:
        safe_limit = self._coerce_limit(limit)
        items = self.get_news_items(symbol, limit=safe_limit)
        return json.dumps(
            {
                "items": items,
                "status": "ok" if items else "unavailable",
            },
            ensure_ascii=False,
        )

    def get_recent_announcements(self, symbol: str, limit: int = 3) -> str:
        safe_limit = self._coerce_limit(limit)
        items = self.get_announcement_items(symbol, limit=safe_limit)
        return json.dumps(
            {
                "items": items,
                "status": "ok" if items else "unavailable",
            },
            ensure_ascii=False,
        )

    def screen_candidate_stocks(
        self,
        limit: int = 3,
        max_pe: float = 30,
        min_revenue_growth: float = 5,
        require_positive_trend: bool = True,
    ) -> str:
        safe_limit = self._coerce_limit(limit)
        key = (safe_limit, float(max_pe), float(min_revenue_growth), bool(require_positive_trend))
        if key not in self._screen_cache:
            items: list[dict[str, str | float]] = []
            for symbol in self.DEFAULT_SCREEN_UNIVERSE:
                try:
                    snapshot = self.get_snapshot_model(symbol)
                except Exception:
                    continue
                if snapshot.pe_ratio > float(max_pe):
                    continue
                if snapshot.revenue_growth < float(min_revenue_growth):
                    continue
                if bool(require_positive_trend) and snapshot.ma5 < snapshot.ma20:
                    continue
                items.append(
                    {
                        "symbol": snapshot.symbol,
                        "company_name": snapshot.company_name,
                        "price": snapshot.price,
                        "pe_ratio": snapshot.pe_ratio,
                        "revenue_growth": snapshot.revenue_growth,
                        "trend": "positive" if snapshot.ma5 >= snapshot.ma20 else "mixed",
                    }
                )
                if len(items) >= safe_limit:
                    break
            self._screen_cache[key] = items
        return json.dumps(
            {
                "items": self._screen_cache[key],
                "status": "ok" if self._screen_cache[key] else "unavailable",
            },
            ensure_ascii=False,
        )

    @staticmethod
    def _coerce_limit(limit: int | str) -> int:
        try:
            value = int(limit)
        except (TypeError, ValueError):
            value = 3
        return max(1, min(value, 10))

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
