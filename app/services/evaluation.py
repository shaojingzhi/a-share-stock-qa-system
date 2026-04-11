from app.models.schemas import EvaluationDetail, EvaluationScores, Recommendation


SECTION_HEADERS = ["【核心结论】", "【基本面】", "【技术面】", "【推荐建议】", "【风险提示】"]
QUESTION_INTENTS = {
    "基本面": "【基本面】",
    "技术面": "【技术面】",
    "风险": "【风险提示】",
    "买入": "【推荐建议】",
    "卖出": "【推荐建议】",
    "推荐": "【推荐建议】",
}
ACTION_LABELS = {
    "buy": "买入",
    "hold": "持有",
    "sell": "卖出",
    "watch": "观察",
}


class EvaluationService:
    def score(
        self,
        question: str,
        answer: str,
        evidence_count: int,
        recommendation: Recommendation,
    ) -> EvaluationScores:
        breakdown = [
            self._score_relevance(question, answer),
            self._score_groundedness(answer, evidence_count),
            self._score_timeliness(answer, evidence_count),
            self._score_recommendation_quality(answer, recommendation),
        ]
        metric_scores = {item.key: item.score for item in breakdown}
        notes = [item.summary for item in breakdown]
        return EvaluationScores(
            answer_relevance=metric_scores["answer_relevance"],
            answer_groundedness=metric_scores["answer_groundedness"],
            timeliness=metric_scores["timeliness"],
            recommendation_quality=metric_scores["recommendation_quality"],
            breakdown=breakdown,
            notes=notes,
        )

    def _score_relevance(self, question: str, answer: str) -> EvaluationDetail:
        section_hits = sum(header in answer for header in SECTION_HEADERS)
        intent_hits = sum(intent in question and target in answer for intent, target in QUESTION_INTENTS.items())
        score = min(0.96, 0.45 + section_hits * 0.08 + intent_hits * 0.12)
        return self._detail(
            key="answer_relevance",
            label="相关性",
            score=score,
            summary=f"回答覆盖 {section_hits} 个固定分区，并命中 {intent_hits} 个问题意图，相关性更可解释。",
        )

    def _score_groundedness(self, answer: str, evidence_count: int) -> EvaluationDetail:
        references_evidence = evidence_count > 0 and "证据参考" in answer and "暂无新增检索证据" not in answer
        score = min(0.97, 0.42 + evidence_count * 0.16 + (0.12 if references_evidence else 0.0))
        return self._detail(
            key="answer_groundedness",
            label="可信度",
            score=score,
            summary=f"本次检索到 {evidence_count} 条证据，且{'已' if references_evidence else '未'}在回答中显式引用证据来源。",
        )

    def _score_timeliness(self, answer: str, evidence_count: int) -> EvaluationDetail:
        freshness_hits = sum(keyword in answer for keyword in ["当前", "最新", "今日", "近期"])
        score = min(0.94, 0.58 + freshness_hits * 0.08 + (0.08 if evidence_count else 0.0))
        return self._detail(
            key="timeliness",
            label="时效性",
            score=score,
            summary=f"回答包含 {freshness_hits} 个时效提示词，{'并结合了最新检索证据' if evidence_count else '但当前缺少检索证据补充'}。",
        )

    def _score_recommendation_quality(self, answer: str, recommendation: Recommendation) -> EvaluationDetail:
        confidence_score = min(1.0, max(0.0, recommendation.confidence))
        rationale_parts = [item for item in recommendation.rationale.split("；") if item.strip()]
        rationale_score = min(1.0, 0.45 + len(rationale_parts) * 0.2)
        action_label = ACTION_LABELS.get(recommendation.action, recommendation.action)
        action_aligned = recommendation.action in answer or action_label in answer
        consistency_score = 0.92 if action_aligned else 0.6
        score = confidence_score * 0.45 + rationale_score * 0.35 + consistency_score * 0.2
        return self._detail(
            key="recommendation_quality",
            label="推荐质量",
            score=score,
            summary=(
                f"推荐质量由置信度、理由充分性和结论一致性共同评分；"
                f"当前提炼出 {len(rationale_parts)} 条主要理由。"
            ),
        )

    @staticmethod
    def _detail(key: str, label: str, score: float, summary: str) -> EvaluationDetail:
        return EvaluationDetail(key=key, label=label, score=round(score, 2), summary=summary)
