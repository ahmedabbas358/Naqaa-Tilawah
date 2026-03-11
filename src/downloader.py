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
from pytubefix import YouTube
from config import DOWNLOADS_DIR

logger = logging.getLogger(__name__)

# ═══════════════════════════════════════
#   Strategy 1: pytubefix (Direct & Cookie-less)
# ═══════════════════════════════════════
def _download_pytubefix(url: str, safe_name: str) -> dict:
    """Download audio directly using pytubefix (bypasses bot checks without cookies)."""
    try:
        # We use use_oauth=False and allow_oauth_cache=False to avoid user prompts
        # pytubefix uses active Android/iOS client spoofing to bypass YouTube blocks.
        yt = YouTube(url, use_oauth=False, allow_oauth_cache=False)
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
            if os.path.exists(out_path):
                os.remove(out_path)
            
    except Exception as e:
        logger.warning(f"pytubefix failed: {e}")
    
    return None

# ═══════════════════════════════════════
#   Strategy 2: Cobalt API (Proxy Fallback + DoH Bypass)
# ═══════════════════════════════════════
COBALT_INSTANCES = [
    "https://api.cobalt.tools",
    "https://cobalt.api.kwiatekmiki.com",
    "https://cobalt.seasi.dev",
    "https://co.e-z.host",
    "https://dl.ngn.tf",
    "https://api.cobalt.best",
    "https://co.wuk.sh",
]

import requests
import urllib3
urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

def _resolve_doh_ip(hostname: str) -> str:
    """Use Cloudflare's 1.1.1.1 DNS over HTTPS to bypass local DNS blocks."""
    try:
        req = urllib.request.Request(
            f"https://cloudflare-dns.com/dns-query?name={hostname}&type=A",
            headers={"accept": "application/dns-json"}
        )
        ctx = ssl.create_default_context()
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
        with urllib.request.urlopen(req, context=ctx, timeout=5) as response:
            data = json.loads(response.read().decode())
            for ans in data.get("Answer", []):
                if ans["type"] == 1:
                    return ans["data"]
    except Exception as e:
        logger.warning(f"DoH failed for {hostname}: {e}")
    return None

def _download_cobalt(url: str, safe_name: str) -> dict:
    headers = {
        "Accept": "application/json",
        "Content-Type": "application/json",
        "Origin": "https://cobalt.tools",
        "Referer": "https://cobalt.tools/",
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/122.0.0.0 Safari/537.36",
    }
    
    payloads_to_try = [
        {"url": url, "isAudioOnly": True, "aFormat": "mp3"},
        {"url": url, "audioFormat": "mp3", "downloadMode": "audio", "isAudioOnly": True},
    ]

    for instance in COBALT_INSTANCES:
        hostname = instance.replace("https://", "").replace("http://", "").split("/")[0]
        
        # Bypass Railway DNS Block via DoH
        ip = _resolve_doh_ip(hostname)
        if ip:
            api_url = f"https://{ip}/api/json"
            headers["Host"] = hostname
            logger.info(f"Cobalt DoH: Resolved {hostname} -> {ip}")
        else:
            api_url = f"{instance}/api/json"
            headers.pop("Host", None)
             
        for payload in payloads_to_try:
            try:
                resp = requests.post(api_url, json=payload, headers=headers, verify=False, timeout=15)
                
                if resp.status_code != 200:
                    continue
                    
                data = resp.json()
                audio_url = data.get("url")
                
                if not audio_url:
                    continue
                    
                out_path = os.path.join(DOWNLOADS_DIR, f"{safe_name}.mp3")
                logger.info(f"Cobalt ({hostname}): direct stream found, downloading...")

                # Download using the retrieved URL (no Host spoofing needed here usually)
                dl_resp = requests.get(audio_url, headers={"User-Agent": headers["User-Agent"]}, stream=True, timeout=30)
                if dl_resp.status_code == 200:
                    with open(out_path, 'wb') as f:
                        for chunk in dl_resp.iter_content(chunk_size=65536):
                            f.write(chunk)

                if os.path.exists(out_path) and os.path.getsize(out_path) > 10240:
                    sz = os.path.getsize(out_path) / 1048576
                    logger.info(f"Cobalt OK ({hostname}): {sz:.1f} MB")
                    return {"path": out_path, "title": "تسجيل صلاة (تم التنزيل)"}
                else:
                    if os.path.exists(out_path):
                        os.remove(out_path)

            except Exception as e:
                logger.warning(f"Cobalt {hostname} failed: {e}")
                continue

    return None

# ═══════════════════════════════════════
#   Strategy 3: yt-dlp (Last Resort)
# ═══════════════════════════════════════
def _get_cookie_file():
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
    safe_name = uuid.uuid4().hex
    out_tmpl = os.path.join(DOWNLOADS_DIR, f"{safe_name}.%(ext)s")
    
    # Check if we should only try youtube links
    if "youtu" not in url:
        return None

    # ============== Strategy 1: Pytubefix ==============
    logger.info("Strategy 1 (pytubefix API)")
    result = _download_pytubefix(url, safe_name)
    if result:
        return result
        
    # ============== Strategy 2: Cobalt Proxy ==============
    logger.info("Strategy 2 (Cobalt Proxy API)")
    result = _download_cobalt(url, safe_name)
    if result:
        return result
        
    # ============== Strategy 3: yt-dlp ==============
    cookie_file = _get_cookie_file()
    po_token = os.environ.get("YT_PO_TOKEN", "").strip()
    
    ydl_opts = {
        "format": "ba/b",
        "outtmpl": out_tmpl,
        "postprocessors": [{
            "key": "FFmpegExtractAudio",
            "preferredcodec": "mp3",
            "preferredquality": "192",
        }],
        "quiet": True,
        "http_headers": {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120.0.0.0 Safari/537.36",
        },
    }

    ext_args = {"youtube": {"player_client": ["ios", "tv"]}}
    if po_token:
        ext_args["youtube"]["po_token"] = [f"web+{po_token}", f"ios+{po_token}"]

    ydl_opts["extractor_args"] = ext_args
    if cookie_file:
        ydl_opts["cookiefile"] = cookie_file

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
            try:
                os.remove(cookie_file)
            except OSError:
                pass

    return None
