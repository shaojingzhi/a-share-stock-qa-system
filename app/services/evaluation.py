from app.models.schemas import EvaluationScores, Recommendation


class EvaluationService:
    def score(
        self,
        question: str,
        answer: str,
        evidence_count: int,
        recommendation: Recommendation,
    ) -> EvaluationScores:
        relevance = 0.9 if any(keyword in answer for keyword in ["基本面", "技术面", "风险"]) else 0.72
        groundedness = min(0.95, 0.55 + evidence_count * 0.12)
        timeliness = 0.82 if "当前" in answer or "最新" in answer else 0.68
        recommendation_quality = 0.86 if recommendation.confidence >= 0.6 else 0.7
        notes = [
            f"问题长度 {len(question)}，适合做深度问答。",
            f"本次引用证据 {evidence_count} 条。",
            "推荐质量为启发式分数，后续应接入历史回测。",
        ]
        return EvaluationScores(
            answer_relevance=round(relevance, 2),
            answer_groundedness=round(groundedness, 2),
            timeliness=round(timeliness, 2),
            recommendation_quality=round(recommendation_quality, 2),
            notes=notes,
        )
