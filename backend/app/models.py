from pydantic import BaseModel, Field


class StartSessionRequest(BaseModel):
    topic: str = Field(min_length=2, max_length=160)
    student_level: str = "Beginner"


class SessionActionRequest(BaseModel):
    session_id: str


class InterruptRequest(BaseModel):
    session_id: str
    spoken_chars: int = Field(ge=0)


class AskRequest(BaseModel):
    session_id: str
    question: str = Field(min_length=1, max_length=1200)
    spoken_chars: int | None = Field(default=None, ge=0)


class TavusSpeechRequest(BaseModel):
    session_id: str
    text: str = Field(min_length=1, max_length=5000)
