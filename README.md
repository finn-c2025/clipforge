# ClipForge — Free Local Stream-to-Shorts Studio

A 100% free, local-first app that turns full livestreams (Twitch/YouTube VOD URLs or local OBS recordings) into `9:16` vertical Shorts & TikToks with stacked face cam + gameplay layout, word-by-word dynamic captions, and one-click publishing via free official APIs.

## Features
- **Zero Paid APIs:** Runs completely locally using `yt-dlp`, `FFmpeg` (Apple Silicon `h264_videotoolbox` accelerated), `faster-whisper`, `OpenCV`, `Pillow`, and built-in **Gemma** via Apple **MLX** (`mlx-lm`) — no external Ollama server needed.
- **Multi-Signal Highlight Detection:** Combines audio energy/laugh spikes, speech hype keywords & WPM, YouTube `Most Replayed` heatmaps, and live chat replay velocity, snapped to natural sentence pauses.
- **Interactive Face Cam & Gameplay Cropper:** Auto-detects webcam placement with OpenCV or lets you drag/resize crop boxes on a sample frame and save reusable Streamer Profiles.
- **Dynamic Word-by-Word Captions:** Renders crisp stroked RGBA caption overlays via Pillow + single-pass FFmpeg composition (plus `.srt` export).
- **Reusable Stream Sets & Bloat Cleanup:** Save any stream + cached transcript/heatmap to `~/Movies/ClipForgeSets` (outside iCloud Drive) to re-test across iterations with zero extra disk duplication, and clean orphaned/temp files with one click in the **Storage & Cleanup** tab or `./cleanup.sh`.
- **Free Official Publishing:** YouTube Data API v3 (`10,000` free units/day = 6 Shorts/day) and TikTok Content Posting API (Inbox Drafts & Direct Post).

## Quick Start
```bash
./start.sh
```
Then open **http://localhost:5173** in your browser.

To inspect or remove old bloat / temp WAVs from the terminal (without touching saved Stream Sets or OAuth tokens):
```bash
./cleanup.sh          # Dry-run disk report
./cleanup.sh --bloat  # Remove orphaned project folders + temp WAVs
```

> **macOS Note:** On first run, `start.sh` creates the Python 3.12 virtual environment at `~/.cache/clipforge-venv` and ClipForge stores all project videos, cache, and OAuth tokens in `~/Movies/ClipForgeData` (plus reusable Stream Sets in `~/Movies/ClipForgeSets`) outside `~/Documents` / iCloud Drive so macOS never evicts or throttles large video files.

See [API_SETUP.md](./API_SETUP.md) to connect your free YouTube & TikTok developer credentials.
