import os
import re
import uuid
import yt_dlp
import logging
import json
import tempfile
import urllib.request
import urllib.error
import ssl
from config import DOWNLOADS_DIR

logger = logging.getLogger(__name__)

# ═══════════════════════════════════════
#   Cobalt API (Bypasses YouTube blocks)
# ═══════════════════════════════════════

COBALT_INSTANCES = [
    "https://api.cobalt.tools",
    "https://co.wuk.sh",
    "https://cobalt.qewertyw.dev",
    "https://api.cobalt.tools/api/json", # fallback to old path just in case
]

def _download_cobalt(url: str, safe_name: str) -> dict:
    """Download audio using Cobalt API."""
    
    headers = {
        "Accept": "application/json",
        "Content-Type": "application/json",
        "Origin": "https://cobalt.tools",
        "Referer": "https://cobalt.tools/",
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36",
    }
    
    payloads_to_try = [
        # New v7/v8 API formats
        {"url": url, "audioFormat": "mp3", "downloadMode": "audio", "isAudioOnly": True},
        # Old format
        {"url": url, "isAudioOnly": True, "aFormat": "mp3"},
    ]

    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE

    for instance in COBALT_INSTANCES:
        api_url = f"{instance}"
        if not api_url.endswith("/api/json") and not api_url.endswith("/"):
             api_url += "/"
             
        for payload in payloads_to_try:
            try:
                # Some cobalt APIs use the naked domain as endpoint, some use /api/json, some use /
                req_url = api_url if "api/json" in api_url else api_url + "api/json" if api_url.endswith("/") else api_url + "/api/json"
                req = urllib.request.Request(
                    req_url, 
                    data=json.dumps(payload).encode("utf-8"), 
                    headers=headers,
                    method="POST"
                )
                
                with urllib.request.urlopen(req, context=ctx, timeout=15) as resp:
                    data = json.loads(resp.read().decode())
                    audio_url = data.get("url")
                    
                    if not audio_url:
                        if data.get("status") == "error":
                            logger.warning(f"Cobalt {instance} returned error: {data.get('text')}")
                            continue # Try next payload or instance
                        continue
                        
                    out_path = os.path.join(DOWNLOADS_DIR, f"{safe_name}.mp3")
                    logger.info(f"Cobalt ({instance}): downloading audio...")

                    dl_req = urllib.request.Request(audio_url, headers=headers)
                    with urllib.request.urlopen(dl_req, timeout=300) as dl_resp:
                        with open(out_path, 'wb') as f:
                            while True:
                                chunk = dl_resp.read(65536)
                                if not chunk:
                                    break
                                f.write(chunk)

                    if os.path.exists(out_path) and os.path.getsize(out_path) > 10240:
                        sz = os.path.getsize(out_path) / 1048576
                        logger.info(f"Cobalt OK: ({sz:.1f} MB)")
                        return {"path": out_path, "title": "تسجيل صلاة (تم التنزيل)"}
                    else:
                        if os.path.exists(out_path):
                            os.remove(out_path)

            except Exception as e:
                logger.warning(f"Cobalt {instance} with payload {payload} failed: {e}")
                continue

    return None

# ═══════════════════════════════════════
#   Piped API instances (YouTube proxy)
# ═══════════════════════════════════════
PIPED_INSTANCES = [
    "https://pipedapi.kavin.rocks",
    "https://api.piped.projectsegfau.lt",
    "https://pipedapi.in.projectsegfau.lt",
    "https://api.piped.yt",
    "https://pipedapi.syncpundit.io",
    "https://pipedapi.lunar.icu",
    "https://pipedapi.smnz.de",
]


def _extract_video_id(url: str) -> str:
    """Extract YouTube video ID from various URL formats."""
    patterns = [
        r'(?:youtu\.be/)([a-zA-Z0-9_-]{11})',
        r'(?:youtube\.com/watch\?v=)([a-zA-Z0-9_-]{11})',
        r'(?:youtube\.com/embed/)([a-zA-Z0-9_-]{11})',
        r'(?:youtube\.com/shorts/)([a-zA-Z0-9_-]{11})',
    ]
    for p in patterns:
        m = re.search(p, url)
        if m:
            return m.group(1)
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


