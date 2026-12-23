"""
Multi-Cloud File Storage Layer:
  1. S3-Compatible Object Storage (Cloudflare R2 / AWS S3 / Backblaze B2 / MinIO / Supabase)
     via zero-dependency AWS Signature Version 4 (`STORAGE_PROVIDER=s3` or S3 env vars)
  2. Vercel Blob REST API (`BLOB_READ_WRITE_TOKEN`)
  3. Local Workspace Disk fallback (`output/app_jobs/`)
"""

import datetime
import hashlib
import hmac
import logging
import os
import shutil
from typing import Optional
from urllib.parse import quote, urlparse
import uuid

import requests

from config import OUTPUT_DIR, OUTPUT_FORMAT_PRESETS

logger = logging.getLogger(__name__)

APP_JOBS_DIR = os.path.join(OUTPUT_DIR, "app_jobs")
os.makedirs(APP_JOBS_DIR, exist_ok=True)


def _s3_config() -> Optional[dict]:
    endpoint = os.getenv("S3_ENDPOINT", "").strip().rstrip("/")
    bucket = os.getenv("S3_BUCKET", "").strip()
    access_key = os.getenv("S3_ACCESS_KEY_ID", "").strip()
    secret_key = os.getenv("S3_SECRET_ACCESS_KEY", "").strip()
    if not (endpoint and bucket and access_key and secret_key):
        return None
    region = (os.getenv("S3_REGION", "auto") or "auto").strip()
    public_base = os.getenv("S3_PUBLIC_BASE_URL", "").strip().rstrip("/")
    return {
        "endpoint": endpoint,
        "bucket": bucket,
        "access_key": access_key,
        "secret_key": secret_key,
        "region": region,
        "public_base": public_base or f"{endpoint}/{bucket}",
    }


def get_storage_status() -> dict:
    s3 = _s3_config()
    pref = os.getenv("STORAGE_PROVIDER", "").strip().lower()
    has_blob = bool(os.getenv("BLOB_READ_WRITE_TOKEN", "").strip())
    if pref == "s3" and s3:
        provider = "s3"
    elif pref == "vercel_blob" and has_blob:
        provider = "vercel_blob"
    elif s3 and not has_blob:
        provider = "s3"
    elif has_blob:
        provider = "vercel_blob"
    elif s3:
        provider = "s3"
    else:
        provider = "local"
    return {
        "provider": provider,
        "vercel_blob_configured": has_blob,
        "s3_configured": s3 is not None,
    }


def has_vercel_blob() -> bool:
    return bool(os.getenv("BLOB_READ_WRITE_TOKEN", "").strip()) or (_s3_config() is not None)


def is_trusted_storage_url(raw_url: str) -> bool:
    """Validate that an external storage URL belongs strictly to Vercel Blob or configured S3/CDN hosts."""
    try:
        parsed = urlparse((raw_url or "").strip())
        if parsed.scheme != "https" or not parsed.hostname:
            return False
        host = parsed.hostname.lower()
        if host == "blob.vercel-storage.com" or host.endswith(".blob.vercel-storage.com"):
            return True
        s3 = _s3_config()
        if s3:
            for base in (s3["public_base"], s3["endpoint"]):
                b_host = (urlparse(base).hostname or "").lower()
                if b_host and (host == b_host or host.endswith("." + b_host)):
                    return True
        extra = [
            h.strip().lower()
            for h in os.getenv("TRUSTED_STORAGE_HOSTS", "").split(",")
            if h.strip()
        ]
        for allowed in extra:
            if host == allowed or host.endswith("." + allowed):
                return True
        return False
    except Exception:
        return False


