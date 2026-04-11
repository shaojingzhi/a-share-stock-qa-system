from __future__ import annotations

from dataclasses import dataclass

from app.models.schemas import AskRequest, EvidenceItem
from app.services.data_provider import AkshareStockDataProvider, StockSnapshot
from app.services.knowledge_base import KnowledgeBaseService


INTENT_TOOLS = {
    "fundamental": ["stock_snapshot", "fundamental_summary", "evidence_retrieval"],
    "technical": ["stock_snapshot", "technical_summary", "evidence_retrieval"],
    "trading": ["stock_snapshot", "fundamental_summary", "technical_summary", "evidence_retrieval"],
    "comprehensive": ["stock_snapshot", "fundamental_summary", "technical_summary", "evidence_retrieval"],
}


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
    def __init__(self, data_provider: AkshareStockDataProvider, knowledge_base: KnowledgeBaseService) -> None:
        self.data_provider = data_provider
        self.knowledge_base = knowledge_base

    def run(self, payload: AskRequest) -> AgentRunResult:
        intent = self._classify_intent(payload.question)
        plan = self._build_plan(intent)
        tools = INTENT_TOOLS[intent]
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
    def _classify_intent(question: str) -> str:
        lowered = question.lower()
        if any(keyword in question for keyword in ["基本面", "财务", "估值", "盈利"]) and "技术面" not in question:
            return "fundamental"
        if any(keyword in question for keyword in ["技术面", "均线", "rsi", "趋势"]) and "基本面" not in question:
            return "technical"
        if any(keyword in question for keyword in ["买", "卖", "买点", "卖点", "仓位", "推荐", "交易"]):
            return "trading"
        if "technical" in lowered and "fundamental" not in lowered:
            return "technical"
        return "comprehensive"

    @staticmethod
    def _build_plan(intent: str) -> list[str]:
        common = ["获取股票快照", "生成核心摘要", "检索相关证据"]
        if intent == "fundamental":
            return common + ["聚焦基本面分析", "检查证据是否足够支撑结论"]
        if intent == "technical":
            return common + ["聚焦技术面分析", "检查证据是否足够支撑结论"]
        if intent == "trading":
            return common + ["聚焦推荐和买卖点", "检查证据是否足够支撑交易建议"]
        return common + ["综合基本面与技术面", "检查证据是否足够支撑综合结论"]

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
