from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from .config import AgentConfig, load_config
from .memory import SessionState
from .provider import OpenAICompatibleProvider, ProviderError
from .tools import WorkspaceTools


class CodingAgent:
    def __init__(
        self,
        config: AgentConfig,
        provider: OpenAICompatibleProvider | Any | None = None,
        state: SessionState | None = None,
        verbose: bool = False,
    ):
        self.config = config
        self.state = state or SessionState.load(config.state_file)
        self.provider = provider or OpenAICompatibleProvider(config)
        self.tools = WorkspaceTools(config, self.state)
        self.messages: list[dict[str, Any]] = []
        self.verbose = verbose

    def ask(self, user_text: str) -> str:
        self.messages.append({"role": "user", "content": user_text})
        for _ in range(self.config.max_iterations):
            self.state.refresh_summary_from_history(
                self.messages,
                keep_last=self.config.keep_last_messages,
                max_chars=self.config.max_summary_chars,
            )
            response = self.provider.complete(
                self._build_request_messages(),
                self.tools.specs(),
            )
            self.messages.append(response.to_assistant_message())
            if not response.tool_calls:
                final = response.content or "(empty response)"
                self._persist_state()
                return final
            for tool_call in response.tool_calls:
                tool_result = self.tools.invoke(tool_call.name, tool_call.arguments)
                if self.verbose:
                    self._print_tool_event(tool_call.name, tool_call.arguments, tool_result)
                self.messages.append(
                    {
                        "role": "tool",
                        "tool_call_id": tool_call.id,
                        "content": tool_result,
                    }
                )
            self._persist_state()
        raise RuntimeError("tool loop exceeded max_iterations")

    def approve_pending_patch(self) -> str:
        result = self.tools.approve_pending_patch()
        self._persist_state()
        return result

    def reject_pending_patch(self) -> str:
        result = self.tools.reject_pending_patch()
        self._persist_state()
        return result

    def clear_conversation(self) -> None:
        self.messages.clear()
        self.state.summary = ""
        self._persist_state()

    def repl(self) -> None:
        print(f"[coding-agent] workspace={self.config.workspace}")
        print("输入问题开始对话，输入 /help 查看命令。")
        while True:
            try:
                user_text = input("\033[36mcoding-agent >> \033[0m").strip()
            except (EOFError, KeyboardInterrupt):
                print()
                break
            if not user_text:
                continue
            if user_text.startswith("/"):
                if self._handle_command(user_text):
                    continue
                break
            try:
                answer = self.ask(user_text)
            except ProviderError as exc:
                print(f"[provider error] {exc}")
                continue
            except Exception as exc:
                print(f"[agent error] {exc}")
                continue
            print(answer)
            print()

    def _handle_command(self, command: str) -> bool:
        if command in {"/exit", "/quit"}:
            return False
        if command == "/help":
            print("/help     查看命令")
            print("/status   查看当前上下文状态")
            print("/approve  应用待确认 patch")
            print("/reject   丢弃待确认 patch")
            print("/clear    清空当前会话摘要与对话历史")
            print("/exit     退出")
            return True
        if command == "/status":
            print(self.state.context_block())
            if self.state.pending_patch:
                print()
                print(self.state.pending_patch.diff)
            return True
        if command == "/approve":
            print(self.approve_pending_patch())
            return True
        if command == "/reject":
            print(self.reject_pending_patch())
            return True
        if command == "/clear":
            self.clear_conversation()
            print("已清空当前会话。")
            return True
        print(f"未知命令：{command}")
        return True

    def _build_request_messages(self) -> list[dict[str, Any]]:
        trimmed_messages = self._trim_messages(self.messages)
        return [{"role": "system", "content": self._system_prompt()}] + trimmed_messages

    def _trim_messages(self, messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
        keep = self.config.keep_last_messages
        trimmed = messages[-keep:]
        normalized: list[dict[str, Any]] = []
        for message in trimmed:
            copied = dict(message)
            if copied.get("role") == "tool" and isinstance(copied.get("content"), str):
                copied["content"] = _smart_clip(
                    copied["content"],
                    self.config.max_tool_output_chars,
                )
            normalized.append(copied)
        return normalized

    def _system_prompt(self) -> str:
        return (
            "你是一个面向本地代码仓库的基础版 coding agent。\n"
            f"当前工作目录：{self.config.workspace}\n"
            "目标：帮助用户做代码问答、代码检索、修改建议和简单任务执行。\n"
            "规则：\n"
            "1. 先读再改；不知道时先搜索与读取上下文。\n"
            "2. 涉及修改或命令执行时，先给出一句话短计划，再调用工具。\n"
            "3. 如需修改文件，只能使用 propose_patch 生成预览，不能宣称已经修改成功。\n"
            "4. 生成 patch 后，明确要求用户运行 /approve 或 /reject。\n"
            "5. run_shell 只用于非破坏性命令；若命令失败，要结合 exit_code 和输出继续分析。\n"
            "6. 回答尽量引用文件路径与行号范围。\n\n"
            f"{self.state.context_block()}"
        )

    def _persist_state(self) -> None:
        self.state.save(self.config.state_file)

    def _print_tool_event(
        self,
        name: str,
        arguments: dict[str, Any],
        tool_result: str,
    ) -> None:
        args_text = json.dumps(arguments, ensure_ascii=False)
        print(f"[tool] {name} {args_text}")
        preview = tool_result[:400]
        print(preview)
        if len(tool_result) > 400:
            print("[tool output truncated]")
        print()


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Local coding agent (OpenAI-compatible)")
    parser.add_argument("--repo", default=".", help="workspace path")
    return parser


def main() -> None:
    args = build_arg_parser().parse_args()
    config = load_config(Path(args.repo))
    agent = CodingAgent(config=config, verbose=True)
    agent.repl()


def _smart_clip(text: str, limit: int) -> str:
    if len(text) <= limit:
        return text
    if limit < 80:
        return text[:limit]
    head = text[: limit // 2]
    tail = text[-(limit // 3) :]
    omitted = len(text) - len(head) - len(tail)
    return f"{head}\n... [omitted {omitted} chars] ...\n{tail}"
