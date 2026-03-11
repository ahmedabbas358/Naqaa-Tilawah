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
#   Cobalt API v10+ (YouTube bypass)
# ═══════════════════════════════════════

COBALT_INSTANCES = [
    "https://api.cobalt.tools",
    "https://cobalt-api.ayo.tf",
    "https://cobalt.canine.tools",
    "https://api.cobalt.smaggel.com",
    "https://cobalt.reze.lol",
    "https://cobalt.api.timelessnesses.me",
]


def _download_cobalt(url: str, safe_name: str) -> dict:
    """Download audio using Cobalt API v10+ (POST to / endpoint)."""

    # Cobalt v10 requires Accept and Content-Type headers
    headers = {
        "Accept": "application/json",
        "Content-Type": "application/json",
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36",
    }

    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE

    # Try both v10 and legacy payload formats
    payloads = [
        # v10 format (official)
        {"url": url, "downloadMode": "audio", "audioFormat": "mp3", "audioBitrate": "128"},
        # Legacy v7/v8 format (some instances still use this)
        {"url": url, "isAudioOnly": True, "aFormat": "mp3"},
    ]

    for instance in COBALT_INSTANCES:
      for payload_dict in payloads:
        try:
            # Try root endpoint first, then /api/json for legacy
            base = instance.rstrip("/")
            endpoints = [base, base + "/api/json"]
            
            for api_url in endpoints:
              try:
                payload = json.dumps(payload_dict).encode("utf-8")
                req = urllib.request.Request(
                    api_url,
                    data=payload,
                    headers=headers,
                    method="POST"
                )

                with urllib.request.urlopen(req, context=ctx, timeout=15) as resp:
                    data = json.loads(resp.read().decode())

                status = data.get("status")

                if status == "error":
                    err = data.get('error', {})
                    code = err.get('code', '') if isinstance(err, dict) else str(err)
                    logger.warning(f"Cobalt {api_url}: error {code}")
                    continue

                # v10 returns status="tunnel" or status="redirect" with url
                audio_url = data.get("url")
                if not audio_url:
                    continue

                out_path = os.path.join(DOWNLOADS_DIR, f"{safe_name}.mp3")
                logger.info(f"Cobalt ({api_url}): downloading audio...")

                dl_req = urllib.request.Request(audio_url, headers={"User-Agent": headers["User-Agent"]})
                with urllib.request.urlopen(dl_req, context=ctx, timeout=300) as dl_resp:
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
              except Exception as inner_e:
                logger.warning(f"Cobalt {api_url} failed: {inner_e}")
                continue

        except Exception as e:
            logger.warning(f"Cobalt {instance} failed: {e}")
            continue

    return None


# ═══════════════════════════════════════
#   Invidious API (YouTube proxy)
# ═══════════════════════════════════════

INVIDIOUS_INSTANCES = [
    "https://vid.puffyan.us",
    "https://inv.nadeko.net",
    "https://invidious.nerdvpn.de",
    "https://iv.nbooo.com",
    "https://invidious.materialio.us",
    "https://invidious.perennialte.ch",
    "https://invidious.privacyredirect.com",
    "https://inv.tux.pizza",
]


