# Next Agent Roadmap

以下内容用于记录下一轮值得继续实现的高频 AI agent 场景，便于后续按 PRD 和故事逐条推进。

## High-Priority Agent Gaps

- [ ] 明确 `planner / executor / evaluator` 分层
- [ ] 增加 `task state machine`，支持任务状态、失败恢复和继续执行
- [ ] 增加 `guardrails / policy layer`，约束高风险推荐和工具调用
- [ ] 增加 `human-in-the-loop` 节点，用于高风险输出确认
- [ ] 增加 `long-term memory`，支持用户偏好与历史研究上下文
- [ ] 增加 `multi-agent collaboration`，拆分为不同研究角色协作
- [ ] 增加 `tool routing / model routing`，更系统地决定何时检索、何时调用工具、何时回退
- [ ] 增加 `cost / latency observability`，记录模型调用成本与工具耗时
- [ ] 增加更严格的 `structured output contract` 与结果校验
- [ ] 增加 `failure recovery hierarchy`，处理模型失败、工具失败和部分成功

## Suggested Next Focus

- [ ] 阶段 A：`planner + executor + evaluator` 架构升级
- [ ] 阶段 B：`guardrails + human approval` 安全升级
- [ ] 阶段 C：`long-term memory + multi-agent collaboration` 能力升级

## Notes

- 每完成一条 PRD 故事后，执行一次 commit 和 push
- `.memory` 和面试相关内容只保存在本地，不提交到 Git


你已经有的

tool calling
trace / observability
reflection + bounded retry
memory persistence
benchmark
backtest
multi-tool research flow
还缺、而且面试高频的

Planner / Executor 明确分层
现在有编排，但还不是清晰的 planner -> executor -> evaluator
面试里经常会问 agent 如何拆任务、如何决定下一步
Long-term memory / user memory
现在更像 run trace，不是用户级长期记忆
高频问题：怎么记住用户偏好、历史上下文、历史决策
Multi-agent collaboration
现在还是单 agent
面试很常问：为什么不用多个 agent？怎么分工？怎么避免冲突？
Human-in-the-loop
现在缺审批/确认节点
高频问题：高风险动作怎么让人类介入
Guardrails / policy layer
比如荐股、风险表达、工具调用约束、幻觉防护
面试很常问 agent 安全性和约束
Session / task state machine
现在没有显式任务状态机
高频问题：agent 如何处理中断、恢复、失败重试、超时
Cost / latency optimization
现在还没有 token、工具耗时、路径选择优化
面试很常问：怎么控制成本和响应延迟
Tool routing / model routing
现在提示词鼓励调用工具，但没有更系统的 router
高频问题：什么时候检索、什么时候调用工具、什么时候不用模型
Structured output contract
你有结构化 answer，但还缺更严格的 schema-first 生成与校验
高频问题：怎么保证 agent 输出稳定可消费
Failure recovery / fallback hierarchy
现在有 fallback，但层次还不够完整
面试里会问：工具坏了怎么办？模型坏了怎么办？部分成功怎么办？
