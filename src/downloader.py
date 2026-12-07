"""
YouTube / Audio URL Downloader with fast multi-strategy fallback.

Order:
  1. Authenticated yt-dlp (when YOUTUBE_COOKIES is provided)
  2. Unauthenticated yt-dlp (android_vr/tv/ios -> default EJS node solver)
  3. pytubefix (ANDROID_VR / WEB / ANDROID)
  4. Cobalt / Piped / Invidious public proxy instances (short timeouts)
  5. Direct audio link download (for non-YouTube direct media URLs)
"""

import logging
import os
import re
import tempfile
import uuid
import requests

from config import DOWNLOADS_DIR

logger = logging.getLogger(__name__)

_yt_dlp = None
_pytubefix = None

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 Chrome/131.0.0.0 Safari/537.36"
)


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


def _extract_video_id(url: str) -> str:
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
    return ""


def _is_youtube(url: str) -> bool:
    return bool(re.search(r'(?:youtube\.com|youtu\.be)', url, re.IGNORECASE))


def _find_downloaded_file(safe_name: str) -> str:
    for ext in ("mp3", "m4a", "wav", "webm", "opus", "ogg", "aac"):
        p = os.path.join(DOWNLOADS_DIR, f"{safe_name}.{ext}")
        if os.path.exists(p) and os.path.getsize(p) > 10240:
            return p
    return ""


def _get_cookie_file():
    cookies = os.environ.get("YOUTUBE_COOKIES", "").strip()
    if not cookies:
        return None
    if "\\n" in cookies and "\n" not in cookies:
        cookies = cookies.replace("\\n", "\n")
    try:
        fd, path = tempfile.mkstemp(suffix=".txt", prefix="yt_cookies_")
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(cookies)
        return path
    except Exception:
        return None


def _download_ytdlp(url: str, safe_name: str, use_cookies: bool = False) -> dict:
    """Download audio via yt-dlp with clean temp cookie cleanup."""
    yt_dlp = _get_yt_dlp()
    out_tmpl = os.path.join(DOWNLOADS_DIR, f"{safe_name}.%(ext)s")
    cookie_file = _get_cookie_file() if use_cookies else None
    po_token = os.environ.get("YT_PO_TOKEN", "").strip()

    base_opts = {
        "format": "ba[ext=m4a]/ba/b",
        "outtmpl": out_tmpl,
        "postprocessors": [
            {"key": "FFmpegExtractAudio", "preferredcodec": "mp3", "preferredquality": "192"}
        ],
        "quiet": True,
        "no_warnings": True,
        "noplaylist": True,
        "http_headers": {
            "User-Agent": USER_AGENT,
            "Accept-Language": "en-US,en;q=0.9,ar;q=0.8",
        },
        "socket_timeout": 25,
        "retries": 2,
    }

    try:
        if _is_youtube(url):
            if cookie_file:
                opts = dict(base_opts)
                opts["cookiefile"] = cookie_file
                ext_args = {"youtube": {"player_client": ["web", "tv"], "player_skip": ["configs"]}}
                if po_token:
                    ext_args["youtube"]["po_token"] = [f"web+{po_token}"]
                opts["extractor_args"] = ext_args
                try:
                    logger.info("  yt-dlp (authenticated web/tv)...")
                    with yt_dlp.YoutubeDL(opts) as ydl:
                        info = ydl.extract_info(url, download=True)
                        p = _find_downloaded_file(safe_name)
                        if p:
                            return {"path": p, "title": (info or {}).get("title", "تسجيل صلاة")}
                except Exception as e:
                    logger.warning(f"  yt-dlp auth failed: {e}")

            # Pass 1: Mobile/TV clients (fast, minimal JS challenge)
            pass1 = dict(base_opts)
            pass1["extractor_args"] = {
                "youtube": {
                    "player_client": ["android_vr", "tv", "ios"],
                    "player_skip": ["webpage", "configs", "js"],
                }
            }
            try:
                logger.info("  yt-dlp Pass 1 (android_vr/tv/ios)...")
                with yt_dlp.YoutubeDL(pass1) as ydl:
                    info = ydl.extract_info(url, download=True)
                    p = _find_downloaded_file(safe_name)
                    if p:
                        return {"path": p, "title": (info or {}).get("title", "تسجيل صلاة")}
            except Exception as e:
                logger.warning(f"  yt-dlp Pass 1 failed: {e}")

            # Pass 2: Default yt-dlp with Node EJS solver
            try:
                logger.info("  yt-dlp Pass 2 (default EJS)...")
                with yt_dlp.YoutubeDL(dict(base_opts)) as ydl:
                    info = ydl.extract_info(url, download=True)
                    p = _find_downloaded_file(safe_name)
                    if p:
                        return {"path": p, "title": (info or {}).get("title", "تسجيل صلاة")}
            except Exception as e:
                logger.warning(f"  yt-dlp Pass 2 failed: {e}")
        else:
            try:
                logger.info("  yt-dlp generic...")
                with yt_dlp.YoutubeDL(dict(base_opts)) as ydl:
                    info = ydl.extract_info(url, download=True)
                    p = _find_downloaded_file(safe_name)
                    if p:
                        return {"path": p, "title": (info or {}).get("title", "تسجيل صلاة")}
            except Exception as e:
                logger.warning(f"  yt-dlp generic failed: {e}")
    finally:
        if cookie_file and os.path.exists(cookie_file):
            try:
                os.remove(cookie_file)
            except OSError:
                pass

    return None


