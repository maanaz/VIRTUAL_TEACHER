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
