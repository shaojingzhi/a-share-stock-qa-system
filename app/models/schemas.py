from typing import Literal

from pydantic import BaseModel, Field


class AskRequest(BaseModel):
    symbol: str = Field(..., pattern=r"^\d{6}$", description="A股股票代码")
    question: str = Field(..., min_length=5, description="用户问题")


class EvidenceItem(BaseModel):
    source: str
    content: str
    relevance: float
    timestamp: str


class Recommendation(BaseModel):
    action: Literal["buy", "hold", "sell", "watch"]
    confidence: float
    rationale: str


class BuySellSignal(BaseModel):
    bias: Literal["bullish", "neutral", "bearish"]
    entry_hint: str
    exit_hint: str
    risk_note: str


class EvaluationDetail(BaseModel):
    key: str
    label: str
    score: float
    summary: str


class EvaluationScores(BaseModel):
    answer_relevance: float
    answer_groundedness: float
    timeliness: float
    recommendation_quality: float
    breakdown: list[EvaluationDetail]
    notes: list[str]


class AskResponse(BaseModel):
    symbol: str
    company_name: str
    answer: str
    recommendation: Recommendation
    signals: BuySellSignal
    evidence: list[EvidenceItem]
    evaluation: EvaluationScores