def _download_piped(video_id: str, safe_name: str) -> dict:
    """
    Download audio via Piped public API instances.
    Piped proxies YouTube content through its own servers,
    completely bypassing YouTube's datacenter blocks.
    """
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120.0.0.0 Safari/537.36"
    }

    for instance in PIPED_INSTANCES:
        try:
            api_url = f"{instance}/streams/{video_id}"
            req = urllib.request.Request(api_url, headers=headers)
            with urllib.request.urlopen(req, timeout=15) as resp:
                data = json.loads(resp.read().decode())

            title = data.get("title", "تسجيل صلاة")

            audio_url = None
            best_bitrate = 0
            for stream in data.get("audioStreams", []):
                bitrate = stream.get("bitrate", 0)
                stream_url = stream.get("url", "")
                if stream_url and bitrate > best_bitrate:
                    best_bitrate = bitrate
                    audio_url = stream_url

            if not audio_url:
                continue

            out_path = os.path.join(DOWNLOADS_DIR, f"{safe_name}.m4a")
            logger.info(f"Piped ({instance}): downloading {title}...")

            dl_req = urllib.request.Request(audio_url, headers=headers)
            with urllib.request.urlopen(dl_req, timeout=300) as dl_resp:
                with open(out_path, 'wb') as f:
                    while True:
                        chunk = dl_resp.read(65536)
                        if not chunk:
                            break
                        f.write(chunk)

            if os.path.exists(out_path) and os.path.getsize(out_path) > 10240:
                sz = os.path.getsize(out_path) / 1048576
                logger.info(f"Piped OK: {title} ({sz:.1f} MB)")
                return {"path": out_path, "title": title}
            else:
                if os.path.exists(out_path):
                    os.remove(out_path)

        except Exception as e:
            logger.warning(f"Piped {instance} failed: {e}")
            continue

    return None


def download_audio_from_url(url: str) -> dict:
    """
    Download audio from URL with multiple fallback strategies:
    1. Cobalt API (fastest, bypasses datacenter blocks beautifully)
    2. yt-dlp with specific iOS client impersonation (bypasses bot detection best)
    3. Piped public API instances
    4. yt-dlp raw (last resort)
    """
    safe_name = uuid.uuid4().hex
    out_tmpl = os.path.join(DOWNLOADS_DIR, f"{safe_name}.%(ext)s")
    cookie_file = _get_cookie_file()
    po_token = os.environ.get("YT_PO_TOKEN", "").strip()

    # ════════════════════════════════
    #  Strategy 1: Cobalt API
    # ════════════════════════════════
    if "youtu" in url:
        logger.info("Strategy 1 (Cobalt API)")
        result = _download_cobalt(url, safe_name)
        if result:
            return result

    # ════════════════════════════════
    #  Strategy 2: yt-dlp (ios + po_token)
    # ════════════════════════════════
    ydl_opts = {
        "format": "ba/b",
        "outtmpl": out_tmpl,
        "postprocessors": [{
            "key": "FFmpegExtractAudio",
            "preferredcodec": "mp3",
            "preferredquality": "192",
        }],
        "quiet": True,
        "no_warnings": False,
        "http_headers": {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120.0.0.0 Safari/537.36",
        },
    }

    # Use 'ios' and 'tv' clients which have far less bot detection logic than 'web'
    ext_args = {"youtube": {"player_client": ["ios", "tv"]}}

    if po_token:
        ext_args["youtube"]["po_token"] = [f"web+{po_token}", f"ios+{po_token}"]
        logger.info("Using PO token for YouTube")

    ydl_opts["extractor_args"] = ext_args

    if cookie_file:
        ydl_opts["cookiefile"] = cookie_file

    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            logger.info(f"Strategy 2 (yt-dlp ios/tv): {url}")
            info = ydl.extract_info(url, download=True)
            title = info.get("title", "تسجيل صلاة")
            for ext in ("mp3", "wav", "m4a", "webm", "opus", "ogg"):
                p = os.path.join(DOWNLOADS_DIR, f"{safe_name}.{ext}")
                if os.path.exists(p):
                    logger.info(f"yt-dlp OK: {title} ({os.path.getsize(p)/1048576:.1f} MB)")
                    return {"path": p, "title": title}
    except Exception as e:
        logger.warning(f"Strategy 2 failed: {e}")
    finally:
        if cookie_file and os.path.exists(cookie_file):
            try:
                os.remove(cookie_file)
            except OSError:
                pass

    # ════════════════════════════════
    #  Strategy 3: Piped API (proxy)
    # ════════════════════════════════
    video_id = _extract_video_id(url)
    if video_id:
        logger.info(f"Strategy 3 (Piped): video_id={video_id}")
        result = _download_piped(video_id, safe_name)
        if result:
            return result

    # ════════════════════════════════
    #  Strategy 4: yt-dlp raw
    # ════════════════════════════════
    try:
        raw_opts = {
            "format": "best",
            "outtmpl": out_tmpl,
            "quiet": True,
        }
        with yt_dlp.YoutubeDL(raw_opts) as ydl:
            logger.info(f"Strategy 4 (yt-dlp raw): {url}")
            info = ydl.extract_info(url, download=True)
            title = info.get("title", "تسجيل صلاة")
            for ext in ("mp3", "wav", "m4a", "webm", "opus", "ogg", "mp4"):
                p = os.path.join(DOWNLOADS_DIR, f"{safe_name}.{ext}")
                if os.path.exists(p):
                    return {"path": p, "title": title}
    except Exception as e:
        logger.warning(f"Strategy 4 failed: {e}")

    logger.error("All download strategies failed.")
    return None
