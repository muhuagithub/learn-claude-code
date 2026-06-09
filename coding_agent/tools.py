from __future__ import annotations

import difflib
import json
import os
import shutil
import subprocess
import time
from fnmatch import fnmatch
from pathlib import Path
from typing import Any

from .config import AgentConfig
from .memory import PatchCandidate, SessionState


IGNORED_NAMES = {
    ".git",
    ".next",
    ".coding-agent",
    ".venv",
    "__pycache__",
    "node_modules",
    "venv",
}

DANGEROUS_COMMAND_PATTERNS = [
    "rm -rf",
    "git reset --hard",
    "git clean -fd",
    "shutdown",
    "reboot",
    "mkfs",
]


class WorkspaceTools:
    def __init__(self, config: AgentConfig, state: SessionState):
        self.config = config
        self.state = state
        self._handlers = {
            "read_file": self.read_file,
            "list_dir": self.list_dir,
            "get_file_tree": self.get_file_tree,
            "search_code": self.search_code,
            "run_shell": self.run_shell,
            "propose_patch": self.propose_patch,
        }

    def specs(self) -> list[dict[str, Any]]:
        return [
            {
                "type": "function",
                "function": {
                    "name": "read_file",
                    "description": "Read a UTF-8 text file from the workspace with line numbers.",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "path": {"type": "string"},
                            "start_line": {"type": "integer", "minimum": 1},
                            "end_line": {"type": "integer", "minimum": 1},
                        },
                        "required": ["path"],
                    },
                },
            },
            {
                "type": "function",
                "function": {
                    "name": "list_dir",
                    "description": "List direct children under a workspace directory.",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "path": {"type": "string"},
                            "limit": {"type": "integer", "minimum": 1},
                        },
                    },
                },
            },
            {
                "type": "function",
                "function": {
                    "name": "get_file_tree",
                    "description": "Render a shallow repository tree for a directory.",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "path": {"type": "string"},
                            "depth": {"type": "integer", "minimum": 1, "maximum": 6},
                            "limit": {"type": "integer", "minimum": 1},
                        },
                    },
                },
            },
            {
                "type": "function",
                "function": {
                    "name": "search_code",
                    "description": "Search code or text files using ripgrep when available.",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "query": {"type": "string"},
                            "path": {"type": "string"},
                            "glob": {"type": "string"},
                            "context_lines": {"type": "integer", "minimum": 0, "maximum": 5},
                            "max_results": {"type": "integer", "minimum": 1, "maximum": 100},
                        },
                        "required": ["query"],
                    },
                },
            },
            {
                "type": "function",
                "function": {
                    "name": "run_shell",
                    "description": "Run a non-destructive shell command in the workspace.",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "command": {"type": "string"},
                            "timeout_sec": {"type": "integer", "minimum": 1, "maximum": 300},
                        },
                        "required": ["command"],
                    },
                },
            },
            {
                "type": "function",
                "function": {
                    "name": "propose_patch",
                    "description": "Create a patch preview. Modes: replace exact text, rewrite entire file, or append to end. Do not claim success before the user runs /approve.",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "path": {"type": "string"},
                            "old_text": {"type": "string"},
                            "new_text": {"type": "string"},
                            "mode": {
                                "type": "string",
                                "enum": ["replace", "rewrite", "append"],
                            },
                            "rationale": {"type": "string"},
                        },
                        "required": ["path", "new_text"],
                    },
                },
            },
        ]

    def invoke(self, name: str, arguments: dict[str, Any]) -> str:
        handler = self._handlers.get(name)
        if handler is None:
            return f"Error: unknown tool '{name}'"
        try:
            return str(handler(**arguments))
        except Exception as exc:
            return f"Error: {exc}"

    def approve_pending_patch(self) -> str:
        patch = self.state.pending_patch
        if patch is None:
            return "没有待确认的 patch。"
        path = self.safe_path(patch.path)
        current_content = ""
        if path.exists():
            current_content = path.read_text(encoding="utf-8", errors="ignore")
        if current_content != patch.original_content:
            return "Patch 已过期：文件内容在预览后发生了变化，请重新生成。"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(patch.updated_content, encoding="utf-8")
        self.state.track_file(patch.path)
        self.state.pending_patch = None
        return f"已应用 patch：{patch.path}"

    def reject_pending_patch(self) -> str:
        if self.state.pending_patch is None:
            return "没有待确认的 patch。"
        rejected_path = self.state.pending_patch.path
        self.state.pending_patch = None
        return f"已丢弃 patch：{rejected_path}"

    def safe_path(self, raw_path: str) -> Path:
        path = (self.config.workspace / raw_path).resolve()
        if not path.is_relative_to(self.config.workspace):
            raise ValueError(f"Path escapes workspace: {raw_path}")
        return path

    def read_file(
        self,
        path: str,
        start_line: int = 1,
        end_line: int = 200,
    ) -> str:
        file_path = self.safe_path(path)
        text = file_path.read_text(encoding="utf-8", errors="ignore")
        lines = text.splitlines()
        if end_line < start_line:
            raise ValueError("end_line must be >= start_line")
        if (end_line - start_line + 1) > self.config.max_read_lines:
            end_line = start_line + self.config.max_read_lines - 1
        start_index = max(start_line - 1, 0)
        end_index = min(end_line, len(lines))
        rendered = [
            f"{line_number:>4} | {line}"
            for line_number, line in enumerate(lines[start_index:end_index], start=start_index + 1)
        ]
        self.state.track_file(path)
        header = f"{path} ({len(lines)} lines)"
        body = "\n".join(rendered) if rendered else "<empty file>"
        if end_index < len(lines):
            body += f"\n... ({len(lines) - end_index} more lines not shown)"
        return header + "\n" + body

    def list_dir(self, path: str = ".", limit: int = 200) -> str:
        target = self.safe_path(path)
        if not target.is_dir():
            raise ValueError(f"Not a directory: {path}")
        entries = []
        for child in sorted(target.iterdir(), key=lambda item: (not item.is_dir(), item.name)):
            if child.name in IGNORED_NAMES:
                continue
            suffix = "/" if child.is_dir() else ""
            entries.append(f"{child.relative_to(self.config.workspace)}{suffix}")
            if len(entries) >= limit:
                break
        return "\n".join(entries) if entries else "(empty directory)"

    def get_file_tree(self, path: str = ".", depth: int = 3, limit: int = 200) -> str:
        root = self.safe_path(path)
        if not root.is_dir():
            raise ValueError(f"Not a directory: {path}")

        lines: list[str] = []

        def walk(current: Path, level: int) -> None:
            if level > depth or len(lines) >= limit:
                return
            for child in sorted(current.iterdir(), key=lambda item: (not item.is_dir(), item.name)):
                if child.name in IGNORED_NAMES:
                    continue
                indent = "  " * level
                marker = "/" if child.is_dir() else ""
                lines.append(f"{indent}{child.name}{marker}")
                if child.is_dir():
                    walk(child, level + 1)
                if len(lines) >= limit:
                    return

        lines.append(f"{root.relative_to(self.config.workspace) if root != self.config.workspace else '.'}/")
        walk(root, 1)
        return "\n".join(lines[:limit])

    def search_code(
        self,
        query: str,
        path: str = ".",
        glob: str | None = None,
        context_lines: int | None = None,
        max_results: int = 20,
    ) -> str:
        target = self.safe_path(path)
        self.state.track_search(f"{path}:{query}")
        context = self.config.search_context_lines if context_lines is None else context_lines
        if shutil.which("rg"):
            return self._search_with_rg(
                query,
                target,
                glob=glob,
                context_lines=context,
                max_results=max_results,
            )
        return self._search_with_python(
            query,
            target,
            glob=glob,
            context_lines=context,
            max_results=max_results,
        )

    def run_shell(self, command: str, timeout_sec: int | None = None) -> str:
        lowered = command.lower()
        if any(pattern in lowered for pattern in DANGEROUS_COMMAND_PATTERNS):
            result = {
                "command": command,
                "blocked": True,
                "reason": "dangerous command pattern",
            }
            return json.dumps(result, ensure_ascii=False, indent=2)
        timeout = timeout_sec or self.config.shell_timeout
        started_at = time.monotonic()
        try:
            completed = subprocess.run(
                command,
                shell=True,
                cwd=self.config.workspace,
                capture_output=True,
                text=True,
                timeout=timeout,
            )
            stdout_text = completed.stdout
            stderr_text = completed.stderr
            exit_code = completed.returncode
            timed_out = False
        except subprocess.TimeoutExpired as exc:
            stdout_text = exc.stdout or ""
            stderr_text = (exc.stderr or "") + f"\nCommand timed out after {timeout}s."
            exit_code = -1
            timed_out = True
        stdout_tail, stdout_truncated = _tail_text(
            stdout_text,
            self.config.max_tool_output_chars // 2,
        )
        stderr_tail, stderr_truncated = _tail_text(
            stderr_text,
            self.config.max_tool_output_chars // 2,
        )
        payload = {
            "command": command,
            "exit_code": exit_code,
            "stdout_tail": stdout_tail,
            "stderr_tail": stderr_tail,
            "duration_ms": int((time.monotonic() - started_at) * 1000),
            "timed_out": timed_out,
            "truncated": stdout_truncated or stderr_truncated,
        }
        serialized = json.dumps(payload, ensure_ascii=False, indent=2)
        self.state.record_shell(serialized)
        return serialized

    def propose_patch(
        self,
        path: str,
        new_text: str,
        old_text: str = "",
        mode: str = "replace",
        rationale: str = "",
    ) -> str:
        file_path = self.safe_path(path)
        original_content = ""
        if mode not in {"replace", "rewrite", "append"}:
            raise ValueError("mode must be one of: replace, rewrite, append")
        if file_path.exists():
            original_content = file_path.read_text(encoding="utf-8", errors="ignore")
        else:
            if mode == "replace" and old_text:
                raise ValueError("cannot replace text in a file that does not exist")
        if mode == "replace":
            if file_path.exists() and not old_text:
                raise ValueError("old_text is required for replace mode on existing files")
            if old_text and old_text not in original_content:
                raise ValueError("old_text not found in target file")
            updated_content = original_content.replace(old_text, new_text, 1)
        elif mode == "rewrite":
            updated_content = new_text
        else:
            updated_content = original_content + new_text
        if updated_content == original_content:
            raise ValueError("patch is empty")
        diff = "\n".join(
            difflib.unified_diff(
                original_content.splitlines(),
                updated_content.splitlines(),
                fromfile=f"a/{path}",
                tofile=f"b/{path}",
                lineterm="",
            )
        )
        self.state.pending_patch = PatchCandidate(
            path=path,
            original_content=original_content,
            updated_content=updated_content,
            diff=diff,
            rationale=rationale,
        )
        preview = _smart_clip_text(diff or "(empty diff)", self.config.max_tool_output_chars)
        truncated = len(preview) < len(diff or "(empty diff)")
        lines = [
            f"Patch staged for {path}.",
            f"Mode: {mode}.",
            "Do not say the file was changed yet. Ask the user to review and run /approve.",
        ]
        if rationale:
            lines.append(f"Rationale: {rationale}")
        lines.append("Diff preview:")
        lines.append(preview or "(empty diff)")
        if truncated:
            lines.append("[diff truncated]")
        return "\n".join(lines)

    def _search_with_rg(
        self,
        query: str,
        target: Path,
        glob: str | None,
        context_lines: int,
        max_results: int,
    ) -> str:
        command = [
            "rg",
            "--line-number",
            "--no-heading",
            "--color",
            "never",
            "--context",
            str(context_lines),
            "--max-count",
            str(max_results),
        ]
        if glob:
            command.extend(["-g", glob])
        command.extend([query, str(target)])
        completed = subprocess.run(
            command,
            cwd=self.config.workspace,
            capture_output=True,
            text=True,
        )
        if completed.returncode not in {0, 1}:
            return self._search_with_python(
                query,
                target,
                glob=glob,
                context_lines=context_lines,
                max_results=max_results,
            )
        output = completed.stdout.strip()
        if not output:
            return "No matches found."
        return _smart_clip_text(output, self.config.max_tool_output_chars)

    def _search_with_python(
        self,
        query: str,
        target: Path,
        glob: str | None,
        context_lines: int,
        max_results: int,
    ) -> str:
        results: list[str] = []
        files = [target] if target.is_file() else list(_iter_files(target))
        for file_path in files:
            relative = file_path.relative_to(self.config.workspace)
            if glob and not fnmatch(str(relative), glob):
                continue
            try:
                lines = file_path.read_text(encoding="utf-8", errors="ignore").splitlines()
            except OSError:
                continue
            for line_number, line in enumerate(lines, start=1):
                if query in line:
                    results.append(
                        _render_search_snippet(
                            relative,
                            lines,
                            line_number=line_number,
                            context_lines=context_lines,
                        )
                    )
                    if len(results) >= max_results:
                        return "\n--\n".join(results)
        return "\n--\n".join(results) if results else "No matches found."


