# Digital You — Phase 6: Video Learning System

**Mobile-first — read this first.** Digital You is a **mobile application**,
not a PC application. The Flutter mobile app is the main product — it is
where loly uploads videos and asks about them. The FastAPI backend only
runs on loly's PC / home server so the phone can reach it over the LAN.
There is **no Windows desktop app, no desktop GUI, no installer, no exe,
and no tkinter/console PC app** for Digital You, and none will be built in
any future phase. All user-facing work stays in the Flutter mobile app.

## What Phase 6 built

- **Video intake** — `POST /api/videos/upload` (multipart, optional title).
  Accepted formats: `.mp4` / `.mov` / `.mkv` / `.webm`. Size limit
  `VIDEO_MAX_UPLOAD_MB` (default 100, in `backend/.env.example`). Files
  are stored under `storage/videos/` (git-ignored — never committed).
  Validation: 400 for unsupported extension / no extension / empty file /
  oversize file; 422 when no file is sent at all.
- **Pipeline** (`backend/services/video.py`) — for each accepted upload,
  synchronously but bounded:
  1. `ffprobe` reads the file (duration, format). Unreadable file →
     status `failed` with the reason.
  2. `ffmpeg` extracts 16 kHz mono WAV audio.
  3. Local Whisper (Phase 3 `services/voice.py`, faster-whisper)
     transcribes the audio. No speech / no Whisper → `failed` with the
     honest reason, never a fake transcript.
  4. Summary: Ollama (`/api/generate`) when reachable, otherwise an
     **extractive** summary (best sentences by content-word frequency,
     key points, top topics) — always labelled with its method, never
     presented as a model summary.
  5. The summary + key points are indexed in Phase 5 memory, category
     `educational`, source `video: <title>`, so chat and memory search
     can find them too.
- **API** — `GET /api/videos` (list, status, no full transcript),
  `GET /api/videos/{id}` (full record: transcript + summary + key points
  + notes + source), `DELETE /api/videos/{id}` (deletes the file, the row,
  and the memory that video indexed), `POST /api/videos/{id}/ask`
  (`{"question": "..."}` — Ollama answer from the transcript when
  reachable, otherwise extractive quotes chosen by greedy maximum
  coverage, so a question naming two topics gets sentences about both;
  "not found in this video" when nothing matches; 404 for an unknown
  id; asking a not-yet-ready video returns source `unavailable` with
  the reason). `GET /api/status` now also reports `video_count`,
  `video_ffmpeg_available`, `video_stt_available`.
- **Brain wiring** — `find_video` questions now search the learned videos
  (`services/video.py::search_videos`) instead of the old Phase 2 stub
  message. Chat "find the video about digital marketing" quotes the
  learned video; with no matching video it honestly says nothing was
  found and to upload one first. (One Phase 2 test asserted the old stub
  text — updated to the new behaviour.)
- **Mobile** — Videos screen is now real: upload from the gallery
  (`image_picker`, new dependency), title dialog, list with status chips
  (done green / failed red / processing amber), duration + size, delete,
  detail page with summary / key points / topics / full transcript and
  an ask-about-this-video box. `ApiService` gained `VideoItem` +
  `listVideos()` / `getVideo()` / `uploadVideo()` / `deleteVideo()` /
  `askVideo()`. `pubspec.yaml` is now `0.6.0+1`.
- **Config** — `VIDEO_UPLOAD_DIR=videos`, `VIDEO_MAX_UPLOAD_MB=100`.
  No new backend dependencies (`python-multipart` was already there).
- **Version** — app `0.6.0`, phase `"6"`. Older tests that hardcoded phase
  `"5"` / version `0.5.0` were updated to `"6"` / `0.6.0`.

## Authorised content only — read this

Only process videos **you own or are authorised to use** — your own
recordings, your own lessons, videos you made. This app **never
downloads videos from the internet**: there is no YouTube / online-video
downloader, no link pasting, and no transcript extraction from platforms
that restrict it. Uploads come only from your phone's own gallery/files.

## Setup on loly's PC (for real video learning)

```powershell
# 1. ffmpeg — download from https://www.gyan.dev/ffmpeg/builds/ (full build),
#    extract, and add its bin folder to PATH. Verify:
ffmpeg -version
ffprobe -version
# 2. Whisper (STT) — in the backend venv:
pip install -r backend\requirements-voice.txt
#    (faster-whisper downloads its "tiny" model on first use — internet
#    needed once, then it works offline.)
# 3. Ollama (optional, for model summaries) — https://ollama.com/download
ollama pull llama3.1:8b
# 4. Start the backend as usual, then the mobile app (see README.md).
```

