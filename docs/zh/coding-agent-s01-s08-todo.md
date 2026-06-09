# 个人 Coding Agent：s01-s08 渐进式开发 Todo

这份文档用于指导你把教程 `s01-s08` 的机制，逐步迁移到你自己的项目中。前提假设：你的另一个项目已经有可复用的文件读写、目录遍历、代码搜索、命令执行等封装类。核心原则只有两个：

1. 不直接把现有类暴露给模型，统一先包一层 adapter。
2. 每次只引入一个新机制，做完就用真实任务验证。

## 准备阶段

- [ ] 盘点现有项目中的基础能力类：文件类、搜索类、命令类。
- [ ] 为每类写一张映射表：`现有类 -> adapter -> agent tool`。
- [ ] 约定运行态目录，例如 `.agent/`，用于保存会话、任务、patch、transcript、日志等状态。
- [ ] 明确当前阶段默认使用文件系统做记忆，不引入数据库、向量库或复杂记忆后端。
- [ ] 先定义最小持久化结构：`session.json`、`tasks/`、`patches/`、`transcripts/`、`logs/`。
- 完成标准：你能清楚说出每个工具背后实际调用的是哪个已有类。

## s01 Agent Loop

- [ ] 实现最小循环：`user -> model -> tool_call -> tool_result -> model`。
- [ ] 先只接一个工具，建议用命令执行或只读工具做打通。
- [ ] 明确退出条件：没有 tool call 时返回最终文本。
- 完成标准：模型可以独立完成 3 个简单操作，不需要你手工复制工具结果。

## s02 Tool Use

- [ ] 建立 `ToolRegistry` 或 dispatch map。
- [ ] 把现有封装类接成 `read_file`、`list_dir`、`search_code`、`run_command`。
- [ ] 加入 workspace 沙箱，禁止路径逃逸。
- 完成标准：新增工具时只需要新增 schema 和 handler，主循环代码不改。

## s03 Todo / 轻量计划

- [ ] 增加内存态 todo，状态固定为 `pending / in_progress / completed`。
- [ ] 限制同一时间只有一个 `in_progress`。
- [ ] 在 system prompt 中要求多步任务先列计划再执行。
- 完成标准：5 步以上任务不再明显跳步、重复或中途跑偏。

## s04 Subagent

- [ ] 增加 `task` 或 `delegate` 工具，用于新建干净上下文的子 agent。
- [ ] 子 agent 只允许访问基础工具，不允许递归再生子 agent。
- [ ] 子 agent 只返回摘要，不回灌完整过程。
- 完成标准：批量搜索、多文件扫描不会污染主会话上下文。

## s05 Skill Loading

- [ ] 建立 `skills/*/SKILL.md` 目录结构。
- [ ] 第一层只在 system prompt 放 skill 名称和描述。
- [ ] 第二层通过 `load_skill` 工具按需注入完整内容。
- 完成标准：模型知道“有哪些知识”，但只在需要时加载正文。

## s06 Context Compact

- [ ] 增加旧 `tool_result` 的微压缩。
- [ ] 达到阈值时自动摘要，并把完整对话转存到 `.agent/transcripts/`。
- [ ] 用 `.agent/session.json` 保存工作记忆：summary、recent files、recent searches、recent commands、pending patch。
- [ ] 提供手动 `compact` 能力，便于长会话中主动压缩。
- [ ] 明确压缩目标是“保持多轮连续性”，而不是构建长期知识库。
- 完成标准：连续读文件、搜代码、跑命令后，对话仍能保持连贯；压缩后 agent 仍知道最近在做什么。

## s07 Task System

- [ ] 将 s03 的内存 todo 升级为持久化任务系统。
- [ ] 任务默认落在 `.agent/tasks/`，继续采用文件系统持久化，不引入数据库任务表。
- [ ] 每个任务一个 JSON，至少包含：`id / subject / status / blockedBy / owner`。
- [ ] 提供 `task_create / task_get / task_list / task_update`。
- 完成标准：任务在压缩、重启后仍然存在，且能表达依赖关系。

## s08 Background Tasks

- [ ] 增加 `background_run` 和 `background_check`。
- [ ] 长命令使用线程或后台执行器运行，主循环继续工作。
- [ ] 每轮调用模型前先排空通知队列，把完成结果注入上下文。
- 完成标准：测试、构建、安装等慢命令运行时，agent 还能继续处理别的任务。

## 每阶段统一验收方式

- [ ] 单元测试：工具、状态机、摘要、任务持久化、后台执行。
- [ ] 集成测试：mock 模型，跑完整 tool loop。
- [ ] 真实任务回归：至少用 3 个你自己的仓库任务验证。

## 实施顺序建议

优先级建议固定为：

1. `s01 -> s02`：先打通最小 agent
2. `s03 -> s05 -> s06`：先让它“不会跑偏、不会遗忘”
3. `s04`：当主上下文开始变脏时再加
4. `s07 -> s08`：当任务变长、命令变慢时再加

如果你是做个人本地 coding agent，`s01-s06` 通常已经能支撑第一版日常使用，`s07-s08` 属于进入“更稳、更长任务”的第二阶段。