def _iter_files(root: Path):
    for current_root, dirnames, filenames in os.walk(root):
        dirnames[:] = [name for name in sorted(dirnames) if name not in IGNORED_NAMES]
        for filename in sorted(filenames):
            if filename in IGNORED_NAMES:
                continue
            yield Path(current_root) / filename


def _tail_text(text: str, limit: int) -> tuple[str, bool]:
    normalized = text or ""
    if len(normalized) <= limit:
        return normalized, False
    return normalized[-limit:], True


def _smart_clip_text(text: str, limit: int) -> str:
    if len(text) <= limit:
        return text
    if limit < 120:
        return text[:limit]
    head = text[: limit // 2]
    tail = text[-(limit // 3) :]
    omitted = len(text) - len(head) - len(tail)
    return f"{head}\n... [omitted {omitted} chars] ...\n{tail}"


def _render_search_snippet(
    relative: Path,
    lines: list[str],
    line_number: int,
    context_lines: int,
) -> str:
    start = max(line_number - context_lines, 1)
    end = min(line_number + context_lines, len(lines))
    rendered = [f"{relative}:{line_number}"]
    for current in range(start, end + 1):
        prefix = ">" if current == line_number else " "
        rendered.append(f"{prefix} {current:>4} | {lines[current - 1]}")
    return "\n".join(rendered)
