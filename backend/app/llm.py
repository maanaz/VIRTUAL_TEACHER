import asyncio
import json
import random
from typing import Protocol

from .config import GEMINI_API_KEY, GEMINI_MODEL, GEMINI_FALLBACK_MODEL, GEMINI_TIMEOUT_SECONDS
from .errors import TeacherBusyError


class LLM(Protocol):
    async def generate(self, prompt: str, *, json_mode: bool = False) -> str: ...


class MockLLM:
    """Deterministic provider for tests and local demos without an API key."""
    def __init__(self):
        self.calls: list[tuple[str, bool]] = []

    async def generate(self, prompt: str, *, json_mode: bool = False) -> str:
        self.calls.append((prompt, json_mode))
        if json_mode:
            return json.dumps({"segments": [
                {"title": "What it is", "key_concepts": ["definition"], "goal": "Understand the basic meaning"},
                {"title": "How it works", "key_concepts": ["training data", "patterns"], "goal": "Understand the basic process"},
                {"title": "Real-world example", "key_concepts": ["applications"], "goal": "Connect the idea to daily life"}
            ]})
        if "student doubt" in prompt.lower() or "student asks" in prompt.lower():
            return "Good question. Think of it this way: a computer learns patterns from examples, rather than receiving a separate rule for every situation."
        return "Let's begin with the main idea. Artificial intelligence helps computers perform tasks that usually require human intelligence. For example, a map app can estimate traffic and suggest a faster route."


class GeminiLLM:
    """Provider adapter. Retries transient failures, then tries a fallback model."""
    def __init__(self, api_key: str | None = None, primary: str | None = None, fallback: str | None = None):
        key = api_key if api_key is not None else GEMINI_API_KEY
        if not key:
            raise ValueError("GEMINI_API_KEY is missing. Copy .env.example to .env and add your key.")
        from google import genai
        self.client = genai.Client(api_key=key)
        self.primary = primary or GEMINI_MODEL
        self.fallback = fallback or GEMINI_FALLBACK_MODEL
        self.last_model = self.primary

    async def _call(self, model: str, prompt: str, json_mode: bool) -> str:
        from google.genai import types
        kwargs: dict = {"temperature": 0.5}
        if json_mode:
            kwargs["response_mime_type"] = "application/json"
        if "gemini-3" in model and "lite" not in model:
            kwargs["thinking_config"] = types.ThinkingConfig(thinking_level="low")
        config = types.GenerateContentConfig(**kwargs)
        response = await asyncio.wait_for(
            asyncio.to_thread(
                self.client.models.generate_content,
                model=model,
                contents=prompt,
                config=config,
            ),
            timeout=GEMINI_TIMEOUT_SECONDS,
        )
        text = (response.text or "").strip()
        if not text:
            raise RuntimeError("The model returned an empty response")
        self.last_model = model
        return text

    async def generate(self, prompt: str, *, json_mode: bool = False) -> str:
        last_error: Exception | None = None
        for model in (self.primary, self.fallback):
            for attempt in range(2):
                try:
                    return await self._call(model, prompt, json_mode)
                except asyncio.TimeoutError as exc:
                    last_error = exc
                    # Do not retry a slow timeout on the same model; fall back immediately.
                    break
                except Exception as exc:  # SDK exceptions vary; retry only likely transient failures.
                    last_error = exc
                    message = str(exc).lower()
                    transient = any(x in message for x in ("429", "500", "502", "503", "504", "timeout", "temporarily", "unavailable"))
                    if not transient:
                        break
                    if attempt == 0:
                        await asyncio.sleep(0.6 + random.random() * 0.3)
        raise TeacherBusyError("Teacher is busy, retrying. Please try again in a moment.") from last_error
