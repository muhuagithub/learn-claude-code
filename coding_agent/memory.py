from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any


@dataclass(slots=True)
class PatchCandidate:
    path: str
    original_content: str
    updated_content: str
    diff: str
    rationale: str = ""


@dataclass(slots=True)
class SessionState:
    summary: str = ""
    recent_files: list[str] = field(default_factory=list)
    recent_searches: list[str] = field(default_factory=list)
    last_shell_result: str = ""
    pending_patch: PatchCandidate | None = None

    @classmethod
    def load(cls, path: Path) -> "SessionState":
        if not path.exists():
            return cls()
        data = json.loads(path.read_text(encoding="utf-8"))
        pending_patch = data.get("pending_patch")
        return cls(
            summary=str(data.get("summary", "")),
            recent_files=list(data.get("recent_files", [])),
            recent_searches=list(data.get("recent_searches", [])),
            last_shell_result=str(data.get("last_shell_result", "")),
            pending_patch=PatchCandidate(**pending_patch) if pending_patch else None,
        )

    def save(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        data = asdict(self)
        path.write_text(
            json.dumps(data, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    def track_file(self, path: str, limit: int = 8) -> None:
        self.recent_files = _remember(self.recent_files, path, limit=limit)

    def track_search(self, query: str, limit: int = 8) -> None:
        self.recent_searches = _remember(self.recent_searches, query, limit=limit)

    def record_shell(self, shell_result: str) -> None:
        self.last_shell_result = shell_result[:1200]

    def refresh_summary_from_history(
        self,
        messages: list[dict[str, Any]],
        keep_last: int = 12,
        max_chars: int = 2500,
    ) -> None:
        if len(messages) <= keep_last:
            return
        older_messages = messages[:-keep_last]
        goals: list[str] = []
        conclusions: list[str] = []
        for message in older_messages[-24:]:
            role = message.get("role")
            if role == "user":
                text = _normalize_message_text(message.get("content"))
                if text:
                    goals.append(text[:180])
            elif role == "assistant":
                text = _normalize_message_text(message.get("content"))
                if not text and message.get("tool_calls"):
                    tool_names = [
                        str(item.get("function", {}).get("name", "tool"))
                        for item in message.get("tool_calls", [])
                        if isinstance(item, dict)
                    ]
                    if tool_names:
                        conclusions.append(f"used tools: {', '.join(tool_names[:4])}")
                    continue
                if text:
                    conclusions.append(text[:180])
        lines: list[str] = []
        if goals:
            lines.append("recent_goals:")
            lines.extend(f"- {item}" for item in goals[-6:])
        if conclusions:
            lines.append("recent_progress:")
            lines.extend(f"- {item}" for item in conclusions[-6:])
        self.summary = "\n".join(lines)[-max_chars:]

    def context_block(self) -> str:
        lines = [
            "Workspace memory:",
            f"- summary: {self.summary or '(empty)'}",
            f"- recent_files: {', '.join(self.recent_files) or '(none)'}",
            f"- recent_searches: {', '.join(self.recent_searches) or '(none)'}",
            f"- last_shell_result: {self.last_shell_result or '(none)'}",
        ]
        if self.pending_patch:
            lines.append(f"- pending_patch: {self.pending_patch.path} (awaiting /approve)")
        else:
            lines.append("- pending_patch: none")
        return "\n".join(lines)


def _normalize_message_text(content: Any) -> str:
    if isinstance(content, str):
        return " ".join(content.split())
    if isinstance(content, list):
        parts: list[str] = []
        for item in content:
            if isinstance(item, str):
                parts.append(item)
            elif isinstance(item, dict) and item.get("type") == "text":
                parts.append(str(item.get("text", "")))
        return " ".join(" ".join(parts).split())
    return ""


def _remember(items: list[str], value: str, limit: int) -> list[str]:
    updated = [item for item in items if item != value]
    updated.insert(0, value)
    return updated[:limit]
