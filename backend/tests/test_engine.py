import json
import pytest
from app.engine import TeacherEngine
from app.errors import InvalidTransitionError

class ScriptedLLM:
    def __init__(self): self.n = 0; self.last_model = "mock"; self.calls = []
    async def generate(self, prompt, *, json_mode=False):
        self.n += 1
        self.calls.append((prompt, json_mode))
        if json_mode:
            return json.dumps({"segments": [
                {"title":"Intro", "key_concepts":["definition"], "goal":"Define it"},
                {"title":"Process", "key_concepts":["examples"], "goal":"Explain it"}
            ]})
        if "Student doubt" in prompt: return "A labeled example includes the correct answer during training."
        return "First sentence explains the idea. Second sentence gives an example. Third sentence adds context."

@pytest.mark.asyncio
async def test_interrupt_resumes_from_sentence_start():
    e=TeacherEngine(ScriptedLLM()); s=await e.start("AI")
    c=await e.next_chunk(s.session_id)
    await e.interrupt(s.session_id, 48)  # halfway through sentence two
    assert s.pending_remainder.startswith("Second sentence")
    await e.ask(s.session_id, "What is an example?")
    resumed=await e.resume(s.session_id)
    assert "Second sentence gives an example" in resumed["text"]

@pytest.mark.asyncio
async def test_followup_doubts_and_no_repeat_context():
    llm=ScriptedLLM(); e=TeacherEngine(llm); s=await e.start("AI")
    await e.next_chunk(s.session_id); await e.interrupt(s.session_id, 5)
    await e.ask(s.session_id, "What is AI?"); await e.ask(s.session_id, "Can you give an example?")
    assert len(s.resolved_doubts)==2
    assert "Previously resolved doubts" in llm.calls[-1][0]

@pytest.mark.asyncio
async def test_invalid_transition_rejected():
    e=TeacherEngine(ScriptedLLM()); s=await e.start("AI")
    with pytest.raises(InvalidTransitionError): await e.ask(s.session_id, "Explain")

@pytest.mark.asyncio
async def test_full_lesson_completes():
    e=TeacherEngine(ScriptedLLM()); s=await e.start("AI")
    await e.next_chunk(s.session_id); await e.next_chunk(s.session_id)
    result=await e.next_chunk(s.session_id)
    assert result["done"] is True and s.status=="DONE"

@pytest.mark.asyncio
async def test_failed_llm_does_not_mutate_session():
    class Broken:
        last_model="broken"
        async def generate(self, prompt, *, json_mode=False):
            if json_mode: return json.dumps({"segments":[{"title":"Intro","key_concepts":["x"],"goal":"x"},{"title":"Next","key_concepts":["y"],"goal":"y"}]})
            raise RuntimeError("model failed")
    e=TeacherEngine(Broken()); s=await e.start("AI")
    before=(s.status, s.segment_index, list(s.history))
    with pytest.raises(RuntimeError): await e.next_chunk(s.session_id)
    assert (s.status, s.segment_index, s.history)==before

@pytest.mark.asyncio
async def test_previous_segment_concepts_are_in_next_prompt():
    llm=ScriptedLLM(); e=TeacherEngine(llm); s=await e.start("AI")
    await e.next_chunk(s.session_id)
    await e.next_chunk(s.session_id)
    second_segment_prompt=llm.calls[-1][0]
    assert "definition" in second_segment_prompt
    assert "Do not re-explain" in second_segment_prompt

@pytest.mark.asyncio
async def test_primary_503_falls_back_to_second_model():
    from app.llm import GeminiLLM
    class FallbackLLM(GeminiLLM):
        def __init__(self):
            self.primary="primary-model"; self.fallback="fallback-model"; self.last_model="primary-model"; self.seen=[]
        async def _call(self, model, prompt, json_mode):
            self.seen.append(model)
            if model == self.primary:
                raise RuntimeError("503 service unavailable")
            self.last_model=model
            return "fallback answer"
    llm=FallbackLLM()
    answer=await llm.generate("hello")
    assert answer == "fallback answer"
    assert llm.seen == ["primary-model", "primary-model", "fallback-model"]
    assert llm.last_model == "fallback-model"


@pytest.mark.asyncio
async def test_ask_during_teaching_and_resume():
    e = TeacherEngine(ScriptedLLM())
    s = await e.start("AI")
    await e.next_chunk(s.session_id)
    assert s.status == "TEACHING"

    # Ask directly while TEACHING with spoken_chars (atomic interrupt + ask)
    res = await e.ask(s.session_id, "What is an example?", spoken_chars=48)
    assert res["status"] == "DOUBT"
    assert s.pending_remainder.startswith("Second sentence")

    resumed = await e.resume(s.session_id)
    assert resumed["status"] == "RESUMING"
    assert "Second sentence gives an example" in resumed["text"]


