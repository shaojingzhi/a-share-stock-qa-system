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

## Interview Demo Guide

### Suggested Demo Flow

1. Show a normal stock QA response with structured sections
2. Expand the `Agent Trace` panel and explain plan, tool calls, observations, and reflection
3. Demonstrate a news- or announcement-driven question to show multi-tool coordination
4. Demonstrate `/api/backtest/summary` and `/api/benchmark/run` to show result validation beyond answer generation

### Suggested Demo Prompts

- `请结合基本面、技术面和买卖点，给出推荐。`
- `请结合新闻和风险给出分析。`
- `请结合公告和风险给出分析。`
- `请先帮我筛选一个股票池，再给建议。`

### Architecture Summary

- `LLM / Heuristic Runner`: prefer tool calling when a model is configured, otherwise fall back to the heuristic agent runner
- `Tools`: stock snapshot, fundamentals, technicals, news, announcements, screener, and evidence retrieval
- `Trace`: structured records for mode, intent, plan, tool calls, observations, and reflection
- `Evaluation`: answer quality, recommendation quality, benchmark summary, and MVP backtest summary

## Benchmark and Backtest

- Run benchmark: `POST /api/benchmark/run`
- View backtest summary: `GET /api/backtest/summary`
- The benchmark reads `BENCHMARK_FIXTURE_PATH` and writes results to `BENCHMARK_RESULTS_PATH`
- The benchmark now includes evidence coverage as an explicit evaluation dimension in addition to answer relevance and groundedness

## Notes

- The default market data provider is `AkShare`
- Evidence snippets are persisted to the local Chroma directory defined by `VECTOR_STORE_PATH`, then retrieved by stock symbol with source, relevance, and timestamp metadata
- QA results are appended as JSON Lines to `RECOMMENDATION_STORE_PATH`, recording the stock symbol, recommendation action, confidence, and evaluation metrics for future backtesting
- Agent traces are appended to `AGENT_MEMORY_PATH` as structured records, including detected intent, internal plan, tool calls, observations, and reflection notes
- `ALLOW_MOCK_DATA=true` is intended for local development only and falls back to demo data only when `AkShare` is unavailable; it does not hide real market API failures
- If no real LLM is configured, the system falls back to rule-based analysis for local development
- The current evaluation module uses MVP-level heuristics and returns metric breakdowns that can be rendered directly in both the API and UI; it can later be extended with `RAGAS` and backtesting frameworks

## Trace vs API Boundary

- User-facing API fields remain the current `/api/ask` response fields: `answer`, `evidence`, `recommendation`, `signals`, and `evaluation`
- Trace-only fields are written to `AGENT_MEMORY_PATH`, including `mode`, `intent`, `plan`, `tool_calls`, `observations`, and `reflection`
- The structured trace is currently meant for runtime persistence and upcoming trace UI work, not for direct exposure in the existing public API schema
