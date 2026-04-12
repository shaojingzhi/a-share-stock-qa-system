# A-Share Stock Analysis QA System

[中文说明](README.md)

This project is an A-share stock research QA system prototype. It combines structured stock data, RAG retrieval, and configurable LLM integration to support fundamental and technical analysis Q&A, while also producing stock recommendations, buy/sell hints, and evaluation results.

The current version already includes a first-step agentic workflow: without a configured LLM it falls back to intent-based planning, tool selection, and one extra retrieval pass; with a tool-capable model configured, it prefers true LLM tool calling and writes lightweight execution memory locally.

## MVP Features

- Stock code + natural language question input
- Fundamental and technical summary generation
- Persistent evidence retrieval backed by local Chroma
- Configurable LLM-powered QA pipeline
- Recommendation direction, trading hints, and risk notes
- Basic answer-quality and recommendation-quality evaluation with per-metric explanations
- Local persistence of each QA result for later recommendation backtesting
- Intent-aware internal planner, tool selection, and reflection flow
- True LLM tool calling when a compatible model is configured
- A news-summary tool can now be used in tool-calling mode as additional catalyst and risk evidence
- An announcement tool can now add company-event evidence in tool-calling mode
- A deterministic stock screener tool can return a small candidate stock pool
- An MVP backtest summary endpoint now provides a minimal recommendation feedback loop
- Local memory persistence for each agent run

## Quick Start

1. Create a virtual environment and install dependencies
2. Configure environment variables
3. Start the service

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
uvicorn app.main:app --reload
```

Open `http://127.0.0.1:8000` in your browser.

## Environment Variables

- `LLM_API_KEY`
- `LLM_BASE_URL`
- `LLM_MODEL`
- `STOCK_DATA_PROVIDER`
- `VECTOR_STORE_PATH`
- `RECOMMENDATION_STORE_PATH`
- `AGENT_MEMORY_PATH`
- `ALLOW_MOCK_DATA`

## Project Structure

- `app/main.py` FastAPI entrypoint
- `app/services/` data, retrieval, QA, and evaluation services
- `app/templates/index.html` web page template
- `app/static/` frontend scripts and styles

## Agent Architecture Layers

### Planner

- `app/services/agent_planner.py`
- Input: user request `symbol + question`
- Output: `intent`, ordered `plan steps`, and `expected_tools`
- Responsibility: decompose the task and classify execution intent without running tools directly

### Executor

- `app/services/agent_executor.py`
- Input: planner output, request context, and the LLM client
- Output: execution result, `tool_trace`, `observations`, and optional `final_answer`
- Responsibility: run either the heuristic or tool-calling path, collect tool results, build observations, and perform bounded retry

### Evaluator

- `app/services/agent_evaluator.py`
- Input: question, evidence set, and phase context
- Output: structured `evaluator_decisions`
- Responsibility: decide whether evidence is sufficient, whether retry is needed, and whether retry output is better than the current result

### Task State

- `app/services/agent_state.py`
- Current request-scoped states: `planned`, `executing`, `evaluating`, `completed`, `failed`
- Responsibility: track runtime state transitions and failure reasons for a single ask request

## Execution Path Mapping

### Heuristic Fallback Path

- Without a configured LLM, the system enters the `planner` first, then lets the `executor` invoke the current heuristic runner as the local execution path
- The heuristic runner handles local summaries and retrieval, and in the current implementation it still reuses planner-derived context for fallback execution
- The evaluator decides whether the evidence is sufficient and whether one extra retrieval pass is needed

### Tool Calling Path

- With a configured LLM, the system follows `planner -> executor(tool calling) -> evaluator -> answer`
- The planner provides `expected_tools`
- The executor performs model-driven tool calls and collects `tool_calls` plus `observations`
- The evaluator decides whether first-pass evidence is sufficient, whether to retry, and whether to keep the first-pass or retry result

## Trace and Architecture Fields

- `/api/trace/latest` currently exposes:
  - `run_id`
  - `intent`
  - `plan`
  - `expected_tools`
  - `tool_calls`
  - `observations`
  - `evaluator_decisions`
  - `state_transitions`
  - `final_state`
  - `failure_reason`
- These fields describe runtime behavior and do not change the existing `/api/ask` response contract

## Durable Runtime

- Each `/api/ask` execution generates a request-scoped `run_id`
- The trace persists that `run_id` to `AGENT_MEMORY_PATH` so planner / executor / evaluator behavior can be correlated for a single execution
- The run store persists a durable record for the same `run_id` in `AGENT_RUN_STORE_PATH`, including top-level status, timestamps, and phased steps
- The current run lifecycle is `planned -> executing -> evaluating -> completed|failed|cancelled`
- `GET /api/runs/{run_id}` reads the durable run record directly
- `POST /api/runs/{run_id}/resume` resumes only `failed` runs and creates a linked child run with lineage metadata
- `POST /api/runs/{run_id}/cancel` is state-level only; it persists `cancelled` but does not interrupt the current in-flight request
- The trace is the runtime-observation layer, while the run store is the post-request durable inspection layer; both are linked by the same `run_id`

## Benchmark and Backtest

- Run benchmark: `POST /api/benchmark/run`
- View backtest summary: `GET /api/backtest/summary`
- The benchmark reads `BENCHMARK_FIXTURE_PATH` and writes results to `BENCHMARK_RESULTS_PATH`
- The benchmark now includes evidence coverage as an explicit evaluation dimension in addition to answer relevance and groundedness
- The benchmark also reads architecture-aware trace metadata such as `run_id`, `trace_mode`, `trace_final_state`, and planner/executor/evaluator counts
- When the benchmark trace can be resolved back to the durable run store by `run_id`, the result also includes durable runtime metadata such as `durable_run_status` and `durable_run_step_count`

## Notes

- The default market data provider is `AkShare`
- Evidence snippets are persisted to the local Chroma directory defined by `VECTOR_STORE_PATH`, then retrieved by stock symbol with source, relevance, and timestamp metadata
- QA results are appended as JSON Lines to `RECOMMENDATION_STORE_PATH`, recording the stock symbol, recommendation action, confidence, and evaluation metrics for future backtesting
- Agent traces are appended to `AGENT_MEMORY_PATH` as structured records, including detected intent, internal plan, tool calls, observations, and reflection notes
- Benchmark runs use a separate `BENCHMARK_TRACE_PATH` so evaluation traces do not overwrite normal runtime traces
- `ALLOW_MOCK_DATA=true` is intended for local development only and falls back to demo data only when `AkShare` is unavailable; it does not hide real market API failures
- If no real LLM is configured, the system falls back to rule-based analysis for local development
- The current evaluation module uses MVP-level heuristics and returns metric breakdowns that can be rendered directly in both the API and UI; it can later be extended with `RAGAS` and backtesting frameworks

## Trace vs API Boundary

- User-facing API fields remain the current `/api/ask` response fields: `answer`, `evidence`, `recommendation`, `signals`, and `evaluation`
- Trace-only fields are written to `AGENT_MEMORY_PATH`, including `mode`, `intent`, `plan`, `tool_calls`, `observations`, and `reflection`
- The structured trace is currently meant for runtime persistence and upcoming trace UI work, not for direct exposure in the existing public API schema