@pytest.mark.asyncio
async def test_ask_during_resuming_and_resume_again():
    e = TeacherEngine(ScriptedLLM())
    s = await e.start("AI")
    await e.next_chunk(s.session_id)
    await e.ask(s.session_id, "First doubt?", spoken_chars=48)
    resumed = await e.resume(s.session_id)
    assert s.status == "RESUMING"

    # Ask again while RESUMING
    res2 = await e.ask(s.session_id, "Wait, what about that?", spoken_chars=len(resumed["text"]) - 10)
    assert res2["status"] == "DOUBT"
    resumed2 = await e.resume(s.session_id)
    assert resumed2["status"] == "RESUMING"
    assert "Third sentence adds context." in resumed2["text"]


@pytest.mark.asyncio
async def test_ask_during_listening_and_two_followups():
    e = TeacherEngine(ScriptedLLM())
    s = await e.start("AI")
    await e.next_chunk(s.session_id)
    await e.interrupt(s.session_id, 48)
    assert s.status == "LISTENING"

    r1 = await e.ask(s.session_id, "Question 1?")
    assert r1["status"] == "DOUBT"
    r2 = await e.ask(s.session_id, "Question 2?")
    assert r2["status"] == "DOUBT"
    assert len(s.resolved_doubts) == 2

    resumed = await e.resume(s.session_id)
    assert "Second sentence gives an example" in resumed["text"]


@pytest.mark.asyncio
async def test_ask_while_next_is_generating_takes_priority():
    import asyncio

    class SlowNextLLM(ScriptedLLM):
        def __init__(self):
            super().__init__()
            self.next_started = asyncio.Event()
            self.allow_next_finish = asyncio.Event()

        async def generate(self, prompt, *, json_mode=False):
            if not json_mode and "Teach this segment: Process" in prompt:
                self.next_started.set()
                await self.allow_next_finish.wait()
            return await super().generate(prompt, json_mode=json_mode)

    llm = SlowNextLLM()
    e = TeacherEngine(llm)
    s = await e.start("AI")
    await e.next_chunk(s.session_id)  # segment 0 -> TEACHING

    # Start generating segment 1 (/next)
    next_task = asyncio.create_task(e.next_chunk(s.session_id))
    await llm.next_started.wait()

    # Student asks a question while /next is still generating
    ask_res = await e.ask(s.session_id, "Quick question during next!", spoken_chars=48)
    assert ask_res["status"] == "DOUBT"
    assert s.status == "DOUBT"

    # Now let the slow /next finish; it must be rejected and NOT overwrite the answer
    llm.allow_next_finish.set()
    with pytest.raises(InvalidTransitionError):
        await next_task

    assert s.status == "DOUBT"
    assert s.history[-1]["text"] == ask_res["answer"]
    assert s.segment_index == 1  # segment 1 was not committed


@pytest.mark.asyncio
async def test_ask_while_resume_or_concurrent_ask():
    e = TeacherEngine(ScriptedLLM())
    s = await e.start("AI")
    await e.next_chunk(s.session_id)
    await e.ask(s.session_id, "Q1?", spoken_chars=48)
    await e.resume(s.session_id)
    assert s.status == "RESUMING"
    # Immediate follow-up question during RESUMING
    r2 = await e.ask(s.session_id, "Q2?", spoken_chars=10)
    assert r2["status"] == "DOUBT"
    resumed = await e.resume(s.session_id)
    assert resumed["status"] == "RESUMING"


@pytest.mark.asyncio
async def test_failed_ask_leaves_previous_valid_state_intact():
    class FailOnDoubtLLM(ScriptedLLM):
        async def generate(self, prompt, *, json_mode=False):
            if "Student doubt" in prompt:
                raise RuntimeError("Gemini failed")
            return await super().generate(prompt, json_mode=json_mode)

    e = TeacherEngine(FailOnDoubtLLM())
    s = await e.start("AI")
    await e.next_chunk(s.session_id)
    prev_history = list(s.history)
    with pytest.raises(RuntimeError):
        await e.ask(s.session_id, "Will this break?", spoken_chars=48)

    assert s.status == "TEACHING"
    assert s.pending_remainder == ""
    assert s.history == prev_history
    assert s.resolved_doubts == []


@pytest.mark.asyncio
async def test_non_echo_pal_rejected_on_session_start(monkeypatch):
    from fastapi.testclient import TestClient
    from app import main as app_main

    async def fake_get_pal_info(*_args, **_kwargs):
        return {"pal_id": "pb465878d68c", "pipeline_mode": "full"}

    monkeypatch.setattr(app_main, "TAVUS_API_KEY", "test-key")
    monkeypatch.setattr(app_main, "TAVUS_PAL_ID", "pb465878d68c")
    monkeypatch.setattr(app_main, "get_pal_info", fake_get_pal_info)
    monkeypatch.setattr(app_main, "engine", TeacherEngine(ScriptedLLM()))

    client = TestClient(app_main.app)
    res = client.post("/session", json={"topic": "AI", "student_level": "Beginner"})
    assert res.status_code == 400
    assert "not 'echo' mode" in res.json()["detail"]
