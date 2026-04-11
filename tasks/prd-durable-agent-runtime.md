# PRD: Durable Agent Runtime

## 1. Introduction

当前项目已经具备 `planner / executor / evaluator` 分层、请求级 task state、结构化 trace、benchmark、backtest 和多工具 tool calling 能力。但这些能力仍然主要发生在一次 HTTP 请求内部：请求执行结束后，runtime 状态主要以 trace 形式存在，缺少可恢复、可查询、可取消、可继续执行的 durable run 模型。

本 PRD 的目标是将当前 agent 从“请求内执行的 agent workflow”升级为“具备最小 durable runtime 能力的 agent system”。第一阶段不引入复杂队列、后台 worker 或分布式调度，而是先补齐 run id、step persistence、run query、failure resume 和 cancel 状态，为后续 guardrails、human-in-the-loop、cost tracking、multi-agent 和 eval ops 打基础。

## 2. Goals

1. 为每次 agent 执行创建稳定的 `run_id`。
2. 持久化每次 run 的状态、步骤、trace 摘要和失败原因。
3. 提供查询 run 详情的 API。
4. 支持对失败 run 做最小可用的 resume。
5. 支持 cancel 状态，使 run 生命周期具备可控边界。
6. 保持现有 `/api/ask` 向后兼容，避免一次性引入复杂异步任务系统。

## 3. User Stories

### US-024 Add agent run model and run id

As a developer, I want every agent execution to have a stable run id so that I can correlate API responses, trace records, and persisted runtime state.

**Acceptance Criteria**

- Add a request-scoped `run_id` generated at the start of each `/api/ask` run
- Persist `run_id` in the agent run record
- Include `run_id` in trace records
- Keep `/api/ask` backward compatible; adding `run_id` to trace is sufficient for this story

### US-025 Persist run states and steps

As a developer, I want run states and steps to be persisted so that a completed or failed run can be inspected after the request finishes.

**Acceptance Criteria**

- Add local persistent storage for agent runs, using JSONL or a similarly lightweight local store
- Store run-level fields: `run_id`, `symbol`, `question`, `status`, `created_at`, `updated_at`, and `failure_reason`
- Store step-level entries for planner, executor, evaluator, and finalization phases
- Persist enough metadata to correlate stored steps with trace state transitions

### US-026 Add run query API

As a developer, I want to query a run by id so that I can debug durable runtime behavior without reading raw files.

**Acceptance Criteria**

- Add `GET /api/runs/{run_id}` or equivalent endpoint
- Return run metadata and ordered steps
- Return `404` for missing runs
- Keep response JSON simple and implementation-oriented

### US-027 Add resume from failed run

As a developer, I want to resume a failed run so that transient tool or model errors do not require starting entirely from scratch.

**Acceptance Criteria**

- Add a minimal resume endpoint, such as `POST /api/runs/{run_id}/resume`
- Resume only runs in `failed` status
- Reuse original `symbol` and `question`
- Create either a new run linked to the original run or update the original run with a resume attempt
- Record resume attempt metadata in persistent storage
- Keep the implementation bounded; no unbounded retry loops

### US-028 Add cancellation state

As a developer, I want a run to support a cancellation state so that the runtime can represent user or system stop requests.

**Acceptance Criteria**

- Add `cancelled` as a persisted run status
- Add `POST /api/runs/{run_id}/cancel` or equivalent endpoint
- Cancelling a completed run must return a clear no-op or conflict response
- Cancelling a failed or pending run must persist the new state
- Document that cancellation is initially state-level only and does not yet terminate background workers

### US-029 Add durable runtime docs and benchmark hook

As a maintainer, I want durable runtime behavior documented and benchmark-visible so that future work can build on it safely.

**Acceptance Criteria**

- Document the run model, step model, and run lifecycle
- Document how `/api/ask`, trace, and run storage relate to each other
- Add basic durable runtime metadata to benchmark output, such as `run_id` and final run status when available
- Keep docs engineering-focused and avoid non-runtime narrative

## 4. Functional Requirements

1. The system must generate a `run_id` for each agent run.
2. The system must persist run-level state locally.
3. The system must persist ordered run steps locally.
4. The system must expose a run query API.
5. The system must support a minimal resume flow for failed runs.
6. The system must support a `cancelled` state.
7. Existing `/api/ask` behavior must remain usable without requiring clients to adopt the new run API immediately.
8. Benchmark output should include durable runtime metadata when available.

## 5. Non-Goals

- No distributed queue or worker system in this round
- No background execution engine in this round
- No multi-user run ownership or authentication in this round
- No production database migration in this round
- No full replay of partial steps in this round
- No human approval workflow in this round

## 6. Design Considerations

- Prefer a lightweight local JSONL store for the first implementation
- Keep `/api/ask` simple and backward compatible
- Keep run query output readable for debugging
- Ensure storage format can later migrate to SQLite/Postgres without rewriting all agent code
- Avoid adding interview-specific language to public docs

## 7. Technical Considerations

- A new `AgentRunStore` or equivalent service should own persistence
- A new run should be created before planner execution begins
- State transitions from `AgentStateMachine` should be reflected in run steps
- Resume should call the existing ask pipeline with the original payload and a resume marker
- Cancel can initially be a state mutation because execution is still request-scoped
- Benchmark should not pollute normal run storage unless explicitly configured to do so

## 8. Success Metrics

- A single `/api/ask` call produces a queryable run record
- A failed run can be inspected with its failure reason and ordered steps
- A failed run can be resumed through an API endpoint
- A run can be marked `cancelled` through an API endpoint
- Benchmark still runs locally and can include durable runtime metadata

## 9. Open Questions

- Should `/api/ask` return `run_id` directly, or should `run_id` remain trace/run-query only for now?
- Should resume mutate the original run or create a linked child run?
- Should the first durable store be JSONL only, or should SQLite be introduced immediately?
- Should benchmark runs persist durable run records or continue using isolated benchmark-only stores?
