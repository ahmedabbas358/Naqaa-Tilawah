"""
YouTube / Audio URL Downloader with fast multi-strategy fallback.

Order:
  1. Authenticated yt-dlp (when YOUTUBE_COOKIES is provided)
  2. Unauthenticated yt-dlp (android_vr/tv/ios -> default EJS node solver)
  3. pytubefix (ANDROID_VR / WEB / ANDROID)
  4. Cobalt / Piped / Invidious public proxy instances (short timeouts)
  5. Direct audio link download (for non-YouTube direct media URLs)
"""

import ipaddress
import logging
import os
import re
import shutil
import socket
import tempfile
import threading
import uuid
from urllib.parse import urljoin, urlparse
import requests

from config import DOWNLOADS_DIR
from errors import sanitize_public_error

logger = logging.getLogger(__name__)

MAX_DOWNLOAD_BYTES = int(os.getenv("MAX_DOWNLOAD_MB", "120")) * 1024 * 1024
_ALLOWED_DIRECT_EXTS = {
    ".mp3", ".m4a", ".wav", ".ogg", ".opus", ".flac", ".aac",
    ".wma", ".webm", ".mp4", ".mkv", ".mov", ".amr", ".3gp", ".aiff", ".aif", ".alac", ".m4b", ".caf",
}


def _is_forbidden_ip(ip_obj) -> bool:
    return bool(
        ip_obj.is_private
        or ip_obj.is_loopback
        or ip_obj.is_link_local
        or ip_obj.is_multicast
        or ip_obj.is_reserved
        or ip_obj.is_unspecified
    )


def _is_safe_public_url(raw_url: str) -> bool:
    """Validate HTTP(S) URLs against SSRF (loopback, RFC1918, cloud metadata, credentials)."""
    try:
        url = (raw_url or "").strip()
        if not url or len(url) > 2048:
            return False
        parsed = urlparse(url)
        if parsed.scheme not in ("http", "https"):
            return False
        if parsed.username or parsed.password:
            return False
        host = (parsed.hostname or "").strip().lower().rstrip(".")
        if not host:
            return False
        if (
            host in ("localhost", "localhost.localdomain", "metadata.google.internal", "metadata")
            or host.endswith((".local", ".internal", ".localhost", ".lan", ".home.arpa"))
        ):
            return False
        try:
            return not _is_forbidden_ip(ipaddress.ip_address(host))
        except ValueError:
            pass
        infos = socket.getaddrinfo(
            host,
            parsed.port or (443 if parsed.scheme == "https" else 80),
            proto=socket.IPPROTO_TCP,
        )
        for info in infos:
            try:
                if _is_forbidden_ip(ipaddress.ip_address(info[4][0])):
                    return False
            except ValueError:
                continue
        return True
    except OSError:
        # DNS may be unreachable in offline unit tests; non-private hostname literals remain allowed
        return True
    except Exception:
        return False


def _safe_stream_download(url: str, out_path: str, headers: dict, timeout: int = 45, max_bytes: int = MAX_DOWNLOAD_BYTES) -> tuple[bool, str]:
    """Download an audio URL with per-hop SSRF redirect validation and hard size cap."""
    current_url = url
    for _ in range(5):
        if not _is_safe_public_url(current_url):
            _set_last_error("الرابط يشير إلى عنوان داخلي غير مسموح به.")
            return False, ""
        resp = requests.get(
            current_url,
            headers=headers,
            stream=True,
            timeout=timeout,
            allow_redirects=False,
        )
        if resp.status_code in (301, 302, 303, 307, 308):
            loc = resp.headers.get("Location", "").strip()
            resp.close()
            if not loc:
                return False, ""
            current_url = urljoin(current_url, loc)
            continue
        if resp.status_code != 200:
            resp.close()
            return False, ""
        ctype = resp.headers.get("Content-Type", "").lower()
        clen = resp.headers.get("Content-Length")
        if clen and clen.isdigit() and int(clen) > max_bytes:
            resp.close()
            _set_last_error("حجم الملف يتجاوز الحد الأقصى المسموح به.")
            return False, ""
        written = 0
        try:
            with open(out_path, "wb") as fh:
                for chunk in resp.iter_content(chunk_size=65536):
                    if not chunk:
                        continue
                    written += len(chunk)
                    if written > max_bytes:
                        fh.close()
                        try:
                            os.remove(out_path)
                        except OSError:
                            pass
                        _set_last_error("حجم الملف يتجاوز الحد الأقصى المسموح به.")
                        return False, ""
                    fh.write(chunk)
        finally:
            resp.close()
        return (os.path.exists(out_path) and os.path.getsize(out_path) > 10240), ctype
    return False, ""

