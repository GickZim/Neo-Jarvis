"""The only code that knows how to talk to a model vendor.

One adapter covers any service offering the OpenAI-style /chat/completions API, so the
vendor is chosen in .env. Providers only propose tool calls; the backend executes them.
"""

import json
from dataclasses import dataclass, field
from typing import Protocol

import httpx


class ProviderError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass
class ToolCall:
    id: str
    name: str
    arguments: str  # raw JSON from the model, not yet trusted


@dataclass
class ModelReply:
    text: str
    tool_calls: list[ToolCall]
    # The assistant message exactly as received. It must be sent back unchanged: some
    # models (Gemini 3) attach signatures to tool calls and reject requests without them.
    message: dict
    usage: dict = field(default_factory=dict)


class AIProvider(Protocol):
    name: str
    model: str

    def generate(self, messages: list[dict], tools: list[dict]) -> ModelReply: ...


class OpenAICompatibleProvider:
    def __init__(
        self,
        *,
        name: str,
        base_url: str,
        api_key: str,
        model: str,
        timeout: float = 60,
        transport: httpx.BaseTransport | None = None,
    ):
        self.name = name
        self.model = model
        self._client = httpx.Client(
            base_url=base_url.rstrip("/") + "/",
            headers={"Authorization": f"Bearer {api_key}"},
            timeout=timeout,
            transport=transport,
        )

    def close(self) -> None:
        self._client.close()

    def generate(self, messages: list[dict], tools: list[dict]) -> ModelReply:
        body = {"model": self.model, "messages": messages}
        if tools:
            body["tools"] = tools
        try:
            response = self._client.post("chat/completions", json=body)
        except httpx.HTTPError as error:
            raise ProviderError("provider_unreachable", "Could not reach the AI provider.") from error

        if response.status_code == 429:
            raise ProviderError("provider_rate_limited", "The AI provider's limit was reached.")
        if response.status_code in (401, 403):
            raise ProviderError("provider_auth_failed", "The AI provider rejected the API key.")
        if response.status_code >= 400:
            raise ProviderError(
                "provider_error", f"The AI provider returned HTTP {response.status_code}."
            )
        try:
            payload = response.json()
            message = payload["choices"][0]["message"]
            calls = [
                ToolCall(
                    id=call["id"],
                    name=call["function"]["name"],
                    arguments=call["function"].get("arguments") or "{}",
                )
                for call in message.get("tool_calls") or []
            ]
            text = message.get("content") or ""
            usage = payload.get("usage") or {}
            json.dumps(message)
        except (ValueError, KeyError, IndexError, TypeError, AttributeError) as error:
            raise ProviderError("provider_bad_response", "The AI reply was not understood.") from error
        return ModelReply(text=text, tool_calls=calls, message=message, usage=usage)
