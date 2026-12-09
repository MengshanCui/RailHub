"""Actual OpenAI-compatible tool calls; no simulated agent or token stream."""
from __future__ import annotations

import inspect
import json
from typing import Any
from urllib.parse import urlsplit

from .contracts import HarnessError


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate JSON key")
        result[key] = value
    return result


def _usage(raw):
    if not isinstance(raw, dict):
        return {}
    aliases = {"prompt_tokens": "input_tokens", "completion_tokens": "output_tokens",
               "total_tokens": "total_tokens"}
    return {new: raw[old] for old, new in aliases.items()
            if type(raw.get(old)) is int and raw[old] >= 0}


def _calls(raw):
    if raw is not None and not isinstance(raw, list):
        raise HarnessError("MODEL_INVALID_TOOL_CALL", "Tool calls must be a list.")
    output = []
    ids = set()
    for call in raw or []:
        if not isinstance(call, dict) or not isinstance(call.get("function"), dict):
            raise HarnessError("MODEL_INVALID_TOOL_CALL", "The model returned an invalid tool call.")
        function = call.get("function", {})
        cid, name = call.get("id"), function.get("name")
        arguments = function.get("arguments", "{}")
        if not isinstance(cid, str) or not cid or cid in ids or not isinstance(name, str) or not name:
            raise HarnessError("MODEL_INVALID_TOOL_CALL", "The model returned an invalid tool call.")
        try:
            arguments = json.loads(arguments, object_pairs_hook=_unique_object) if isinstance(arguments, str) else arguments
        except (ValueError, TypeError, RecursionError):
            raise HarnessError("MODEL_INVALID_TOOL_ARGUMENTS", "The model returned invalid tool arguments.") from None
        if not isinstance(arguments, dict):
            raise HarnessError("MODEL_INVALID_TOOL_ARGUMENTS", "Tool arguments must be an object.")
        ids.add(cid)
        output.append({"id": cid, "name": name, "arguments": arguments})
    return output


