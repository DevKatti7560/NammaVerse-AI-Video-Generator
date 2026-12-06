# NammaVerse AI Video Generator

Local Windows desktop-web application that turns a text prompt into an animated MP4 video with AI story planning, multi-voice narration/dialogue, synchronized scenes, optional subtitles, and local FFmpeg assembly.

## Project Structure

```text
NammaVerse-AI-Video-Generator/
├── backend/
│   ├── requirements.txt
│   └── app/
│       ├── __init__.py
│       ├── config.py          # Environment config, dependency checks, cost estimation
│       ├── db.py              # SQLite persistence & single-job concurrency guard
│       ├── main.py            # FastAPI routes & async job lifecycle
│       ├── schemas.py         # Pydantic request/response models
│       └── providers/
│           ├── __init__.py
│           └── base.py        # Modular Story, Video, and TTS provider interfaces
├── frontend/
│   ├── index.html
│   ├── package.json
│   ├── vite.config.js
│   └── src/
│       ├── main.jsx
│       ├── App.jsx
│       └── styles/
│           └── app.css        # Plain CSS dark theme
├── generated_videos/          # Local final MP4 output folder
├── .env.example
└── .gitignore
```

## Prerequisites (Windows)

1. **Python 3.11+** (recommended 3.12 from python.org or `winget install Python.Python.3.12`)
2. **Node.js 20+** (already installed if `node -v` works)
3. **FFmpeg & FFprobe** (`winget install Gyan.FFmpeg`, then restart terminal so `ffmpeg` and `ffprobe` are on `PATH`)
4. **Gemini API Key** from Google AI Studio (`GEMINI_API_KEY`)

## Setup & Run on Windows

1. Configure environment variables:
   ```powershell
   copy .env.example .env
   # Edit .env and set GEMINI_API_KEY=...
   ```

2. Start the FastAPI backend:
   ```powershell
   cd backend
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1
   pip install -r requirements.txt
   uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
   ```

3. Start the React + Vite frontend (in a second PowerShell terminal):
   ```powershell
   cd frontend
   npm install
   npm run dev
   ```

4. Open `http://localhost:5173` in your browser.
