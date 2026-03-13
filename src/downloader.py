"""
YouTube/Audio URL Downloader — Production-grade with multiple fallback strategies.

Strategy 1: Cobalt API (best for cloud servers — proxies the download)
Strategy 2: yt-dlp with modern extractor args
Strategy 3: pytubefix with WEB client (direct native)
"""

import os
import re
import uuid
import logging
import json
import tempfile
import ssl
import os
import re
import uuid
import logging
import json
import tempfile
import ssl
import urllib.request
import urllib.error
import requests
import socket

logger = logging.getLogger(__name__)

# Lazy imports — only load when needed
_yt_dlp = None
_pytubefix = None


def _get_yt_dlp():
    global _yt_dlp
    if _yt_dlp is None:
        import yt_dlp
        _yt_dlp = yt_dlp
    return _yt_dlp


def _get_pytubefix():
    global _pytubefix
    if _pytubefix is None:
        from pytubefix import YouTube
        _pytubefix = YouTube
    return _pytubefix


from config import DOWNLOADS_DIR


def _extract_video_id(url: str) -> str:
    """Extract YouTube video ID from various URL formats."""
    patterns = [
        r'(?:youtu\.be/)([a-zA-Z0-9_-]{11})',
        r'(?:youtube\.com/watch\?v=)([a-zA-Z0-9_-]{11})',
        r'(?:youtube\.com/embed/)([a-zA-Z0-9_-]{11})',
        r'(?:youtube\.com/shorts/)([a-zA-Z0-9_-]{11})',
        r'(?:youtube\.com/live/)([a-zA-Z0-9_-]{11})',
        r'[?&]v=([a-zA-Z0-9_-]{11})',
    ]
    for p in patterns:
        m = re.search(p, url)
        if m:
            return m.group(1)
    return None


def _is_youtube(url: str) -> bool:
    return bool(re.search(r'youtu\.?be', url, re.IGNORECASE))


# ═══════════════════════════════════════
#   Strategy 1: COBALT API (Best for cloud)
# ═══════════════════════════════════════
# Cobalt downloads on their servers and gives us a direct link.
# This bypasses YouTube's cloud IP blocking entirely.

COBALT_INSTANCES = [
    "https://co.wuk.sh",
    "https://cobalt.q-m.info",
    "https://cobalt-api.kwiatekit.com",
    "https://api.cobalt.kwiatekit.com",
    "https://cobalt.catterall.info",
    "https://cobalt.mind-overflow.net",
    "https://dl.khk11x.dev",
    "https://cobalt.canine.ly",
    "https://api.rapidco.us",
]

def _download_cobalt(url: str, safe_name: str) -> dict:
    """Download audio via Cobalt API — works from cloud servers."""
    headers = {
        "Accept": "application/json",
        "Content-Type": "application/json",
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/131.0.0.0 Safari/537.36",
    }

    payload_v11 = {
        "url": url,
        "videoQuality": "audio",
        "audioFormat": "mp3",
        "isAudioOnly": True
    }
    
    payload_v7 = {
        "url": url,
        "downloadMode": "audio",
        "audioFormat": "mp3",
    }

    for instance in COBALT_INSTANCES:
        try:
            logger.info(f"  Cobalt ({instance}): requesting...")
            
            # Try v11 (POST /) First using standard requests
            resp = requests.post(f"{instance}/", json=payload_v11, headers=headers, timeout=10)
            
            if resp.status_code != 200:
                # Fallback to v7/v10
                resp = requests.post(f"{instance}/api/json", json=payload_v7, headers=headers, timeout=10)

            if resp.status_code != 200:
                logger.warning(f"  Cobalt HTTP {resp.status_code}: {resp.text[:100]}")
                continue

            data = resp.json()
            status = data.get("status")

            if status == "error":
                logger.warning(f"  Cobalt error: {data.get('text', 'unknown')}")
                continue

            # Cobalt returns either a direct URL or a stream
            audio_url = data.get("url")
            if not audio_url:
                logger.warning("  Cobalt: no URL in response")
                continue

            title = "تسجيل صلاة"  # Cobalt doesn't always return title

            out_path = os.path.join(DOWNLOADS_DIR, f"{safe_name}.mp3")
            logger.info(f"  Cobalt: downloading audio...")

            dl_resp = requests.get(
                audio_url,
                headers={"User-Agent": headers["User-Agent"]},
                stream=True,
                timeout=60
            )

            if dl_resp.status_code == 200:
                with open(out_path, 'wb') as f:
                    for chunk in dl_resp.iter_content(chunk_size=65536):
                        f.write(chunk)

            if os.path.exists(out_path) and os.path.getsize(out_path) > 10240:
                sz = os.path.getsize(out_path) / 1048576
                logger.info(f"  ✅ Cobalt OK: ({sz:.1f} MB)")
                return {"path": out_path, "title": title}
            else:
                if os.path.exists(out_path):
                    os.remove(out_path)

        except Exception as e:
            logger.warning(f"  Cobalt {instance} failed: {type(e).__name__}")
            continue

    return None