def _sign_s3_v4_headers(
    method: str,
    url: str,
    s3: dict,
    payload_bytes: bytes,
    content_type: str = "",
) -> dict:
    parsed = urlparse(url)
    host = parsed.netloc
    now = datetime.datetime.now(datetime.timezone.utc)
    amz_date = now.strftime("%Y%m%dT%H%M%SZ")
    date_stamp = now.strftime("%Y%m%d")
    payload_hash = hashlib.sha256(payload_bytes).hexdigest()

    canonical_uri = "/".join(quote(seg, safe="-_.~") for seg in (parsed.path or "/").split("/"))
    if not canonical_uri.startswith("/"):
        canonical_uri = "/" + canonical_uri

    hdr_map = {
        "host": host,
        "x-amz-content-sha256": payload_hash,
        "x-amz-date": amz_date,
    }
    if content_type:
        hdr_map["content-type"] = content_type

    signed_keys = sorted(hdr_map.keys())
    canonical_headers = "".join(f"{k}:{hdr_map[k]}\n" for k in signed_keys)
    signed_headers = ";".join(signed_keys)
    canonical_request = "\n".join(
        [method.upper(), canonical_uri, parsed.query or "", canonical_headers, signed_headers, payload_hash]
    )

    credential_scope = f"{date_stamp}/{s3['region']}/s3/aws4_request"
    string_to_sign = "\n".join(
        [
            "AWS4-HMAC-SHA256",
            amz_date,
            credential_scope,
            hashlib.sha256(canonical_request.encode("utf-8")).hexdigest(),
        ]
    )

    def _hmac(key: bytes, msg: str) -> bytes:
        return hmac.new(key, msg.encode("utf-8"), hashlib.sha256).digest()

    k_date = _hmac(("AWS4" + s3["secret_key"]).encode("utf-8"), date_stamp)
    k_region = _hmac(k_date, s3["region"])
    k_service = _hmac(k_region, "s3")
    k_signing = _hmac(k_service, "aws4_request")
    sig = hmac.new(k_signing, string_to_sign.encode("utf-8"), hashlib.sha256).hexdigest()

    out = {
        "x-amz-date": amz_date,
        "x-amz-content-sha256": payload_hash,
        "Authorization": (
            f"AWS4-HMAC-SHA256 Credential={s3['access_key']}/{credential_scope}, "
            f"SignedHeaders={signed_headers}, Signature={sig}"
        ),
    }
    if content_type:
        out["content-type"] = content_type
    return out


def _s3_put_bytes(pathname: str, data: bytes, content_type: str, s3: dict) -> str:
    clean_key = pathname.strip("/")
    put_url = f"{s3['endpoint']}/{s3['bucket']}/{clean_key}"
    headers = _sign_s3_v4_headers("PUT", put_url, s3, data, content_type=content_type)
    resp = requests.put(put_url, headers=headers, data=data, timeout=180)
    if resp.ok:
        return f"{s3['public_base']}/{clean_key}"
    logger.warning(f"S3 PUT failed ({resp.status_code}): {resp.text[:200]}")
    return ""


def _s3_delete_url(object_url: str, s3: dict):
    clean = (object_url or "").strip()
    if not clean:
        return
    base_prefix = s3["public_base"].rstrip("/") + "/"
    key = clean[len(base_prefix):] if clean.startswith(base_prefix) else urlparse(clean).path.lstrip("/")
    if not key:
        return
    del_url = f"{s3['endpoint']}/{s3['bucket']}/{key}"
    headers = _sign_s3_v4_headers("DELETE", del_url, s3, b"")
    requests.delete(del_url, headers=headers, timeout=30)


