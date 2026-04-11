from __future__ import annotations

from dataclasses import dataclass

from app.models.schemas import AskRequest, EvidenceItem
from app.services.agent_planner import AgentPlanner
from app.services.data_provider import AkshareStockDataProvider, StockSnapshot
from app.services.knowledge_base import KnowledgeBaseService


@dataclass
class AgentRunResult:
    intent: str
    snapshot: StockSnapshot
    fundamental_summary: str
    technical_summary: str
    evidence: list[EvidenceItem]
    plan: list[str]
    tools: list[str]
    reflection: list[str]


class AgentRunner:
    def __init__(self, data_provider: AkshareStockDataProvider, knowledge_base: KnowledgeBaseService, planner: AgentPlanner) -> None:
        self.data_provider = data_provider
        self.knowledge_base = knowledge_base
        self.planner = planner

    def run(self, payload: AskRequest) -> AgentRunResult:
        plan_result = self.planner.create_plan(payload)
        intent = plan_result.intent
        plan = plan_result.steps
        tools = plan_result.expected_tools
        reflection: list[str] = []

        snapshot = self.data_provider.get_snapshot(payload.symbol)
        fundamental_summary = self.data_provider.build_fundamental_summary(snapshot)
        technical_summary = self.data_provider.build_technical_summary(snapshot)
        evidence = self.knowledge_base.retrieve(
            payload.symbol,
            self._build_retrieval_query(payload.question, intent, retry=False),
            [fundamental_summary, technical_summary],
            snapshot.timestamp,
        )

        if self._needs_more_evidence(intent, evidence):
            reflection.append("初次检索证据不足，已执行一次补充检索。")
            second_pass = self.knowledge_base.retrieve(
                payload.symbol,
                self._build_retrieval_query(payload.question, intent, retry=True),
                [fundamental_summary, technical_summary],
                snapshot.timestamp,
            )
            evidence = self._merge_evidence(evidence, second_pass)
        else:
            reflection.append("初次检索证据充足，无需补充检索。")

        return AgentRunResult(
            intent=intent,
            snapshot=snapshot,
            fundamental_summary=fundamental_summary,
            technical_summary=technical_summary,
            evidence=evidence,
            plan=plan,
            tools=tools,
            reflection=reflection,
        )

    @staticmethod
    def _build_retrieval_query(question: str, intent: str, retry: bool) -> str:
        suffix_map = {
            "fundamental": "请补充估值、盈利质量和财务表现依据",
            "technical": "请补充趋势、均线和动量依据",
            "trading": "请补充推荐理由、买卖点和风险依据",
            "comprehensive": "请补充基本面、技术面和风险依据",
        }
        if not retry:
            return question
        return f"{question}；{suffix_map[intent]}"

    @staticmethod
    def _needs_more_evidence(intent: str, evidence: list[EvidenceItem]) -> bool:
        if len(evidence) < 2:
            return True
        top_relevance = max((item.relevance for item in evidence), default=0.0)
        if top_relevance < 0.6:
            return True
        sources = {item.source for item in evidence}
        if intent in {"fundamental", "comprehensive", "trading"} and "fundamental-summary" not in sources:
            return True
        if intent in {"technical", "comprehensive", "trading"} and "technical-summary" not in sources:
            return True
        return False

    @staticmethod
    def _merge_evidence(primary: list[EvidenceItem], secondary: list[EvidenceItem]) -> list[EvidenceItem]:
        merged: list[EvidenceItem] = []
        seen: set[tuple[str, str]] = set()
        for item in primary + secondary:
            key = (item.source, item.content)
            if key in seen:
                continue
            seen.add(key)
            merged.append(item)
        return merged[:4]
