import os
from dotenv import load_dotenv

load_dotenv()

TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "")
GROQ_API_KEY = os.getenv("GROQ_API_KEY", "").strip()
ADMIN_PANEL_URL = os.getenv("ADMIN_PANEL_URL", "https://naqaa-tilawah.vercel.app").rstrip("/")

# Default owner/admin Telegram ID + optional comma-separated ADMIN_IDS env var
_DEFAULT_ADMINS = {1339627053}
_extra_admins = {
    int(x.strip())
    for x in os.getenv("ADMIN_IDS", "").split(",")
    if x.strip().isdigit()
}
ADMIN_IDS = _DEFAULT_ADMINS | _extra_admins

DOWNLOADS_DIR = os.getenv("DOWNLOADS_DIR", "downloads")
OUTPUT_DIR = os.getenv("OUTPUT_DIR", "output")
SETTINGS_DIR = os.getenv("SETTINGS_DIR", "user_data")
MODELS_DIR = os.getenv("MODELS_DIR", "models")
_UNIFIED_LOCAL_DB = os.path.join(SETTINGS_DIR, "app_backend.db")
DB_PATH = os.getenv("DB_PATH") or os.getenv("BACKEND_DB_PATH") or _UNIFIED_LOCAL_DB
ML_WEIGHTS_PATH = os.getenv("ML_WEIGHTS_PATH", os.path.join(MODELS_DIR, "prayer_ml_weights.json"))

MAX_FILE_SIZE_MB = 50  # Telegram Bot API upload limit
TELEGRAM_MAX_DOWNLOAD_MB = 20  # Telegram Bot API getFile download limit
TELEGRAM_MAX_UPLOAD_MB = 48  # Safe margin for outgoing files

for d in [DOWNLOADS_DIR, OUTPUT_DIR, SETTINGS_DIR, MODELS_DIR]:
    os.makedirs(d, exist_ok=True)

DEFAULT_SETTINGS = {
    "quality": "medium",
    "silence_gap": 0.8,
    "remove_fatiha": True,
    "output_format": "mp3",
}

DEFAULT_BOT_CONFIG = {
    "maintenance_mode": False,
    "maintenance_msg": "🛠️ البوت في وضع الصيانة المؤقتة للتحديث. سنعود قريباً بإذن الله.",
    "rate_limit_sec": 15,
    "max_concurrent": 3,
    "ml_enabled": True,
    "ml_blend_weight": 0.38,
    "auto_retrain_every": 5,
    "allow_youtube": True,
}

QUALITY_PRESETS = {
    "high":   {"bitrate": "320k"},
    "medium": {"bitrate": "192k"},
    "low":    {"bitrate": "128k"},
}

OUTPUT_FORMAT_PRESETS = {
    "mp3":  {"ext": ".mp3",  "mime": "audio/mpeg", "lossless": False},
    "m4a":  {"ext": ".m4a",  "mime": "audio/mp4",  "lossless": False},
    "opus": {"ext": ".opus", "mime": "audio/opus", "lossless": False},
    "flac": {"ext": ".flac", "mime": "audio/flac", "lossless": True},
    "wav":  {"ext": ".wav",  "mime": "audio/wav",  "lossless": True},
}