def upload_bytes_blob(pathname: str, data: bytes, content_type: str = "application/octet-stream") -> str:
    """Upload raw bytes to configured Cloud Storage (Vercel Blob or S3/R2); returns CDN URL or empty string."""
    if not data:
        return ""
    status = get_storage_status()
    if status["provider"] == "s3":
        s3 = _s3_config()
        if s3:
            try:
                return _s3_put_bytes(pathname, data, content_type, s3)
            except Exception as e:
                logger.warning(f"S3 upload error: {e}")

    blob_token = os.getenv("BLOB_READ_WRITE_TOKEN", "").strip()
    if not blob_token:
        return ""
    safe_path = "/".join(quote(part, safe="-._~()") for part in pathname.strip("/").split("/"))
    try:
        resp = requests.put(
            f"https://blob.vercel-storage.com/{safe_path}",
            headers={
                "Authorization": f"Bearer {blob_token}",
                "x-api-version": "7",
                "content-type": content_type,
            },
            data=data,
            timeout=180,
        )
        if resp.ok:
            return str(resp.json().get("url", "") or "")
        logger.warning(f"Vercel Blob upload failed ({resp.status_code}): {resp.text[:200]}")
    except Exception as e:
        logger.warning(f"Vercel Blob upload error: {e}")
    return ""


def delete_blob_urls(urls: list):
    """Best-effort cleanup of cloud storage objects (Vercel Blob / S3)."""
    clean_urls = [str(u) for u in (urls or []) if u]
    if not clean_urls:
        return

    s3 = _s3_config()
    blob_urls = []
    for u in clean_urls:
        host = (urlparse(u).hostname or "").lower()
        if host == "blob.vercel-storage.com" or host.endswith(".blob.vercel-storage.com"):
            blob_urls.append(u)
        elif s3:
            try:
                _s3_delete_url(u, s3)
            except Exception:
                pass

    blob_token = os.getenv("BLOB_READ_WRITE_TOKEN", "").strip()
    if blob_token and blob_urls:
        try:
            requests.post(
                "https://blob.vercel-storage.com/delete",
                headers={
                    "Authorization": f"Bearer {blob_token}",
                    "x-api-version": "7",
                    "content-type": "application/json",
                },
                json={"urls": blob_urls},
                timeout=30,
            )
        except Exception:
            pass


def list_blob_objects(prefix: str = "naqaa-tmp/", limit: int = 200) -> list:
    """
    List stored cloud objects under `prefix` from Vercel Blob or S3-compatible storage.
    Returns list of dicts: [{"url": str, "pathname": str, "uploaded_at": float}].
    Safe no-op returning [] when cloud storage is unconfigured or unreachable.
    """
    clean_prefix = (prefix or "").lstrip("/")
    results = []

    blob_token = os.getenv("BLOB_READ_WRITE_TOKEN", "").strip()
    if blob_token:
        try:
            resp = requests.get(
                "https://blob.vercel-storage.com",
                params={"prefix": clean_prefix, "limit": str(max(1, min(1000, int(limit))))},
                headers={
                    "Authorization": f"Bearer {blob_token}",
                    "x-api-version": "7",
                },
                timeout=20,
            )
            if resp.ok:
                for b in (resp.json().get("blobs") or []):
                    url = str(b.get("url") or "")
                    if not url:
                        continue
                    uploaded_raw = str(b.get("uploadedAt") or "").strip()
                    ts = 0.0
                    if uploaded_raw:
                        try:
                            iso = uploaded_raw.replace("Z", "+00:00")
                            ts = datetime.datetime.fromisoformat(iso).timestamp()
                        except Exception:
                            ts = 0.0
                    results.append({
                        "url": url,
                        "pathname": str(b.get("pathname") or ""),
                        "uploaded_at": ts,
                    })
        except Exception as e:
            logger.debug(f"Vercel Blob list error ({clean_prefix}): {e}")

    s3 = _s3_config()
    if s3 and not blob_token:
        try:
            import xml.etree.ElementTree as ET

            q_prefix = quote(clean_prefix, safe="-_.~/")
            list_url = f"{s3['endpoint']}/{s3['bucket']}?list-type=2&max-keys={max(1, min(1000, int(limit)))}&prefix={q_prefix}"
            headers = _sign_s3_v4_headers("GET", list_url, s3, b"")
            resp = requests.get(list_url, headers=headers, timeout=20)
            if resp.ok and resp.content:
                root = ET.fromstring(resp.content)
                for node in root.findall(".//{*}Contents"):
                    key_el = node.find("{*}Key")
                    mod_el = node.find("{*}LastModified")
                    key = (key_el.text or "").strip() if key_el is not None else ""
                    if not key:
                        continue
                    ts = 0.0
                    if mod_el is not None and mod_el.text:
                        try:
                            ts = datetime.datetime.fromisoformat(mod_el.text.strip().replace("Z", "+00:00")).timestamp()
                        except Exception:
                            ts = 0.0
                    results.append({
                        "url": f"{s3['public_base']}/{key}",
                        "pathname": key,
                        "uploaded_at": ts,
                    })
        except Exception as e:
            logger.debug(f"S3 list error ({clean_prefix}): {e}")

    return results


