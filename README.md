# A 股股票分析问答系统

[English README](README.en.md)

一个面向 A 股研究场景的问答系统原型，结合结构化股票数据、RAG 检索和可配置大模型，支持基本面、技术面问答，并输出推荐、买卖点提示与质量评估。

当前版本已加入第一阶段 agent 化能力：未配置模型时会根据问题意图自动规划内部步骤、选择工具、在证据不足时补一次检索；配置了支持工具调用的模型后，会优先走真正的 LLM tool calling 流程，并把运行痕迹写入本地 memory。

## MVP 能力

- 股票代码 + 自然语言问题输入
- 基本面摘要、技术面摘要生成
- 基于本地 Chroma 的持久化证据检索与证据返回
- 可配置 LLM 问答链路
- 推荐方向、买卖提示、风险说明
- 回答质量与推荐质量的基础评估，并展示每项评分的解释说明
- 每次问答结果都会落盘保存，便于后续回测推荐质量
- 基于问题意图的内部 planner / tool selection / reflection 流程
- 配置 LLM 后支持真正的 tool calling 分析流程
- 已支持新闻摘要工具，可在 tool calling 路径中作为近端催化和风险补充证据
- 已支持公告解析工具，可在 tool calling 路径中补充公司事件证据
- 已支持股票筛选工具，可返回一个小而确定的候选股票池
- 已支持 MVP 级回测汇总接口，用于展示推荐结果的最小反馈闭环
- 每次 agent 运行会写入本地 memory，便于后续追踪

## 快速开始

1. 创建虚拟环境并安装依赖
2. 配置环境变量
3. 启动服务

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
uvicorn app.main:app --reload
```

打开 `http://127.0.0.1:8000`。

## 环境变量

- `LLM_API_KEY`
- `LLM_BASE_URL`
- `LLM_MODEL`
- `STOCK_DATA_PROVIDER`
- `VECTOR_STORE_PATH`
- `RECOMMENDATION_STORE_PATH`
- `AGENT_MEMORY_PATH`
- `ALLOW_MOCK_DATA`

## 项目结构

- `app/main.py` FastAPI 入口
- `app/services/` 数据、检索、问答、评估服务
- `app/templates/index.html` Web 页面
- `app/static/` 前端脚本与样式

## Agent 架构分层

### Planner

- `app/services/agent_planner.py`
- 输入：用户请求 `symbol + question`
- 输出：`intent`、有序 `plan steps`、`expected_tools`
- 责任：只负责任务拆解与执行意图判断，不直接运行工具

### Executor

- `app/services/agent_executor.py`
- 输入：planner 输出、请求上下文、LLM 客户端
- 输出：执行结果、`tool_trace`、`observations`、`final_answer`
- 责任：负责运行 heuristic 或 tool-calling 路径、收集工具执行结果、组织 observation，并执行有界重试

### Evaluator

- `app/services/agent_evaluator.py`
- 输入：问题、证据集合、当前阶段信息
- 输出：结构化 `evaluator_decisions`
- 责任：判断证据是否充分、是否需要重试、以及重试结果是否优于首轮结果

### Task State

- `app/services/agent_state.py`
- 当前支持的请求级状态：`planned`、`executing`、`evaluating`、`completed`、`failed`
- 责任：记录一次 ask 请求在运行过程中的状态流和失败原因

## 执行路径映射

### Heuristic Fallback Path

- 未配置可用 LLM 时，系统先进入 `planner`，随后由 `executor` 调用当前的 heuristic runner 作为本地执行路径
- heuristic runner 负责本地摘要与检索，并在当前实现中复用 planner 结果生成 fallback 执行上下文
- evaluator 负责判断证据是否足够，以及是否要补一次检索

### Tool Calling Path

- 配置可用 LLM 时，系统走 `planner -> executor(tool calling) -> evaluator -> answer`
- planner 提供 `expected_tools`
- executor 运行模型驱动的工具调用，并收集 `tool_calls` 与 `observations`
- evaluator 负责首轮证据检查、重试决策和“保留首轮还是采用重试结果”的判断

## Trace 与架构字段

- `/api/trace/latest` 当前会暴露：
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
- 这些字段用于描述 runtime 过程，不改变现有 `/api/ask` 返回结构

## Durable Runtime

- `/api/ask` 每次执行都会生成一个 request-scoped `run_id`
- trace 会把 `run_id` 写入 `AGENT_MEMORY_PATH`，用于关联同一次执行的 planner / executor / evaluator 过程
- run store 会把同一个 `run_id` 的 durable 记录写入 `AGENT_RUN_STORE_PATH`，保存顶层状态、时间戳和分阶段 steps
- 当前 run lifecycle 以 `planned -> executing -> evaluating -> completed|failed|cancelled` 为主
- `GET /api/runs/{run_id}` 用于直接读取 durable run record
- `POST /api/runs/{run_id}/resume` 只允许恢复 `failed` run，并创建带 lineage 的 child run
- `POST /api/runs/{run_id}/cancel` 只做 state-level cancellation；它会持久化 `cancelled` 状态，但不会中断当前 in-flight request
- trace 用于运行过程观察，run store 用于请求结束后的 durable inspection；两者通过同一个 `run_id` 关联

## Benchmark 与回测

- 运行 benchmark：`POST /api/benchmark/run`
- 查看回测汇总：`GET /api/backtest/summary`
- benchmark 会读取 `BENCHMARK_FIXTURE_PATH`，并把结果写入 `BENCHMARK_RESULTS_PATH`
- 当前 benchmark 已把证据覆盖度纳入评估，作为 answer relevance / groundedness 之外的补充维度
- 当前 benchmark 还会读取架构层 trace 元数据，包括 `run_id`、`trace_mode`、`trace_final_state`、planner / executor / evaluator 计数
- 如果 benchmark trace 能在 run store 中解析到同一个 `run_id`，结果里还会补充 durable runtime 元数据，如 `durable_run_status` 和 `durable_run_step_count`

## 说明

- 默认数据源实现为 `AkShare` 适配层
- 证据片段会持久化到 `VECTOR_STORE_PATH` 指定的本地 Chroma 目录，并按股票代码检索返回来源、相关度与时间戳
- 问答结果会以 JSON Lines 追加写入 `RECOMMENDATION_STORE_PATH`，记录股票代码、推荐动作、置信度和评估指标，后续可以据此补充收益标签与回测结果
- agent 运行痕迹会写入 `AGENT_MEMORY_PATH`，采用结构化 trace 记录问题意图、内部计划、工具调用、观察结果和反思结论
- benchmark 使用独立的 `BENCHMARK_TRACE_PATH` 保存评测 trace，不污染正常运行 trace
- `ALLOW_MOCK_DATA=true` 仅用于本地开发且仅在 `AkShare` 不可用时回退演示数据，不会掩盖真实行情接口失败
- 如果未配置真实 LLM，会自动退化为规则式分析回答，便于本地开发
- 当前评估模块为 MVP 启发式实现，会返回可直接渲染到 API 和 UI 的分项评分说明，后续可继续接入 `RAGAS` 与回测框架

## Trace 与 API 边界

- 用户可见 API 字段仍保持在 `/api/ask` 返回的 `answer`、`evidence`、`recommendation`、`signals`、`evaluation`
- 仅 trace 持久化字段写入 `AGENT_MEMORY_PATH`，包括 `mode`、`intent`、`plan`、`tool_calls`、`observations`、`reflection`
- 当前结构化 trace 只用于 agent 运行记录和后续 UI trace 展示，不直接暴露在现有 API schema 中
