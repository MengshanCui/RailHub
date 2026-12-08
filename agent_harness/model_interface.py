"""Provider adapter and a credential-free model boundary."""
from dataclasses import dataclass, field
import os
from typing import Protocol


@dataclass(frozen=True)
class Reply:
    message: dict
    usage: dict[str, int] = field(default_factory=dict)
    model_version: str | None = None


class ModelFailure(Exception):
    def __init__(self, kind: str, *, retryable: bool):
        super().__init__(kind)
        self.kind = kind
        self.retryable = retryable


class Model(Protocol):
    name: str
    source: str
    redaction_values: tuple[str, ...]

    def respond(self, messages, tools, *, timeout, max_output_tokens) -> Reply: ...


class OpenAIModel:
    source = "provider"

    def __init__(self, name):
        self.name = name
        key = os.environ.get("HARNESS_OPENAI_API_KEY")
        if not key:
            raise ValueError("Set HARNESS_OPENAI_API_KEY for a provider run")
        self.redaction_values = (key,)
        from openai import OpenAI

        self.client = OpenAI(api_key=key, max_retries=0)

    def respond(self, messages, tools, *, timeout, max_output_tokens):
        from openai import APIConnectionError, APIStatusError, APITimeoutError, RateLimitError

        try:
            response = self.client.chat.completions.create(
                model=self.name,
                messages=messages,
                tools=tools,
                parallel_tool_calls=False,
                timeout=timeout,
                max_completion_tokens=max_output_tokens,
            )
        except (APITimeoutError, APIConnectionError, RateLimitError) as exc:
            raise ModelFailure(type(exc).__name__, retryable=True) from None
        except APIStatusError as exc:
            raise ModelFailure(
                f"provider_http_{exc.status_code}", retryable=exc.status_code >= 500
            ) from None
        if not response.choices:
            raise ModelFailure("empty_model_response", retryable=False)
        raw = response.choices[0].message
        message = {"role": "assistant", "content": raw.content}
        if raw.tool_calls:
            message["tool_calls"] = [
                {
                    "id": call.id,
                    "type": "function",
                    "function": {"name": call.function.name, "arguments": call.function.arguments},
                }
                for call in raw.tool_calls
                if call.type == "function"
            ]
        usage = response.usage
        counts = ({"input_tokens": usage.prompt_tokens, "output_tokens": usage.completion_tokens,
                   "total_tokens": usage.total_tokens} if usage else {})
        return Reply(message, counts, response.model)
