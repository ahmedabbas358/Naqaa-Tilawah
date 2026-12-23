"""Download and SHA-256 verify yt-dlp.exe for Windows desktop release bundling."""

import hashlib
import os
import sys
import time
import urllib.request

SUMS_URL = "https://github.com/yt-dlp/yt-dlp/releases/latest/download/SHA2-256SUMS"
BIN_URL = "https://github.com/yt-dlp/yt-dlp/releases/latest/download/yt-dlp.exe"
ASSET_NAME = "yt-dlp.exe"


def _fetch(url: str, timeout: int = 60) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": "naqaa-release-ci/1.0"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def main() -> int:
    if len(sys.argv) < 2:
        print("Usage: bundle_yt_dlp_windows.py <output_path>", file=sys.stderr)
        return 2

    out_path = sys.argv[1]
    sums_raw = _fetch(SUMS_URL, timeout=30).decode("utf-8", errors="replace")
    expected = ""
    for line in sums_raw.splitlines():
        parts = line.strip().split()
        if len(parts) >= 2 and parts[-1].lstrip("*") == ASSET_NAME:
            expected = parts[0].strip().lower()
            break

    if len(expected) != 64:
        print(f"ERROR: Could not find valid SHA-256 for {ASSET_NAME} (got={expected!r})", file=sys.stderr)
        return 1

    last_err = None
    for attempt in range(1, 4):
        try:
            data = _fetch(BIN_URL, timeout=90)
            actual = hashlib.sha256(data).hexdigest().lower()
            if actual != expected:
                raise RuntimeError(
                    f"SHA-256 mismatch: expected={expected} actual={actual} bytes={len(data)}"
                )
            if len(data) < 5_000_000:
                raise RuntimeError(f"Binary too small: {len(data)} bytes")
            os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
            with open(out_path, "wb") as fh:
                fh.write(data)
            print(f"Verified {ASSET_NAME} written to {out_path} ({len(data)} bytes, sha256={actual[:12]}...)")
            return 0
        except Exception as exc:
            last_err = exc
            print(f"Attempt {attempt}/3 failed: {exc}", file=sys.stderr)
            time.sleep(3 * attempt)

    print(f"ERROR: Failed to bundle verified {ASSET_NAME}: {last_err}", file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