# ═══════════════════════════════════════
#   Strategy 2: yt-dlp (Reliable with correct config)
# ═══════════════════════════════════════

def _get_cookie_file():
    cookies = os.environ.get("YOUTUBE_COOKIES", "").strip()
    if not cookies:
        return None
        
    # Railway dashboard often escapes literal newlines when pasting block text.
    if "\\n" in cookies and "\n" not in cookies:
        cookies = cookies.replace("\\n", "\n")
        
    try:
        fd, path = tempfile.mkstemp(suffix=".txt", prefix="yt_cookies_")
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(cookies)
        return path
    except Exception:
        return None


def _download_ytdlp(url: str, safe_name: str) -> dict:
    """Download audio via yt-dlp with two-pass strategy.
    
    Pass 1: tv/ios/android clients WITHOUT cookies (no JS challenge needed)
    Pass 2: web client WITH cookies (authenticated fallback)
    """
    yt_dlp = _get_yt_dlp()
    out_tmpl = os.path.join(DOWNLOADS_DIR, f"{safe_name}.%(ext)s")
    cookie_file = _get_cookie_file()
    po_token = os.environ.get("YT_PO_TOKEN", "").strip()

    base_opts = {
        "format": "ba[ext=m4a]/ba/b",
        "outtmpl": out_tmpl,
        "postprocessors": [
            {"key": "FFmpegExtractAudio", "preferredcodec": "mp3", "preferredquality": "192"}
        ],
        "quiet": True,
        "no_warnings": False,
        "http_headers": {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/131.0.0.0 Safari/537.36",
            "Accept-Language": "en-US,en;q=0.9,ar;q=0.8",
            "Sec-Fetch-Mode": "navigate",
        },
        "socket_timeout": 30,
        "retries": 3,
        "sleep_interval_requests": 1,
        "sleep_interval": 1,
    }

    # ── PASS 1: Unauthenticated (tv/ios/android — no JS challenge needed) ──
    if _is_youtube(url):
        pass1_opts = dict(base_opts)
        pass1_opts["extractor_args"] = {
            "youtube": {
                "player_client": ["tv", "ios", "android"],
                "player_skip": ["webpage", "configs", "js"],
            }
        }
        # Do NOT pass cookies here — ios/android skip when cookies are set
        try:
            logger.info(f"  yt-dlp Pass 1 (tv/ios/android, no cookies): {url[:60]}...")
            with yt_dlp.YoutubeDL(pass1_opts) as ydl:
                info = ydl.extract_info(url, download=True)
                title = info.get("title", "تسجيل صلاة")
                for ext in ("mp3", "m4a", "wav", "webm", "opus", "ogg"):
                    p = os.path.join(DOWNLOADS_DIR, f"{safe_name}.{ext}")
                    if os.path.exists(p) and os.path.getsize(p) > 10240:
                        sz = os.path.getsize(p) / 1048576
                        logger.info(f"  ✅ yt-dlp Pass 1 OK: {title} ({sz:.1f} MB)")
                        return {"path": p, "title": title}
        except Exception as e:
            logger.warning(f"  yt-dlp Pass 1 failed: {e}")

    # ── PASS 2: Authenticated web client (needs JS but has cookies) ──
    if cookie_file and _is_youtube(url):
        pass2_opts = dict(base_opts)
        pass2_opts["cookiefile"] = cookie_file
        ext_args = {
            "youtube": {
                "player_client": ["web"],
                "player_skip": ["configs"],
            }
        }
        if po_token:
            ext_args["youtube"]["po_token"] = [f"web+{po_token}"]
        pass2_opts["extractor_args"] = ext_args

        try:
            logger.info(f"  yt-dlp Pass 2 (web + cookies): {url[:60]}...")
            with yt_dlp.YoutubeDL(pass2_opts) as ydl:
                info = ydl.extract_info(url, download=True)
                title = info.get("title", "تسجيل صلاة")
                for ext in ("mp3", "m4a", "wav", "webm", "opus", "ogg"):
                    p = os.path.join(DOWNLOADS_DIR, f"{safe_name}.{ext}")
                    if os.path.exists(p) and os.path.getsize(p) > 10240:
                        sz = os.path.getsize(p) / 1048576
                        logger.info(f"  ✅ yt-dlp Pass 2 OK: {title} ({sz:.1f} MB)")
                        return {"path": p, "title": title}
        except Exception as e:
            logger.warning(f"  yt-dlp Pass 2 failed: {e}")

    # ── PASS 3: Non-YouTube URLs (generic yt-dlp) ──
    if not _is_youtube(url):
        try:
            logger.info(f"  yt-dlp generic: {url[:60]}...")
            with yt_dlp.YoutubeDL(base_opts) as ydl:
                info = ydl.extract_info(url, download=True)
                title = info.get("title", "تسجيل صلاة")
                for ext in ("mp3", "m4a", "wav", "webm", "opus", "ogg"):
                    p = os.path.join(DOWNLOADS_DIR, f"{safe_name}.{ext}")
                    if os.path.exists(p) and os.path.getsize(p) > 10240:
                        sz = os.path.getsize(p) / 1048576
                        logger.info(f"  ✅ yt-dlp OK: {title} ({sz:.1f} MB)")
                        return {"path": p, "title": title}
        except Exception as e:
            logger.warning(f"  yt-dlp failed: {e}")

    # Cleanup cookie file
    if cookie_file and os.path.exists(cookie_file):
        try:
            os.remove(cookie_file)
        except OSError:
            pass

    return None


