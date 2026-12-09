import httpx

from .config import TAVUS_API_KEY, TAVUS_FACE_ID, TAVUS_PAL_ID

TAVUS_API_BASE = "https://tavusapi.com/v2"


class TavusNotConfigured(Exception):
    pass


def _headers() -> dict[str, str]:
    if not TAVUS_API_KEY or not TAVUS_PAL_ID:
        raise TavusNotConfigured(
            "Set TAVUS_API_KEY and TAVUS_PAL_ID in backend/.env. "
            "TAVUS_PAL_ID must identify an Echo-mode PAL."
        )
    return {"x-api-key": TAVUS_API_KEY, "Content-Type": "application/json"}


async def create_conversation(topic: str, student_level: str) -> dict:
    """Create one Tavus Echo-mode room for this Gemini-controlled lesson."""
    payload = {
        "pal_id": TAVUS_PAL_ID,
        "conversation_name": f"Computer Science Class - {topic[:45]}",
        "conversational_context": (
            "This is an echo-mode avatar room. Do not independently teach or answer. "
            "The application controls all educational content with its Gemini teacher. "
            f"The class topic is {topic}; student level is {student_level}. "
            "Only speak text explicitly sent by the application."
        ),
        "properties": {
            "max_call_duration": 900,
            "participant_left_timeout": 30,
        },
    }
    if TAVUS_FACE_ID:
        payload["face_id"] = TAVUS_FACE_ID

    async with httpx.AsyncClient(timeout=30) as client:
        response = await client.post(
            f"{TAVUS_API_BASE}/conversations",
            headers=_headers(),
            json=payload,
        )
        response.raise_for_status()
        return response.json()


async def speak_text(conversation_id: str, text: str) -> None:
    """Ask the echo PAL to speak the exact Gemini-generated text."""
    payload = {
        "message_type": "conversation",
        "event_type": "conversation.echo",
        "properties": {"modality": "text", "text": text, "done": True},
    }
    async with httpx.AsyncClient(timeout=20) as client:
        response = await client.post(
            f"{TAVUS_API_BASE}/conversations/{conversation_id}/send-app-message",
            headers=_headers(),
            json=payload,
        )
        if not response.is_success:
            raise RuntimeError(
                f"Tavus echo failed ({response.status_code}): {response.text[:1000]}"
            )


async def interrupt_speech(conversation_id: str) -> None:
    # Server-side Send App Message uses the same interaction envelope.
    payload = {
        "message_type": "conversation",
        "event_type": "conversation.interrupt",
    }
    async with httpx.AsyncClient(timeout=20) as client:
        response = await client.post(
            f"{TAVUS_API_BASE}/conversations/{conversation_id}/send-app-message",
            headers=_headers(),
            json=payload,
        )
        if not response.is_success:
            raise RuntimeError(
                f"Tavus interrupt failed ({response.status_code}): {response.text[:1000]}"
            )


async def end_conversation(conversation_id: str) -> None:
    async with httpx.AsyncClient(timeout=20) as client:
        response = await client.post(
            f"{TAVUS_API_BASE}/conversations/{conversation_id}/end",
            headers=_headers(),
        )
        # A room may already have ended; treat that as cleanup, not a lesson failure.
        if response.status_code not in (200, 202, 404, 409):
            response.raise_for_status()
