from __future__ import annotations

from dataclasses import dataclass

from app.models.schemas import AskRequest


INTENT_TOOLS = {
    "fundamental": ["get_stock_snapshot", "get_fundamental_summary", "retrieve_evidence"],
    "technical": ["get_stock_snapshot", "get_technical_summary", "retrieve_evidence"],
    "trading": ["get_stock_snapshot", "get_fundamental_summary", "get_technical_summary", "retrieve_evidence"],
    "comprehensive": ["get_stock_snapshot", "get_fundamental_summary", "get_technical_summary", "retrieve_evidence"],
}


@dataclass(frozen=True)
class AgentPlan:
    intent: str
    steps: list[str]
    expected_tools: list[str]


class AgentPlanner:
    def create_plan(self, payload: AskRequest) -> AgentPlan:
        intent = self._classify_intent(payload.question)
        return AgentPlan(intent=intent, steps=self._build_steps(intent), expected_tools=INTENT_TOOLS[intent])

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
    def _build_steps(intent: str) -> list[str]:
        common = ["获取股票快照", "生成核心摘要", "检索相关证据"]
        if intent == "fundamental":
            return common + ["聚焦基本面分析", "检查证据是否足够支撑结论"]
        if intent == "technical":
            return common + ["聚焦技术面分析", "检查证据是否足够支撑结论"]
        if intent == "trading":
            return common + ["聚焦推荐和买卖点", "检查证据是否足够支撑交易建议"]
        return common + ["综合基本面与技术面", "检查证据是否足够支撑综合结论"]
