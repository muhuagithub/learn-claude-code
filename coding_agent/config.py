from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv


DEFAULT_OPENAI_BASE_URL = "https://api.openai.com/v1"


@dataclass(slots=True)
class AgentConfig:
    workspace: Path
    api_key: str
    model: str
    base_url: str = DEFAULT_OPENAI_BASE_URL
    shell_timeout: int = 30
    max_iterations: int = 8
    keep_last_messages: int = 14
    max_tool_output_chars: int = 4000
    max_summary_chars: int = 2500
    max_read_lines: int = 220
    search_context_lines: int = 1
    state_dir_name: str = ".coding-agent"

    @property
    def state_dir(self) -> Path:
        return self.workspace / self.state_dir_name

    @property
    def state_file(self) -> Path:
        return self.state_dir / "session.json"


def load_config(repo: str | Path | None = None) -> AgentConfig:
    load_dotenv(override=False)
    workspace = Path(repo or ".").resolve()
    return AgentConfig(
        workspace=workspace,
        api_key=os.getenv("OPENAI_API_KEY", "").strip(),
        model=os.getenv("OPENAI_MODEL", "").strip(),
        base_url=os.getenv("OPENAI_BASE_URL", DEFAULT_OPENAI_BASE_URL).rstrip("/"),
    )
