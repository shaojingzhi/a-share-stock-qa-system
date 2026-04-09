from __future__ import annotations

from app.core.config import Settings
from app.models.schemas import AskRequest, AskResponse, BuySellSignal, Recommendation
from app.services.data_provider import AkshareStockDataProvider
from app.services.evaluation import EvaluationService
from app.services.knowledge_base import KnowledgeBaseService
from app.services.llm_client import LLMClient


class StockQAService:
    def __init__(
        self,
        settings: Settings,
        data_provider: AkshareStockDataProvider,
        knowledge_base: KnowledgeBaseService,
        evaluation_service: EvaluationService,
    ) -> None:
        self.settings = settings
        self.data_provider = data_provider
        self.knowledge_base = knowledge_base
        self.evaluation_service = evaluation_service
        self.llm_client = LLMClient(settings.llm_api_key, settings.llm_base_url, settings.llm_model)

    async def answer(self, payload: AskRequest) -> AskResponse:
        snapshot = self.data_provider.get_snapshot(payload.symbol)
        fundamental_summary = self.data_provider.build_fundamental_summary(snapshot)
        technical_summary = self.data_provider.build_technical_summary(snapshot)
        evidence = self.knowledge_base.retrieve(
            payload.symbol,
            payload.question,
            [fundamental_summary, technical_summary],
            snapshot.timestamp,
        )
        recommendation = self._build_recommendation(snapshot)
        signals = self._build_signals(snapshot)
        answer = await self._build_answer(payload, snapshot.company_name, fundamental_summary, technical_summary, evidence, recommendation, signals)
        evaluation = self.evaluation_service.score(payload.question, answer, len(evidence), recommendation)
        return AskResponse(
            symbol=payload.symbol,
            company_name=snapshot.company_name,
            answer=answer,
            recommendation=recommendation,
            signals=signals,
            evidence=evidence,
            evaluation=evaluation,
        )

    async def _build_answer(
        self,
        payload: AskRequest,
        company_name: str,
        fundamental_summary: str,
        technical_summary: str,
        evidence: list,
        recommendation: Recommendation,
        signals: BuySellSignal,
    ) -> str:
        prompt = LLMClient.build_prompt(payload.symbol, payload.question, [item.content for item in evidence])
        llm_response = await self.llm_client.complete(prompt)
        conclusion = llm_response or (
            f"针对 {company_name}（{payload.symbol}）的问题“{payload.question}”，当前可从基本面和技术面两侧综合判断，"
            f"结论偏向 {recommendation.action}。"
        )
        evidence_summary = "；".join(item.source for item in evidence[:2]) if evidence else "暂无新增检索证据"
        return "\n".join(
            [
                "【核心结论】",
                conclusion.strip(),
                "",
                "【基本面】",
                fundamental_summary,
                "",
                "【技术面】",
                technical_summary,
                "",
                "【推荐建议】",
                f"当前建议：{recommendation.action}（置信度 {recommendation.confidence:.0%}）。{recommendation.rationale}",
                f"买卖提示：{signals.entry_hint}；离场提示：{signals.exit_hint}。",
                "",
                "【风险提示】",
                f"重点风险：{signals.risk_note}。证据参考：{evidence_summary}。",
                "以上内容仅作研究辅助，不构成投资建议。",
            ]
        )

    def _build_recommendation(self, snapshot) -> Recommendation:
        score = 0
        score += 1 if snapshot.pe_ratio < 25 else -1
        score += 1 if snapshot.roe > 10 else 0
        score += 1 if snapshot.ma5 >= snapshot.ma20 else -1
        score += 1 if snapshot.rsi < 70 else -1

        if score >= 3:
            action = "buy"
            confidence = 0.78
            rationale = "估值与趋势共振，短中期信号相对积极。"
        elif score == 2:
            action = "watch"
            confidence = 0.66
            rationale = "基本面尚可，但仍需等待更强确认信号。"
        elif score >= 0:
            action = "hold"
            confidence = 0.58
            rationale = "指标分化，适合跟踪而非激进加仓。"
        else:
            action = "sell"
            confidence = 0.62
            rationale = "趋势和估值信号偏弱，应优先控制回撤。"
        return Recommendation(action=action, confidence=confidence, rationale=rationale)

    def _build_signals(self, snapshot) -> BuySellSignal:
        if snapshot.ma5 >= snapshot.ma20 and snapshot.rsi < 70:
            return BuySellSignal(
                bias="bullish",
                entry_hint="关注回踩 5 日均线附近后的量价配合",
                exit_hint="若跌破 20 日均线且放量走弱，可考虑止盈止损",
                risk_note="短期波动、财报低于预期和市场风格切换",
            )
        if snapshot.rsi >= 70:
            return BuySellSignal(
                bias="bearish",
                entry_hint="避免追高，等待指标回落后再观察",
                exit_hint="若高位放量滞涨，可考虑分批兑现",
                risk_note="高位震荡后回撤风险上升",
            )
        return BuySellSignal(
            bias="neutral",
            entry_hint="等待突破关键压力位或基本面催化再考虑参与",
            exit_hint="跌破阶段支撑位时应重新评估仓位",
            risk_note="趋势未完全明朗，容易出现反复震荡",
        )