def delete_orphaned_prefix_blobs(prefix: str = "naqaa-tmp/", max_age_sec: int = 7200, limit: int = 200) -> int:
    """Sweep stale cloud objects left behind by aborted/crashed chunked uploads."""
    import time as _time

    objs = list_blob_objects(prefix=prefix, limit=limit)
    if not objs:
        return 0
    cutoff = _time.time() - max(0, int(max_age_sec))
    stale_urls = [
        o["url"]
        for o in objs
        if o.get("url") and (o.get("uploaded_at", 0.0) <= 0.0 or o["uploaded_at"] < cutoff)
    ]
    if not stale_urls:
        return 0
    delete_blob_urls(stale_urls)
    return len(stale_urls)


def upload_job_file(job_id: str, local_path: str, filename: str) -> dict:
    """
    Persist a processed audio file to Cloud Storage (Vercel Blob / S3/R2 when configured)
    or inside local `output/app_jobs/<job_id>/<filename>`.
    """
    size_bytes = os.path.getsize(local_path) if os.path.exists(local_path) else 0
    if has_vercel_blob() and os.path.exists(local_path):
        try:
            ext = os.path.splitext(filename)[1].lower() or ".mp3"
            fmt_key = ext.lstrip(".")
            mime = (OUTPUT_FORMAT_PRESETS.get(fmt_key) or {}).get("mime", "audio/mpeg")
            pathname = f"naqaa-jobs/{job_id}/audio_{uuid.uuid4().hex[:8]}{ext}"
            with open(local_path, "rb") as fh:
                data_bytes = fh.read()
            blob_url = upload_bytes_blob(pathname, data_bytes, content_type=mime)
            if blob_url:
                return {
                    "filename": filename,
                    "size_bytes": size_bytes,
                    "blob_url": blob_url,
                    "stream_path": f"/api/v1/files/{job_id}/{quote(filename, safe='')}",
                }
        except Exception as e:
            logger.warning(f"Cloud storage upload error, falling back to local path: {e}")

    job_dir = os.path.join(APP_JOBS_DIR, job_id)
    os.makedirs(job_dir, exist_ok=True)
    dest = os.path.join(job_dir, filename)
    if os.path.abspath(local_path) != os.path.abspath(dest):
        shutil.copy2(local_path, dest)
    return {
        "filename": filename,
        "size_bytes": size_bytes,
        "blob_url": "",
        "stream_path": f"/api/v1/files/{job_id}/{quote(filename, safe='')}",
    }


def resolve_local_job_file(job_id: str, filename: str) -> Optional[str]:
    safe_job = os.path.basename(job_id)
    safe_name = os.path.basename(filename)
    path = os.path.join(APP_JOBS_DIR, safe_job, safe_name)
    return path if os.path.isfile(path) else None


def delete_job_files(job_id: str, output_files: list):
    safe_job = os.path.basename(job_id)
    job_dir = os.path.join(APP_JOBS_DIR, safe_job)
    if os.path.isdir(job_dir):
        shutil.rmtree(job_dir, ignore_errors=True)

    urls = [f.get("blob_url") for f in (output_files or []) if f.get("blob_url")]
    delete_blob_urls(urls)
