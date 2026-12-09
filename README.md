# Classroom AI — Virtual Human Teacher MVP

A small interview-demo project: Gemini (or a deterministic mock) creates a lesson outline and teaches in short chunks. Students can interrupt with text or browser speech recognition, ask follow-up doubts, and resume from the beginning of the interrupted sentence. When configured, one Tavus Echo avatar speaks the same Gemini-generated lesson and answers.

## Architecture

```text
React classroom -> FastAPI -> TeacherEngine -> Gemini / MockLLM
       |               |                    |
       |               |                    +-- one lesson plan, history, interruption/resume state
       |               +-- Tavus Echo API -> same Gemini text is spoken by the avatar
       +-- Web Speech API for student microphone; browser TTS fallback
```

**Unified teacher design:** Gemini is the only educational brain. Tavus is configured as an Echo-mode PAL and speaks the exact text returned by the Gemini lesson engine. Typed questions and browser speech recognition both go through the same FastAPI session and history. Tavus Echo mode disables its transport microphone; the browser handles student speech-to-text, preventing a second independent PAL from answering.

## Run locally

### Backend (Python 3.11+)

```bash
cd backend
python -m venv .venv
# Windows PowerShell: .venv\\Scripts\\Activate.ps1
# macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env   # Windows: Copy-Item .env.example .env
# Add GEMINI_API_KEY to .env. Without it, the app runs with MockLLM.
uvicorn app.main:app --reload --port 8000
```

### Frontend (Node 18+)

```bash
cd frontend
npm install
npm run dev
```

Open http://localhost:5173. API docs: http://localhost:8000/docs.

## Tavus Echo setup (required for the human avatar)

1. Create an Echo-mode PAL. Tavus documents the create-PAL request as `POST https://tavusapi.com/v2/pals` with `{"pal_name":"Computer Science Teacher Echo","pipeline_mode":"echo","default_face_id":"YOUR_FACE_ID"}`. Use a valid face ID from your Tavus Faces library.
2. Put the resulting `pal_id` in `TAVUS_PAL_ID` and the selected face in `TAVUS_FACE_ID` in `backend/.env`.
3. Set `TAVUS_API_KEY` in `backend/.env`, then restart FastAPI.
4. Click Start class. FastAPI creates one Tavus conversation for the Gemini session. Gemini-generated lesson and doubt text is sent to Tavus with `conversation.echo`; interruptions use `conversation.interrupt`.
5. End class to close the Tavus conversation and release its session slot.

The backend keeps the Tavus API key private. Do not put it in a `VITE_` variable. Existing `TAVUS_PERSONA_ID` / `TAVUS_REPLICA_ID` environment names are accepted as migration aliases, but use the new PAL/Face names.

## Tests and CLI

```bash
cd backend
python -m pytest -q
python -m app.cli
```

Without a Gemini key, the CLI and API use MockLLM. With a key, `GEMINI_MODEL` defaults to `gemini-3.8-flash` and fallback defaults to `gemini-3.5-flash-lite`; both are environment-configurable. Confirm current availability for your AI Studio project on https://ai.google.dev/gemini-api/docs/models.

## Current limitations

- Session state is in memory and is lost when the backend restarts.
- Browser speech synthesis boundary events vary by browser; interruption snaps back to a sentence start using the latest character index received.
- Web Speech API speech recognition is best supported in Chrome-based browsers and may require microphone permission/HTTPS (localhost is allowed).
- Tavus Echo mode speaks exact Gemini-generated text; progress during avatar speech is estimated from text length because the current iframe integration does not expose word-boundary callbacks to React.
- Student microphone input uses browser Web Speech API; it is transcribed in the browser and passed into the same Gemini session. Echo-mode Tavus does not independently listen to the student's microphone.
- The initial MVP does not persist transcripts or sessions to a database.
