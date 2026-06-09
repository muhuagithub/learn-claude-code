from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from coding_agent.config import AgentConfig
from coding_agent.memory import SessionState
from coding_agent.provider import ChatResponse, ToolCall
from coding_agent.runtime import CodingAgent
from coding_agent.tools import WorkspaceTools


class FakeProvider:
    def __init__(self, responses):
        self.responses = list(responses)

    def complete(self, messages, tools):
        assert messages[0]["role"] == "system"
        assert tools
        return self.responses.pop(0)


def make_config(tmp_path: Path) -> AgentConfig:
    return AgentConfig(
        workspace=tmp_path,
        api_key="test-key",
        model="test-model",
    )


class CodingAgentTests(unittest.TestCase):
    def test_safe_path_blocks_workspace_escape(self):
        with tempfile.TemporaryDirectory() as tmp:
            tools = WorkspaceTools(make_config(Path(tmp)), SessionState())
            with self.assertRaisesRegex(ValueError, "escapes workspace"):
                tools.safe_path("../escape.txt")

    def test_search_code_falls_back_without_rg(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            (tmp_path / "app.py").write_text(
                "def demo():\n    value = 1\n    return 'needle'\n    # end\n",
                encoding="utf-8",
            )
            with patch("coding_agent.tools.shutil.which", return_value=None):
                tools = WorkspaceTools(make_config(tmp_path), SessionState())
                result = tools.search_code("needle", context_lines=1)
            self.assertIn("app.py:3", result)
            self.assertIn(">    3 |     return 'needle'", result)
            self.assertIn("     2 |     value = 1", result)

    def test_patch_requires_explicit_approval(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            target = tmp_path / "sample.py"
            target.write_text("print('old')\n", encoding="utf-8")
            state = SessionState()
            tools = WorkspaceTools(make_config(tmp_path), state)

            preview = tools.propose_patch(
                path="sample.py",
                old_text="print('old')",
                new_text="print('new')",
                rationale="update output",
            )

            self.assertIn("Patch staged for sample.py.", preview)
            self.assertIsNotNone(state.pending_patch)
            self.assertEqual(target.read_text(encoding="utf-8"), "print('old')\n")

            applied = tools.approve_pending_patch()
            self.assertIn("已应用 patch", applied)
            self.assertEqual(target.read_text(encoding="utf-8"), "print('new')\n")
            self.assertIsNone(state.pending_patch)

    def test_patch_supports_rewrite_mode(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            target = tmp_path / "module.py"
            target.write_text("print('old')\n", encoding="utf-8")
            state = SessionState()
            tools = WorkspaceTools(make_config(tmp_path), state)

            preview = tools.propose_patch(
                path="module.py",
                new_text="def main():\n    return 'new'\n",
                mode="rewrite",
                rationale="replace demo file",
            )

            self.assertIn("Mode: rewrite.", preview)
            self.assertEqual(target.read_text(encoding="utf-8"), "print('old')\n")
            self.assertIsNotNone(state.pending_patch)
            tools.approve_pending_patch()
            self.assertIn("def main()", target.read_text(encoding="utf-8"))

    def test_summary_keeps_goals_and_progress_sections(self):
        state = SessionState()
        messages = [
            {"role": "user", "content": "先查看 main.py 并解释结构"},
            {
                "role": "assistant",
                "content": "",
                "tool_calls": [{"function": {"name": "read_file"}}],
            },
            {"role": "assistant", "content": "main.py 主要负责 CLI 入口。"},
            {"role": "user", "content": "接着看看 tests 目录"},
            {"role": "assistant", "content": "tests 里主要是 smoke 和背景任务测试。"},
            {"role": "user", "content": "最新消息，占位"},
        ]

        state.refresh_summary_from_history(messages, keep_last=1, max_chars=500)

        self.assertIn("recent_goals:", state.summary)
        self.assertIn("recent_progress:", state.summary)
        self.assertIn("查看 main.py", state.summary)
        self.assertIn("CLI 入口", state.summary)

    def test_runtime_completes_tool_loop_and_updates_state(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            (tmp_path / "main.py").write_text(
                "def hello():\n    return 'world'\n",
                encoding="utf-8",
            )
            provider = FakeProvider(
                [
                    ChatResponse(
                        content="",
                        tool_calls=[
                            ToolCall(
                                id="call_1",
                                name="read_file",
                                arguments={"path": "main.py", "start_line": 1, "end_line": 20},
                            )
                        ],
                    ),
                    ChatResponse(content="`main.py` 定义了 hello 函数并返回 world。"),
                ]
            )
            agent = CodingAgent(
                config=make_config(tmp_path),
                provider=provider,
                verbose=False,
            )

            answer = agent.ask("解释 main.py")

            self.assertIn("hello", answer)
            self.assertEqual(agent.state.recent_files[0], "main.py")
            saved_state = json.loads(
                (tmp_path / ".coding-agent" / "session.json").read_text(encoding="utf-8")
            )
            self.assertEqual(saved_state["recent_files"][0], "main.py")

    def test_trim_messages_preserves_header_and_tail(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            agent = CodingAgent(
                config=make_config(tmp_path),
                provider=FakeProvider([]),
                verbose=False,
            )
            long_output = "header\n" + ("x" * 5000) + "\ntrailer"
            trimmed = agent._trim_messages(
                [
                    {
                        "role": "tool",
                        "tool_call_id": "call_1",
                        "content": long_output,
                    }
                ]
            )
            self.assertIn("header", trimmed[0]["content"])
            self.assertIn("trailer", trimmed[0]["content"])
            self.assertIn("[omitted", trimmed[0]["content"])


if __name__ == "__main__":
    unittest.main()
