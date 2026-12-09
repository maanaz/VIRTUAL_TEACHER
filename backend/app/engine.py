import asyncio
import json
import re
import uuid
from dataclasses import dataclass, field
from typing import Any

from .errors import InvalidTransitionError
from .llm import LLM

VALID_STATES = {"IDLE", "TEACHING", "LISTENING", "DOUBT", "RESUMING", "DONE"}


@dataclass
class Segment:
    title: str
    key_concepts: list[str]
    goal: str


@dataclass
class LessonSession:
    session_id: str
    topic: str
    student_level: str
    status: str = "IDLE"
    plan: list[Segment] = field(default_factory=list)
    segment_index: int = 0
    current_segment_index: int | None = None
    current_chunk: str = ""
    pending_remainder: str = ""
    covered_concepts: list[str] = field(default_factory=list)
    resolved_doubts: list[str] = field(default_factory=list)
    history: list[dict[str, str]] = field(default_factory=list)
    last_model: str = "mock"
    generation: int = 0
    lock: asyncio.Lock = field(default_factory=asyncio.Lock, repr=False)

    def public(self) -> dict[str, Any]:
        return {
            "session_id": self.session_id,
            "topic": self.topic,
            "student_level": self.student_level,
            "status": self.status,
            "segment_index": self.segment_index,
            "segment_count": len(self.plan),
            "current_segment": self.plan[self.segment_index].title if self.plan and self.segment_index < len(self.plan) else None,
            "covered_concepts": self.covered_concepts,
            "resolved_doubts": self.resolved_doubts,
            "history": self.history[-12:],
            "last_model": self.last_model,
            "generation": self.generation,
        }


