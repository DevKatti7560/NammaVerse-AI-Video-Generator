# 🎬 NammaVerse AI Video Generator

**Turn your imagination into animated videos — locally, with free tools.**

NammaVerse AI Video Generator is a local Windows-based web application that transforms text prompts into animated MP4 videos. It combines story planning, multi-character voice narration, animated scenes, subtitles, optional background music, and local FFmpeg video assembly.

Built with **React, FastAPI, Python, Edge-TTS, and FFmpeg**, the application provides a FREE MODE workflow without requiring paid AI APIs.

---

## 📸 Application Screenshots

### 1. Video Generation Completed

![NammaVerse Video Generation Completed](Screenshots/01-Video-Generation-Completed.png)

### 2. NammaVerse Home Interface

![NammaVerse Home Interface](Screenshots/02-NammaVerse-Home-Interface.png)

---

## ✨ Features

- 📝 **Text-to-Story Generation** – Create stories and scenes from text prompts.
- 🎭 **Multi-Character Dialogue** – Generate dialogue with different character voices.
- 🗣️ **Multilingual Voice Generation** – Supports available Edge-TTS voices across supported languages.
- 🎞️ **Animated Scene Generation** – Generate locally animated scenes using Python and FFmpeg.
- 🎵 **Background Music** – Upload custom background music.
- 💬 **Subtitle Generation** – Generate synchronized SRT subtitles.
- 🎥 **MP4 Video Export** – Combine scenes, narration, subtitles, and audio into an MP4 video.
- 🖥️ **Local Processing** – Run the application on your Windows machine.
- 💰 **FREE MODE** – No paid API keys required for the local video-generation workflow.

---

## 🛠️ Tech Stack

| Component | Technology |
|---|---|
| Frontend | React.js, Vite |
| Styling | CSS |
| Backend | Python, FastAPI |
| API Communication | REST API |
| Voice Generation | Microsoft Edge-TTS |
| Video Processing | FFmpeg, FFprobe |
| Story Planning | Local templates / optional Gemini integration |
| Database | SQLite |
| Data Validation | Pydantic |
| Testing | Python unittest |

---

## 🏗️ Project Architecture

```text
NammaVerse-AI-Video-Generator/
│
├── backend/
│   ├── app/
│   │   ├── providers/
│   │   │   ├── base.py
│   │   │   ├── registry.py
│   │   │   ├── story_gemini.py
│   │   │   ├── tts_edge.py
│   │   │   ├── video_local_animated.py
│   │   │   └── video_mock.py
│   │   │
│   │   ├── services/
│   │   │   ├── audio_processor.py
│   │   │   ├── music_service.py
│   │   │   ├── scene_audio_service.py
│   │   │   ├── subtitle_service.py
│   │   │   ├── video_assembler.py
│   │   │   └── video_mock_service.py
│   │   │
│   │   ├── config.py
│   │   ├── db.py
│   │   ├── main.py
│   │   └── schemas.py
│   │
│   ├── tests/
│   └── requirements.txt
│
├── frontend/
│   ├── src/
│   │   ├── styles/
│   │   │   └── app.css
│   │   ├── App.jsx
│   │   └── main.jsx
│   ├── index.html
│   ├── package.json
│   └── vite.config.js
│
├── Screenshots/
│   ├── 01-Video-Generation-Completed.png
│   └── 02-NammaVerse-Home-Interface.png
│
├── generated_videos/
├── .env.example
├── .gitignore
└── README.md
```

---

## ⚙️ Prerequisites

Install the following software before running the application:

1. **Python 3.11 or later**
2. **Node.js 20 or later**
3. **FFmpeg and FFprobe**
4. **Git**
5. **A modern web browser**

### Install FFmpeg

On Windows, you can install FFmpeg using:

```powershell
winget install Gyan.FFmpeg
```

Restart PowerShell after installation and verify:

```powershell
ffmpeg -version
ffprobe -version
```

---

## 🚀 Installation and Setup

### Step 1: Clone the Repository

```powershell
git clone https://github.com/DevKatti7560/NammaVerse-AI-Video-Generator.git
```

Navigate into the project:

```powershell
cd NammaVerse-AI-Video-Generator
```

### Step 2: Set Up the Backend

Navigate to the backend folder:

```powershell
cd backend
```

Create a Python virtual environment:

```powershell
python -m venv .venv
```

Activate the environment:

```powershell
.\.venv\Scripts\Activate.ps1
```

Install the dependencies:

```powershell
pip install -r requirements.txt
```

### Step 3: Start the Backend Server

Run:

```powershell
python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

Backend server:

```text
http://127.0.0.1:8000
```

FastAPI documentation:

```text
http://127.0.0.1:8000/docs
```

### Step 4: Start the Frontend

Open a **second PowerShell terminal**.

Navigate to the frontend directory:

```powershell
cd NammaVerse-AI-Video-Generator/frontend
```

Install frontend dependencies:

```powershell
npm install
```

Start the development server:

```powershell
npm run dev
```

### Step 5: Open the Application

Open your browser and visit:

```text
http://localhost:5173
```

Keep both backend and frontend terminals running while using the application.

---

## 🎥 How to Generate a Video

1. Open the NammaVerse application.
2. Enter your story prompt.
3. Select the animation style.
4. Choose the desired video duration.
5. Select the language.
6. Choose the voice configuration.
7. Select the aspect ratio (16:9 or 9:16).
8. Enable or disable subtitles.
9. Optionally upload background music.
10. Click **Plan Story & Dialogue** to prepare the story.
11. Click **Generate Video** to create the final video.
12. Preview and download the generated MP4.

Generated videos are saved locally in the `generated_videos/` directory.

---

## 💰 FREE MODE

NammaVerse includes a local FREE MODE workflow.

| Feature | Availability |
|---|---|
| Local story templates | Free |
| Edge-TTS voice generation | Free |
| Local animated scenes | Free |
| Subtitle generation | Free |
| FFmpeg video assembly | Free |
| Custom background music | Local upload |
| Paid Gemini integration | Optional |

**No paid API key is required for the FREE MODE workflow.**

Note: Edge-TTS requires an internet connection for voice generation. Local video assembly uses FFmpeg.

---

## 🧪 Testing

The backend includes unit and integration test modules.

Run the available tests from the backend directory:

```powershell
python -m unittest discover -s tests -v
```

---

## 🔮 Future Enhancements

- More diverse animated scenes and backgrounds.
- Improved character animation and movement.
- Better subtitle formatting and synchronization.
- Advanced scene transitions and visual effects.
- Additional multilingual voice options.
- Optional AI-generated images and cinematic video integration.
- Improved story consistency and dialogue generation.
- Enhanced video editing and customization controls.

---

## 👨‍💻 Developer

**Devaraja Katti**

- GitHub: [@DevKatti7560](https://github.com/DevKatti7560)
- LinkedIn: [Devaraja Katti](https://www.linkedin.com/in/devaraja-katti-58136a2a1/)

---

## ⭐ Support

If you find this project interesting, consider giving the repository a **Star ⭐** on GitHub!

**NammaVerse AI Video Generator — Imagine. Create. Animate.** 🎬
