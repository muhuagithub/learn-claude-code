---
name: coding-agent-roadmap
description: |
  本仓库实战版 coding agent 的开发大纲。仅在任务明确涉及 coding_agent/
  实现、OpenAI-compatible provider、patch 闭环、上下文管理与 CLI 演进时加载。
---

# Coding Agent Roadmap

## 目标

基于当前仓库实现一套与 `agents/s01-s12` 并行存在的实战版本地 Coding Agent，面向真实代码仓库提供：

- 文件读写、目录遍历、代码检索、Shell 执行
- 代码问答、修改建议、简单任务执行
- 多轮开发辅助场景下的基础上下文管理与检索
- patch 预览、命令执行反馈、代码修改闭环

## 约束

- 教学脚本 `agents/` 保持原样，不把产品逻辑混入教程实现。
- 实战版统一放在 `coding_agent/`，以 CLI 方式运行。
- 模型接入优先使用 **OpenAI-compatible** 接口，环境变量使用：
  - `OPENAI_API_KEY`
  - `OPENAI_BASE_URL`
  - `OPENAI_MODEL`
- 非必要不引入新依赖，优先使用标准库与现有依赖。

## 当前落地边界

### V1 已有能力

- OpenAI-compatible `chat/completions` tool loop
- 仓库工具：
  - `read_file`
  - `list_dir`
  - `get_file_tree`
  - `search_code`
  - `run_shell`
  - `propose_patch`
- `read_file` / `search_code` 具备基础片段裁剪能力
- `propose_patch` 支持 `replace` / `rewrite` / `append` 三种预览模式
- `.coding-agent/session.json` 持久化会话摘要、最近文件、最近搜索、最近命令结果、待确认 patch
- CLI 命令：
  - `/status`
  - `/approve`
  - `/reject`
  - `/clear`
  - `/exit`

### V1 明确不做

- Web UI
- 多 agent / worktree / task board
- 向量数据库
- 自动直接改文件而不经 patch 预览

## 后续迭代顺序

### Phase 2

- 改善上下文压缩质量
- 为搜索结果和读取结果增加更稳定的片段裁剪
- 增强命令执行反馈和失败诊断

### Phase 3

- 支持更丰富的 patch 生成形式
- 增加修改后低成本自动验证
- 优化 REPL 交互风格与状态提示

### Phase 4

- 在确认需求后再考虑子代理、任务系统或 worktree 隔离
- 必须基于真实使用痛点推进，不能提前堆复杂度

## 实施原则

- 永远优先“最小完整闭环”，不要把 Claude Code/Codex 的全部机制一次性搬进来。
- 修改文件前先读取上下文；生成 patch 后必须等待显式确认。
- 与 `coding_agent/` 无关的任务，不应加载本 roadmap skill，避免无关上下文污染。
