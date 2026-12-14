import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent.parent
if os.getenv("MUSEFLOW_SKIP_DOTENV", "").strip().lower() not in ("1", "true", "yes"):
    try:
        from dotenv import load_dotenv

        _repo_root = BASE_DIR.parent
        if (_repo_root / ".env").exists():
            load_dotenv(_repo_root / ".env")
        else:
            load_dotenv()
    except ImportError:
        pass


def _parse_float_env(name: str, default: float, min_value: float = 1.0) -> float:
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    try:
        val = float(raw.strip())
        return val if val >= min_value else default
    except ValueError:
        return default


def _parse_cors_origins() -> list[str]:
    default_origins = [
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:8765",
        "http://127.0.0.1:8765",
    ]
    raw = os.getenv("MUSEFLOW_CORS_ORIGINS", "").strip()
    if not raw:
        return default_origins
    origins = [origin.strip() for origin in raw.split(",") if origin.strip()]
    return origins or default_origins


_env_data_dir = os.getenv("MUSEFLOW_DATA_DIR")
DATA_DIR = Path(_env_data_dir).resolve() if _env_data_dir else BASE_DIR / "data"
DB_DIR = DATA_DIR / "db"
THUMBNAILS_DIR = DATA_DIR / "thumbnails"
COVER_CACHE_DIR = DATA_DIR / "cache" / "covers"


def ensure_data_dirs() -> None:
    """Create runtime data directories lazily rather than at module import time."""
    DB_DIR.mkdir(parents=True, exist_ok=True)
    THUMBNAILS_DIR.mkdir(parents=True, exist_ok=True)


DATABASE_URL = f"sqlite:///{DB_DIR / 'museflow.db'}"

# Host, Port & CORS
SERVER_HOST = os.getenv("MUSEFLOW_HOST", "127.0.0.1")
SERVER_PORT = int(os.getenv("MUSEFLOW_PORT", "8765"))
CORS_ORIGINS = _parse_cors_origins()

# Max telemetry dwell time cap in seconds (prevents overnight window inflation)
MAX_DWELL_SECONDS = _parse_float_env("MAX_DWELL_SECONDS", 180.0, min_value=1.0)

# Supported media extensions
SUPPORTED_IMAGE_EXTS = {
    ".jpg", ".jpeg", ".png", ".webp", ".gif", ".bmp",
    ".avif", ".heic", ".raw", ".cr2", ".nef", ".arw",
}
SUPPORTED_VIDEO_EXTS = {".mp4", ".mov", ".mkv", ".webm", ".avi", ".flv", ".m4v"}
SUPPORTED_AUDIO_EXTS = {".mp3", ".wav", ".flac", ".aac", ".m4a", ".ogg", ".ape"}
# Subtitles and companion lyric/cue files
SUPPORTED_SUBTITLE_EXTS = {".srt", ".vtt", ".ass", ".sub", ".lrc", ".slc", ".cue"}

ALL_MEDIA_EXTS = SUPPORTED_IMAGE_EXTS | SUPPORTED_VIDEO_EXTS | SUPPORTED_AUDIO_EXTS | SUPPORTED_SUBTITLE_EXTS

# AI LLM Settings
LLM_BASE_URL = os.getenv("LLM_BASE_URL", "https://api.openai.com/v1")
LLM_API_KEY = os.getenv("LLM_API_KEY", "")
LLM_MODEL = os.getenv("LLM_MODEL", "gpt-4o")

# NAS Mount & Media Discovery Roots (Generic Open Source Defaults)
MUSEFLOW_NAS_MOUNT = os.getenv("MUSEFLOW_NAS_MOUNT", "/mnt/media")
_env_media_roots = os.getenv("MUSEFLOW_MEDIA_ROOTS", "")
if _env_media_roots:
    MEDIA_SEARCH_ROOTS = [p.strip() for p in _env_media_roots.split(",") if p.strip()]
else:
    MEDIA_SEARCH_ROOTS = [
        MUSEFLOW_NAS_MOUNT,
        "/media",
        "/mnt/media",
        str(BASE_DIR / "sample_media"),
    ]