# ═══════════════════════════════════════
#   Strategy 3: pytubefix (Direct native)
# ═══════════════════════════════════════

def _download_pytubefix(url: str, safe_name: str) -> dict:
    """Download audio via pytubefix with multi-client fallback."""
    try:
        YouTube = _get_pytubefix()
        
        # TV_EMBED and ANDROID_MUSIC are often blocked. Try these:
        clients = ['ANDROID_VR', 'WEB', 'ANDROID']
        audio_stream = None
        yt_title = "تسجيل صلاة"
        
        for client in clients:
            try:
                logger.info(f"  pytubefix: trying client {client}...")
                yt = YouTube(url, client=client, use_oauth=False, allow_oauth_cache=False)
                audio_stream = yt.streams.filter(only_audio=True).order_by('abr').desc().first()
                if audio_stream:
                    yt_title = yt.title
                    break
            except Exception as e:
                logger.debug(f"  pytubefix client {client} failed: {type(e).__name__}")
                continue


        if not audio_stream:
            logger.warning("  pytubefix: No audio stream found with any client.")
            return None

        out_path = os.path.join(DOWNLOADS_DIR, f"{safe_name}.mp3")
        logger.info(f"  pytubefix: downloading {yt_title}...")
        audio_stream.download(output_path=DOWNLOADS_DIR, filename=f"{safe_name}.mp3")

        if os.path.exists(out_path) and os.path.getsize(out_path) > 10240:
            sz = os.path.getsize(out_path) / 1048576
            logger.info(f"  ✅ pytubefix OK: {yt_title} ({sz:.1f} MB)")
            return {"path": out_path, "title": yt_title}
        else:
            if os.path.exists(out_path):
                os.remove(out_path)

    except Exception as e:
        logger.warning(f"  pytubefix failed: {e}")

    return None


