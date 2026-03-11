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

# ═══════════════════════════════════════
#   GLOBAL DNS OVER HTTPS (DoH) PATCH
# ═══════════════════════════════════════
# Bypasses internal Railway DNS blocks for all Python libraries
_orig_getaddrinfo = socket.getaddrinfo
_dns_cache = {}

def global_doh_getaddrinfo(host, port, family=0, type=0, proto=0, flags=0):
    if host in _dns_cache:
        ip = _dns_cache[host]
        if ip: return [(socket.AF_INET, socket.SOCK_STREAM, socket.IPPROTO_TCP, '', (ip, port))]
    
    ip = None
    try:
        # Step 1: Query Cloudflare DoH (1.1.1.1)
        req = urllib.request.Request(
            f"https://cloudflare-dns.com/dns-query?name={host}&type=A",
            headers={"accept": "application/dns-json"}
        )
        ctx = ssl.create_default_context()
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
        with urllib.request.urlopen(req, context=ctx, timeout=3) as response:
            data = json.loads(response.read().decode())
            # First look for standard A records
            for ans in data.get("Answer", []):
                if ans["type"] == 1:
                    ip = ans["data"]
                    break
            
            # Step 2: Handle CNAME recursion if standard A record wasn't found
            if not ip:
                for ans in data.get("Answer", []):
                    if ans["type"] == 5: # CNAME
                        cname = ans["data"]
                        req2 = urllib.request.Request(
                            f"https://cloudflare-dns.com/dns-query?name={cname}&type=A",
                            headers={"accept": "application/dns-json"}
                        )
                        with urllib.request.urlopen(req2, context=ctx, timeout=3) as resp2:
                            d2 = json.loads(resp2.read().decode())
                            for a2 in d2.get("Answer", []):
                                if a2["type"] == 1:
                                    ip = a2["data"]
                                    break
                        break
    except Exception:
        pass

    if ip:
        logger.info(f"Global DoH: Resolved {host} -> {ip}")
        _dns_cache[host] = ip
        return [(socket.AF_INET, socket.SOCK_STREAM, socket.IPPROTO_TCP, '', (ip, port))]
        
    return _orig_getaddrinfo(host, port, family, type, proto, flags)

# Enable globally to bypass Railway DNS across Piped, Cobalt, and yt-dlp
socket.getaddrinfo = global_doh_getaddrinfo


# ═══════════════════════════════════════
#   Strategy 1: pytubefix (Direct Native)
# ═══════════════════════════════════════
def _download_pytubefix(url: str, safe_name: str) -> dict:
    try:
        # Note: use_po_token is currently breaking with EOF interactive stdin prompts on servers.
        # We explicitly disable it and use typical ANDROID/IOS spoofing.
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
#   Strategy 2: PIPED API (YouTube Alternative Proxy)
# ═══════════════════════════════════════
PIPED_INSTANCES = [
    "https://api.piped.yt",
    "https://pipedapi.kavin.rocks",
    "https://api.piped.projectsegfau.lt",
    "https://pipedapi.in.projectsegfau.lt",
]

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

def _download_piped(video_id: str, safe_name: str) -> dict:
    headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/120.0.0.0"}
    for instance in PIPED_INSTANCES:
        try:
            api_url = f"{instance}/streams/{video_id}"
            resp = requests.get(api_url, headers=headers, timeout=10)
            if resp.status_code != 200: continue
            data = resp.json()
            title = data.get("title", "تسجيل صلاة")
            audio_url = None
            best_bitrate = 0
            for stream in data.get("audioStreams", []):
                bitrate = stream.get("bitrate", 0)
                stream_url = stream.get("url", "")
                if stream_url and bitrate > best_bitrate:
                    best_bitrate = bitrate
                    audio_url = stream_url

            if not audio_url: continue
            out_path = os.path.join(DOWNLOADS_DIR, f"{safe_name}.m4a")
            logger.info(f"Piped ({instance}): downloading {title}...")
            
            dl_resp = requests.get(audio_url, headers=headers, stream=True, timeout=300)
            if dl_resp.status_code == 200:
                with open(out_path, 'wb') as f:
                    for chunk in dl_resp.iter_content(chunk_size=65536):
                        f.write(chunk)
            
            if os.path.exists(out_path) and os.path.getsize(out_path) > 10240:
                sz = os.path.getsize(out_path) / 1048576
                logger.info(f"Piped OK: {title} ({sz:.1f} MB)")
                return {"path": out_path, "title": title}
            else:
                if os.path.exists(out_path): os.remove(out_path)
        except Exception as e:
            logger.warning(f"Piped {instance} failed: {e}")
            continue
    return None

