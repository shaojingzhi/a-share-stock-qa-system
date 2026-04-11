from __future__ import annotations

from dataclasses import dataclass

from app.models.schemas import AgentEvaluatorDecision, AskRequest, EvidenceItem
from app.services.agent_evaluator import AgentEvaluator
from app.services.agent_planner import AgentPlan
from app.services.agent_runner import AgentRunner
from app.services.data_provider import StockSnapshot
from app.services.llm_client import LLMClient
from app.services.stock_tools import StockToolExecutor


@dataclass
class AgentExecutionResult:
    mode: str
    intent: str
    plan: list[str]
    expected_tools: list[str]
    snapshot: StockSnapshot
    fundamental_summary: str
    technical_summary: str
    evidence: list[EvidenceItem]
    final_answer: str | None
    tool_trace: list[dict]
    observations: list[dict[str, str]]
    evaluator_decisions: list[dict]
    reflection: list[str]


class AgentExecutor:
    def __init__(self, agent_runner: AgentRunner, data_provider, knowledge_base, evaluator: AgentEvaluator) -> None:
        self.agent_runner = agent_runner
        self.data_provider = data_provider
        self.knowledge_base = knowledge_base
        self.evaluator = evaluator

    async def execute(self, payload: AskRequest, plan: AgentPlan, llm_client: LLMClient) -> AgentExecutionResult:
        if llm_client.is_configured():
            tool_call_result = await self._run_tool_calling(payload, plan, llm_client)
            if tool_call_result is not None:
                return tool_call_result
        return self._run_heuristic(payload)

    def _run_heuristic(self, payload: AskRequest) -> AgentExecutionResult:
        run = self.agent_runner.run(payload)
        snapshot = run.snapshot
        observations = [
            {"kind": "planner", "summary": f"planner 产出 intent={run.intent}，预期工具={', '.join(run.tools)}"},
            {"kind": "stock_snapshot", "summary": f"已获取 {snapshot.company_name} 的股票快照"},
            {"kind": "evidence", "summary": f"本轮检索到 {len(run.evidence)} 条证据"},
        ]
        return AgentExecutionResult(
            mode="heuristic-agent-runner",
            intent=run.intent,
            plan=run.plan,
            expected_tools=run.tools,
            snapshot=snapshot,
            fundamental_summary=run.fundamental_summary,
            technical_summary=run.technical_summary,
            evidence=run.evidence,
            final_answer=None,
            tool_trace=[],
            observations=observations,
            evaluator_decisions=run.evaluator_decisions,
            reflection=run.reflection,
        )

    async def _run_tool_calling(self, payload: AskRequest, plan: AgentPlan, llm_client: LLMClient) -> AgentExecutionResult | None:
        stock_tools = StockToolExecutor(self.data_provider, self.knowledge_base, request_symbol=payload.symbol)

        tool_response = await self._invoke_tool_calling_round(stock_tools, payload, plan.expected_tools, llm_client, retry=False)
        if tool_response is None or not tool_response.get("content") or not tool_response.get("trace"):
            return None

        snapshot = stock_tools.get_snapshot_model(payload.symbol)
        fundamental_summary = stock_tools.get_fundamental_summary_text(payload.symbol)
        technical_summary = stock_tools.get_technical_summary_text(payload.symbol)
        evidence = self._resolve_tool_calling_evidence(payload, tool_response["trace"], stock_tools)
        reflection = ["模型使用 tool calling 完成首轮分析。"]
        observations = [
            {"kind": "planner", "summary": f"planner 产出 intent={plan.intent}，预期工具={', '.join(plan.expected_tools)}"},
            {"kind": "stock_snapshot", "summary": f"已获取 {snapshot.company_name} 的股票快照"},
            {"kind": "evidence", "summary": f"首轮工具调用返回 {len(evidence)} 条证据"},
        ]
        if any(item.get("tool") == "get_recent_news" for item in tool_response["trace"]):
            news_count = sum(1 for item in evidence if str(item.source).startswith("news-"))
            observations.append({"kind": "news", "summary": f"新闻工具补充了 {news_count} 条消息面证据"})
        if any(item.get("tool") == "get_recent_announcements" for item in tool_response["trace"]):
            announcement_count = sum(1 for item in evidence if str(item.source).startswith("announcement-"))
            observations.append({"kind": "announcement", "summary": f"公告工具补充了 {announcement_count} 条公司公告证据"})
        if any(item.get("tool") == "screen_candidate_stocks" for item in tool_response["trace"]):
            screener_count = sum(1 for item in evidence if str(item.source).startswith("screener-"))
            observations.append({"kind": "screener", "summary": f"筛选工具返回了 {screener_count} 条候选股票证据"})

        first_decision = self.evaluator.assess_evidence(payload.question, evidence, phase="executor-initial", intent=plan.intent)
        evaluator_decisions = [first_decision.model_dump()]
        if first_decision.should_retry:
            reflection.append("首轮工具调用证据不足，已执行一次有界重试。")
            retry_response = await self._invoke_tool_calling_round(stock_tools, payload, plan.expected_tools, llm_client, retry=True)
            if retry_response is not None and retry_response.get("content") and retry_response.get("trace"):
                retry_evidence = self._resolve_tool_calling_evidence(payload, retry_response["trace"], stock_tools)
                retry_decision = self.evaluator.assess_evidence(payload.question, retry_evidence, phase="executor-retry", intent=plan.intent)
                evaluator_decisions.append(retry_decision.model_dump())
                comparison = self.evaluator.compare_evidence(payload.question, current=evidence, candidate=retry_evidence, intent=plan.intent)
                selected_evidence = retry_evidence if comparison.use_candidate else evidence
                evaluator_decisions.append(
                    AgentEvaluatorDecision(
                        phase="executor-selection",
                        evidence_sufficient=not first_decision.should_retry if not comparison.use_candidate else not retry_decision.should_retry,
                        should_retry=False,
                        evidence_count=len(selected_evidence),
                        top_relevance=round(max((item.relevance for item in selected_evidence), default=0.0), 2),
                        reason=comparison.reason,
                        selected_result="candidate" if comparison.use_candidate else "current",
                    ).model_dump()
                )
                merged_trace = tool_response["trace"] + retry_response["trace"]
                tool_response = {"content": tool_response["content"], "trace": merged_trace}
                if comparison.use_candidate:
                    tool_response = {"content": retry_response["content"], "trace": merged_trace}
                    evidence = retry_evidence
                observations.append({"kind": "retry", "summary": f"重试后拿到 {len(retry_evidence)} 条证据"})
                observations.append({"kind": "evaluator", "summary": comparison.reason})
                if comparison.use_candidate and retry_decision.evidence_sufficient:
                    reflection.append("重试后的证据已满足当前回答要求。")
                elif comparison.use_candidate:
                    reflection.append("重试结果优于首轮，但证据仍有限，已保留重试后的最佳结果。")
                else:
                    reflection.append("重试未优于首轮结果，已保留首轮最佳结果。")
            else:
                observations.append({"kind": "retry", "summary": "重试未返回有效工具结果，沿用首轮分析。"})
                reflection.append("重试失败，已安全回退到首轮结果。")
        else:
            reflection.append("首轮工具调用证据充足，无需重试。")
            observations.append({"kind": "evaluator", "summary": first_decision.reason})

        return AgentExecutionResult(
            mode="llm-tool-calling",
            intent=plan.intent,
            plan=plan.steps,
            expected_tools=plan.expected_tools,
            snapshot=snapshot,
            fundamental_summary=fundamental_summary,
            technical_summary=technical_summary,
            evidence=evidence,
            final_answer=tool_response["content"],
            tool_trace=tool_response.get("trace", []),
            observations=observations,
            evaluator_decisions=evaluator_decisions,
            reflection=reflection,
        )

    async def _invoke_tool_calling_round(self, stock_tools: StockToolExecutor, payload: AskRequest, expected_tools: list[str], llm_client: LLMClient, *, retry: bool) -> dict | None:
        user_prompt = (
            f"请分析股票 {payload.symbol}，回答问题：{payload.question}。"
            "必要时调用工具获取行情、基本面、技术面和证据，再给出最终结构化回答。"
        )
        user_prompt += f"planner 建议优先考虑这些工具：{', '.join(expected_tools)}。"
        if any(keyword in payload.question for keyword in ["新闻", "消息", "催化", "热点", "风险"]):
            user_prompt += "如与消息面、催化剂或短期风险相关，请优先考虑调用 get_recent_news。"
        if any(keyword in payload.question for keyword in ["公告", "披露", "合同", "回购", "减持", "增持"]):
            user_prompt += "如与公司事件或披露相关，请优先考虑调用 get_recent_announcements。"
        if any(keyword in payload.question for keyword in ["筛选", "股票池", "候选", "选股"]):
            user_prompt += "如问题涉及股票池或选股，请优先考虑调用 screen_candidate_stocks。"
        if retry:
            user_prompt += "首轮证据不足，请优先补充 retrieve_evidence；如果问题涉及消息面、风险或公告，也请考虑再次调用 get_recent_news 或 get_recent_announcements。"

        return await llm_client.complete_with_tools(
            system_prompt=LLMClient.build_tool_calling_system_prompt(),
            user_prompt=user_prompt,
            tools=stock_tools.tool_definitions(),
            tool_executor=stock_tools.execute,
        )

    def _resolve_tool_calling_evidence(self, payload: AskRequest, trace: list[dict], stock_tools: StockToolExecutor) -> list[EvidenceItem]:
        evidence: list[EvidenceItem] = []
        retrieve_calls = [item for item in trace if item.get("tool") == "retrieve_evidence"]
        if retrieve_calls:
            latest = retrieve_calls[-1].get("arguments", {})
            question = str(latest.get("question", payload.question))
            focus = str(latest.get("focus", ""))
            cached = stock_tools.get_cached_evidence_items(payload.symbol, question, focus)
            if cached is not None:
                evidence.extend(cached)
            else:
                evidence.extend(stock_tools.get_evidence_items(payload.symbol, question, focus))
        else:
            evidence.extend(stock_tools.get_evidence_items(payload.symbol, payload.question))

        news_calls = [item for item in trace if item.get("tool") == "get_recent_news"]
        if news_calls:
            latest_news = news_calls[-1].get("arguments", {})
            limit = StockToolExecutor._coerce_limit(latest_news.get("limit", 3) or 3)
            news_items = stock_tools.get_cached_news_items(payload.symbol, limit=limit) or stock_tools.get_news_items(payload.symbol, limit=limit)
            evidence.extend(self._build_news_evidence(news_items))

        announcement_calls = [item for item in trace if item.get("tool") == "get_recent_announcements"]
        if announcement_calls:
            latest_announcement = announcement_calls[-1].get("arguments", {})
            limit = StockToolExecutor._coerce_limit(latest_announcement.get("limit", 3) or 3)
            announcement_items = stock_tools.get_cached_announcement_items(payload.symbol, limit=limit) or stock_tools.get_announcement_items(payload.symbol, limit=limit)
            evidence.extend(self._build_announcement_evidence(announcement_items))

        screener_calls = [item for item in trace if item.get("tool") == "screen_candidate_stocks"]
        if screener_calls:
            latest_screen = screener_calls[-1].get("arguments", {})
            limit = StockToolExecutor._coerce_limit(latest_screen.get("limit", 3) or 3)
            screener_json = stock_tools.screen_candidate_stocks(
                limit=limit,
                max_pe=float(latest_screen.get("max_pe", 30) or 30),
                min_revenue_growth=float(latest_screen.get("min_revenue_growth", 5) or 5),
                require_positive_trend=bool(latest_screen.get("require_positive_trend", True)),
            )
            screener_items = __import__("json").loads(screener_json).get("items", [])
            evidence.extend(self._build_screener_evidence(screener_items))

        return evidence[:6]

    def _build_news_evidence(self, news_items: list[dict[str, str]]) -> list[EvidenceItem]:
        from app.models.schemas import EvidenceItem

        evidence: list[EvidenceItem] = []
        for item in news_items[:3]:
            title = item.get("title", "").strip()
            if not title:
                continue
            content = item.get("content", "").strip()
            source = item.get("source", "市场新闻")
            published_at = item.get("published_at", "latest")
            snippet = title if not content else f"{title}：{content[:120]}"
            evidence.append(EvidenceItem(source=f"news-{source}", content=snippet, relevance=0.72, timestamp=published_at))
        return evidence

    def _build_announcement_evidence(self, announcement_items: list[dict[str, str]]) -> list[EvidenceItem]:
        from app.models.schemas import EvidenceItem

        evidence: list[EvidenceItem] = []
        for item in announcement_items[:3]:
            title = item.get("title", "").strip()
            if not title:
                continue
            notice_type = item.get("announcement_type", "公司公告").strip() or "公司公告"
            published_at = item.get("published_at", "latest")
            evidence.append(EvidenceItem(source=f"announcement-{notice_type}", content=f"{notice_type}：{title}", relevance=0.75, timestamp=published_at))
        return evidence

    def _build_screener_evidence(self, screener_items: list[dict]) -> list[EvidenceItem]:
        from app.models.schemas import EvidenceItem

        evidence: list[EvidenceItem] = []
        for item in screener_items[:3]:
            symbol = str(item.get("symbol", "")).strip()
            if not symbol:
                continue
            company_name = str(item.get("company_name", symbol))
            summary = (
                f"候选股票 {company_name}（{symbol}），"
                f"市盈率 {float(item.get('pe_ratio', 0.0)):.2f}，"
                f"营收增速 {float(item.get('revenue_growth', 0.0)):.2f}%，"
                f"趋势 {item.get('trend', 'unknown')}。"
            )
            evidence.append(EvidenceItem(source="screener-candidate", content=summary, relevance=0.78, timestamp="latest"))
        return evidence
