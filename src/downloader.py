import os
import uuid
import yt_dlp
import logging
from config import DOWNLOADS_DIR

logger = logging.getLogger(__name__)


def download_audio_from_url(url: str) -> dict:
    """
    Download audio from URL. Returns dict with 'path' and 'title'.
    Uses UUID filename to avoid unicode issues with ffmpeg.
    """
    safe_name = uuid.uuid4().hex
    out_tmpl = os.path.join(DOWNLOADS_DIR, f"{safe_name}.%(ext)s")

    ydl_opts = {
        "format": "bestaudio[ext=m4a]/bestaudio[ext=webm]/bestaudio/best",
        "outtmpl": out_tmpl,
        "postprocessors": [{
            "key": "FFmpegExtractAudio",
            "preferredcodec": "wav",
            "preferredquality": "0",
        }],
        "quiet": True,
        "no_warnings": True,
        "extractor_args": {
            "youtube": {
                "player_client": ["android", "web"]
            }
        },
        "http_headers": {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                          "AppleWebKit/537.36 Chrome/120.0.0.0 Safari/537.36",
        },
    }

    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            logger.info(f"Downloading: {url}")
            info = ydl.extract_info(url, download=True)
            title = info.get("title", "تسجيل صلاة")

            wav = os.path.join(DOWNLOADS_DIR, f"{safe_name}.wav")
            if os.path.exists(wav):
                logger.info(f"Downloaded: {title} ({os.path.getsize(wav)/1048576:.1f} MB)")
                return {"path": wav, "title": title}

            for ext in ("wav", "mp3", "m4a", "webm", "opus", "ogg"):
                p = os.path.join(DOWNLOADS_DIR, f"{safe_name}.{ext}")
                if os.path.exists(p):
                    return {"path": p, "title": title}

    except Exception as e:
        logger.error(f"Download error: {e}")
        # Retry with simpler format
        try:
            ydl_opts["format"] = "best"
            with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                info = ydl.extract_info(url, download=True)
                title = info.get("title", "تسجيل صلاة")
                wav = os.path.join(DOWNLOADS_DIR, f"{safe_name}.wav")
                if os.path.exists(wav):
                    return {"path": wav, "title": title}
        except Exception as e2:
            logger.error(f"Retry failed: {e2}")

    return None
