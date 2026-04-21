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
                "def demo():\n    return 'needle'\n",
                encoding="utf-8",
            )
            with patch("coding_agent.tools.shutil.which", return_value=None):
                tools = WorkspaceTools(make_config(tmp_path), SessionState())
                result = tools.search_code("needle")
            self.assertIn("app.py:2:return 'needle'", result)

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


if __name__ == "__main__":
    unittest.main()