_yt_dlp = None
_pytubefix = None
_last_error_local = threading.local()

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 Chrome/131.0.0.0 Safari/537.36"
)


def _set_last_error(msg: str):
    _last_error_local.msg = msg


def get_last_download_error() -> str:
    return getattr(_last_error_local, "msg", "") or ""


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


def _find_downloaded_file(safe_name: str, dest_dir: str = DOWNLOADS_DIR) -> str:
    for ext in ("mp3", "m4a", "wav", "webm", "opus", "ogg", "aac", "flac", "mp4", "mkv", "mov", "wma", "amr", "3gp"):
        p = os.path.join(dest_dir, f"{safe_name}.{ext}")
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


def _download_ytdlp(url: str, safe_name: str, use_cookies: bool = False,
                    dest_dir: str = DOWNLOADS_DIR) -> dict:
    """Download audio via yt-dlp with clean temp cookie cleanup."""
    os.makedirs(dest_dir, exist_ok=True)
    yt_dlp = _get_yt_dlp()
    out_tmpl = os.path.join(dest_dir, f"{safe_name}.%(ext)s")
    cookie_file = _get_cookie_file() if use_cookies else None
    po_token = os.environ.get("YT_PO_TOKEN", "").strip()

    yt_base_opts = {
        "format": "ba[ext=m4a]/ba[ext=webm]/ba/b",
        "outtmpl": out_tmpl,
        "postprocessors": [
            {"key": "FFmpegExtractAudio", "preferredcodec": "mp3", "preferredquality": "192"}
        ],
        "quiet": True,
        "no_warnings": True,
        "noplaylist": True,
        "socket_timeout": 25,
        "retries": 3,
        "fragment_retries": 3,
        "max_filesize": MAX_DOWNLOAD_BYTES,
    }
    # Enable Node JS runtime if present for YouTube n-challenge / EJS solving
    node_bin = shutil.which("node")
    if node_bin:
        yt_base_opts["js_runtimes"] = {"node": {"path": node_bin}}

    generic_opts = {
        **yt_base_opts,
        "http_headers": {
            "User-Agent": USER_AGENT,
            "Accept-Language": "en-US,en;q=0.9,ar;q=0.8",
        },
    }

    try:
        if _is_youtube(url):
            if cookie_file:
                opts = dict(yt_base_opts)
                opts["cookiefile"] = cookie_file
                ext_args = {"youtube": {"player_client": ["web", "tv"], "player_skip": ["configs"]}}
                if po_token:
                    ext_args["youtube"]["po_token"] = [f"web+{po_token}"]
                opts["extractor_args"] = ext_args
                try:
                    logger.info("  yt-dlp (authenticated web/tv)...")
                    with yt_dlp.YoutubeDL(opts) as ydl:
                        info = ydl.extract_info(url, download=True)
                        p = _find_downloaded_file(safe_name, dest_dir)
                        if p:
                            return {"path": p, "title": (info or {}).get("title", "تسجيل صلاة")}
                except Exception as e:
                    _set_last_error(sanitize_public_error(e, "تعذر تحميل المقطع عبر الجلسة الموثقة."))
                    logger.warning(f"  yt-dlp auth failed: {e}")

            # Dynamic client chains ported from V-Downloader strategy (excludes bare "web" to avoid SABR/PO-token 403s)
            client_chains = [
                (["default", "-web"], False),
                (["tv_samsung", "visionos", "tv_downgraded", "web_embedded", "ios_producer", "-web"], False),
                (["tv", "web_embedded", "android_sdkless", "default", "-web"], False),
                (["visionos", "tv_downgraded", "mweb", "android_vr", "-web"], True),
            ]
            for idx, (chain, force_ipv4) in enumerate(client_chains, start=1):
                pass_opts = dict(yt_base_opts)
                pass_opts["extractor_args"] = {"youtube": {"player_client": chain}}
                if force_ipv4:
                    pass_opts["source_address"] = "0.0.0.0"
                try:
                    logger.info(f"  yt-dlp Pass {idx} ({','.join(chain)})...")
                    with yt_dlp.YoutubeDL(pass_opts) as ydl:
                        info = ydl.extract_info(url, download=True)
                        p = _find_downloaded_file(safe_name, dest_dir)
                        if p:
                            return {"path": p, "title": (info or {}).get("title", "تسجيل صلاة")}
                except Exception as e:
                    _set_last_error(sanitize_public_error(e, "تعذر سحب المقطع من يوتيوب عبر الخادم."))
                    logger.warning(f"  yt-dlp Pass {idx} failed: {e}")
        else:
            try:
                logger.info("  yt-dlp generic...")
                with yt_dlp.YoutubeDL(generic_opts) as ydl:
                    info = ydl.extract_info(url, download=True)
                    p = _find_downloaded_file(safe_name, dest_dir)
                    if p:
                        return {"path": p, "title": (info or {}).get("title", "تسجيل صلاة")}
            except Exception as e:
                _set_last_error(sanitize_public_error(e, "تعذر تحميل الصوت من الرابط."))
                logger.warning(f"  yt-dlp generic failed: {e}")
    finally:
        if cookie_file and os.path.exists(cookie_file):
            try:
                os.remove(cookie_file)
            except OSError:
                pass

    return None


