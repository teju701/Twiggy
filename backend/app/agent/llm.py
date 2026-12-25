import asyncio
import json
from dataclasses import dataclass, field
from typing import Any, Protocol
from uuid import uuid4

import httpx

from app.config import get_settings


@dataclass(frozen=True)
class ToolCall:
    """Normalized tool call requested by an LLM."""

    id: str
    name: str
    arguments: dict[str, Any]
    thought_signature: str | None = None


@dataclass(frozen=True)
class LLMResponse:
    """Normalized LLM turn response with token usage."""

    text: str
    tool_calls: list[ToolCall] = field(default_factory=list)
    input_tokens: int = 0
    output_tokens: int = 0
    model: str = ""


class LLMClient(Protocol):
    """Thin adapter interface for tool-calling LLMs."""

    async def generate(
        self,
        *,
        system_prompt: str,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]],
    ) -> LLMResponse: ...


class LLMError(Exception):
    """Raised when an LLM provider request fails."""


def _to_gemini_contents(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    contents: list[dict[str, Any]] = []
    for msg in messages:
        role = msg["role"]
        if role == "user":
            contents.append({"role": "user", "parts": [{"text": msg["content"]}]})
        elif role == "assistant":
            parts: list[dict[str, Any]] = []
            if msg.get("content"):
                parts.append({"text": msg["content"]})
            for tc in msg.get("tool_calls", []):
                fc_part: dict[str, Any] = {
                    "functionCall": {"name": tc["name"], "args": tc.get("arguments", {})}
                }
                if tc.get("thought_signature"):
                    fc_part["thoughtSignature"] = tc["thought_signature"]
                parts.append(fc_part)
            if parts:
                contents.append({"role": "model", "parts": parts})
        elif role == "tool":
            contents.append(
                {
                    "role": "user",
                    "parts": [
                        {
                            "functionResponse": {
                                "name": msg["name"],
                                "response": {"result": msg["result"]},
                            }
                        }
                    ],
                }
            )
    return contents


class GeminiClient:
    """Gemini REST API client with exponential backoff on rate limits."""

    def __init__(self, api_key: str, model: str = "gemini-2.5-flash") -> None:
        self.api_key = api_key
        self.model = model

    async def generate(
        self,
        *,
        system_prompt: str,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]],
    ) -> LLMResponse:
        url = (
            f"https://generativelanguage.googleapis.com/v1beta/models/"
            f"{self.model}:generateContent"
        )
        payload: dict[str, Any] = {
            "systemInstruction": {"parts": [{"text": system_prompt}]},
            "contents": _to_gemini_contents(messages),
            "generationConfig": {"temperature": 0.2},
        }
        if tools:
            payload["tools"] = [{"functionDeclarations": tools}]
            payload["toolConfig"] = {"functionCallingConfig": {"mode": "AUTO"}}

        last_err: str = ""
        backoffs = (2.0, 6.0, 18.0, 45.0)
        for attempt in range(5):
            try:
                async with httpx.AsyncClient(timeout=45.0) as client:
                    resp = await client.post(
                        url,
                        headers={"x-goog-api-key": self.api_key},
                        json=payload,
                    )
            except httpx.HTTPError as exc:
                last_err = f"Gemini network error: {exc}"
                if attempt < 4:
                    await asyncio.sleep(backoffs[attempt])
                    continue
                break
            if resp.status_code in (429, 503) and attempt < 4:
                await asyncio.sleep(backoffs[attempt])
                continue
            if resp.status_code >= 400:
                last_err = f"Gemini HTTP {resp.status_code}: {resp.text[:300]}"
                break

            data = resp.json()
            candidates = data.get("candidates", [])
            if not candidates:
                raise LLMError("Gemini returned no candidates.")
            parts = candidates[0].get("content", {}).get("parts", [])
            text_chunks: list[str] = []
            calls: list[ToolCall] = []
            for part in parts:
                if "text" in part:
                    text_chunks.append(part["text"])
                elif "functionCall" in part:
                    fc = part["functionCall"]
                    calls.append(
                        ToolCall(
                            id=f"call_{uuid4().hex[:8]}",
                            name=fc["name"],
                            arguments=fc.get("args", {}),
                            thought_signature=part.get("thoughtSignature"),
                        )
                    )
            usage = data.get("usageMetadata", {})
            return LLMResponse(
                text="\n".join(text_chunks).strip(),
                tool_calls=calls,
                input_tokens=int(usage.get("promptTokenCount", 0)),
                output_tokens=int(usage.get("candidatesTokenCount", 0)),
                model=self.model,
            )

        raise LLMError(last_err or "Gemini request failed.")


