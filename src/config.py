import os
from dotenv import load_dotenv

load_dotenv()

TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "")
DOWNLOADS_DIR = os.getenv("DOWNLOADS_DIR", "downloads")
OUTPUT_DIR = os.getenv("OUTPUT_DIR", "output")
SETTINGS_DIR = os.getenv("SETTINGS_DIR", "user_data")
MAX_FILE_SIZE_MB = 50  # Telegram limit

for d in [DOWNLOADS_DIR, OUTPUT_DIR, SETTINGS_DIR]:
    os.makedirs(d, exist_ok=True)

DEFAULT_SETTINGS = {
    "quality": "high",
    "silence_gap": 0.5,
    "remove_fatiha": True,
    "output_format": "mp3",
}

QUALITY_PRESETS = {
    "high":   {"bitrate": "320k"},
    "medium": {"bitrate": "192k"},
    "low":    {"bitrate": "128k"},
}