# ═══════════════════════════════════════
#   Strategy 4: PIPED API (YouTube Frontend alternative)
# ═══════════════════════════════════════

PIPED_INSTANCES = [
    'https://pipedapi.kavin.rocks',
    'https://pipedapi.smnz.de',
    'https://pipedapi.adminforge.de',
    'https://api.piped.privacydev.net',
    'https://pipedapi.in.projectsegfau.lt',
    'https://watchapi.whatever.social',
    'https://piped-api.garudalinux.org',
    'https://pipedapi.lunar.icu'
]

def _download_piped(url: str, safe_name: str) -> dict:
    """Download audio via Piped API."""
    video_id = _extract_video_id(url)
    if not video_id:
        return None

    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/131.0.0.0 Safari/537.36",
    }

    for instance in PIPED_INSTANCES:
        try:
            logger.info(f"  Piped ({instance}): requesting...")
            resp = requests.get(f"{instance}/streams/{video_id}", headers=headers, timeout=10)
            
            if resp.status_code != 200:
                logger.warning(f"  Piped HTTP {resp.status_code}")
                continue

            data = resp.json()
            title = data.get('title', 'تسجيل صلاة')
            audio_streams = data.get('audioStreams', [])
            
            if not audio_streams:
                logger.warning("  Piped: no audio streams found")
                continue

            # Get best quality M4A or MP3
            best_stream = max(audio_streams, key=lambda x: x.get('bitrate', 0))
            audio_url = best_stream.get('url')
            
            if not audio_url:
                continue

            out_path = os.path.join(DOWNLOADS_DIR, f"{safe_name}.mp3")
            logger.info(f"  Piped: downloading audio...")

            dl_resp = requests.get(audio_url, headers=headers, stream=True, timeout=60)

            if dl_resp.status_code == 200:
                with open(out_path, 'wb') as f:
                    for chunk in dl_resp.iter_content(chunk_size=65536):
                        if chunk:
                            f.write(chunk)

            if os.path.exists(out_path) and os.path.getsize(out_path) > 10240:
                sz = os.path.getsize(out_path) / 1048576
                logger.info(f"  ✅ Piped OK: {title[:20]} ({sz:.1f} MB)")
                return {"path": out_path, "title": title}
            else:
                if os.path.exists(out_path):
                    os.remove(out_path)

        except Exception as e:
            logger.warning(f"  Piped {instance} failed: {type(e).__name__}")
            continue

    return None

# ═══════════════════════════════════════
#   Strategy 5: INVIDIOUS API
# ═══════════════════════════════════════

INVIDIOUS_INSTANCES = [
    'https://invidious.flokinet.to',
    'https://inv.tux.pizza',
    'https://invidious.projectsegfau.lt',
    'https://invidious.protokolla.fi',
    'https://vid.priv.au',
    'https://invidious.perennialte.ch',
    'https://yt.artemislena.eu'
]

