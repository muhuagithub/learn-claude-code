from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any
from urllib import error, request

from .config import AgentConfig


class ProviderError(RuntimeError):
    pass


@dataclass(slots=True)
class ToolCall:
    id: str
    name: str
    arguments: dict[str, Any]
    arguments_text: str = ""

    def to_api_dict(self) -> dict[str, Any]:
        arguments_text = self.arguments_text or json.dumps(
            self.arguments,
            ensure_ascii=False,
        )
        return {
            "id": self.id,
            "type": "function",
            "function": {
                "name": self.name,
                "arguments": arguments_text,
            },
        }


@dataclass(slots=True)
class ChatResponse:
    content: str
    tool_calls: list[ToolCall] = field(default_factory=list)

    def to_assistant_message(self) -> dict[str, Any]:
        message: dict[str, Any] = {
            "role": "assistant",
            "content": self.content or "",
        }
        if self.tool_calls:
            message["tool_calls"] = [tool_call.to_api_dict() for tool_call in self.tool_calls]
        return message


def _extract_text(content: Any) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts: list[str] = []
        for item in content:
            if isinstance(item, str):
                parts.append(item)
            elif isinstance(item, dict) and item.get("type") == "text":
                parts.append(str(item.get("text", "")))
        return "\n".join(part for part in parts if part).strip()
    return str(content or "")


class OpenAICompatibleProvider:
    def __init__(self, config: AgentConfig):
        self.config = config

    def complete(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]],
    ) -> ChatResponse:
        if not self.config.api_key:
            raise ProviderError("Missing OPENAI_API_KEY")
        if not self.config.model:
            raise ProviderError("Missing OPENAI_MODEL")

        payload: dict[str, Any] = {
            "model": self.config.model,
            "messages": messages,
        }
        if tools:
            payload["tools"] = tools
            payload["tool_choice"] = "auto"

        url = self._chat_completions_url()
        body = json.dumps(payload).encode("utf-8")
        req = request.Request(
            url,
            data=body,
            headers={
                "Authorization": f"Bearer {self.config.api_key}",
                "Content-Type": "application/json",
            },
            method="POST",
        )
        try:
            with request.urlopen(req, timeout=60) as resp:
                raw = json.loads(resp.read().decode("utf-8"))
        except error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="ignore")
            raise ProviderError(f"HTTP {exc.code}: {detail}") from exc
        except error.URLError as exc:
            raise ProviderError(f"Network error: {exc.reason}") from exc

        try:
            message = raw["choices"][0]["message"]
        except (KeyError, IndexError, TypeError) as exc:
            raise ProviderError(f"Malformed provider response: {raw}") from exc

        tool_calls: list[ToolCall] = []
        for item in message.get("tool_calls", []) or []:
            if item.get("type") != "function":
                continue
            function = item.get("function") or {}
            arguments_text = function.get("arguments", "") or "{}"
            try:
                arguments = json.loads(arguments_text)
            except json.JSONDecodeError:
                arguments = {"__raw_arguments": arguments_text}
            tool_calls.append(
                ToolCall(
                    id=str(item.get("id", "")),
                    name=str(function.get("name", "")),
                    arguments=arguments,
                    arguments_text=arguments_text,
                )
            )

        return ChatResponse(
            content=_extract_text(message.get("content")),
            tool_calls=tool_calls,
        )

    def _chat_completions_url(self) -> str:
        if self.config.base_url.endswith("/chat/completions"):
            return self.config.base_url
        return f"{self.config.base_url}/chat/completions"
