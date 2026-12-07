"""
Dual File Storage Layer: Local workspace disk (default dev) + Vercel Blob REST API (production).
"""

import logging
import os
import shutil
from typing import Optional

import requests

from config import OUTPUT_DIR

logger = logging.getLogger(__name__)

APP_JOBS_DIR = os.path.join(OUTPUT_DIR, "app_jobs")
os.makedirs(APP_JOBS_DIR, exist_ok=True)


def has_vercel_blob() -> bool:
    return bool(os.getenv("BLOB_READ_WRITE_TOKEN", "").strip())


def upload_job_file(job_id: str, local_path: str, filename: str) -> dict:
    """
    Persist a processed audio file either to Vercel Blob (when configured)
    or inside local `output/app_jobs/<job_id>/<filename>`.
    Returns metadata including relative streaming route and optional blob_url.
    """
    size_bytes = os.path.getsize(local_path) if os.path.exists(local_path) else 0
    blob_token = os.getenv("BLOB_READ_WRITE_TOKEN", "").strip()

    if blob_token and os.path.exists(local_path):
        try:
            pathname = f"naqaa-jobs/{job_id}/{filename}"
            with open(local_path, "rb") as fh:
                resp = requests.put(
                    f"https://blob.vercel-storage.com/{pathname}",
                    headers={
                        "Authorization": f"Bearer {blob_token}",
                        "x-api-version": "7",
                        "content-type": "audio/mpeg",
                    },
                    data=fh,
                    timeout=180,
                )
            if resp.ok:
                data = resp.json()
                blob_url = data.get("url", "")
                if blob_url:
                    return {
                        "filename": filename,
                        "size_bytes": size_bytes,
                        "blob_url": blob_url,
                        "stream_path": f"/api/v1/files/{job_id}/{filename}",
                    }
            else:
                logger.warning(f"Vercel Blob upload failed ({resp.status_code}): {resp.text[:200]}")
        except Exception as e:
            logger.warning(f"Vercel Blob upload error, falling back to local path: {e}")

    job_dir = os.path.join(APP_JOBS_DIR, job_id)
    os.makedirs(job_dir, exist_ok=True)
    dest = os.path.join(job_dir, filename)
    if os.path.abspath(local_path) != os.path.abspath(dest):
        shutil.copy2(local_path, dest)
    return {
        "filename": filename,
        "size_bytes": size_bytes,
        "blob_url": "",
        "stream_path": f"/api/v1/files/{job_id}/{filename}",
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

    blob_token = os.getenv("BLOB_READ_WRITE_TOKEN", "").strip()
    urls = [f.get("blob_url") for f in (output_files or []) if f.get("blob_url")]
    if blob_token and urls:
        try:
            requests.post(
                "https://blob.vercel-storage.com/delete",
                headers={
                    "Authorization": f"Bearer {blob_token}",
                    "x-api-version": "7",
                    "content-type": "application/json",
                },
                json={"urls": urls},
                timeout=30,
            )
        except Exception:
            pass
