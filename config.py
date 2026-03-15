"""Configuration for AI TikTok Video Bot — Arabic Channel."""
import os

# ─── Load .env file if present ─────────────────────────────
_env_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env")
if os.path.exists(_env_path):
    with open(_env_path) as _f:
        for _line in _f:
            _line = _line.strip()
            if _line and not _line.startswith("#") and "=" in _line:
                _key, _val = _line.split("=", 1)
                os.environ.setdefault(_key.strip(), _val.strip())

# ─── Paths ───────────────────────────────────────────────
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
ASSETS_DIR = os.path.join(BASE_DIR, "assets")
OUTPUT_DIR = os.path.join(BASE_DIR, "output")
LOGS_DIR = os.path.join(BASE_DIR, "logs")

# ─── Video Settings ──────────────────────────────────────
VIDEO_WIDTH = 1080
VIDEO_HEIGHT = 1920  # 9:16 TikTok format
VIDEO_FPS = 24
VIDEO_DURATION = 15  # seconds per video

# ─── Text-to-Speech ─────────────────────────────────────
TTS_VOICE = "ar-AE-HamdanNeural"  # Arabic voice
TTS_RATE = "-5%"

# ─── Content Settings ───────────────────────────────────
VIDEOS_PER_DAY = 3
POST_TIMES = ["09:00", "14:00", "20:00"]

# ─── Colors & Fonts ─────────────────────────────────────
BG_COLORS = [
    (15, 15, 35),     # Dark blue
    (35, 15, 35),     # Dark purple
    (15, 35, 25),     # Dark green
    (35, 25, 15),     # Dark orange
    (25, 15, 35),     # Indigo
]

TEXT_COLOR = (255, 255, 255)
ACCENT_COLORS = [
    (0, 200, 255),    # Cyan
    (255, 100, 200),  # Pink
    (100, 255, 150),  # Green
    (255, 200, 50),   # Gold
    (200, 100, 255),  # Purple
]

# ─── DeepSeek API ────────────────────────────────────────
DEEPSEEK_API_KEY = os.environ.get("DEEPSEEK_API_KEY", "")
DEEPSEEK_BASE_URL = "https://api.deepseek.com"

# ─── Pexels API (free - get key at https://www.pexels.com/api/) ──
PEXELS_API_KEY = os.environ.get("PEXELS_API_KEY", "")

# ─── MongoDB (stores used text to avoid repeats) ───────
MONGODB_URI = os.environ.get("MONGODB_URI", "mongodb://localhost:27017")

# ─── YouTube Upload ────────────────────────────────────
YOUTUBE_UPLOAD_ENABLED = os.environ.get("YOUTUBE_UPLOAD", "true").lower() == "true"

# ─── TikTok Session (fill after login) ──────────────────
TIKTOK_SESSION_ID = os.environ.get("TIKTOK_SESSION_ID", "")

# ─── Watermark / Branding ───────────────────────────────────
WATERMARK_TEXT = os.environ.get("WATERMARK_TEXT", "@Mindfueldaily013")
TIKTOK_USERNAME = os.environ.get("TIKTOK_USERNAME", "mindfueldaily013")
WATERMARK_ENABLED = os.environ.get("WATERMARK_ENABLED", "true").lower() == "true"

# ─── TikTok LIVE Streaming ────────────────────────────────────
TIKTOK_RTMP_URL = os.environ.get("TIKTOK_RTMP_URL", "")
TIKTOK_STREAM_KEY = os.environ.get("TIKTOK_STREAM_KEY", "")

# ─── Background Music ───────────────────────────────────────
MUSIC_ENABLED = os.environ.get("MUSIC_ENABLED", "true").lower() == "true"
MUSIC_VOLUME = float(os.environ.get("MUSIC_VOLUME", "0.05"))

# ─── Day-Aware Scheduling ───────────────────────────────────
DAY_THEME_ENABLED = os.environ.get("DAY_THEME_ENABLED", "true").lower() == "true"

# ─── Trending Music (Jamendo free API) ──────────────────────
JAMENDO_CLIENT_ID = os.environ.get("JAMENDO_CLIENT_ID", "")
MUSIC_GENRES = ["ambient", "cinematic", "lofi", "electronic", "acoustic", "inspirational"]
MUSIC_MAX_TRACKS = 20
MUSIC_AUTO_REFRESH = os.environ.get("MUSIC_AUTO_REFRESH", "true").lower() == "true"
