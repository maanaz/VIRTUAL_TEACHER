from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware

from .config import GEMINI_API_KEY, TAVUS_API_KEY, TAVUS_PAL_ID
from .engine import TeacherEngine
from .errors import InvalidTransitionError, TeacherBusyError
from .llm import GeminiLLM, MockLLM
from .models import (
    AskRequest,
    InterruptRequest,
    SessionActionRequest,
    StartSessionRequest,
    TavusSpeechRequest,
)
from .tavus import (
    create_conversation,
    end_conversation,
    interrupt_speech,
    speak_text,
)

app = FastAPI(title="Virtual Human Teacher API", version="0.2.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

try:
    llm = GeminiLLM() if GEMINI_API_KEY else MockLLM()
except Exception:
    llm = MockLLM()
engine = TeacherEngine(llm)

# In-memory mapping: one Tavus room belongs to one TeacherEngine session.
tavus_rooms: dict[str, str] = {}


def handle_error(exc: Exception):
    if isinstance(exc, KeyError):
        raise HTTPException(404, str(exc))
    if isinstance(exc, InvalidTransitionError):
        raise HTTPException(409, str(exc))
    if isinstance(exc, TeacherBusyError):
        raise HTTPException(503, "Teacher is busy, retrying. Please try again.")
    raise HTTPException(500, str(exc))


@app.get("/health")
async def health():
    return {
        "ok": True,
        "llm_provider": "gemini" if isinstance(llm, GeminiLLM) else "mock",
        "tavus_configured": bool(TAVUS_API_KEY and TAVUS_PAL_ID),
    }


@app.post("/session")
async def create_session(body: StartSessionRequest):
    try:
        session = await engine.start(body.topic, body.student_level)
        tavus = None
        tavus_error = None
        if TAVUS_API_KEY and TAVUS_PAL_ID:
            try:
                tavus = await create_conversation(body.topic, body.student_level)
                conversation_id = tavus.get("conversation_id")
                if conversation_id:
                    tavus_rooms[session.session_id] = conversation_id
                else:
                    tavus_error = "Tavus created no conversation_id; using browser voice fallback."
                    tavus = None
            except Exception as exc:
                # Keep the lesson usable; React falls back to browser speech.
                tavus_error = str(exc)
                tavus = None
        return {
            "session": session.public(),
            "message": f"Your class on {body.topic} is ready.",
            "tavus": tavus,
            "tavus_error": tavus_error,
        }
    except Exception as exc:
        handle_error(exc)


@app.get("/session/{session_id}")
async def get_session(session_id: str):
    try:
        return engine.get(session_id).public()
    except Exception as exc:
        handle_error(exc)


@app.post("/next")
async def next_chunk(body: SessionActionRequest):
    try:
        return await engine.next_chunk(body.session_id)
    except Exception as exc:
        handle_error(exc)


@app.post("/interrupt")
async def interrupt(body: InterruptRequest):
    try:
        return await engine.interrupt(body.session_id, body.spoken_chars)
    except Exception as exc:
        handle_error(exc)


@app.post("/ask")
async def ask(body: AskRequest):
    try:
        return await engine.ask(body.session_id, body.question)
    except Exception as exc:
        handle_error(exc)


@app.post("/resume")
async def resume(body: SessionActionRequest):
    try:
        return await engine.resume(body.session_id)
    except Exception as exc:
        handle_error(exc)


@app.post("/tavus/speak")
async def tavus_speak(body: TavusSpeechRequest):
    conversation_id = tavus_rooms.get(body.session_id)
    if not conversation_id:
        raise HTTPException(409, "This class has no active Tavus Echo room.")
    try:
        await speak_text(conversation_id, body.text)
        return {"ok": True, "queued": True}
    except Exception as exc:
        raise HTTPException(502, f"Tavus could not speak this response: {exc}")


@app.post("/tavus/interrupt")
async def tavus_interrupt(body: SessionActionRequest):
    conversation_id = tavus_rooms.get(body.session_id)
    if not conversation_id:
        return {"ok": True, "active": False}
    try:
        await interrupt_speech(conversation_id)
        return {"ok": True, "active": True}
    except Exception as exc:
        # A Tavus interruption failure must not prevent the student from
        # submitting a question to the Gemini lesson engine.
        return {"ok": False, "active": True, "warning": str(exc)}


@app.post("/tavus/end")
async def tavus_end(body: SessionActionRequest):
    conversation_id = tavus_rooms.pop(body.session_id, None)
    if not conversation_id:
        return {"ok": True, "ended": False}
    try:
        await end_conversation(conversation_id)
        return {"ok": True, "ended": True}
    except Exception as exc:
        raise HTTPException(502, f"Could not end Tavus conversation: {exc}")
