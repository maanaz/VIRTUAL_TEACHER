import logging
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field
from .config import TAVUS_API_KEY, TAVUS_PAL_ID
from .tavus import create_conversation, end_conversation, get_pal_info
from .tavus_llm import router as tavus_llm_router

logger = logging.getLogger("virtual_teacher")
logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
app = FastAPI(title="Virtual Human Teacher API", version="0.3.0")
app.include_router(tavus_llm_router)
app.add_middleware(CORSMiddleware, allow_origins=["http://localhost:5173", "http://127.0.0.1:5173", "http://localhost:5174", "http://127.0.0.1:5174"], allow_credentials=True, allow_methods=["*"], allow_headers=["*"])

class StartSessionRequest(BaseModel):
    topic: str = Field(min_length=2, max_length=160)
    student_level: str = "Beginner"
class SessionActionRequest(BaseModel):
    session_id: str

rooms: dict[str, str] = {}
sessions: dict[str, dict] = {}

@app.get("/health")
async def health():
    configured = bool(TAVUS_API_KEY and TAVUS_PAL_ID)
    mode = error = None
    if configured:
        try:
            pal = await get_pal_info()
            mode = pal.get("pipeline_mode")
        except Exception as exc:
            error = str(exc)
    return {"ok": True, "llm_provider": "gemini-via-tavus-adapter", "tavus_configured": configured, "tavus_pal_pipeline_mode": mode, "tavus_full_ready": mode == "full", "tavus_pal_error": error}

@app.post("/session")
async def create_session(body: StartSessionRequest):
    if not (TAVUS_API_KEY and TAVUS_PAL_ID):
        raise HTTPException(400, "Configure TAVUS_API_KEY and TAVUS_PAL_ID in backend/.env.")
    try:
        pal = await get_pal_info(refresh=True)
        mode = pal.get("pipeline_mode")
        if mode != "full":
            raise HTTPException(400, f"Configured Tavus PAL ({TAVUS_PAL_ID}) is in '{mode}' mode. Set TAVUS_PAL_ID to your original Full-mode PAL (pb465878d68c).")
        data = await create_conversation(body.topic, body.student_level)
        cid = data.get("conversation_id")
        if not cid or not data.get("conversation_url"):
            raise HTTPException(502, f"Tavus response missing conversation_id or conversation_url: {data}")
        sid = cid
        sessions[sid] = {"session_id": sid, "topic": body.topic, "student_level": body.student_level, "status": "TEACHING", "segment_index": 0, "segment_count": 1, "current_segment": body.topic, "covered_concepts": [], "resolved_doubts": [], "history": []}
        rooms[sid] = cid
        return {"session": sessions[sid], "tavus": data, "message": f"Your class on {body.topic} is ready."}
    except HTTPException:
        raise
    except Exception as exc:
        logger.exception("Could not create Tavus class")
        raise HTTPException(502, f"Could not create Full Pipeline Tavus conversation: {exc}") from exc

@app.get("/session/{session_id}")
async def get_session(session_id: str):
    if session_id not in sessions:
        raise HTTPException(404, "Session not found")
    return sessions[session_id]

@app.post("/tavus/end")
async def tavus_end(body: SessionActionRequest):
    cid = rooms.pop(body.session_id, None)
    sessions.pop(body.session_id, None)
    if not cid:
        return {"ok": True, "ended": False}
    try:
        await end_conversation(cid)
        return {"ok": True, "ended": True}
    except Exception as exc:
        raise HTTPException(502, f"Could not end Tavus conversation: {exc}") from exc
