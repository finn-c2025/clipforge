import os
import shutil
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[2]
DATA_DIR = Path(
    os.environ.get("CLIPFORGE_DATA_DIR", str(Path.home() / "Movies" / "ClipForgeData"))
)
PROJECTS_DIR = DATA_DIR / "projects"
PROFILES_DIR = DATA_DIR / "profiles"
TOKENS_DIR = DATA_DIR / "tokens"
STREAM_SETS_DIR = Path(
    os.environ.get("CLIPFORGE_SETS_DIR", str(Path.home() / "Movies" / "ClipForgeSets"))
)

for _d in (DATA_DIR, PROJECTS_DIR, PROFILES_DIR, TOKENS_DIR, STREAM_SETS_DIR):
    _d.mkdir(parents=True, exist_ok=True)

FFMPEG_BIN = os.environ.get("FFMPEG_BIN") or shutil.which("ffmpeg") or "/opt/homebrew/bin/ffmpeg"
FFPROBE_BIN = os.environ.get("FFPROBE_BIN") or shutil.which("ffprobe") or "/opt/homebrew/bin/ffprobe"

DEFAULT_LLM_MODEL = os.environ.get("CLIPFORGE_LLM_MODEL", "mlx-community/gemma-3-1b-it-4bit")
AVAILABLE_LLM_MODELS = [
    "mlx-community/gemma-3-1b-it-4bit",
    "mlx-community/gemma-2-2b-it-4bit",
    "mlx-community/gemma-3-4b-it-4bit",
]

YOUTUBE_REDIRECT_URI = os.environ.get(
    "YOUTUBE_REDIRECT_URI",
    "http://localhost:8000/api/auth/youtube/callback",
)
TIKTOK_REDIRECT_URI = os.environ.get(
    "TIKTOK_REDIRECT_URI",
    "http://localhost:8000/api/auth/tiktok/callback",
)
FRONTEND_URL = os.environ.get("FRONTEND_URL", "http://localhost:5173")

FONT_CANDIDATES: dict[str, list[str]] = {
    "Arial Rounded Bold": [
        "/System/Library/Fonts/Supplemental/Arial Rounded Bold.ttf",
        "/Library/Fonts/Arial Rounded Bold.ttf",
    ],
    "Arial Black": [
        "/System/Library/Fonts/Supplemental/Arial Black.ttf",
        "/Library/Fonts/Arial Black.ttf",
    ],
    "Impact": [
        "/System/Library/Fonts/Supplemental/Impact.ttf",
        "/Library/Fonts/Impact.ttf",
    ],
    "Arial Bold": [
        "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
        "/Library/Fonts/Arial Bold.ttf",
    ],
    "DIN Condensed Bold": [
        "/System/Library/Fonts/Supplemental/DIN Condensed Bold.ttf",
    ],
}


def resolve_font_path(font_name: str) -> str | None:
    """Return the first existing font file path for the requested font name."""
    for path in FONT_CANDIDATES.get(font_name, []):
        if Path(path).is_file():
            return path
    for candidates in FONT_CANDIDATES.values():
        for path in candidates:
            if Path(path).is_file():
                return path
    return None


def list_available_fonts() -> list[str]:
    """Return font names that exist on this system."""
    available: list[str] = []
    for name, candidates in FONT_CANDIDATES.items():
        if any(Path(p).is_file() for p in candidates):
            available.append(name)
    return available
