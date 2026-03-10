import os
import re
import uuid
import yt_dlp
import logging
import json
import tempfile
import urllib.request
import urllib.error
from config import DOWNLOADS_DIR

logger = logging.getLogger(__name__)

# Public Invidious instances that proxy YouTube audio
INVIDIOUS_INSTANCES = [
    "https://invidious.nerdvpn.de",
    "https://inv.nadeko.net",
    "https://invidious.privacyredirect.com",
    "https://invidious.protokollen.com",
    "https://iv.datura.network",
    "https://yt.cdaut.de",
    "https://yewtu.be",
]


def _extract_video_id(url: str) -> str:
    """Extract YouTube video ID from various URL formats."""
    patterns = [
        r'(?:youtu\.be/|youtube\.com/watch\?v=|youtube\.com/embed/)([a-zA-Z0-9_-]{11})',
        r'([a-zA-Z0-9_-]{11})',
    ]
    for p in patterns:
        m = re.search(p, url)
        if m:
            return m.group(1)
    return None


def _download_invidious(video_id: str, safe_name: str) -> dict:
    """
    Download audio via Invidious public instances.
    These instances proxy YouTube content and bypass bot detection.
    """
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                      "AppleWebKit/537.36 Chrome/120.0.0.0 Safari/537.36"
    }

    for instance in INVIDIOUS_INSTANCES:
        try:
            # Step 1: Get video info from Invidious API
            api_url = f"{instance}/api/v1/videos/{video_id}"
            req = urllib.request.Request(api_url, headers=headers)
            with urllib.request.urlopen(req, timeout=15) as resp:
                info = json.loads(resp.read().decode())

            title = info.get("title", "تسجيل صلاة")

            # Step 2: Find best audio stream
            audio_url = None
            for fmt in info.get("adaptiveFormats", []):
                if fmt.get("type", "").startswith("audio/"):
                    audio_url = fmt.get("url")
                    break

            if not audio_url:
                # Fallback: use direct Invidious audio endpoint
                audio_url = f"{instance}/latest_version?id={video_id}&itag=140"

            # Step 3: Download the audio
            out_path = os.path.join(DOWNLOADS_DIR, f"{safe_name}.m4a")
            logger.info(f"Downloading via Invidious ({instance}): {title}")

            dl_req = urllib.request.Request(audio_url, headers=headers)
            with urllib.request.urlopen(dl_req, timeout=120) as dl_resp:
                with open(out_path, 'wb') as f:
                    while True:
                        chunk = dl_resp.read(65536)
                        if not chunk:
                            break
                        f.write(chunk)

            # Verify file is valid (at least 10KB)
            if os.path.exists(out_path) and os.path.getsize(out_path) > 10240:
                sz = os.path.getsize(out_path) / 1048576
                logger.info(f"Invidious download OK: {title} ({sz:.1f} MB)")
                return {"path": out_path, "title": title}
            else:
                logger.warning(f"Invidious {instance}: file too small, skipping")
                if os.path.exists(out_path):
                    os.remove(out_path)

        except Exception as e:
            logger.warning(f"Invidious {instance} failed: {e}")
            continue

    return None


def _get_cookie_file():
    """Create temp cookie file from YOUTUBE_COOKIES env var."""
    cookies = os.environ.get("YOUTUBE_COOKIES", "").strip()
    if not cookies:
        return None
    try:
        fd, path = tempfile.mkstemp(suffix=".txt", prefix="yt_cookies_")
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(cookies)
        return path
    except Exception:
        return None


def download_audio_from_url(url: str) -> dict:
    """
    Download audio from URL with multiple fallback strategies:
    1. yt-dlp (with cookies if available)
    2. Invidious public instances (proxy YouTube audio)
    """
    safe_name = uuid.uuid4().hex
    out_tmpl = os.path.join(DOWNLOADS_DIR, f"{safe_name}.%(ext)s")
    cookie_file = _get_cookie_file()

    # === Strategy 1: yt-dlp ===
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

    if cookie_file:
        ydl_opts["cookiefile"] = cookie_file

    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            logger.info(f"Strategy 1 (yt-dlp): {url}")
            info = ydl.extract_info(url, download=True)
            title = info.get("title", "تسجيل صلاة")

            wav = os.path.join(DOWNLOADS_DIR, f"{safe_name}.wav")
            if os.path.exists(wav):
                logger.info(f"yt-dlp OK: {title} ({os.path.getsize(wav)/1048576:.1f} MB)")
                return {"path": wav, "title": title}

            for ext in ("wav", "mp3", "m4a", "webm", "opus", "ogg"):
                p = os.path.join(DOWNLOADS_DIR, f"{safe_name}.{ext}")
                if os.path.exists(p):
                    return {"path": p, "title": title}
    except Exception as e:
        logger.warning(f"yt-dlp failed: {e}")
    finally:
        if cookie_file and os.path.exists(cookie_file):
            try:
                os.remove(cookie_file)
            except OSError:
                pass

    # === Strategy 2: Invidious (YouTube proxy) ===
    video_id = _extract_video_id(url)
    if video_id:
        logger.info(f"Strategy 2 (Invidious): video_id={video_id}")
        result = _download_invidious(video_id, safe_name)
        if result:
            return result

    logger.error("All download strategies failed.")
    return None
