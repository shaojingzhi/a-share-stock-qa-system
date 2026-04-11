from __future__ import annotations

from dataclasses import dataclass

from app.models.schemas import AskRequest, EvidenceItem
from app.services.agent_evaluator import AgentEvaluator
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
    evaluator_decisions: list[dict]
    reflection: list[str]


class AgentRunner:
    def __init__(self, data_provider: AkshareStockDataProvider, knowledge_base: KnowledgeBaseService, planner: AgentPlanner, evaluator: AgentEvaluator) -> None:
        self.data_provider = data_provider
        self.knowledge_base = knowledge_base
        self.planner = planner
        self.evaluator = evaluator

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

        evaluator_decisions = []
        first_decision = self.evaluator.assess_evidence(payload.question, evidence, phase="heuristic-initial", intent=intent)
        evaluator_decisions.append(first_decision.model_dump())
        if first_decision.should_retry:
            reflection.append("初次检索证据不足，已执行一次补充检索。")
            second_pass = self.knowledge_base.retrieve(
                payload.symbol,
                self._build_retrieval_query(payload.question, intent, retry=True),
                [fundamental_summary, technical_summary],
                snapshot.timestamp,
            )
            evidence = self._merge_evidence(evidence, second_pass)
            final_decision = self.evaluator.assess_evidence(payload.question, evidence, phase="heuristic-final", intent=intent)
            evaluator_decisions.append(final_decision.model_dump())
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
            evaluator_decisions=evaluator_decisions,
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