def _download_invidious(video_id: str, safe_name: str) -> dict:
    """Download audio via Invidious public API instances."""
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/125.0.0.0 Safari/537.36"
    }

    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE

    for instance in INVIDIOUS_INSTANCES:
        try:
            api_url = f"{instance}/api/v1/videos/{video_id}"
            req = urllib.request.Request(api_url, headers=headers)
            with urllib.request.urlopen(req, context=ctx, timeout=15) as resp:
                data = json.loads(resp.read().decode())

            title = data.get("title", "تسجيل صلاة")

            # Find best audio stream from adaptiveFormats
            audio_url = None
            best_bitrate = 0
            for fmt in data.get("adaptiveFormats", []):
                mime = fmt.get("type", "")
                if "audio" in mime:
                    bitrate = int(fmt.get("bitrate", "0"))
                    stream_url = fmt.get("url", "")
                    if stream_url and bitrate > best_bitrate:
                        best_bitrate = bitrate
                        audio_url = stream_url

            if not audio_url:
                logger.warning(f"Invidious {instance}: no audio streams found")
                continue

            out_path = os.path.join(DOWNLOADS_DIR, f"{safe_name}.m4a")
            logger.info(f"Invidious ({instance}): downloading {title}...")

            dl_req = urllib.request.Request(audio_url, headers=headers)
            with urllib.request.urlopen(dl_req, context=ctx, timeout=300) as dl_resp:
                with open(out_path, 'wb') as f:
                    while True:
                        chunk = dl_resp.read(65536)
                        if not chunk:
                            break
                        f.write(chunk)

            if os.path.exists(out_path) and os.path.getsize(out_path) > 10240:
                sz = os.path.getsize(out_path) / 1048576
                logger.info(f"Invidious OK: {title} ({sz:.1f} MB)")
                return {"path": out_path, "title": title}
            else:
                if os.path.exists(out_path):
                    os.remove(out_path)

        except Exception as e:
            logger.warning(f"Invidious {instance} failed: {e}")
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
        r'(?:youtube\.com/live/)([a-zA-Z0-9_-]{11})',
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
    """Download audio via Piped public API instances."""
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/125.0.0.0 Safari/537.36"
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


# ═══════════════════════════════════════
#        MAIN DOWNLOAD FUNCTION
# ═══════════════════════════════════════

def download_audio_from_url(url: str) -> dict:
    """
    Download audio from URL with 5 fallback strategies:
    1. Cobalt API v10 (fastest, bypasses datacenter blocks)
    2. yt-dlp with iOS/TV client impersonation
    3. Invidious API (YouTube proxy — NEW!)
    4. Piped API (YouTube proxy)
    5. yt-dlp raw (last resort)
    """
    safe_name = uuid.uuid4().hex
    out_tmpl = os.path.join(DOWNLOADS_DIR, f"{safe_name}.%(ext)s")
    cookie_file = _get_cookie_file()
    po_token = os.environ.get("YT_PO_TOKEN", "").strip()
    video_id = _extract_video_id(url) if "youtu" in url else None

    # ════════════════════════════════
    #  Strategy 1: Cobalt API v10
    # ════════════════════════════════
    if "youtu" in url or "soundcloud" in url:
        logger.info("Strategy 1 (Cobalt API v10)")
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
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/125.0.0.0 Safari/537.36",
        },
    }

    # Use 'ios' and 'tv' clients which bypass bot detection better than 'web'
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
    #  Strategy 3: Invidious API (NEW!)
    # ════════════════════════════════
    if video_id:
        logger.info(f"Strategy 3 (Invidious): video_id={video_id}")
        result = _download_invidious(video_id, safe_name)
        if result:
            return result

    # ════════════════════════════════
    #  Strategy 4: Piped API (proxy)
    # ════════════════════════════════
    if video_id:
        logger.info(f"Strategy 4 (Piped): video_id={video_id}")
        result = _download_piped(video_id, safe_name)
        if result:
            return result

    # ════════════════════════════════
    #  Strategy 5: yt-dlp raw
    # ════════════════════════════════
    try:
        raw_opts = {
            "format": "best",
            "outtmpl": out_tmpl,
            "quiet": True,
        }
        with yt_dlp.YoutubeDL(raw_opts) as ydl:
            logger.info(f"Strategy 5 (yt-dlp raw): {url}")
            info = ydl.extract_info(url, download=True)
            title = info.get("title", "تسجيل صلاة")
            for ext in ("mp3", "wav", "m4a", "webm", "opus", "ogg", "mp4"):
                p = os.path.join(DOWNLOADS_DIR, f"{safe_name}.{ext}")
                if os.path.exists(p):
                    return {"path": p, "title": title}
    except Exception as e:
        logger.warning(f"Strategy 5 failed: {e}")

    logger.error("All download strategies failed.")
    return None
