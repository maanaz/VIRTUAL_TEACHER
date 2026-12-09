import os
from pathlib import Path
from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parent.parent / ".env")

GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.8-flash")
GEMINI_FALLBACK_MODEL = os.getenv("GEMINI_FALLBACK_MODEL", "gemini-3.5-flash-lite")
GEMINI_TIMEOUT_SECONDS = float(os.getenv("GEMINI_TIMEOUT_SECONDS", "12.0"))

TAVUS_API_KEY = os.getenv("TAVUS_API_KEY", "")
# TAVUS_PERSONA_ID / TAVUS_REPLICA_ID are accepted as migration aliases only.
TAVUS_PAL_ID = os.getenv("TAVUS_PAL_ID", "") or os.getenv("TAVUS_PERSONA_ID", "")
TAVUS_FACE_ID = os.getenv("TAVUS_FACE_ID", "") or os.getenv("TAVUS_REPLICA_ID", "")
TAVUS_TIMEOUT_SECONDS = float(os.getenv("TAVUS_TIMEOUT_SECONDS", "15.0"))
TAVUS_LLM_SHARED_SECRET = os.getenv("TAVUS_LLM_SHARED_SECRET", "")
