from __future__ import annotations

import uuid

from app.core.config import Settings
from app.models.schemas import AskRequest, AskResponse, BuySellSignal, Recommendation
from app.services.agent_executor import AgentExecutor
from app.services.agent_memory import AgentMemoryService
from app.services.agent_planner import AgentPlan, AgentPlanner
from app.services.agent_run_store import AgentRunStore
from app.services.agent_state import AgentStateMachine
from app.services.data_provider import AkshareStockDataProvider
from app.services.evaluation import EvaluationService
from app.services.knowledge_base import KnowledgeBaseService
from app.services.llm_client import LLMClient
from app.services.recommendation_store import RecommendationStoreService


SIGNAL_WEIGHTS = {"positive": 2, "neutral": 0, "negative": -2}
ACTION_LABELS = {"buy": "买入", "hold": "持有", "sell": "卖出", "watch": "观察"}


class StockQAService:
    def __init__(
        self,
        settings: Settings,
        data_provider: AkshareStockDataProvider,
        knowledge_base: KnowledgeBaseService,
        evaluation_service: EvaluationService,
        recommendation_store: RecommendationStoreService,
        agent_executor: AgentExecutor,
        agent_run_store: AgentRunStore,
        agent_memory: AgentMemoryService,
        agent_planner: AgentPlanner,
    ) -> None:
        self.settings = settings
        self.data_provider = data_provider
        self.knowledge_base = knowledge_base
        self.evaluation_service = evaluation_service
        self.recommendation_store = recommendation_store
        self.agent_executor = agent_executor
        self.agent_run_store = agent_run_store
        self.agent_memory = agent_memory
        self.agent_planner = agent_planner
        self.llm_client = LLMClient(settings.llm_api_key, settings.llm_base_url, settings.llm_model)

    async def answer(self, payload: AskRequest, *, persist_side_effects: bool = True, persist_trace: bool = True, trace_memory_path: str | None = None) -> AskResponse:
        return await self._answer_internal(
            payload,
            run_id=str(uuid.uuid4()),
            parent_run_id=None,
            resumed_from_run_id=None,
            persist_side_effects=persist_side_effects,
            persist_trace=persist_trace,
            trace_memory_path=trace_memory_path,
        )

    async def resume_failed_run(self, run_id: str, *, persist_trace: bool = True, trace_memory_path: str | None = None) -> tuple[str, AskResponse]:
        source_run = self.agent_run_store.get_run(run_id)
        if source_run is None:
            raise ValueError("Run not found")
        if source_run.status != "failed":
            raise ValueError("Only failed runs can be resumed")
        child_run_id = str(uuid.uuid4())
        self.agent_run_store.persist_run(
            run_id=child_run_id,
            parent_run_id=source_run.run_id,
            resumed_from_run_id=source_run.run_id,
            symbol=source_run.symbol,
            question=source_run.question,
            status="planned",
            failure_reason=None,
            planner_steps=[],
            state_transitions=[],
        )
        if self.agent_run_store.record_resume_attempt(source_run.run_id, child_run_id) is None:
            self.agent_run_store.delete_run(child_run_id)
            raise ValueError("Run resume limit reached")
        response = await self._answer_internal(
            AskRequest(symbol=source_run.symbol, question=source_run.question),
            run_id=child_run_id,
            parent_run_id=source_run.run_id,
            resumed_from_run_id=source_run.run_id,
            persist_side_effects=True,
            persist_trace=persist_trace,
            trace_memory_path=trace_memory_path,
        )
        return child_run_id, response

    async def _answer_internal(
        self,
        payload: AskRequest,
        *,
        run_id: str,
        parent_run_id: str | None,
        resumed_from_run_id: str | None,
        persist_side_effects: bool,
        persist_trace: bool,
        trace_memory_path: str | None,
    ) -> AskResponse:
        state_machine = AgentStateMachine()
        plan: AgentPlan | None = None
        trace_payload: dict = {"run_id": run_id, "mode": "unknown", "intent": "unknown", "plan": [], "expected_tools": []}
        try:
            state_machine.transition("planned", "接收请求并生成 planner 输出。")
            self._persist_run_snapshot(
                run_id=run_id,
                parent_run_id=parent_run_id,
                resumed_from_run_id=resumed_from_run_id,
                payload=payload,
                status=state_machine.final_state,
                failure_reason=state_machine.failure_reason,
                planner_steps=[],
                state_transitions=[item.model_dump() for item in state_machine.transitions],
            )
            plan = self.agent_planner.create_plan(payload)
            self._persist_run_snapshot(
                run_id=run_id,
                parent_run_id=parent_run_id,
                resumed_from_run_id=resumed_from_run_id,
                payload=payload,
                status=state_machine.final_state,
                failure_reason=state_machine.failure_reason,
                planner_steps=plan.steps,
                state_transitions=[item.model_dump() for item in state_machine.transitions],
            )
            state_machine.transition("executing", "进入 executor 执行阶段。")
            self._persist_run_snapshot(
                run_id=run_id,
                parent_run_id=parent_run_id,
                resumed_from_run_id=resumed_from_run_id,
                payload=payload,
                status=state_machine.final_state,
                failure_reason=state_machine.failure_reason,
                planner_steps=plan.steps,
                state_transitions=[item.model_dump() for item in state_machine.transitions],
            )
            execution = await self.agent_executor.execute(payload, plan, self.llm_client)
            snapshot = execution.snapshot
            fundamental_summary = execution.fundamental_summary
            technical_summary = execution.technical_summary
            evidence = execution.evidence
            recommendation = self._build_recommendation(snapshot)
            signals = self._build_signals(snapshot, recommendation)
            if execution.final_answer is not None:
                answer = execution.final_answer
            else:
                answer = await self._build_answer(
                    payload,
                    snapshot.company_name,
                    fundamental_summary,
                    technical_summary,
                    evidence,
                    recommendation,
                    signals,
                )
            state_machine.transition("evaluating", "进入回答质量与推荐质量评估阶段。")
            self._persist_run_snapshot(
                run_id=run_id,
                parent_run_id=parent_run_id,
                resumed_from_run_id=resumed_from_run_id,
                payload=payload,
                status=state_machine.final_state,
                failure_reason=state_machine.failure_reason,
                planner_steps=plan.steps,
                state_transitions=[item.model_dump() for item in state_machine.transitions],
            )
            trace_payload = {
                "run_id": run_id,
                "mode": execution.mode,
                "intent": execution.intent,
                "plan": execution.plan,
                "expected_tools": execution.expected_tools,
                "tool_calls": [
                    {
                        "name": item["tool"],
                        "arguments": item.get("arguments", {}),
                        "status": "completed",
                        "summary": f"执行器调用了 {item['tool']}",
                    }
                    for item in execution.tool_trace
                ],
                "observations": execution.observations,
                "evaluator_decisions": execution.evaluator_decisions,
                "reflection": execution.reflection,
            }

            evaluation = self.evaluation_service.score(payload.question, answer, len(evidence), recommendation)
            response = AskResponse(
                symbol=payload.symbol,
                company_name=snapshot.company_name,
                answer=answer,
                recommendation=recommendation,
                signals=signals,
                evidence=evidence,
                evaluation=evaluation,
            )
            state_machine.transition("completed", "请求已完成，结果可返回。")
            trace_payload.update(
                {
                    "state_transitions": [item.model_dump() for item in state_machine.transitions],
                    "final_state": state_machine.final_state,
                    "failure_reason": state_machine.failure_reason,
                }
            )
            self._persist_run_snapshot(
                run_id=run_id,
                parent_run_id=parent_run_id,
                resumed_from_run_id=resumed_from_run_id,
                payload=payload,
                status=state_machine.final_state,
                failure_reason=state_machine.failure_reason,
                planner_steps=plan.steps,
                state_transitions=trace_payload["state_transitions"],
            )
            if persist_side_effects:
                try:
                    self.recommendation_store.persist(
                        payload.question,
                        response,
                        entry_price=float(snapshot.price),
                        market_timestamp=str(snapshot.timestamp),
                    )
                except (OSError, ValueError):
                    pass
            if persist_trace:
                try:
                    memory_service = self.agent_memory if trace_memory_path is None else AgentMemoryService(trace_memory_path)
                    memory_service.persist(payload, trace_payload, response)
                except OSError:
                    pass
            return response
        except Exception as exc:
            state_machine.fail(str(exc))
            trace_payload.update(
                {
                    "state_transitions": [item.model_dump() for item in state_machine.transitions],
                    "final_state": state_machine.final_state,
                    "failure_reason": state_machine.failure_reason,
                }
            )
            planner_steps = plan.steps if plan is not None else []
            self._persist_run_snapshot(
                run_id=run_id,
                parent_run_id=parent_run_id,
                resumed_from_run_id=resumed_from_run_id,
                payload=payload,
                status=state_machine.final_state,
                failure_reason=state_machine.failure_reason,
                planner_steps=planner_steps,
                state_transitions=trace_payload["state_transitions"],
            )
            if persist_trace:
                try:
                    memory_service = self.agent_memory if trace_memory_path is None else AgentMemoryService(trace_memory_path)
                    memory_service.persist_failure(payload, trace_payload, str(exc))
                except OSError:
                    pass
            raise

    def _persist_run_snapshot(
        self,
        *,
        run_id: str,
        parent_run_id: str | None,
        resumed_from_run_id: str | None,
        payload: AskRequest,
        status: str,
        failure_reason: str | None,
        planner_steps: list[str],
        state_transitions: list[dict],
    ) -> None:
        try:
            self.agent_run_store.persist_run(
                run_id=run_id,
                parent_run_id=parent_run_id,
                resumed_from_run_id=resumed_from_run_id,
                symbol=payload.symbol,
                question=payload.question,
                status=status,
                failure_reason=failure_reason,
                planner_steps=planner_steps,
                state_transitions=state_transitions,
            )
        except OSError:
            pass

    async def _build_answer(
        self,
        payload: AskRequest,
        company_name: str,
        fundamental_summary: str,
        technical_summary: str,
        evidence: list,
        recommendation: Recommendation,
        signals: BuySellSignal,
        provided_answer: str | None = None,
    ) -> str:
        llm_response = provided_answer
        if llm_response is None:
            prompt = LLMClient.build_prompt(payload.symbol, payload.question, [item.content for item in evidence])
            llm_response = await self.llm_client.complete(prompt)
        action_label = ACTION_LABELS.get(recommendation.action, recommendation.action)
        conclusion = llm_response or (
            f"针对 {company_name}（{payload.symbol}）的问题“{payload.question}”，当前可从基本面和技术面两侧综合判断，"
            f"结论偏向 {action_label}。"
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
                f"当前建议：{action_label}（置信度 {recommendation.confidence:.0%}）。{recommendation.rationale}",
                f"买卖提示：{signals.entry_hint}；离场提示：{signals.exit_hint}。",
                "",
                "【风险提示】",
                f"重点风险：{signals.risk_note}。证据参考：{evidence_summary}。",
                "以上内容仅作研究辅助，不构成投资建议。",
            ]
        )

    def _build_recommendation(self, snapshot) -> Recommendation:
        valuation_signal = self._classify_valuation(snapshot.pe_ratio, snapshot.pb_ratio)
        quality_signal = self._classify_quality(snapshot.roe, snapshot.revenue_growth)
        trend_signal = self._classify_trend(snapshot.ma5, snapshot.ma20, snapshot.change_pct)
        momentum_signal = self._classify_momentum(snapshot.rsi)
        assessments = [valuation_signal, quality_signal, trend_signal, momentum_signal]
        score = sum(SIGNAL_WEIGHTS[item[0]] for item in assessments)
        positive_count = sum(1 for level, _ in assessments if level == "positive")
        negative_count = sum(1 for level, _ in assessments if level == "negative")

        if score >= 5 and positive_count >= 3:
            action = "buy"
            confidence = 0.82
        elif score <= -4 and negative_count >= 2:
            action = "sell"
            confidence = 0.76
        elif score >= 1:
            action = "hold"
            confidence = 0.68
        else:
            action = "watch"
            confidence = 0.61

        primary_reasons = [reason for level, reason in assessments if level != "neutral"]
        if not primary_reasons:
            primary_reasons = [reason for _, reason in assessments[:2]]
        rationale = "；".join(primary_reasons[:3])
        return Recommendation(action=action, confidence=confidence, rationale=rationale)

    def _build_signals(self, snapshot, recommendation: Recommendation) -> BuySellSignal:
        if recommendation.action == "buy":
            return BuySellSignal(
                bias="bullish",
                entry_hint="优先等待回踩 5 日均线或放量突破后的二次确认再分批参与",
                exit_hint="若跌破 20 日均线且 RSI 快速转弱，应及时收紧止损",
                risk_note="追高后回撤、财报不及预期和板块风格切换会削弱买入逻辑",
            )
        if recommendation.action == "sell":
            return BuySellSignal(
                bias="bearish",
                entry_hint="避免抄底，至少等均线重新走平并出现止跌信号后再观察",
                exit_hint="若反弹无量且受阻于 20 日均线，可继续兑现或降低仓位",
                risk_note="弱趋势下贸然补仓容易放大回撤，优先保护本金",
            )
        if recommendation.action == "hold":
            return BuySellSignal(
                bias="neutral",
                entry_hint="已有仓位可继续跟踪，等待基本面或趋势信号进一步确认后再决定是否加仓",
                exit_hint="若跌破 20 日均线或基本面转弱，应重新评估持仓理由",
                risk_note="当前更像持有而非追涨窗口，需持续跟踪业绩兑现度",
            )
        return BuySellSignal(
            bias="neutral",
            entry_hint="先观察均线关系和盈利指标是否同步改善，再决定是否参与",
            exit_hint="若迟迟无法突破关键压力位，继续观望优于仓促进场",
            risk_note="信号分化阶段容易反复震荡，等待更明确的赔率机会",
        )

    @staticmethod
    def _classify_valuation(pe_ratio: float, pb_ratio: float) -> tuple[str, str]:
        if pe_ratio <= 20 and pb_ratio <= 3:
            return "positive", f"估值处于相对合理区间，动态市盈率 {pe_ratio:.2f}、市净率 {pb_ratio:.2f}"
        if pe_ratio >= 35 or pb_ratio >= 6:
            return "negative", f"估值偏高，动态市盈率 {pe_ratio:.2f}、市净率 {pb_ratio:.2f} 已抬升风险收益要求"
        return "neutral", f"估值中性，动态市盈率 {pe_ratio:.2f}、市净率 {pb_ratio:.2f} 仍需结合业绩验证"

    @staticmethod
    def _classify_quality(roe: float, revenue_growth: float) -> tuple[str, str]:
        if roe >= 12 and revenue_growth >= 10:
            return "positive", f"盈利质量较稳，ROE {roe:.2f}% 且营收增速 {revenue_growth:.2f}%"
        if roe < 6 or revenue_growth < 0:
            return "negative", f"基本面承压，ROE {roe:.2f}% 与营收增速 {revenue_growth:.2f}% 难以支撑乐观预期"
        return "neutral", f"基本面分化，ROE {roe:.2f}% 与营收增速 {revenue_growth:.2f}% 仍待进一步确认"

    @staticmethod
    def _classify_trend(ma5: float, ma20: float, change_pct: float) -> tuple[str, str]:
        premium = (ma5 - ma20) / ma20 if ma20 else 0.0
        if premium >= 0.02 and change_pct >= 0:
            return "positive", f"短线趋势占优，5 日均线高于 20 日均线约 {premium:.1%} 且当日涨跌幅 {change_pct:.2f}%"
        if premium <= -0.02 and change_pct <= 0:
            return "negative", f"趋势偏弱，5 日均线低于 20 日均线约 {abs(premium):.1%} 且当日涨跌幅 {change_pct:.2f}%"
        return "neutral", f"均线趋势尚未拉开，5 日与 20 日均线差距约 {premium:.1%}"

    @staticmethod
    def _classify_momentum(rsi: float) -> tuple[str, str]:
        if 45 <= rsi <= 65:
            return "positive", f"动量健康，RSI {rsi:.2f} 处于可持续区间"
        if rsi >= 75:
            return "negative", f"短线过热，RSI {rsi:.2f} 提示追高回撤风险"
        if rsi <= 30:
            return "negative", f"动量偏弱，RSI {rsi:.2f} 反映卖压仍待消化"
        return "neutral", f"动量中性，RSI {rsi:.2f} 暂未给出明确方向"
