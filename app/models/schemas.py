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


class AgentToolCall(BaseModel):
    name: str
    arguments: dict[str, str | int | float | bool | None]
    status: Literal["completed", "skipped"]
    summary: str


class AgentObservation(BaseModel):
    kind: str
    summary: str


class AgentEvaluatorDecision(BaseModel):
    phase: str
    evidence_sufficient: bool
    should_retry: bool
    evidence_count: int
    top_relevance: float
    reason: str
    selected_result: str | None = None


class AgentStateTransition(BaseModel):
    state: Literal["planned", "executing", "evaluating", "completed", "failed"]
    summary: str
    timestamp: str


class AgentRunStep(BaseModel):
    phase: Literal["planner", "executor", "evaluator", "finalization"]
    status: Literal["planned", "executing", "evaluating", "completed", "failed", "cancelled"]
    summary: str
    timestamp: str


class AgentRunRecord(BaseModel):
    run_id: str
    parent_run_id: str | None = None
    resumed_from_run_id: str | None = None
    symbol: str
    question: str
    status: Literal["planned", "executing", "evaluating", "completed", "failed", "cancelled"]
    created_at: str
    updated_at: str
    failure_reason: str | None = None
    resume_attempt_count: int = 0
    steps: list[AgentRunStep]


class AgentTraceRecord(BaseModel):
    run_id: str
    recorded_at: str
    symbol: str
    question: str
    mode: str
    intent: str
    plan: list[str]
    expected_tools: list[str]
    tool_calls: list[AgentToolCall]
    observations: list[AgentObservation]
    evaluator_decisions: list[AgentEvaluatorDecision]
    state_transitions: list[AgentStateTransition]
    final_state: Literal["planned", "executing", "evaluating", "completed", "failed"]
    failure_reason: str | None = None
    reflection: list[str]
    recommendation: str
    confidence: float
    evidence_sources: list[str]


class AskResponse(BaseModel):
    symbol: str
    company_name: str
    answer: str
    recommendation: Recommendation
    signals: BuySellSignal
    evidence: list[EvidenceItem]
    evaluation: EvaluationScores
