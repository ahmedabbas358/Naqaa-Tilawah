import os
import re
import uuid
import yt_dlp
import logging
import json
import tempfile
import ssl
import urllib.request
import urllib.error
import urllib3
import requests
import socket
from pytubefix import YouTube
from config import DOWNLOADS_DIR

logger = logging.getLogger(__name__)

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

def _extract_video_id(url: str) -> str:
    patterns = [
        r'(?:youtu\.be/)([a-zA-Z0-9_-]{11})',
        r'(?:youtube\.com/watch\?v=)([a-zA-Z0-9_-]{11})',
        r'(?:youtube\.com/embed/)([a-zA-Z0-9_-]{11})',
        r'(?:youtube\.com/shorts/)([a-zA-Z0-9_-]{11})',
    ]
    for p in patterns:
        m = re.search(p, url)
        if m: return m.group(1)
    return None

# ═══════════════════════════════════════
#   Strategy 1: INVIDIOUS API (Massive Open-Source Network)
# ═══════════════════════════════════════
# Invidious proxies videos natively and bypasses PO Tokens.
INVIDIOUS_INSTANCES = [
    "https://inv.tux.pizza",
    "https://invidious.asir.dev",
    "https://invidious.no-logs.com",
    "https://invidious.adminforge.de",
    "https://invidious.perennialte.ch",
    "https://yewtu.be",
    "https://vid.puffyan.us",
    "https://inv.riverside.rocks",
    "https://invidio.xamh.de",
    "https://invidious.weblibre.org"
]

def _download_invidious(video_id: str, safe_name: str) -> dict:
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/120.0.0.0",
        "Accept": "application/json"
    }
    
    for instance in INVIDIOUS_INSTANCES:
        try:
            api_url = f"{instance}/api/v1/videos/{video_id}"
            resp = requests.get(api_url, headers=headers, timeout=10)
            
            if resp.status_code != 200:
                continue
                
            data = resp.json()
            title = data.get("title", "تسجيل صلاة")
            
            # Find the best audio stream
            audio_url = None
            format_streams = data.get("adaptiveFormats", []) + data.get("formatStreams", [])
            for stream in format_streams:
                # We want an audio format (usually mp4a or webm audio)
                mime = stream.get("type", "")
                if "audio" in mime:
                    audio_url = stream.get("url")
                    if audio_url:
                        break # Just take the first valid audio url

            if not audio_url:
                continue
                
            out_path = os.path.join(DOWNLOADS_DIR, f"{safe_name}.m4a")
            logger.info(f"Invidious ({instance}): downloading {title}...")
            
            dl_resp = requests.get(audio_url, headers={"User-Agent": headers["User-Agent"]}, stream=True, timeout=300)
            if dl_resp.status_code == 200:
                with open(out_path, 'wb') as f:
                    for chunk in dl_resp.iter_content(chunk_size=65536):
                        f.write(chunk)
            
            if os.path.exists(out_path) and os.path.getsize(out_path) > 10240:
                sz = os.path.getsize(out_path) / 1048576
                logger.info(f"Invidious OK: {title} ({sz:.1f} MB)")
                return {"path": out_path, "title": title}
            else:
                if os.path.exists(out_path): os.remove(out_path)
                
        except Exception as e:
            logger.warning(f"Invidious {instance} failed: {e}")
            continue
            
    return None

# ═══════════════════════════════════════
#   Strategy 2: pytubefix (Direct Native)
# ═══════════════════════════════════════
def _download_pytubefix(url: str, safe_name: str) -> dict:
    try:
        yt = YouTube(url, client='ANDROID_MUSIC', use_oauth=False, allow_oauth_cache=False)
        audio_stream = yt.streams.filter(only_audio=True).order_by('abr').desc().first()
        if not audio_stream:
            logger.warning("pytubefix: No audio stream found.")
            return None
        out_path = os.path.join(DOWNLOADS_DIR, f"{safe_name}.mp3")
        logger.info(f"pytubefix: downloading {yt.title}...")
        audio_stream.download(output_path=DOWNLOADS_DIR, filename=f"{safe_name}.mp3")
        if os.path.exists(out_path) and os.path.getsize(out_path) > 10240:
            sz = os.path.getsize(out_path) / 1048576
            logger.info(f"pytubefix OK: {yt.title} ({sz:.1f} MB)")
            return {"path": out_path, "title": yt.title}
        else:
            if os.path.exists(out_path): os.remove(out_path)
    except Exception as e:
        logger.warning(f"pytubefix failed: {e}")
    return None

# ═══════════════════════════════════════
#   Strategy 3: yt-dlp (Last Resort)
# ═══════════════════════════════════════
def _get_cookie_file():
    cookies = os.environ.get("YOUTUBE_COOKIES", "").strip()
    if not cookies: return None
    try:
        fd, path = tempfile.mkstemp(suffix=".txt", prefix="yt_cookies_")
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(cookies)
        return path
    except Exception: return None

def download_audio_from_url(url: str) -> dict:
    safe_name = uuid.uuid4().hex
    out_tmpl = os.path.join(DOWNLOADS_DIR, f"{safe_name}.%(ext)s")
    
    if "youtu" not in url:
        return None
        
    video_id = _extract_video_id(url)
    if video_id:
        logger.info(f"Strategy 1 (Invidious API): video_id={video_id}")
        result = _download_invidious(video_id, safe_name)
        if result: return result

    logger.info("Strategy 2 (pytubefix API)")
    result = _download_pytubefix(url, safe_name)
    if result: return result
        
    cookie_file = _get_cookie_file()
    po_token = os.environ.get("YT_PO_TOKEN", "").strip()
    
    ydl_opts = {
        "format": "ba/b",
        "outtmpl": out_tmpl,
        "postprocessors": [{"key": "FFmpegExtractAudio", "preferredcodec": "mp3", "preferredquality": "192"}],
        "quiet": True,
        "http_headers": {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/120.0.0.0"},
    }

    ext_args = {"youtube": {"player_client": ["ios", "tv"]}}
    if po_token: ext_args["youtube"]["po_token"] = [f"web+{po_token}", f"ios+{po_token}"]
    ydl_opts["extractor_args"] = ext_args
    if cookie_file: ydl_opts["cookiefile"] = cookie_file

    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            logger.info(f"Strategy 3 (yt-dlp): {url}")
            info = ydl.extract_info(url, download=True)
            title = info.get("title", "تسجيل صلاة")
            for ext in ("mp3", "wav", "m4a", "webm", "opus", "ogg"):
                p = os.path.join(DOWNLOADS_DIR, f"{safe_name}.{ext}")
                if os.path.exists(p):
                    logger.info(f"yt-dlp OK: {title} ({os.path.getsize(p)/1048576:.1f} MB)")
                    return {"path": p, "title": title}
    except Exception as e:
        logger.warning(f"Strategy 3 failed: {e}")
    finally:
        if cookie_file and os.path.exists(cookie_file):
            try: os.remove(cookie_file)
            except OSError: pass

    return None