Without ffmpeg the upload still works but processing fails with a clear
"ffmpeg is not installed" reason. Without faster-whisper it fails with
"faster-whisper is not installed". Without Ollama the summary is
extractive (labelled as such) and video Q&A quotes transcript sentences.

## What was tested (this VM, 2026-12-10)

- `python3 -m py_compile` all backend + test files: **PASS**
- `pytest tests -v`: **151 passed, 0 failed** (Phase 1–5: 127, Phase 6:
  24 new — upload validation: no file 422, unsupported extension 400,
  no extension 400, empty file 400, oversize 400 via patched setting;
  fake MP4/MOV uploads return 201 + status `failed` with an honest
  reason, no crash; a real 1-second MP4 generated with ffmpeg gets past
  ffprobe + audio extraction then fails honestly on faster-whisper
  (not installed here); metadata-only ingest creates a `done` record
  with summary/key points/notes and an `educational` memory
  (source `video: <title>`, searchable via `/api/memory?q=...` and the
  educational category); list view omits full transcripts; ask finds
  SEO + email marketing sentences, answers "three strategies", says
  "could not find" for a nonsense question, `unavailable` for a failed
  video, 404 for an unknown video, 422 for an empty question; delete
  removes the record, its file and its memory (second delete 404);
  chat `find_video` quotes the learned video and honestly reports none
  learned; extractive summary pure-function tests; status phase `"6"` /
  version `0.6.0` with video flags).
  - Failures found and fixed during testing: (1) my first extractive
    answer ranking returned the two highest-scoring sentences, so a
    question about "SEO and email marketing" missed the SEO sentence —
    replaced with greedy maximum-coverage sentence selection (now
    covers both topics). (2) The extractive notes test expected the
    unstemmed word "marketing" — notes are stemmed tokens ("market"),
    test corrected. (3) One Phase 2 test asserted the old "Video
    learning abhi nahi bana — Phase 6" stub reply — updated to the new
    honest "nothing found, upload one first" reply.
- Live `uvicorn` + curl (port 8126, fresh DB): **all PASS** — `/health`
  0.6.0, `/api/videos` empty, `/api/status` phase 6 with
  `video_ffmpeg_available: true`, `video_stt_available: false`;
  fake MP4 upload → 201, status `failed`, error "could not read this
  video file (ffprobe could not parse it…)"; ask on the failed video →
  source `unavailable`, "not ready"; unknown video ask 404;
  unsupported extension 400; delete → list empty again. A video record
  added via the service path (transcript supplied directly) was
  `done`, askable (extractive reply quoting the SEO + content + email
  sentences), findable by chat `find_video`, and searchable in memory.
  The server was then **stopped and restarted** on a new port — the
  video was still `done` and still askable (restart persistence
  proven). Both servers were killed afterwards; ports 8126/8127
  confirmed down, no uvicorn process left.
- NOT tested here: real Whisper transcription of a real video (no
  faster-whisper on this VM — the honest-failure path was tested
  instead), a live Ollama video summary / Ollama video answer (no
  Ollama on this VM — mocked-Ollama + extractive paths only), the
  Flutter build (no Flutter on this VM), and a real phone upload over
  LAN — all need loly's PC + phone. ffmpeg **was** available here, so
  ffprobe + audio extraction of a real MP4 were genuinely exercised.

## Honest limits of this phase

- Processing is **synchronous-but-bounded**: uploading a long video
  blocks that request until transcription finishes (ffmpeg timeouts
  apply). Background jobs (Celery) are a later phase — for now, keep
  uploads short on a slow PC, or wait for the upload to finish.
- No vision understanding yet: the summary comes from the spoken
  transcript only. A vision-language model that reads frames is a
  later upgrade; `ffprobe` only reports duration/format, frames are
  not analysed.
- Extractive summaries quote the transcript's own sentences — they are
  accurate but plain. A model summary (Ollama) is better when Ollama
  is running with a pulled model.
- Videos are stored as files under `storage/videos/`; deleting a video
  deletes its file and its indexed memory. There is no undo and no
  cloud backup — back up `storage/` yourself if a video matters.