class TeacherEngine:
    def __init__(self, llm: LLM):
        self.llm = llm
        self.sessions: dict[str, LessonSession] = {}
        self.plan_cache: dict[tuple[str, str], list[Segment]] = {}

    async def start(self, topic: str, student_level: str = "Beginner") -> LessonSession:
        cache_key = (topic.strip().lower(), student_level.lower())
        if cache_key in self.plan_cache:
            plan = self.plan_cache[cache_key]
        else:
            prompt = f"""Create a beginner-friendly lesson outline for: {topic}\nStudent level: {student_level}.\nReturn ONLY valid JSON with this shape: {{\"segments\":[{{\"title\":\"...\",\"key_concepts\":[\"...\"],\"goal\":\"...\"}}]}}. Create 3 to 5 segments in a logical order. Keep concept names short."""
            raw = await self.llm.generate(prompt, json_mode=True)
            try:
                data = json.loads(raw)
                plan = [Segment(**item) for item in data["segments"]]
                if not 2 <= len(plan) <= 6:
                    raise ValueError("Plan must contain 2 to 6 segments")
            except Exception as exc:
                raise ValueError(f"Could not parse lesson outline: {exc}") from exc
            self.plan_cache[cache_key] = plan
        session = LessonSession(str(uuid.uuid4()), topic.strip(), student_level, plan=plan)
        self.sessions[session.session_id] = session
        return session

    def get(self, session_id: str) -> LessonSession:
        session = self.sessions.get(session_id)
        if not session:
            raise KeyError("Session not found")
        return session

    def _context(self, s: LessonSession, covered_override: list[str] | None = None, segment_index: int | None = None) -> str:
        active_index = s.current_segment_index if segment_index is None else segment_index
        active_segment = s.plan[active_index].__dict__ if active_index is not None and active_index < len(s.plan) else (s.plan[s.segment_index].__dict__ if s.segment_index < len(s.plan) else 'complete')
        covered = s.covered_concepts if covered_override is None else covered_override
        return f"""You are a warm, excellent human teacher. Teach in clear spoken language, around 70-90 words.\nTopic: {s.topic}\nStudent level: {s.student_level}\nLesson outline: {json.dumps([x.__dict__ for x in s.plan])}\nCurrent segment: {active_segment}\nAlready covered concepts: {covered}\nPreviously resolved doubts: {s.resolved_doubts}\nConversation history (last 8 turns): {s.history[-8:]}\nIMPORTANT: Do not re-explain covered concepts or resolved doubts. If needed, refer to them in one short phrase and move forward. Use examples and natural spoken language."""

    async def next_chunk(self, session_id: str) -> dict[str, Any]:
        s = self.get(session_id)
        async with s.lock:
            if s.status not in {"IDLE", "TEACHING", "RESUMING"}:
                raise InvalidTransitionError(f"Cannot teach while state is {s.status}")
            if s.pending_remainder:
                raise InvalidTransitionError("Resume the interrupted explanation before requesting the next segment")
            if s.segment_index >= len(s.plan):
                if s.current_segment_index is not None:
                    s.covered_concepts = list(dict.fromkeys(s.covered_concepts + s.plan[s.current_segment_index].key_concepts))
                s.status = "DONE"
                s.generation += 1
                return {"text": "That completes today's lesson. Great work!", "status": s.status, "done": True, "model": s.last_model, "generation": s.generation}
            # The previous segment is considered covered only when the UI asks for the next one.
            candidate_covered = list(s.covered_concepts)
            if s.current_segment_index is not None:
                candidate_covered.extend(s.plan[s.current_segment_index].key_concepts)
            next_index = s.segment_index
            segment = s.plan[next_index]
            my_gen = s.generation
            length_hint = " Keep this opening segment concise, around 40-50 words." if next_index == 0 else ""
            prompt = self._context(s, covered_override=candidate_covered, segment_index=next_index) + f"\nTeach this segment: {segment.title}. Goal: {segment.goal}. Key concepts: {segment.key_concepts}. Do not introduce later segments.{length_hint}"

        # Release the session lock during the slow LLM call so student questions can interrupt immediately.
        text = await self.llm.generate(prompt)

        async with s.lock:
            if s.generation != my_gen:
                raise InvalidTransitionError("Lesson generation was superseded by a student interaction.")
            s.covered_concepts = list(dict.fromkeys(candidate_covered))
            s.current_segment_index = next_index
            s.current_chunk = text
            s.status = "TEACHING"
            s.history.append({"role": "teacher", "text": text})
            s.last_model = getattr(self.llm, "last_model", "mock")
            s.segment_index += 1
            return {"text": text, "status": s.status, "done": False, "segment_title": segment.title, "model": s.last_model, "generation": s.generation}

    @staticmethod
    def _sentence_start(text: str, position: int) -> int:
        """Snap an interruption back to the start of the sentence being spoken."""
        position = max(0, min(position, len(text)))
        prior = list(re.finditer(r"[.!?](?:[\"')\]]*)\s+", text[:position]))
        return prior[-1].end() if prior else 0

    async def interrupt(self, session_id: str, spoken_chars: int) -> dict[str, Any]:
        s = self.get(session_id)
        async with s.lock:
            if s.status not in {"TEACHING", "RESUMING"}:
                raise InvalidTransitionError(f"Cannot interrupt while state is {s.status}")
            start = self._sentence_start(s.current_chunk, spoken_chars)
            remainder = s.current_chunk[start:].strip()
            s.generation += 1
            s.pending_remainder = remainder
            s.status = "LISTENING"
            return {"status": s.status, "pending_remainder": remainder, "resume_from_sentence": start, "generation": s.generation}

    async def ask(self, session_id: str, question: str, spoken_chars: int | None = None) -> dict[str, Any]:
        s = self.get(session_id)
        async with s.lock:
            if s.status not in {"TEACHING", "RESUMING", "LISTENING", "DOUBT"}:
                raise InvalidTransitionError(f"Cannot ask a doubt while state is {s.status}")
            prev_status = s.status
            prev_remainder = s.pending_remainder
            s.generation += 1
            my_gen = s.generation
            if s.status in {"TEACHING", "RESUMING"}:
                if s.current_chunk:
                    pos = 0 if spoken_chars is None else spoken_chars
                    start = self._sentence_start(s.current_chunk, pos)
                    s.pending_remainder = s.current_chunk[start:].strip()
                s.status = "LISTENING"
            prompt = self._context(s) + f"\nStudent doubt: {question}\nAnswer this doubt simply and directly. Do not continue the lesson yet. End by checking whether the student understands."

        try:
            answer = await self.llm.generate(prompt)
        except Exception:
            async with s.lock:
                if s.generation == my_gen:
                    s.status = prev_status
                    s.pending_remainder = prev_remainder
            raise

        async with s.lock:
            if s.generation != my_gen:
                raise InvalidTransitionError("Question was superseded by a newer student interaction.")
            # Commit history/state only after successful generation.
            s.history.extend([{"role": "student", "text": question}, {"role": "teacher", "text": answer}])
            s.resolved_doubts.append(question)
            s.status = "DOUBT"
            s.last_model = getattr(self.llm, "last_model", "mock")
            return {"answer": answer, "status": s.status, "model": s.last_model, "pending_remainder": s.pending_remainder, "generation": s.generation}

    async def resume(self, session_id: str) -> dict[str, Any]:
        s = self.get(session_id)
        async with s.lock:
            if s.status not in {"DOUBT", "LISTENING"}:
                raise InvalidTransitionError(f"Cannot resume while state is {s.status}")
            # Do not regenerate the interrupted explanation. Replay from sentence start.
            s.generation += 1
            remainder = s.pending_remainder
            bridge = "Great question. Now let's continue from where we paused. "
            text = bridge + remainder if remainder else "Let's continue with the next part of our lesson."
            s.pending_remainder = ""
            s.current_chunk = text
            s.status = "RESUMING"
            s.history.append({"role": "teacher", "text": text})
            return {"text": text, "status": s.status, "model": s.last_model, "generation": s.generation}
