# PRD: 面试级 A 股研究 Agent 增强版

## 1. Overview

当前项目已经具备 A 股问答、RAG、推荐、评估和基础 tool calling 能力，但离“可用于 AI Agent 面试展示”的成熟项目还有明显差距。现阶段系统更像一个具备 agent 元素的智能问答应用，而不是一个完整的研究型 agent。

本次增强的目标是基于现有 `Ralph` 架构，升级为一个更适合面试展示的 A 股研究 Agent MVP。重点补齐以下能力：

- 可解释的 agent trace
- reflection 和 retry 闭环
- 更具展示价值的高价值研究工具
- 更可信的 benchmark 和推荐验证
- 更完整的 demo 叙事和交互体验

## 2. Goals

1. 将当前项目升级为一个能清晰展示 `plan -> tool call -> observe -> reflect -> retry -> answer -> evaluate` 流程的 Agent 系统。
2. 让面试官可以通过 UI 和文档快速理解系统架构、推理过程和验证方法。
3. 增加至少 4 类高价值研究工具：新闻摘要、公告解析、股票筛选、简单回测。
4. 增加一套最小但可信的 benchmark / evaluation 工作流。
5. 所有新增故事都要足够小，适合 `Ralph` 单轮推进。

## 3. User Stories

### US-008 Add structured agent trace model

As an interviewer, I want the system to persist a structured agent trace so that I can inspect how the agent decided what to do.

**Acceptance Criteria**

- Add a structured agent trace model for plan, tool calls, observations, reflection, and final mode
- Persist the trace to local storage per request
- Keep the existing public response schema backward-compatible
- Document which fields are trace-only and which remain user-facing

### US-009 Show agent trace in the UI

As a demo viewer, I want to see the agent trace in the browser so that the system feels like a real agent instead of a black box.

**Acceptance Criteria**

- Add a trace panel to the existing web UI
- Show plan steps, tool calls, and reflection results in a readable order
- Keep the existing answer panel intact
- Verify in browser using dev-browser skill

### US-010 Add reflection and retry loop

As a user, I want the agent to detect weak evidence and retry retrieval or tool usage so that the final answer is better grounded.

**Acceptance Criteria**

- Add an explicit evidence sufficiency check after tool execution
- Trigger one bounded retry when evidence is weak or incomplete
- Record the retry decision and result in the trace
- Keep the retry bounded to avoid runaway loops

### US-011 Add news summary tool

As a researcher, I want the agent to retrieve and summarize recent stock-related news so that the answer can include near-term catalysts and risks.

**Acceptance Criteria**

- Add a news retrieval tool with a stable interface
- Return recent headlines or summary snippets as traceable evidence
- Make the tool available in tool-calling mode
- Gracefully degrade when no news source is configured

### US-012 Add announcement parsing tool

As a researcher, I want the agent to parse company announcements so that important corporate events can affect the analysis.

**Acceptance Criteria**

- Add an announcement retrieval/parsing tool
- Extract key event type, date, and summary
- Make announcement results visible in trace and evidence
- Gracefully degrade when no announcement source is configured

### US-013 Add stock screener tool

As a user, I want the agent to screen candidate stocks using simple rules so that the project demonstrates more than single-stock QA.

**Acceptance Criteria**

- Add a stock screener tool that returns a small candidate list
- Support simple rule-based filters such as valuation, growth, and trend
- Provide a result format that can be consumed by the agent and displayed in the UI
- Keep the initial scope small and deterministic

### US-014 Add simple backtest for recommendations

As an interviewer, I want to see a minimal recommendation backtest so that the project demonstrates a feedback loop beyond text quality.

**Acceptance Criteria**

- Add a simple backtest utility over stored recommendation history
- Report basic metrics such as win rate, average return, and drawdown proxy
- Keep the implementation explicitly labeled as MVP-level
- Surface the result in API output or a simple report file

### US-015 Add benchmark and evaluation harness

As a system builder, I want a repeatable benchmark workflow so that the quality of answers and recommendations can be demonstrated quantitatively.

**Acceptance Criteria**

- Add a small benchmark dataset or fixture set
- Add a script or endpoint to run benchmark evaluation
- Score answer quality and recommendation quality separately
- Save benchmark results for later comparison

### US-016 Add interview demo mode and docs

As a presenter, I want a clear demo path so that I can show the project in an interview without explaining everything manually.

**Acceptance Criteria**

- Add a demo walkthrough section in documentation
- Add one or more recommended demo prompts
- Explain the architecture in a concise diagram-like section
- Make it easy to show the difference between heuristic fallback and true tool calling

## 4. Functional Requirements

1. The system must persist a structured agent trace per request.
2. The UI must expose the trace in a readable and demo-friendly layout.
3. The agent must support a bounded reflection/retry step when evidence is weak.
4. The tool-calling path must be able to use at least news, announcement, screener, and evidence tools.
5. The system must maintain a safe fallback path when external tools or model configuration are unavailable.
6. The system must support a minimal recommendation backtest using persisted history.
7. The system must support a repeatable benchmark run against stored prompts and expected qualities.
8. The project documentation must clearly explain how to demo the agent behavior.

## 5. Non-Goals

- Full quantitative backtesting engine
- Real-time market streaming
- Production-grade multi-user platform
- Automated trading execution
- Full compliance workflow for investment advice
- Comprehensive financial data warehouse

## 6. Design Considerations

- Keep the UI simple and credible, not visually overloaded
- Make the trace easy to follow from top to bottom
- Preserve the current answer-first reading flow
- Prefer side panel or collapsible sections for trace details

## 7. Technical Considerations

- Reuse the current FastAPI and frontend structure
- Keep backward compatibility for `/api/ask` where practical
- Avoid unbounded autonomous loops
- Keep each tool behind a stable service interface
- Ensure runtime traces and generated artifacts are either ignored or intentionally versioned
- Make external-data-dependent tools degrade gracefully in local development

## 8. Success Metrics

- A demo user can understand the full agent flow in under 3 minutes
- The system can successfully demonstrate one complete tool-calling scenario end-to-end
- The benchmark harness produces repeatable results locally
- The project includes at least one recommendation validation output beyond heuristics
- The UI clearly shows the difference between answer content and agent trace

## 9. Open Questions

- Which news and announcement source should be preferred for the first MVP implementation?
- Should benchmark results be shown in the UI, CLI output, or saved reports only?
- Should the screener be added as a new endpoint or remain internal to the agent tools?
- How much of the trace should be persisted versus only shown in memory/logs?