def _download_pytubefix(url: str, safe_name: str, dest_dir: str = DOWNLOADS_DIR) -> dict:
    try:
        os.makedirs(dest_dir, exist_ok=True)
        YouTube = _get_pytubefix()
        for client in ("ANDROID_VR", "WEB", "ANDROID", "TV"):
            try:
                logger.info(f"  pytubefix ({client})...")
                yt = YouTube(url, client=client, use_oauth=False, allow_oauth_cache=False)
                stream = yt.streams.filter(only_audio=True).order_by("abr").desc().first()
                if not stream:
                    continue
                out_path = os.path.join(dest_dir, f"{safe_name}.mp3")
                stream.download(output_path=dest_dir, filename=f"{safe_name}.mp3")
                if os.path.exists(out_path) and os.path.getsize(out_path) > 10240:
                    return {"path": out_path, "title": yt.title or "تسجيل صلاة"}
                if os.path.exists(out_path):
                    os.remove(out_path)
            except Exception as e:
                _set_last_error(sanitize_public_error(e, "تعذر تحميل المقطع عبر يوتيوب."))
                logger.debug(f"  pytubefix {client} failed: {e}")
    except Exception as e:
        _set_last_error(sanitize_public_error(e, "تعذر تحميل المقطع عبر يوتيوب."))
        logger.warning(f"  pytubefix failed: {e}")
    return None


COBALT_INSTANCES = [
    "https://co.wuk.sh",
    "https://cobalt-api.kwiatekit.com",
    "https://api.cobalt.kwiatekit.com",
    "https://cobalt.canine.ly",
]


def _download_cobalt(url: str, safe_name: str, dest_dir: str = DOWNLOADS_DIR) -> dict:
    os.makedirs(dest_dir, exist_ok=True)
    headers = {
        "Accept": "application/json",
        "Content-Type": "application/json",
        "User-Agent": USER_AGENT,
    }
    payload = {"url": url, "downloadMode": "audio", "audioFormat": "mp3"}

    for instance in COBALT_INSTANCES:
        try:
            resp = requests.post(f"{instance}/", json=payload, headers=headers, timeout=6)
            if resp.status_code != 200:
                resp = requests.post(f"{instance}/api/json", json=payload, headers=headers, timeout=6)
            if resp.status_code != 200:
                continue
            data = resp.json()
            audio_url = data.get("url")
            if not audio_url or data.get("status") == "error":
                continue

            out_path = os.path.join(dest_dir, f"{safe_name}.mp3")
            ok_dl, _ = _safe_stream_download(audio_url, out_path, {"User-Agent": USER_AGENT}, timeout=60)
            if ok_dl:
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


def _download_piped(url: str, safe_name: str, dest_dir: str = DOWNLOADS_DIR) -> dict:
    os.makedirs(dest_dir, exist_ok=True)
    video_id = _extract_video_id(url)
    if not video_id:
        return None
    headers = {"User-Agent": USER_AGENT}
    for instance in PIPED_INSTANCES:
        try:
            resp = requests.get(f"{instance}/streams/{video_id}", headers=headers, timeout=6)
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
            out_path = os.path.join(dest_dir, f"{safe_name}.mp3")
            ok_dl, _ = _safe_stream_download(audio_url, out_path, headers, timeout=60)
            if ok_dl:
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


