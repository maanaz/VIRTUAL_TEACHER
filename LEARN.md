# Interview learning notes

## 8 likely interview questions

**1. Why use an LLM?**  
The LLM converts a topic and learner context into a structured outline, short spoken explanations, and contextual answers to student doubts.

**2. Why generate a lesson outline first?**  
Planning once gives the application a stable sequence of segments. The teacher can answer interruptions without losing track of what comes next.

**3. How does interruption work?**  
The browser reports the latest speech boundary character position. The backend finds the beginning of the sentence containing that position and stores the remaining text. After the doubt is answered, the teacher replays that remainder instead of asking the LLM to regenerate it.

**4. How does the teacher avoid repeating itself?**  
The prompt includes covered concepts, resolved doubts, and recent conversation turns, with an explicit instruction not to re-explain them.

**5. Why use a state machine?**  
It makes valid actions explicit. For example, a doubt cannot be asked before a lesson is active, and resume is only allowed after a doubt response.

**6. Why use an LLM interface and MockLLM?**  
The engine depends on a small provider contract rather than Gemini-specific code. MockLLM makes tests deterministic and lets development continue without API access.

**7. How are API keys protected?**  
Gemini and Tavus keys are read from backend environment variables. React calls FastAPI and never receives provider secrets.

**8. How do Gemini and Tavus work together without creating two teachers?**  
Gemini is the single educational brain. FastAPI sends the exact text returned by the lesson engine to a Tavus Echo-mode PAL using `conversation.echo`. Student text and browser speech-to-text both enter the same `TeacherEngine` session. Echo mode disables Tavus's independent microphone/STT/LLM path, so it only speaks the text supplied by our application.


## Unified voice/chat architecture

- `/session` creates one lesson session and one Tavus Echo conversation.
- `/next`, `/ask`, and `/resume` all operate on the same `session_id`.
- The frontend adds the Gemini response to the transcript and asks FastAPI to send that exact response to Tavus.
- `/tavus/interrupt` stops avatar speech before the lesson engine stores its sentence-level remainder.
- `/tavus/end` closes the room when the class ends.
- If Tavus is unavailable, browser speech synthesis remains the fallback.