def _to_openai_messages(
    system_prompt: str, messages: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = [{"role": "system", "content": system_prompt}]
    for msg in messages:
        role = msg["role"]
        if role == "user":
            out.append({"role": "user", "content": msg["content"]})
        elif role == "assistant":
            entry: dict[str, Any] = {"role": "assistant", "content": msg.get("content") or ""}
            if msg.get("tool_calls"):
                entry["tool_calls"] = [
                    {
                        "id": tc["id"],
                        "type": "function",
                        "function": {
                            "name": tc["name"],
                            "arguments": json.dumps(tc.get("arguments", {})),
                        },
                    }
                    for tc in msg["tool_calls"]
                ]
            out.append(entry)
        elif role == "tool":
            out.append(
                {
                    "role": "tool",
                    "tool_call_id": msg["tool_call_id"],
                    "content": json.dumps(msg["result"]),
                }
            )
    return out


class GroqClient:
    """OpenAI-compatible Groq client for fallback or explicit configuration."""

    def __init__(self, api_key: str, model: str = "llama-3.3-70b-versatile") -> None:
        self.api_key = api_key
        self.model = model

    async def generate(
        self,
        *,
        system_prompt: str,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]],
    ) -> LLMResponse:
        payload: dict[str, Any] = {
            "model": self.model,
            "messages": _to_openai_messages(system_prompt, messages),
            "temperature": 0.2,
        }
        if tools:
            payload["tools"] = [{"type": "function", "function": t} for t in tools]
            payload["tool_choice"] = "auto"

        async with httpx.AsyncClient(timeout=45.0) as client:
            resp = await client.post(
                "https://api.groq.com/openai/v1/chat/completions",
                headers={"Authorization": f"Bearer {self.api_key}"},
                json=payload,
            )
        if resp.status_code >= 400:
            raise LLMError(f"Groq HTTP {resp.status_code}: {resp.text[:300]}")

        data = resp.json()
        choice = data["choices"][0]["message"]
        calls: list[ToolCall] = []
        for tc in choice.get("tool_calls", []):
            raw_args = tc["function"].get("arguments", "{}")
            args = json.loads(raw_args) if isinstance(raw_args, str) else raw_args
            calls.append(ToolCall(id=tc["id"], name=tc["function"]["name"], arguments=args))
        usage = data.get("usage", {})
        return LLMResponse(
            text=(choice.get("content") or "").strip(),
            tool_calls=calls,
            input_tokens=int(usage.get("prompt_tokens", 0)),
            output_tokens=int(usage.get("completion_tokens", 0)),
            model=self.model,
        )


class FallbackLLMClient:
    """Try primary LLM client and fall back to secondary on failure."""

    def __init__(self, primary: LLMClient, secondary: LLMClient | None = None) -> None:
        self.primary = primary
        self.secondary = secondary

    async def generate(
        self,
        *,
        system_prompt: str,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]],
    ) -> LLMResponse:
        try:
            return await self.primary.generate(
                system_prompt=system_prompt, messages=messages, tools=tools
            )
        except LLMError:
            if self.secondary is None:
                raise
            return await self.secondary.generate(
                system_prompt=system_prompt, messages=messages, tools=tools
            )


def get_default_llm_client() -> LLMClient:
    """Build configured LLM client from environment settings."""
    settings = get_settings()
    gemini = (
        GeminiClient(settings.gemini_api_key, settings.llm_model)
        if settings.gemini_api_key
        else None
    )
    groq = GroqClient(settings.groq_api_key) if settings.groq_api_key else None

    if settings.llm_provider == "groq" and groq is not None:
        return FallbackLLMClient(groq, gemini)
    if gemini is not None:
        return FallbackLLMClient(gemini, groq)
    if groq is not None:
        return groq
    raise LLMError("No LLM API key configured (set GEMINI_API_KEY or GROQ_API_KEY).")