def _download_pytubefix(url: str, safe_name: str) -> dict:
    try:
        YouTube = _get_pytubefix()
        for client in ("ANDROID_VR", "WEB", "ANDROID"):
            try:
                logger.info(f"  pytubefix ({client})...")
                yt = YouTube(url, client=client, use_oauth=False, allow_oauth_cache=False)
                stream = yt.streams.filter(only_audio=True).order_by("abr").desc().first()
                if not stream:
                    continue
                out_path = os.path.join(DOWNLOADS_DIR, f"{safe_name}.mp3")
                stream.download(output_path=DOWNLOADS_DIR, filename=f"{safe_name}.mp3")
                if os.path.exists(out_path) and os.path.getsize(out_path) > 10240:
                    return {"path": out_path, "title": yt.title or "تسجيل صلاة"}
                if os.path.exists(out_path):
                    os.remove(out_path)
            except Exception as e:
                logger.debug(f"  pytubefix {client} failed: {e}")
    except Exception as e:
        logger.warning(f"  pytubefix failed: {e}")
    return None


COBALT_INSTANCES = [
    "https://co.wuk.sh",
    "https://cobalt-api.kwiatekit.com",
    "https://api.cobalt.kwiatekit.com",
    "https://cobalt.canine.ly",
]


def _download_cobalt(url: str, safe_name: str) -> dict:
    headers = {
        "Accept": "application/json",
        "Content-Type": "application/json",
        "User-Agent": USER_AGENT,
    }
    payload = {"url": url, "downloadMode": "audio", "audioFormat": "mp3"}

    for instance in COBALT_INSTANCES:
        try:
            resp = requests.post(f"{instance}/", json=payload, headers=headers, timeout=5)
            if resp.status_code != 200:
                resp = requests.post(f"{instance}/api/json", json=payload, headers=headers, timeout=5)
            if resp.status_code != 200:
                continue
            data = resp.json()
            audio_url = data.get("url")
            if not audio_url or data.get("status") == "error":
                continue

            out_path = os.path.join(DOWNLOADS_DIR, f"{safe_name}.mp3")
            dl_resp = requests.get(audio_url, headers={"User-Agent": USER_AGENT}, stream=True, timeout=60)
            if dl_resp.status_code == 200:
                with open(out_path, "wb") as f:
                    for chunk in dl_resp.iter_content(chunk_size=65536):
                        if chunk:
                            f.write(chunk)
            if os.path.exists(out_path) and os.path.getsize(out_path) > 10240:
                title = data.get("filename") or "تسجيل صلاة"
                return {"path": out_path, "title": os.path.splitext(title)[0]}
            if os.path.exists(out_path):
                os.remove(out_path)
        except Exception:
            continue
    return None


PIPED_INSTANCES = [
    "https://pipedapi.kavin.rocks",
    "https://pipedapi.adminforge.de",
    "https://api.piped.privacydev.net",
    "https://watchapi.whatever.social",
]


