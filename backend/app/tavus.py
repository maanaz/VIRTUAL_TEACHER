import httpx
from .config import TAVUS_API_KEY, TAVUS_FACE_ID, TAVUS_PAL_ID, TAVUS_TIMEOUT_SECONDS

TAVUS_API_BASE = "https://tavusapi.com/v2"
_pal_cache: dict[str, dict] = {}

class TavusNotConfigured(Exception):
    pass

def _headers() -> dict[str, str]:
    if not TAVUS_API_KEY or not TAVUS_PAL_ID:
        raise TavusNotConfigured("Set TAVUS_API_KEY and TAVUS_PAL_ID in backend/.env.")
    return {"x-api-key": TAVUS_API_KEY, "Content-Type": "application/json"}

async def get_pal_info(pal_id: str | None = None, *, refresh: bool = False) -> dict:
    target = pal_id or TAVUS_PAL_ID
    if not target:
        raise TavusNotConfigured("TAVUS_PAL_ID is not configured.")
    if not refresh and target in _pal_cache:
        return _pal_cache[target]
    async with httpx.AsyncClient(timeout=httpx.Timeout(10.0, connect=5.0)) as client:
        response = await client.get(f"{TAVUS_API_BASE}/pals/{target}", headers=_headers())
        response.raise_for_status()
        data = response.json()
        _pal_cache[target] = data
        return data

async def create_conversation(topic: str, student_level: str) -> dict:
    payload = {
        "pal_id": TAVUS_PAL_ID,
        "conversation_name": f"Computer Science Class - {topic[:45]}",
        "conversational_context": (
            "You are Shalin, a patient and engaging Computer Science teacher. "
            f"Teach the topic {topic} to a {student_level} student. "
            "Start with a short welcoming introduction and teach in small, clear sections. "
            "Invite questions naturally. If interrupted, answer the question first, then continue "
            "from the exact point reached without repeating already-covered material. "
            "Keep explanations conversational and suitable for spoken delivery."
        ),
        "properties": {"max_call_duration": 900, "participant_left_timeout": 30},
    }
    if TAVUS_FACE_ID:
        payload["face_id"] = TAVUS_FACE_ID
    async with httpx.AsyncClient(timeout=httpx.Timeout(TAVUS_TIMEOUT_SECONDS, connect=5.0)) as client:
        response = await client.post(f"{TAVUS_API_BASE}/conversations", headers=_headers(), json=payload)
        if not response.is_success:
            raise RuntimeError(f"Tavus create_conversation failed ({response.status_code}): {response.text[:500]}")
        return response.json()

async def end_conversation(conversation_id: str) -> None:
    async with httpx.AsyncClient(timeout=httpx.Timeout(10.0, connect=5.0)) as client:
        response = await client.post(f"{TAVUS_API_BASE}/conversations/{conversation_id}/end", headers=_headers())
        if response.status_code not in (200, 202, 404, 409):
            response.raise_for_status()
