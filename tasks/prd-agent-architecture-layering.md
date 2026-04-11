# PRD: Agent Architecture Layering Upgrade

## 1. Introduction

当前项目已经具备 tool calling、trace、reflection/retry、benchmark、backtest 和多工具研究能力，但整体执行流仍然偏向“增强型单体问答服务”。为了进一步提升系统的工程清晰度、可维护性和可扩展性，下一轮需要把当前 agent 流程明确重构为更标准的 `planner -> executor -> evaluator` 分层架构，并补上任务状态机能力。

这一轮不追求完整的多 agent 协作，也不优先做复杂 UI，而是先把单 Agent 内核分层做清楚，让系统在 API 与 trace 层面更像一个可持续演进的 agent runtime。

## 2. Goals

1. 将现有问答流程升级为清晰的 `planner / executor / evaluator` 三层结构。
2. 为 agent 运行增加显式任务状态机，支持状态可视化、失败记录和继续扩展。
3. 保持现有 `/api/ask` 主能力可用，同时增强 trace 中的结构化运行信息。
4. 让后续的 guardrails、human-in-the-loop、long-term memory、multi-agent 能自然接入。
5. 继续遵循小故事、可单轮验证、便于后续 Ralph 逐条实现的原则。

## 3. User Stories

### US-017 Define planner layer

As a system designer, I want a dedicated planner layer so that task decomposition is explicit and not mixed with tool execution logic.

**Acceptance Criteria**

- Introduce a planner component that receives a user request and outputs a structured plan
- Planner output must include intent, ordered steps, and expected tool categories
- Planner output must be traceable in the existing trace system
- Keep current `/api/ask` compatibility intact

### US-018 Define executor layer

As a system designer, I want a dedicated executor layer so that tool execution and observation collection are isolated from planning.

**Acceptance Criteria**

- Introduce an executor component responsible for running tools and collecting observations
- Executor must support existing stock, evidence, news, announcement, and screener tools
- Executor must expose structured tool-call results and observations
- Existing retry logic must live in or clearly belong to the executor flow

### US-019 Define evaluator layer

As a system designer, I want a dedicated evaluator layer so that result checking is separate from planning and execution.

**Acceptance Criteria**

- Introduce an evaluator component for evidence sufficiency and result quality checks
- Evaluator must reuse or wrap current evidence evaluation logic
- Evaluator output must be traceable and available for later benchmark integration
- Evaluator must support a bounded “retry or continue” decision

### US-020 Add task state machine

As a developer, I want the agent run to expose explicit task states so that it is easier to debug, resume, and extend later.

**Acceptance Criteria**

- Add a task-state model such as `planned`, `executing`, `evaluating`, `completed`, `failed`
- Persist or expose the final state in trace records
- Record failure reason when a run cannot complete normally
- Keep the initial implementation simple and request-scoped

### US-021 Add planner/executor/evaluator trace sections

As a demo viewer, I want the trace to reflect architecture layers so that I can understand how the agent runtime works.

**Acceptance Criteria**

- Trace output must distinguish planner, executor, and evaluator stages
- Trace must show state transitions in order
- Existing trace UI must remain readable after the change
- Verify in browser using dev-browser skill

### US-022 Add architecture-aware benchmark hooks

As a system builder, I want the new architecture layers to be visible to benchmark workflows so that future evaluation can compare planner/executor/evaluator behavior.

**Acceptance Criteria**

- Benchmark runner can access architecture-level trace information
- Benchmark results include basic layer-aware metadata such as final mode and final state
- Existing benchmark output remains runnable in local development
- This story does not need to redesign the full benchmark scoring model yet

### US-023 Add architecture documentation

As a maintainer, I want the new layered architecture documented so that future iterations can extend the system safely.

**Acceptance Criteria**

- Document planner, executor, evaluator, and task state responsibilities
- Document how current tool calling and fallback paths map into the new structure
- Keep docs focused on engineering architecture rather than interview narrative
- Update local todo references if needed

## 4. Functional Requirements

1. The system must define a planner stage that outputs a structured plan.
2. The system must define an executor stage that runs tools and captures observations.
3. The system must define an evaluator stage that checks evidence sufficiency and retry decisions.
4. The system must expose request-scoped task states.
5. The trace system must clearly map to planner, executor, evaluator, and state transitions.
6. Existing tool calling and heuristic fallback paths must remain operational.
7. Existing `/api/ask` behavior must remain backward-compatible where practical.
8. The benchmark system must remain runnable after the refactor.

## 5. Non-Goals

- Full multi-agent orchestration in this round
- Human approval flows in this round
- Long-term user memory in this round
- Complex cost accounting in this round
- New public product surface beyond what is needed to expose the new architecture

## 6. Design Considerations

- Prefer minimal UI adjustments; focus on trace clarity rather than visual redesign
- Keep the existing answer-first layout intact
- New architecture signals should appear in trace, not overload the main answer body

## 7. Technical Considerations

- Reuse current services where possible instead of rewriting everything from scratch
- Keep the initial state machine request-scoped and lightweight
- Avoid introducing unbounded loops or orchestration complexity in this round
- Structure code so future guardrails and multi-agent roles can be attached cleanly

## 8. Success Metrics

- The runtime is clearly explainable as planner / executor / evaluator
- A single request can expose architecture-aware trace information end-to-end
- Benchmark runs still succeed after the refactor
- The codebase becomes easier to extend for guardrails, long-term memory, and multi-agent work

## 9. Open Questions

- Should task state be returned by a dedicated API or remain trace-only for now?
- Should retry remain executor-owned or be fully evaluator-triggered?
- How much planner logic should remain heuristic versus model-driven in this phase?
