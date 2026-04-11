from __future__ import annotations

from app.core.config import Settings
from app.models.schemas import AskRequest, AskResponse, BuySellSignal, Recommendation
from app.services.agent_memory import AgentMemoryService
from app.services.agent_planner import AgentPlanner
from app.services.agent_runner import AgentRunner
from app.services.data_provider import AkshareStockDataProvider
from app.services.evaluation import EvaluationService
from app.services.knowledge_base import KnowledgeBaseService
from app.services.llm_client import LLMClient
from app.services.recommendation_store import RecommendationStoreService
from app.services.stock_tools import StockToolExecutor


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
        agent_runner: AgentRunner,
        agent_memory: AgentMemoryService,
        agent_planner: AgentPlanner,
    ) -> None:
        self.settings = settings
        self.data_provider = data_provider
        self.knowledge_base = knowledge_base
        self.evaluation_service = evaluation_service
        self.recommendation_store = recommendation_store
        self.agent_runner = agent_runner
        self.agent_memory = agent_memory
        self.agent_planner = agent_planner
        self.llm_client = LLMClient(settings.llm_api_key, settings.llm_base_url, settings.llm_model)

    async def answer(self, payload: AskRequest, *, persist_side_effects: bool = True) -> AskResponse:
        tool_call_result = await self._run_tool_calling(payload)
        if tool_call_result is None:
            run = self.agent_runner.run(payload)
            snapshot = run.snapshot
            fundamental_summary = run.fundamental_summary
            technical_summary = run.technical_summary
            evidence = run.evidence
            recommendation = self._build_recommendation(snapshot)
            signals = self._build_signals(snapshot, recommendation)
            answer = await self._build_answer(
                payload,
                snapshot.company_name,
                fundamental_summary,
                technical_summary,
                evidence,
                recommendation,
                signals,
            )
            trace_payload = {
                "mode": "heuristic-agent-runner",
                "intent": run.intent,
                "plan": run.plan,
                "expected_tools": run.tools,
                "tool_calls": [],
                "observations": [
                    {"kind": "planner", "summary": f"planner 产出 intent={run.intent}，预期工具={', '.join(run.tools)}"},
                    {"kind": "stock_snapshot", "summary": f"已获取 {snapshot.company_name} 的股票快照"},
                    {"kind": "evidence", "summary": f"本轮检索到 {len(evidence)} 条证据"},
                ],
                "reflection": run.reflection,
            }
        else:
            snapshot = tool_call_result["snapshot"]
            fundamental_summary = tool_call_result["fundamental_summary"]
            technical_summary = tool_call_result["technical_summary"]
            evidence = tool_call_result["evidence"]
            answer = tool_call_result["answer"]
            recommendation = self._build_recommendation(snapshot)
            signals = self._build_signals(snapshot, recommendation)
            trace_payload = {
                "mode": "llm-tool-calling",
                "intent": tool_call_result["intent"],
                "plan": tool_call_result["plan"],
                "expected_tools": tool_call_result["expected_tools"],
                "tool_calls": [
                    {
                        "name": item["tool"],
                        "arguments": item.get("arguments", {}),
                        "status": "completed",
                        "summary": f"模型调用了 {item['tool']}",
                    }
                    for item in tool_call_result["trace"]
                ],
                "observations": tool_call_result["observations"],
                "reflection": tool_call_result["reflection"],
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
            try:
                self.agent_memory.persist(
                    payload,
                    trace_payload,
                    response,
                )
            except OSError:
                pass
        return response

    async def _run_tool_calling(self, payload: AskRequest) -> dict | None:
        if not self.llm_client.is_configured():
            return None

        plan_result = self.agent_planner.create_plan(payload)
        stock_tools = StockToolExecutor(self.data_provider, self.knowledge_base, request_symbol=payload.symbol)

        tool_response = await self._invoke_tool_calling_round(
            stock_tools,
            payload,
            plan_result.expected_tools,
            retry=False,
        )
        if tool_response is None or not tool_response.get("content") or not tool_response.get("trace"):
            return None

        snapshot = stock_tools.get_snapshot_model(payload.symbol)
        fundamental_summary = stock_tools.get_fundamental_summary_text(payload.symbol)
        technical_summary = stock_tools.get_technical_summary_text(payload.symbol)
        evidence = self._resolve_tool_calling_evidence(payload, tool_response["trace"], stock_tools)
        reflection = ["模型使用 tool calling 完成首轮分析。"]
        observations = [
            {"kind": "planner", "summary": f"planner 产出 intent={plan_result.intent}，预期工具={', '.join(plan_result.expected_tools)}"},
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

        if self._needs_more_evidence(payload.question, evidence):
            reflection.append("首轮工具调用证据不足，已执行一次有界重试。")
            retry_response = await self._invoke_tool_calling_round(
                stock_tools,
                payload,
                plan_result.expected_tools,
                retry=True,
            )
            if retry_response is not None and retry_response.get("content") and retry_response.get("trace"):
                retry_evidence = self._resolve_tool_calling_evidence(payload, retry_response["trace"], stock_tools)
                retry_is_better = self._is_better_evidence(payload.question, current=evidence, candidate=retry_evidence)
                merged_trace = tool_response["trace"] + retry_response["trace"]
                tool_response = {
                    "content": tool_response["content"],
                    "trace": merged_trace,
                }
                if retry_is_better:
                    tool_response = {
                        "content": retry_response["content"],
                        "trace": merged_trace,
                    }
                    evidence = retry_evidence
                observations.append({"kind": "retry", "summary": f"重试后拿到 {len(retry_evidence)} 条证据"})
                if retry_is_better and not self._needs_more_evidence(payload.question, retry_evidence):
                    reflection.append("重试后的证据已满足当前回答要求。")
                elif retry_is_better:
                    reflection.append("重试结果优于首轮，但证据仍有限，已保留重试后的最佳结果。")
                else:
                    reflection.append("重试未优于首轮结果，已保留首轮最佳结果。")
            else:
                observations.append({"kind": "retry", "summary": "重试未返回有效工具结果，沿用首轮分析。"})
                reflection.append("重试失败，已安全回退到首轮结果。")
        else:
            reflection.append("首轮工具调用证据充足，无需重试。")

        return {
            "intent": plan_result.intent,
            "plan": plan_result.steps,
            "expected_tools": plan_result.expected_tools,
            "snapshot": snapshot,
            "fundamental_summary": fundamental_summary,
            "technical_summary": technical_summary,
            "evidence": evidence,
            "answer": tool_response["content"],
            "trace": tool_response.get("trace", []),
            "observations": observations,
            "reflection": reflection,
        }

    async def _invoke_tool_calling_round(
        self,
        stock_tools: StockToolExecutor,
        payload: AskRequest,
        expected_tools: list[str],
        *,
        retry: bool,
    ) -> dict | None:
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

        return await self.llm_client.complete_with_tools(
            system_prompt=LLMClient.build_tool_calling_system_prompt(),
            user_prompt=user_prompt,
            tools=stock_tools.tool_definitions(),
            tool_executor=stock_tools.execute,
        )

    def _resolve_tool_calling_evidence(self, payload: AskRequest, trace: list[dict], stock_tools: StockToolExecutor) -> list:
        evidence = []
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
            news_items = stock_tools.get_cached_news_items(payload.symbol, limit=limit)
            if news_items is None:
                news_items = stock_tools.get_news_items(payload.symbol, limit=limit)
            evidence.extend(self._build_news_evidence(news_items))

        announcement_calls = [item for item in trace if item.get("tool") == "get_recent_announcements"]
        if announcement_calls:
            latest_announcement = announcement_calls[-1].get("arguments", {})
            limit = StockToolExecutor._coerce_limit(latest_announcement.get("limit", 3) or 3)
            announcement_items = stock_tools.get_cached_announcement_items(payload.symbol, limit=limit)
            if announcement_items is None:
                announcement_items = stock_tools.get_announcement_items(payload.symbol, limit=limit)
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

    def _needs_more_evidence(self, question: str, evidence: list) -> bool:
        if len(evidence) < 2:
            return True
        top_relevance = max((item.relevance for item in evidence), default=0.0)
        if top_relevance < 0.6:
            return True
        sources = {item.source for item in evidence}
        asks_fundamental = any(keyword in question for keyword in ["基本面", "财务", "估值", "盈利"])
        asks_technical = any(keyword in question for keyword in ["技术面", "均线", "RSI", "rsi", "趋势"])
        asks_trading = any(keyword in question for keyword in ["买", "卖", "买点", "卖点", "仓位", "推荐", "交易"])
        if (asks_fundamental or asks_trading) and "fundamental-summary" not in sources:
            return True
        if (asks_technical or asks_trading) and "technical-summary" not in sources:
            return True
        return False

    def _is_better_evidence(self, question: str, current: list, candidate: list) -> bool:
        current_missing = self._needs_more_evidence(question, current)
        candidate_missing = self._needs_more_evidence(question, candidate)
        if current_missing and not candidate_missing:
            return True
        if not current_missing and candidate_missing:
            return False
        current_relevance = max((item.relevance for item in current), default=0.0)
        candidate_relevance = max((item.relevance for item in candidate), default=0.0)
        if candidate_relevance > current_relevance:
            return True
        if candidate_relevance < current_relevance:
            return False
        return len(candidate) >= len(current)

    def _build_news_evidence(self, news_items: list[dict[str, str]]) -> list:
        evidence: list[dict[str, str | float]] = []
        for item in news_items[:3]:
            title = item.get("title", "").strip()
            if not title:
                continue
            content = item.get("content", "").strip()
            source = item.get("source", "市场新闻")
            published_at = item.get("published_at", "latest")
            snippet = title if not content else f"{title}：{content[:120]}"
            evidence.append(
                {
                    "source": f"news-{source}",
                    "content": snippet,
                    "relevance": 0.72,
                    "timestamp": published_at,
                }
            )
        return [StockQAService._coerce_evidence_item(item) for item in evidence]

    def _build_announcement_evidence(self, announcement_items: list[dict[str, str]]) -> list:
        evidence: list[dict[str, str | float]] = []
        for item in announcement_items[:3]:
            title = item.get("title", "").strip()
            if not title:
                continue
            notice_type = item.get("announcement_type", "公司公告").strip() or "公司公告"
            published_at = item.get("published_at", "latest")
            summary = f"{notice_type}：{title}"
            evidence.append(
                {
                    "source": f"announcement-{notice_type}",
                    "content": summary,
                    "relevance": 0.75,
                    "timestamp": published_at,
                }
            )
        return [StockQAService._coerce_evidence_item(item) for item in evidence]

    def _build_screener_evidence(self, screener_items: list[dict]) -> list:
        evidence: list[dict[str, str | float]] = []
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
            evidence.append(
                {
                    "source": "screener-candidate",
                    "content": summary,
                    "relevance": 0.78,
                    "timestamp": "latest",
                }
            )
        return [StockQAService._coerce_evidence_item(item) for item in evidence]

    @staticmethod
    def _coerce_evidence_item(item: dict):
        from app.models.schemas import EvidenceItem

        return EvidenceItem(
            source=str(item["source"]),
            content=str(item["content"]),
            relevance=float(item["relevance"]),
            timestamp=str(item["timestamp"]),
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
