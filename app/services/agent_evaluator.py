from __future__ import annotations

from dataclasses import dataclass

from app.models.schemas import AgentEvaluatorDecision, EvidenceItem


@dataclass(frozen=True)
class EvidenceComparison:
    use_candidate: bool
    reason: str


class AgentEvaluator:
    def assess_evidence(self, question: str, evidence: list[EvidenceItem], *, phase: str, intent: str | None = None) -> AgentEvaluatorDecision:
        evidence_count = len(evidence)
        top_relevance = max((item.relevance for item in evidence), default=0.0)
        if evidence_count < 2:
            return AgentEvaluatorDecision(
                phase=phase,
                evidence_sufficient=False,
                should_retry=True,
                evidence_count=evidence_count,
                top_relevance=round(top_relevance, 2),
                reason="证据条数少于 2 条，需要补充检索。",
            )
        if top_relevance < 0.6:
            return AgentEvaluatorDecision(
                phase=phase,
                evidence_sufficient=False,
                should_retry=True,
                evidence_count=evidence_count,
                top_relevance=round(top_relevance, 2),
                reason="最高相关度低于 0.6，需要补充更贴近问题的证据。",
            )

        sources = {item.source for item in evidence}
        asks_fundamental = (intent in {"fundamental", "comprehensive", "trading"}) or any(keyword in question for keyword in ["基本面", "财务", "估值", "盈利"])
        asks_technical = (intent in {"technical", "comprehensive", "trading"}) or any(keyword in question for keyword in ["技术面", "均线", "RSI", "rsi", "趋势"])
        asks_trading = (intent == "trading") or any(keyword in question for keyword in ["买", "卖", "买点", "卖点", "仓位", "推荐", "交易"])
        if (asks_fundamental or asks_trading) and "fundamental-summary" not in sources:
            return AgentEvaluatorDecision(
                phase=phase,
                evidence_sufficient=False,
                should_retry=True,
                evidence_count=evidence_count,
                top_relevance=round(top_relevance, 2),
                reason="缺少基本面摘要证据。",
            )
        if (asks_technical or asks_trading) and "technical-summary" not in sources:
            return AgentEvaluatorDecision(
                phase=phase,
                evidence_sufficient=False,
                should_retry=True,
                evidence_count=evidence_count,
                top_relevance=round(top_relevance, 2),
                reason="缺少技术面摘要证据。",
            )

        return AgentEvaluatorDecision(
            phase=phase,
            evidence_sufficient=True,
            should_retry=False,
            evidence_count=evidence_count,
            top_relevance=round(top_relevance, 2),
            reason="当前证据足以支撑本轮回答。",
        )

    def compare_evidence(self, question: str, current: list[EvidenceItem], candidate: list[EvidenceItem], *, intent: str | None = None) -> EvidenceComparison:
        current_decision = self.assess_evidence(question, current, phase="current", intent=intent)
        candidate_decision = self.assess_evidence(question, candidate, phase="candidate", intent=intent)
        if not current_decision.evidence_sufficient and candidate_decision.evidence_sufficient:
            return EvidenceComparison(use_candidate=True, reason="候选证据已满足充分性要求。")
        if current_decision.evidence_sufficient and not candidate_decision.evidence_sufficient:
            return EvidenceComparison(use_candidate=False, reason="首轮证据已经充分，候选证据未提升质量。")
        if candidate_decision.top_relevance > current_decision.top_relevance:
            return EvidenceComparison(use_candidate=True, reason="候选证据相关度更高。")
        if candidate_decision.top_relevance < current_decision.top_relevance:
            return EvidenceComparison(use_candidate=False, reason="首轮证据相关度更高。")
        if len(candidate) >= len(current):
            return EvidenceComparison(use_candidate=True, reason="候选证据数量更多或相同。")
        return EvidenceComparison(use_candidate=False, reason="首轮证据更稳定。")
