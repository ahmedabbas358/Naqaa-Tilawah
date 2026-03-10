import os
import uuid
import yt_dlp
import logging
import json
import urllib.request
from config import DOWNLOADS_DIR

logger = logging.getLogger(__name__)

def _fallback_cobalt(url: str, safe_name: str) -> dict:
    """Fallback to Cobalt API when yt-dlp is blocked by YouTube's bot protection."""
    logger.info("yt-dlp blocked. Attempting fallback via Cobalt API...")
    req_url = "https://api.cobalt.tools/"
    headers = {
        "Accept": "application/json",
        "Content-Type": "application/json",
        "Origin": "https://cobalt.tools",
        "Referer": "https://cobalt.tools/",
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
    }
    data = json.dumps({
        "url": url,
        "downloadMode": "audio",
        "audioFormat": "wav"
    }).encode("utf-8")
    
    req = urllib.request.Request(req_url, data=data, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=30) as response:
            res = json.loads(response.read().decode())
            if res.get("status") in ["stream", "redirect", "success"] and res.get("url"):
                download_url = res.get("url")
                out_path = os.path.join(DOWNLOADS_DIR, f"{safe_name}.wav")
                logger.info("Cobalt accepted. Downloading file...")
                
                dl_req = urllib.request.Request(download_url, headers={"User-Agent": headers["User-Agent"]})
                with urllib.request.urlopen(dl_req, timeout=120) as dl_res, open(out_path, 'wb') as f:
                    f.write(dl_res.read())
                
                logger.info("Cobalt download successful.")
                return {"path": out_path, "title": "تسجيل صلاة (بديل)"}
            else:
                logger.error(f"Cobalt returned unexpected response: {res}")
    except Exception as e:
        logger.error(f"Cobalt fallback failed: {e}")
    return None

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
                # 'web' triggers bot checks, use mobile clients
                "player_client": ["android", "ios"]
            }
        },
        "http_headers": {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                          "AppleWebKit/537.36 Chrome/120.0.0.0 Safari/537.36",
        },
    }

    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            logger.info(f"Downloading with yt-dlp: {url}")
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
        
    # If yt-dlp fails (usually bot block), try Cobalt API fallback
    fallback_res = _fallback_cobalt(url, safe_name)
    if fallback_res:
        return fallback_res
        
    return None
