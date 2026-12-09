import asyncio
import json
import secrets
import time
import uuid
from typing import Any
from fastapi import APIRouter, Header, HTTPException
from fastapi.responses import StreamingResponse
from .config import GEMINI_API_KEY, GEMINI_MODEL, TAVUS_LLM_SHARED_SECRET

router = APIRouter()

def _messages_to_prompt(messages: list[dict[str, Any]]) -> str:
    parts = []
    for item in messages:
        role = str(item.get("role", "user")).upper()
        content = item.get("content", "")
        if isinstance(content, list):
            content = " ".join(str(x.get("text", "")) if isinstance(x, dict) else str(x) for x in content)
        parts.append(f"{role}: {content}")
    return "\n\n".join(parts)

@router.post("/tavus/v1/chat/completions")
async def chat_completions(body: dict, authorization: str | None = Header(default=None)):
    if not GEMINI_API_KEY:
        raise HTTPException(503, "GEMINI_API_KEY is not configured on the adapter server.")
    if not TAVUS_LLM_SHARED_SECRET:
        raise HTTPException(503, "Set TAVUS_LLM_SHARED_SECRET before exposing the adapter.")
    expected = f"Bearer {TAVUS_LLM_SHARED_SECRET}"
    if not authorization or not secrets.compare_digest(authorization, expected):
        raise HTTPException(401, "Invalid LLM adapter credentials.")
    messages = body.get("messages") or []
    if not messages:
        raise HTTPException(400, "messages is required")
    prompt = _messages_to_prompt(messages)
    model = body.get("model") or GEMINI_MODEL
    stream = bool(body.get("stream", True))
    try:
        from google import genai
        client = genai.Client(api_key=GEMINI_API_KEY)
        response = await asyncio.wait_for(
            asyncio.to_thread(client.models.generate_content, model=model, contents=prompt),
            timeout=60,
        )
        answer = (response.text or "").strip()
        if not answer:
            raise RuntimeError("Gemini returned an empty response")
    except Exception as exc:
        raise HTTPException(502, f"Gemini generation failed: {exc}") from exc

    completion_id = f"chatcmpl-{uuid.uuid4().hex}"
    created = int(time.time())
    async def events():
        if not stream:
            yield "data: " + json.dumps({"id": completion_id, "object": "chat.completion", "created": created, "model": model, "choices": [{"index": 0, "message": {"role": "assistant", "content": answer}, "finish_reason": "stop"}]}) + "\n\n"
            return
        # Gemini is called once; its final answer is emitted as OpenAI-compatible SSE chunks.
        # This preserves Tavus's streaming protocol, although first-token latency equals Gemini generation time.
        words = answer.split(" ")
        for index, word in enumerate(words):
            piece = word if index == 0 else " " + word
            chunk = {"id": completion_id, "object": "chat.completion.chunk", "created": created, "model": model, "choices": [{"index": 0, "delta": {"content": piece}, "finish_reason": None}]}
            yield "data: " + json.dumps(chunk) + "\n\n"
        final = {"id": completion_id, "object": "chat.completion.chunk", "created": created, "model": model, "choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}]}
        yield "data: " + json.dumps(final) + "\n\n"
        yield "data: [DONE]\n\n"
    return StreamingResponse(events(), media_type="text/event-stream", headers={"Cache-Control": "no-cache", "Connection": "keep-alive", "X-Accel-Buffering": "no"})