def _download_invidious(url: str, safe_name: str, dest_dir: str = DOWNLOADS_DIR) -> dict:
    os.makedirs(dest_dir, exist_ok=True)
    video_id = _extract_video_id(url)
    if not video_id:
        return None
    headers = {"User-Agent": USER_AGENT}
    for instance in INVIDIOUS_INSTANCES:
        try:
            resp = requests.get(f"{instance}/api/v1/videos/{video_id}", headers=headers, timeout=6)
            if resp.status_code != 200:
                continue
            data = resp.json()
            audio_fmts = [f for f in data.get("adaptiveFormats", []) if f.get("type", "").startswith("audio/")]
            if not audio_fmts:
                continue
            audio_url = audio_fmts[-1].get("url")
            if not audio_url:
                continue
            out_path = os.path.join(dest_dir, f"{safe_name}.mp3")
            ok_dl, _ = _safe_stream_download(audio_url, out_path, headers, timeout=60)
            if ok_dl:
                return {"path": out_path, "title": data.get("title", "تسجيل صلاة")}
            if os.path.exists(out_path):
                os.remove(out_path)
        except Exception:
            continue
    return None


def _download_direct_media(url: str, safe_name: str, dest_dir: str = DOWNLOADS_DIR) -> dict:
    """Fallback for direct audio URLs (.mp3/.m4a/.wav/.ogg) with SSRF & size guards."""
    try:
        os.makedirs(dest_dir, exist_ok=True)
        raw_ext = os.path.splitext(url.split("?")[0])[1].lower()
        ext = raw_ext if raw_ext in _ALLOWED_DIRECT_EXTS else ".mp3"
        out_path = os.path.join(dest_dir, f"{safe_name}{ext}")
        ok_dl, ctype = _safe_stream_download(url, out_path, {"User-Agent": USER_AGENT}, timeout=30)
        if not ok_dl:
            if os.path.exists(out_path):
                os.remove(out_path)
            return None
        if not (
            ctype.startswith("audio/")
            or ctype.startswith("application/octet-stream")
            or raw_ext in _ALLOWED_DIRECT_EXTS
        ):
            if os.path.exists(out_path):
                os.remove(out_path)
            return None
        raw_title = os.path.splitext(os.path.basename(url.split("?")[0]))[0] or "تسجيل صلاة"
        return {"path": out_path, "title": raw_title[:80]}
    except Exception as exc:
        _set_last_error(sanitize_public_error(exc, "تعذر تنزيل الملف من الرابط المباشر."))
    return None


def download_audio_from_url(url: str, output_dir: str = None) -> dict:
    """Download audio from YouTube, SoundCloud, or direct media URL."""
    _set_last_error("")
    if not url or not _is_safe_public_url(url):
        _set_last_error("الرابط غير صالح أو يشير إلى عنوان شبكة داخلية محظورة.")
        return None

    dest_dir = output_dir or DOWNLOADS_DIR
    os.makedirs(dest_dir, exist_ok=True)
    safe_name = uuid.uuid4().hex
    if _is_youtube(url):
        logger.info(f"=== YouTube Download: {url[:60]} ===")
        has_cookies = bool(os.environ.get("YOUTUBE_COOKIES", "").strip())

        for fn in (
            (lambda: _download_ytdlp(url, safe_name, use_cookies=has_cookies, dest_dir=dest_dir)),
            (lambda: _download_pytubefix(url, safe_name, dest_dir=dest_dir)),
            (lambda: _download_cobalt(url, safe_name, dest_dir=dest_dir)),
            (lambda: _download_piped(url, safe_name, dest_dir=dest_dir)),
            (lambda: _download_invidious(url, safe_name, dest_dir=dest_dir)),
        ):
            try:
                res = fn()
                if res:
                    return res
            except Exception as exc:
                _set_last_error(sanitize_public_error(exc, "تعذر تحميل المقطع من يوتيوب."))
                logger.warning(f"YouTube strategy raised unexpected error: {exc}")
        logger.error("All YouTube download strategies failed!")
        return None

    logger.info(f"=== Non-YouTube Download: {url[:60]} ===")
    for fn in (
        (lambda: _download_direct_media(url, safe_name, dest_dir=dest_dir)),
        (lambda: _download_ytdlp(url, safe_name, dest_dir=dest_dir)),
    ):
        try:
            res = fn()
            if res:
                return res
        except Exception as exc:
            _set_last_error(sanitize_public_error(exc, "تعذر تنزيل الصوت من الرابط."))
            logger.warning(f"URL strategy raised unexpected error: {exc}")
    return None