# ═══════════════════════════════════════
#   Strategy 3: Cobalt API (Standard)
# ═══════════════════════════════════════
COBALT_INSTANCES = [
    "https://co.wuk.sh",
    "https://cobalt.catboy.de",
    "https://api.cobalt.tools",           # Discontinued youtube, but kept as proxy test
    "https://cobalt.api.kwiatekmiki.com",
    "https://cobalt.seasi.dev",
]

def _download_cobalt(url: str, safe_name: str) -> dict:
    headers = {
        "Accept": "application/json",
        "Content-Type": "application/json",
        "Origin": "https://cobalt.tools",
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/120.0.0.0",
    }
    payloads = [
        {"url": url, "isAudioOnly": True, "aFormat": "mp3"},
        {"url": url, "audioFormat": "mp3", "downloadMode": "audio", "isAudioOnly": True},
    ]

    for instance in COBALT_INSTANCES:
        try:
            api_url = f"{instance}/api/json" if not instance.endswith("/") else f"{instance}api/json"
            for payload in payloads:
                try:
                    resp = requests.post(api_url, json=payload, headers=headers, timeout=10)
                    if resp.status_code != 200: continue
                    data = resp.json()
                    audio_url = data.get("url")
                    if not audio_url: continue
                    
                    out_path = os.path.join(DOWNLOADS_DIR, f"{safe_name}.mp3")
                    logger.info(f"Cobalt ({instance}): downloading audio...")
                    
                    dl_resp = requests.get(audio_url, headers={"User-Agent": headers["User-Agent"]}, stream=True, timeout=300)
                    if dl_resp.status_code == 200:
                        with open(out_path, 'wb') as f:
                            for chunk in dl_resp.iter_content(chunk_size=65536):
                                f.write(chunk)
                    
                    if os.path.exists(out_path) and os.path.getsize(out_path) > 10240:
                        sz = os.path.getsize(out_path) / 1048576
                        logger.info(f"Cobalt OK: ({sz:.1f} MB)")
                        return {"path": out_path, "title": "تسجيل صلاة (تم التنزيل)"}
                    else:
                        if os.path.exists(out_path): os.remove(out_path)
                except Exception as e:
                    logger.warning(f"Cobalt {instance} failed: {e}")
                    continue
        except Exception as e:
            continue
                
    return None

# ═══════════════════════════════════════
#   Strategy 4: yt-dlp (Last Resort)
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

    logger.info("Strategy 1 (pytubefix API)")
    result = _download_pytubefix(url, safe_name)
    if result: return result
        
    video_id = _extract_video_id(url)
    if video_id:
        logger.info(f"Strategy 2 (Piped API): video_id={video_id}")
        result = _download_piped(video_id, safe_name)
        if result: return result

    logger.info("Strategy 3 (Cobalt API)")
    result = _download_cobalt(url, safe_name)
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
            logger.info(f"Strategy 4 (yt-dlp): {url}")
            info = ydl.extract_info(url, download=True)
            title = info.get("title", "تسجيل صلاة")
            for ext in ("mp3", "wav", "m4a", "webm", "opus", "ogg"):
                p = os.path.join(DOWNLOADS_DIR, f"{safe_name}.{ext}")
                if os.path.exists(p):
                    logger.info(f"yt-dlp OK: {title} ({os.path.getsize(p)/1048576:.1f} MB)")
                    return {"path": p, "title": title}
    except Exception as e:
        logger.warning(f"Strategy 4 failed: {e}")
    finally:
        if cookie_file and os.path.exists(cookie_file):
            try: os.remove(cookie_file)
            except OSError: pass

    return None
