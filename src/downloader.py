import os
import uuid
import yt_dlp
import logging
import tempfile
from config import DOWNLOADS_DIR

logger = logging.getLogger(__name__)


def _get_cookie_file():
    """
    Create a temporary cookie file from YOUTUBE_COOKIES env var.
    The env var should contain Netscape-format cookie data.
    Returns the temp file path, or None.
    """
    cookies = os.environ.get("YOUTUBE_COOKIES", "").strip()
    if not cookies:
        return None
    try:
        fd, path = tempfile.mkstemp(suffix=".txt", prefix="yt_cookies_")
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(cookies)
        logger.info("YouTube cookies loaded from environment.")
        return path
    except Exception as e:
        logger.error(f"Failed to write cookie file: {e}")
        return None


def download_audio_from_url(url: str) -> dict:
    """
    Download audio from URL. Returns dict with 'path' and 'title'.
    Uses UUID filename to avoid unicode issues with ffmpeg.
    
    Supports YouTube cookies via YOUTUBE_COOKIES env var for bypassing
    bot protection on datacenter IPs.
    """
    safe_name = uuid.uuid4().hex
    out_tmpl = os.path.join(DOWNLOADS_DIR, f"{safe_name}.%(ext)s")

    cookie_file = _get_cookie_file()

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
                "player_client": ["android", "ios"]
            }
        },
        "http_headers": {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                          "AppleWebKit/537.36 Chrome/120.0.0.0 Safari/537.36",
        },
    }

    # Add cookies if available
    if cookie_file:
        ydl_opts["cookiefile"] = cookie_file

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
        logger.error(f"yt-dlp failed: {e}")

    finally:
        # Clean up temp cookie file
        if cookie_file and os.path.exists(cookie_file):
            try:
                os.remove(cookie_file)
            except OSError:
                pass

    return None