def _download_invidious(url: str, safe_name: str) -> dict:
    video_id = _extract_video_id(url)
    if not video_id:
        return None

    headers = {"User-Agent": "Mozilla/5.0"}

    for instance in INVIDIOUS_INSTANCES:
        try:
            logger.info(f"  Invidious ({instance}): requesting...")
            resp = requests.get(f"{instance}/api/v1/videos/{video_id}", headers=headers, timeout=10)
            if resp.status_code != 200:
                continue

            data = resp.json()
            title = data.get("title", "تسجيل صلاة")
            fmts = data.get("adaptiveFormats", [])
            audio_fmts = [f for f in fmts if f.get("type", "").startswith("audio/")]
            
            if not audio_fmts:
                continue

            best_fmt = audio_fmts[-1]  # Highest bitrate usually at the end
            audio_url = best_fmt["url"]
            out_path = os.path.join(DOWNLOADS_DIR, f"{safe_name}.mp3")

            logger.info(f"  Invidious: downloading audio...")
            dl_resp = requests.get(audio_url, headers=headers, stream=True, timeout=60)

            if dl_resp.status_code == 200:
                with open(out_path, 'wb') as f:
                    for chunk in dl_resp.iter_content(chunk_size=65536):
                        f.write(chunk)

            if os.path.exists(out_path) and os.path.getsize(out_path) > 10240:
                sz = os.path.getsize(out_path) / 1048576
                logger.info(f"  ✅ Invidious OK: {title[:20]} ({sz:.1f} MB)")
                return {"path": out_path, "title": title}
            else:
                if os.path.exists(out_path):
                    os.remove(out_path)

        except Exception as e:
            logger.warning(f"  Invidious {instance} failed: {type(e).__name__}")
            continue

    return None

# ═══════════════════════════════════════
#   MAIN ENTRY POINT
# ═══════════════════════════════════════

def download_audio_from_url(url: str) -> dict:
    """
    Download audio from a URL using multiple fallback strategies.
    Supports: YouTube, SoundCloud, and any yt-dlp compatible URL.

    Returns: {"path": str, "title": str} or None
    """
    if not url or not url.startswith("http"):
        return None

    safe_name = uuid.uuid4().hex

    is_yt = _is_youtube(url)

    if is_yt:
        logger.info(f"=== YouTube Download: {url[:60]} ===")
        # If user provided YouTube Cookies via env vars, yt-dlp is our MOST powerful
        # and unblockable strategy since it simulates a real, logged-in user.
        # Try it FIRST before any blocked public APIs.
        has_cookies = bool(os.environ.get("YOUTUBE_COOKIES", "").strip())
        
        if has_cookies:
            logger.info("YOUTUBE_COOKIES detected! Prioritizing authenticated yt-dlp...")
            result = _download_ytdlp(url, safe_name)
            if result:
                return result
            logger.warning("Authenticated yt-dlp failed, falling back to public APIs...")

        logger.info("Strategy 1: Cobalt API")
        result = _download_cobalt(url, safe_name)
        if result:
            return result
            
        if not has_cookies: # Only try anonymous yt-dlp if authenticated one wasn't attempted or failed
            logger.info("Strategy 2: yt-dlp (Anonymous)")
            result = _download_ytdlp(url, safe_name)
            if result:
                return result

        logger.info("Strategy 3: pytubefix")
        result = _download_pytubefix(url, safe_name)
        if result:
            return result

        logger.info("Strategy 4: Piped API")
        result = _download_piped(url, safe_name)
        if result:
            return result
        
        logger.info("Strategy 5: Invidious API")
        result = _download_invidious(url, safe_name)
        if result:
            return result

        logger.error("All YouTube strategies failed!")
        return None
    else:
        # Non-YouTube URLs: use yt-dlp directly (supports SoundCloud, etc.)
        logger.info(f"=== Non-YouTube Download: {url[:60]} ===")

        logger.info("Strategy: yt-dlp (generic)")
        result = _download_ytdlp(url, safe_name)
        if result:
            return result

        logger.error("Download failed for non-YouTube URL")
        return None