def _download_piped(url: str, safe_name: str) -> dict:
    video_id = _extract_video_id(url)
    if not video_id:
        return None
    headers = {"User-Agent": USER_AGENT}
    for instance in PIPED_INSTANCES:
        try:
            resp = requests.get(f"{instance}/streams/{video_id}", headers=headers, timeout=5)
            if resp.status_code != 200:
                continue
            data = resp.json()
            audio_streams = data.get("audioStreams", [])
            if not audio_streams:
                continue
            best = max(audio_streams, key=lambda x: x.get("bitrate", 0))
            audio_url = best.get("url")
            if not audio_url:
                continue
            out_path = os.path.join(DOWNLOADS_DIR, f"{safe_name}.mp3")
            dl = requests.get(audio_url, headers=headers, stream=True, timeout=60)
            if dl.status_code == 200:
                with open(out_path, "wb") as f:
                    for chunk in dl.iter_content(chunk_size=65536):
                        if chunk:
                            f.write(chunk)
            if os.path.exists(out_path) and os.path.getsize(out_path) > 10240:
                return {"path": out_path, "title": data.get("title", "تسجيل صلاة")}
            if os.path.exists(out_path):
                os.remove(out_path)
        except Exception:
            continue
    return None


INVIDIOUS_INSTANCES = [
    "https://inv.tux.pizza",
    "https://invidious.protokolla.fi",
    "https://invidious.perennialte.ch",
    "https://yt.artemislena.eu",
]


def _download_invidious(url: str, safe_name: str) -> dict:
    video_id = _extract_video_id(url)
    if not video_id:
        return None
    headers = {"User-Agent": USER_AGENT}
    for instance in INVIDIOUS_INSTANCES:
        try:
            resp = requests.get(f"{instance}/api/v1/videos/{video_id}", headers=headers, timeout=5)
            if resp.status_code != 200:
                continue
            data = resp.json()
            audio_fmts = [f for f in data.get("adaptiveFormats", []) if f.get("type", "").startswith("audio/")]
            if not audio_fmts:
                continue
            audio_url = audio_fmts[-1].get("url")
            if not audio_url:
                continue
            out_path = os.path.join(DOWNLOADS_DIR, f"{safe_name}.mp3")
            dl = requests.get(audio_url, headers=headers, stream=True, timeout=60)
            if dl.status_code == 200:
                with open(out_path, "wb") as f:
                    for chunk in dl.iter_content(chunk_size=65536):
                        if chunk:
                            f.write(chunk)
            if os.path.exists(out_path) and os.path.getsize(out_path) > 10240:
                return {"path": out_path, "title": data.get("title", "تسجيل صلاة")}
            if os.path.exists(out_path):
                os.remove(out_path)
        except Exception:
            continue
    return None


def _download_direct_media(url: str, safe_name: str) -> dict:
    """Fallback for direct audio URLs (.mp3/.m4a/.wav/.ogg)."""
    try:
        resp = requests.get(url, headers={"User-Agent": USER_AGENT}, stream=True, timeout=30)
        if resp.status_code != 200:
            return None
        ctype = resp.headers.get("Content-Type", "").lower()
        ext = os.path.splitext(url.split("?")[0])[1].lower()
        if not (ctype.startswith("audio/") or ext in (".mp3", ".m4a", ".wav", ".ogg", ".opus", ".flac")):
            return None
        if not ext or len(ext) > 5:
            ext = ".mp3"
        out_path = os.path.join(DOWNLOADS_DIR, f"{safe_name}{ext}")
        with open(out_path, "wb") as f:
            for chunk in resp.iter_content(chunk_size=65536):
                if chunk:
                    f.write(chunk)
        if os.path.exists(out_path) and os.path.getsize(out_path) > 10240:
            raw_title = os.path.splitext(os.path.basename(url.split("?")[0]))[0] or "تسجيل صلاة"
            return {"path": out_path, "title": raw_title}
        if os.path.exists(out_path):
            os.remove(out_path)
    except Exception:
        pass
    return None


def download_audio_from_url(url: str) -> dict:
    """Download audio from YouTube, SoundCloud, or direct media URL."""
    if not url or not url.startswith("http"):
        return None

    safe_name = uuid.uuid4().hex
    if _is_youtube(url):
        logger.info(f"=== YouTube Download: {url[:60]} ===")
        has_cookies = bool(os.environ.get("YOUTUBE_COOKIES", "").strip())

        for fn in (
            (lambda: _download_ytdlp(url, safe_name, use_cookies=has_cookies)),
            (lambda: _download_pytubefix(url, safe_name)),
            (lambda: _download_cobalt(url, safe_name)),
            (lambda: _download_piped(url, safe_name)),
            (lambda: _download_invidious(url, safe_name)),
        ):
            res = fn()
            if res:
                return res
        logger.error("All YouTube download strategies failed!")
        return None

    logger.info(f"=== Non-YouTube Download: {url[:60]} ===")
    return _download_ytdlp(url, safe_name) or _download_direct_media(url, safe_name)