class ModelAdapter:
    def __init__(self, settings):
        self.settings = settings

    async def respond(self, messages, tools, on_delta=None) -> dict[str, Any]:
        if not self.settings.chat_api_key:
            raise HarnessError("MODEL_NOT_CONFIGURED", "Set OPENAI_API_KEY to enable live model calls.")
        try:
            import httpx
        except ImportError:
            raise HarnessError("MODEL_DEPENDENCY_UNAVAILABLE", "Install the project's HTTP client dependency.") from None
        payload = {"model": self.settings.chat_model, "messages": messages,
                   self.settings.chat_max_tokens_parameter: self.settings.chat_max_output_tokens,
                   "stream": on_delta is not None}
        if self.settings.chat_temperature is not None:
            payload["temperature"] = self.settings.chat_temperature
        if tools:
            payload["tools"] = tools
            payload["tool_choice"] = "auto"
        if on_delta is not None and urlsplit(self.settings.chat_api_base).hostname == "api.openai.com":
            payload["stream_options"] = {"include_usage": True}
        url = self.settings.chat_api_base.rstrip("/") + "/chat/completions"
        headers = {"Authorization": f"Bearer {self.settings.chat_api_key}", "Content-Type": "application/json"}
        timeout = min(self.settings.tool_timeout_seconds, self.settings.run_timeout_seconds)
        try:
            async with httpx.AsyncClient(timeout=timeout, follow_redirects=False) as client:
                if on_delta is None:
                    response = await client.post(url, headers=headers, json=payload)
                    self._check_status(response.status_code)
                    try:
                        data = response.json()
                        choice = data["choices"][0]
                        message = choice["message"]
                        if not isinstance(choice, dict) or not isinstance(message, dict):
                            raise ValueError("Invalid choice")
                    except (ValueError, KeyError, IndexError, TypeError):
                        raise HarnessError("MODEL_INVALID_RESPONSE", "The provider returned an invalid response.") from None
                    self._check_finish(choice.get("finish_reason"))
                    content = message.get("content") if message.get("content") is not None else ""
                    if not isinstance(content, str):
                        raise HarnessError("MODEL_INVALID_RESPONSE", "Expected a text model response.")
                    return {"content": content, "tool_calls": _calls(message.get("tool_calls")),
                            "usage": _usage(data.get("usage")), "model": data.get("model") or self.settings.chat_model}
                return await self._stream(client, url, headers, payload, on_delta)
        except httpx.TimeoutException:
            raise HarnessError("MODEL_TIMEOUT", "The model request timed out.", retryable=True) from None
        except httpx.RequestError:
            raise HarnessError("MODEL_CONNECTION_FAILED", "The model provider could not be reached.", retryable=True) from None

    @staticmethod
    def _check_status(status):
        if not 200 <= status < 300:
            raise HarnessError(f"MODEL_HTTP_{status}", f"The model provider returned HTTP {status}.",
                               retryable=status == 429 or status >= 500)

    @staticmethod
    def _check_finish(reason):
        if reason == "length":
            raise HarnessError("MODEL_OUTPUT_TRUNCATED", "The model reached its output limit before finishing.")
        if reason in {"content_filter", "error"}:
            raise HarnessError("MODEL_OUTPUT_UNAVAILABLE", "The provider did not return a complete answer.")
        if reason not in {"stop", "tool_calls"}:
            raise HarnessError("MODEL_INVALID_RESPONSE", "The provider did not report a supported completion reason.")

    async def _stream(self, client, url, headers, payload, on_delta):
        text = []
        calls = {}
        usage = {}
        actual_model = self.settings.chat_model
        finish_reason = None
        saw_finish = False
        done = False
        data_lines = []

        async def consume(value):
            nonlocal usage, actual_model, finish_reason, saw_finish, done
            if value == "[DONE]":
                done = True
                return
            try:
                item = json.loads(value)
                if "error" in item:
                    raise HarnessError("MODEL_STREAM_FAILED", "The provider reported a stream failure.")
                actual_model = item.get("model") or actual_model
                if item.get("usage"):
                    usage = _usage(item["usage"])
                for choice in item.get("choices", []):
                    if choice.get("index", 0) != 0:
                        continue
                    if choice.get("finish_reason") is not None:
                        finish_reason = choice["finish_reason"]
                        saw_finish = True
                    delta = choice.get("delta", {})
                    content = delta.get("content")
                    if content:
                        if not isinstance(content, str):
                            raise ValueError("Invalid content")
                        text.append(content)
                        result = on_delta(content)
                        if inspect.isawaitable(result):
                            await result
                    for fragment in delta.get("tool_calls", []):
                        index = fragment.get("index", 0)
                        if type(index) is not int or not 0 <= index < 32:
                            raise ValueError("Invalid tool index")
                        entry = calls.setdefault(index, {"id": "", "function": {"name": "", "arguments": ""}})
                        if fragment.get("id"):
                            entry["id"] = fragment["id"]
                        fn = fragment.get("function", {})
                        if fn.get("name"):
                            entry["function"]["name"] += fn["name"]
                        if fn.get("arguments"):
                            entry["function"]["arguments"] += fn["arguments"]
                        if len(entry["function"]["arguments"]) > 64000:
                            raise ValueError("Oversized arguments")
            except (ValueError, TypeError, KeyError, AttributeError):
                raise HarnessError("MODEL_INVALID_STREAM", "The model stream contained an invalid event.") from None

        async with client.stream("POST", url, headers=headers, json=payload) as response:
            self._check_status(response.status_code)
            async for line in response.aiter_lines():
                if line.startswith("data:"):
                    data_lines.append(line[5:].lstrip(" "))
                elif line == "" and data_lines:
                    await consume("\n".join(data_lines))
                    data_lines.clear()
                if done:
                    break
            if data_lines and not done:
                await consume("\n".join(data_lines))
        if not saw_finish:
            raise HarnessError("MODEL_STREAM_INCOMPLETE", "The model stream ended before a completed response.", retryable=True)
        self._check_finish(finish_reason)
        return {"content": "".join(text), "tool_calls": _calls([calls[k] for k in sorted(calls)]),
                "usage": usage, "model": actual_model}
