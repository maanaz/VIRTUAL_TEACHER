# Shalin: Tavus Full Pipeline + one Gemini brain

## What changed
- The app creates one Tavus Full Pipeline conversation.
- Student microphone audio goes through Tavus native perception and turn-taking.
- Typed questions are sent into the same Daily conversation using `conversation.interrupt` followed by `conversation.respond`.
- The browser no longer calls a separate `/ask` Gemini route or sends separate Echo speech.
- Tavus calls this FastAPI OpenAI-compatible endpoint; the endpoint calls Gemini.

## 1. Backend environment
Copy `backend/.env.example` to `backend/.env` and set `GEMINI_API_KEY`, `TAVUS_API_KEY`, and `TAVUS_LLM_SHARED_SECRET` (use a long random value).
Set `TAVUS_PAL_ID=pb465878d68c` (the original Full-mode Shalin PAL, not Echo PAL `pf7348021a15`) and `TAVUS_FACE_ID=r8fbdfb197a8`.

## 2. Deploy the adapter on a public HTTPS URL
Tavus cloud cannot call `localhost`. Deploy this FastAPI backend to a public HTTPS host. The endpoint is:
`https://YOUR_PUBLIC_HOST/tavus/v1/chat/completions`

Configure the original Full PAL's custom LLM layer (`layers.llm`) with base URL `https://YOUR_PUBLIC_HOST/tavus/v1`, model `gemini-3.8-flash`, and the same shared secret as its API key. Keep the Gemini API key only in this backend; do not paste it into Tavus.

The adapter emits OpenAI-compatible SSE chunks. It currently generates the Gemini answer before emitting chunks, so the response follows the streaming protocol but first-token latency is not true token-by-token Gemini streaming.

## 3. Verify
Start the backend and open `/health`. It should report `tavus_full_ready: true` and `tavus_pal_pipeline_mode: full`. If it reports `echo`, `.env` still points to the Echo PAL.

## 4. Run the frontend
Run `npm install` in `frontend`, then `npm run dev`. Start a class, allow camera and microphone, and test spoken and typed questions.

## Important limitation
This removes the separate lesson engine from the live answer path. Spoken and typed turns share the same Tavus conversation history. Explicit structured lesson progress/covered-concept tracking from the old local `TeacherEngine` is not yet synchronized into Tavus's conversation state; continuity currently relies on the conversation history and teacher prompt.
