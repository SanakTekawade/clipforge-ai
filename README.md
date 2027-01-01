# ClipForge AI

Turn long YouTube videos or uploaded video files into viral, speaker-tracked, subtitled short-form clips for **YouTube Shorts**, **Instagram Reels**, and **Facebook Reels**.

Built with **React + TypeScript + Tailwind CSS** on the frontend and **FastAPI + FFmpeg + yt-dlp + Faster-Whisper + OpenCV + Google Gemini API + SQLite** on the backend.

## Key Features
- **Direct YouTube URL Streaming (No Full-Video Downloads)**: Reads metadata and captions directly from authorized YouTube URLs, analyses via Gemini, streams **only** each selected short clip segment, and automatically deletes temporary buffers. Only final generated clips are saved.
- **Direct Video Upload Fallback**: Drag-and-drop MP4, MOV, MKV, WebM, or AVI files directly.
- **7-Factor Multimodal Viral Detection**: Scores every candidate moment from 0–100 across *opening hook*, *gameplay action*, *streamer reaction*, *audio engagement*, *story completeness*, *entertainment value*, and *retention potential*.
- **Interactive AI Best Moment Timeline**: Colour-coded full-duration highlight bar (**Green** High, **Yellow** Medium, **Red** Low, **Grey** Unanalysed) with action/reaction/audio intensity bars, manual timestamp trimming, Top 5/10/20 view, sorting, and batch generation using cached analysis.
- **Optional Gaming Facecam Mode (OFF by default)**:
  - Detects persistent corner/edge streamer facecams (or manual corner/custom override) without confusing in-game characters for the real streamer.
  - Smooth motion-energy gameplay tracking (masking out the facecam box).
  - Clean `9:16` vertical split-screen (default **Top 30% facecam / Bottom 70% gameplay**, adjustable `25%–45%` & Top/Bottom).
  - Auto fallback to normal vertical framing if no facecam is detected.
- **Animated Captions & Subtitle ON/OFF Toggle**:
  - Modern **Enable Subtitles: ON/OFF** switch (preserves transcription for AI analysis even when OFF).
  - Word-by-word ASS captions with keyword highlighting supporting **English, Hindi, and Hinglish**.
  - **Auto** safe-zone placement in Gaming Facecam Mode (lower gameplay area, away from facecam & social UI buttons), plus Bottom / Lower Middle / Top / Custom position, font size, colours, BG opacity, outline, shadow, words/line, and live preview.
- **Clip Editor & Export**: Trim start/end, adjust aspect ratio (`9:16`, `16:9`, `1:1`, `original`), quality (`720p`, `1080p`, `4K`), crop pan/zoom, silence removal, edit AI social captions (YouTube Shorts, Instagram Reels, Facebook Reels), re-render, download individually or **Download All as ZIP**.
- **SQLite History & Analysis Caching**: Reopen previous projects and batch-generate clips without wasting Gemini API quota.
- **Hardware Aware**: Auto-detects NVIDIA NVENC (`h264_nvenc`) and CUDA (requires `cublas64_12.dll`), with clean CPU fallback (`libx264` / `int8`).

## Requirements
- Windows 10/11 (optimized for Lenovo LOQ / Core i5-13450HX / RTX 4050 6GB / 16GB RAM)
- Python 3.12 (recommended for ML/video wheels)
- Node.js LTS
- FFmpeg Full Build (`Gyan.FFmpeg`) with `libass`
- A Google Gemini API key from https://aistudio.google.com/apikey

## Quick Start (Windows)
1. **First-time setup**: Double-click `setup.bat` (creates `.venv`, installs Python & npm packages, builds the React frontend, creates `.env` from `.env.example`).
2. **Add your Gemini API key**:
   - Either open **Settings** inside the web app, paste your `GEMINI_API_KEY`, click **Verify Key & Model**, and click **Save Settings**.
   - Or edit `.env` directly:
     ```env
     GEMINI_API_KEY=your_api_key_here
     GEMINI_MODEL=gemini-3.5-flash-lite
     ```
3. **Launch**: Double-click **`start.bat`** and open **http://127.0.0.1:8000**.

## Notes & Troubleshooting
- **Security**: `.env` is excluded via `.gitignore` — never commit your Gemini API key.
- **YouTube access errors / 403**: Update `yt-dlp` (`.venv\Scripts\python -m pip install -U "yt-dlp[default]"`) or upload the video file directly.
- **NVENC encoding**: Requires an NVIDIA driver compatible with your installed FFmpeg build (driver 610+ for FFmpeg 9.1). Otherwise ClipForge automatically encodes using `libx264`.
- **Use only footage you have permission to download and repurpose.**
