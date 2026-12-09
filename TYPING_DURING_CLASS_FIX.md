# Typing During Class – Fix

## What was wrong

The React chat textarea was disabled whenever the shared `busy` flag was true. That flag is used by lesson generation as well as other operations, so the input could become unavailable during class activity.

Also, `interruptAndAsk()` awaited the Tavus interrupt request before calling the Gemini `/ask` endpoint. If Tavus returned HTTP 400, the function jumped to `catch` and never submitted the student's question to Gemini.

## Changes

- The chat textarea is now disabled only when there is no active lesson session.
- A separate `questionSending` state prevents duplicate question submissions without blocking typing.
- Tavus interruption is now best-effort. If Tavus returns an error, the student question still reaches the Gemini lesson engine.
- The backend returns Tavus's response body in the warning, so the exact reason for a 400 can be diagnosed on the next run.
- The Tavus server-side app-message payloads follow Tavus's documented server API format: the conversation ID is in the URL path, and the message body contains `message_type`, `event_type`, and (for echo) `properties`.

## Apply

Replace your existing project with this updated project, or copy these files over your current project:

- `frontend/src/App.jsx`
- `backend/app/main.py`
- `backend/app/tavus.py`

Restart both FastAPI and Vite after replacing the files.

## Important diagnostic note

This change guarantees that a Tavus interrupt error will no longer prevent Gemini from receiving the student's question. It does not prove that Tavus's HTTP 400 itself is resolved. If Tavus still refuses to interrupt, the UI will now show the response body. Share that full warning so the exact Tavus-side validation error can be corrected. During a failed interrupt, the avatar may continue its current utterance while Gemini prepares the answer.
