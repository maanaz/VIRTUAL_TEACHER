# Tavus Echo PAL setup for Classroom AI

This project needs a PAL with `pipeline_mode` set to `echo`. A normal full-pipeline PAL can independently listen and answer, which would create the two-teacher problem this integration is designed to avoid.

## Create the Echo PAL

Use Tavus API (PowerShell):

```powershell
$headers = @{
  "x-api-key" = "YOUR_TAVUS_API_KEY"
  "Content-Type" = "application/json"
}

$body = @{
  pal_name = "Computer Science Teacher Echo"
  pipeline_mode = "echo"
  default_face_id = "YOUR_FACE_ID"
  greeting = ""
  dynamic_greeting = $false
  languages = @("en-us")
} | ConvertTo-Json

Invoke-RestMethod -Method Post -Uri "https://tavusapi.com/v2/pals" -Headers $headers -Body $body
```

Copy the returned `pal_id`. Use a face ID that already exists in your Tavus Faces library. Do not paste your API key into React or share it in chat.

## backend/.env

```env
TAVUS_API_KEY=your_key
TAVUS_PAL_ID=your_echo_pal_id
TAVUS_FACE_ID=your_face_id
```

Restart FastAPI after editing `.env`.

## How it works

- `/session` creates the Gemini lesson session and one Tavus conversation.
- `/next`, `/ask`, and `/resume` continue to use the same TeacherEngine session.
- React sends each generated teacher response to `/tavus/speak`.
- FastAPI sends `conversation.echo` to the active Tavus conversation, making the avatar speak the exact Gemini text.
- On interruption, FastAPI sends `conversation.interrupt`, then the existing lesson engine saves the pending remainder and handles the student's question.
- `/tavus/end` closes the room when End Class is clicked.

If Tavus is not configured or its conversation cannot be created, the lesson still works using browser speech synthesis.
