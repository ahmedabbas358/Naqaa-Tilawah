import os
import re
import uuid
import logging
import json
import urllib.request
import urllib.error
from pytubefix import YouTube
from pytubefix.cli import on_progress
from config import DOWNLOADS_DIR

logger = logging.getLogger(__name__)

# ═══════════════════════════════════════
#   Piped API instances (YouTube proxy)
# ═══════════════════════════════════════
PIPED_INSTANCES = [
    "https://pipedapi.kavin.rocks",
    "https://api.piped.projectsegfau.lt",
    "https://pipedapi.in.projectsegfau.lt",
    "https://api.piped.yt",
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

def _download_piped(video_id: str, safe_name: str) -> dict:
    """Download audio via Piped public API instances."""
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                      "AppleWebKit/537.36 Chrome/120.0.0.0 Safari/537.36"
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
    Download audio from URL.
    Strategy 1: pytubefix (native PO token generation, no JS runtime needed)
    Strategy 2: Piped API proxy
    """
    safe_name = uuid.uuid4().hex
    os.makedirs(DOWNLOADS_DIR, exist_ok=True)
    po_token = os.environ.get("YT_PO_TOKEN", "").strip()

    # ════════════════════════════════
    #  Strategy 1: pytubefix
    # ════════════════════════════════
    try:
        logger.info(f"Strategy 1 (pytubefix): {url}")
        
        # Pytubefix can use a PO token if provided, or generate one natively
        # we configure it to use the web client
        if po_token:
            yt = YouTube(url, client='WEB', use_po_token=True, po_token_verifier=lambda: (po_token, 'visitor_data_not_needed'))
            logger.info("Using provided PO token via pytubefix")
        else:
            # If no PO token provided, pytubefix handles authentication natively without requiring JS runtime!
            yt = YouTube(url, client='WEB')
            
        title = yt.title or "تسجيل صلاة"
        
        # Get highest quality audio stream
        stream = yt.streams.get_audio_only()
        if stream:
            logger.info(f"Downloading stream: {stream.abr} {stream.mime_type}")
            out_file = stream.download(output_path=DOWNLOADS_DIR, filename=f"{safe_name}.m4a")
            
            if os.path.exists(out_file):
                sz = os.path.getsize(out_file) / 1048576
                logger.info(f"pytubefix OK: {title} ({sz:.1f} MB)")
                return {"path": out_file, "title": title}
        else:
            logger.warning("No audio stream found by pytubefix")
    except Exception as e:
        logger.warning(f"Strategy 1 failed: {e}")

    # ════════════════════════════════
    #  Strategy 2: Piped API (proxy)
    # ════════════════════════════════
    video_id = _extract_video_id(url)
    if video_id:
        logger.info(f"Strategy 2 (Piped): video_id={video_id}")
        result = _download_piped(video_id, safe_name)
        if result:
            return result

    logger.error("All download strategies failed.")
    return None
