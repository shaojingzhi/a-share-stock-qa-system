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

## 面试 Demo 指南

### 推荐演示路径

1. 先展示普通问答结果和结构化回答
2. 再展开 `Agent Trace` 面板，说明 plan、tool calls、observations、reflection
3. 演示有新闻或公告的问题，体现多工具协同
4. 演示 `/api/backtest/summary` 和 `/api/benchmark/run`，说明项目不只生成答案，还会做结果验证

### 推荐演示问题

- `请结合基本面、技术面和买卖点，给出推荐。`
- `请结合新闻和风险给出分析。`
- `请结合公告和风险给出分析。`
- `请先帮我筛选一个股票池，再给建议。`

### 架构说明

- `LLM / Heuristic Runner`：有模型时优先走 tool calling，无模型时回退到启发式 agent runner
- `Tools`：股票快照、基本面、技术面、新闻、公告、筛选、证据检索
- `Trace`：结构化记录 mode、intent、plan、tool calls、observations、reflection
- `Evaluation`：回答质量、推荐质量、benchmark 汇总、MVP 回测汇总

## Benchmark 与回测

- 运行 benchmark：`POST /api/benchmark/run`
- 查看回测汇总：`GET /api/backtest/summary`
- benchmark 会读取 `BENCHMARK_FIXTURE_PATH`，并把结果写入 `BENCHMARK_RESULTS_PATH`
- 当前 benchmark 已把证据覆盖度纳入评估，作为 answer relevance / groundedness 之外的补充维度

## 说明

- 默认数据源实现为 `AkShare` 适配层
- 证据片段会持久化到 `VECTOR_STORE_PATH` 指定的本地 Chroma 目录，并按股票代码检索返回来源、相关度与时间戳
- 问答结果会以 JSON Lines 追加写入 `RECOMMENDATION_STORE_PATH`，记录股票代码、推荐动作、置信度和评估指标，后续可以据此补充收益标签与回测结果
- agent 运行痕迹会写入 `AGENT_MEMORY_PATH`，采用结构化 trace 记录问题意图、内部计划、工具调用、观察结果和反思结论
- `ALLOW_MOCK_DATA=true` 仅用于本地开发且仅在 `AkShare` 不可用时回退演示数据，不会掩盖真实行情接口失败
- 如果未配置真实 LLM，会自动退化为规则式分析回答，便于本地开发
- 当前评估模块为 MVP 启发式实现，会返回可直接渲染到 API 和 UI 的分项评分说明，后续可继续接入 `RAGAS` 与回测框架

## Trace 与 API 边界

- 用户可见 API 字段仍保持在 `/api/ask` 返回的 `answer`、`evidence`、`recommendation`、`signals`、`evaluation`
- 仅 trace 持久化字段写入 `AGENT_MEMORY_PATH`，包括 `mode`、`intent`、`plan`、`tool_calls`、`observations`、`reflection`
- 当前结构化 trace 只用于 agent 运行记录和后续 UI trace 展示，不直接暴露在现有 API schema 中
