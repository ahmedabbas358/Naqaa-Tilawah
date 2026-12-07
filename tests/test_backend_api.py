import os
import sys
import tempfile
import time
import unittest
from array import array
import math
import shutil
import wave

_TMP = tempfile.mkdtemp(prefix="naqaa_api_test_")
os.environ["DB_PATH"] = os.path.join(_TMP, "core_test.db")
os.environ["BACKEND_DB_PATH"] = os.path.join(_TMP, "app_test.db")
os.environ["ML_WEIGHTS_PATH"] = os.path.join(_TMP, "weights_test.json")
os.environ["DOWNLOADS_DIR"] = os.path.join(_TMP, "downloads")
os.environ["OUTPUT_DIR"] = os.path.join(_TMP, "output")
os.environ["SETTINGS_DIR"] = os.path.join(_TMP, "settings")
os.environ["JWT_SECRET"] = "test-only-ephemeral-signing-key"

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BACKEND_DIR = os.path.join(ROOT_DIR, "backend")
SRC_DIR = os.path.join(ROOT_DIR, "src")
for p in (ROOT_DIR, BACKEND_DIR, SRC_DIR):
    if p not in sys.path:
        sys.path.insert(0, p)

from fastapi.testclient import TestClient  # noqa: E402
from main import app  # noqa: E402


def _make_wav_bytes(dur_ms: int = 24000) -> bytes:
    """Create a realistic synthetic prayer WAV (Fatiha + pause + Surah + Takbeer) in memory."""
    sr = 8000
    n_fatiha = int(sr * 10.0)
    n_pause = int(sr * 1.4)
    n_surah = int(sr * 11.0)
    n_sil = int(sr * 3.0)
    n_takbeer = int(sr * 1.2)

    samples = array("h")

    def add_tone(cnt: int, amp: float):
        for i in range(cnt):
            samples.append(int(amp * math.sin(2.0 * math.pi * 260.0 * i / sr)))

    add_tone(n_fatiha, 9000.0)
    samples.extend([0] * n_pause)
    add_tone(n_surah, 9500.0)
    samples.extend([0] * n_sil)
    add_tone(n_takbeer, 11000.0)
    samples.extend([0] * n_sil)

    if sys.byteorder != "little":
        samples.byteswap()
    wav_path = os.path.join(_TMP, "sample_in.wav")
    with wave.open(wav_path, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(samples.tobytes())
    with open(wav_path, "rb") as fh:
        return fh.read()


class TestBackendControlAndAudioAPI(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # Never block tests on remote binary downloads; use system FFmpeg or cached bin_root if present
        if not shutil.which("ffmpeg"):
            try:
                import static_ffmpeg
                bin_root = os.path.join(os.path.dirname(static_ffmpeg.__file__), "bin")
                if os.path.isdir(bin_root):
                    for root_dir, _, files in os.walk(bin_root):
                        if "ffmpeg.exe" in files or "ffmpeg" in files:
                            os.environ["PATH"] = root_dir + os.pathsep + os.environ.get("PATH", "")
                            break
            except Exception:
                pass
        cls.client = TestClient(app)

    def test_01_health_and_initial_admin_bootstrap(self):
        r = self.client.get("/api/v1/health")
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.json()["ok"])

        # First-time admin bootstrap works once, then locks
        r2 = self.client.post("/api/v1/auth/admin-setup", json={
            "display_name": "Admin Owner",
            "email": "admin@naqaa.test",
            "password": "StrongTestPassword!1",
        })
        self.assertEqual(r2.status_code, 200)
        self.__class__.admin_token = r2.json()["access_token"]
        self.assertEqual(r2.json()["user"]["role"], "admin")

        r3 = self.client.post("/api/v1/auth/admin-setup", json={
            "display_name": "Rogue",
            "email": "rogue@naqaa.test",
            "password": "AnotherPassword!2",
        })
        self.assertEqual(r3.status_code, 403)

    def test_02_user_register_admin_gates_ban_and_announcements(self):
        # Register regular user
        r = self.client.post("/api/v1/auth/register", json={
            "display_name": "قارئ اختباري",
            "email": "reader@naqaa.test",
            "password": "UserPass1234",
        })
        self.assertEqual(r.status_code, 200)
        user_token = r.json()["access_token"]
        user_id = r.json()["user"]["user_id"]
        self.__class__.user_token = user_token
        self.__class__.user_id = user_id

        # Non-admin cannot hit admin endpoints
        r_forbid = self.client.get(
            "/api/v1/admin/overview",
            headers={"Authorization": f"Bearer {user_token}"},
        )
        self.assertEqual(r_forbid.status_code, 403)

        # Admin creates broadcast announcement & enables maintenance mode + min version
        adm_h = {"Authorization": f"Bearer {self.admin_token}"}
        r_ann = self.client.post("/api/v1/admin/announcements", headers=adm_h, json={
            "title": "تحديث جديد",
            "body": "تم تحسين عزل الفاتحة والتكبيرات.",
            "level": "feature",
        })
        self.assertEqual(r_ann.status_code, 200)

        r_cfg = self.client.patch("/api/v1/admin/config", headers=adm_h, json={
            "maintenance_mode": True,
            "min_app_version": "2.0.0",
        })
        self.assertEqual(r_cfg.status_code, 200)

        app_cfg = self.client.get("/api/v1/app-config?app_version=1.0.0").json()
        self.assertTrue(app_cfg["config"]["maintenance_mode"])
        self.assertTrue(app_cfg["update_required"])
        self.assertEqual(len(app_cfg["announcements"]), 1)

        # Blocked under maintenance mode
        usr_h = {"Authorization": f"Bearer {user_token}"}
        r_maint = self.client.post("/api/v1/jobs/url", headers=usr_h, json={"url": "https://example.com/a.mp3"})
        self.assertEqual(r_maint.status_code, 503)

        # Disable maintenance, test user ban
        self.client.patch("/api/v1/admin/config", headers=adm_h, json={"maintenance_mode": False, "min_app_version": "1.0.0"})
        self.client.patch(f"/api/v1/admin/users/{user_id}", headers=adm_h, json={"is_banned": True, "ban_reason": "تجربة الحظر"})
        r_ban = self.client.get("/api/v1/jobs", headers=usr_h)
        self.assertEqual(r_ban.status_code, 403)

        # Unban and promote to VIP
        self.client.patch(f"/api/v1/admin/users/{user_id}", headers=adm_h, json={"is_banned": False, "role": "vip"})
        r_me = self.client.get("/api/v1/auth/me", headers=usr_h)
        self.assertEqual(r_me.status_code, 200)
        self.assertEqual(r_me.json()["user"]["role"], "vip")

    def test_03_upload_process_stream_range_and_ml_feedback(self):
        wav_bytes = _make_wav_bytes()
        usr_h = {"Authorization": f"Bearer {self.user_token}"}

        if shutil.which("ffmpeg") and shutil.which("ffprobe"):
            r_up = self.client.post(
                "/api/v1/jobs/upload",
                headers=usr_h,
                files={"file": ("prayer_test.wav", wav_bytes, "audio/wav")},
                data={"mode": "merged", "title": "اختبار الفجر"},
            )
        else:
            from unittest.mock import patch

            def _fake_export(proc_self, filepath, title, output_dir, merged=True):
                os.makedirs(output_dir, exist_ok=True)
                out_file = os.path.join(output_dir, f"{title}_تلاوة.mp3")
                with open(out_file, "wb") as f:
                    f.write(b"ID3" + (b"\x00" * 2048))
                proc_self.last_run_meta = {
                    "duration_sec": 26.4,
                    "rakahs_detected": 1,
                    "engine_used": "ml_acoustic",
                    "surahs": ["الفاتحة"],
                    "fatiha_ranges": [(0, 10000)],
                    "surah_ranges": [(11400, 22400)],
                    "noise_floor_db": -52.0,
                    "speech_p85_db": -14.0,
                    "features_snapshot": {},
                }
                return [out_file]

            with patch("worker.PrayerProcessor.process_recitation_only", _fake_export), \
                 patch("worker.PrayerProcessor._get_duration_ms", return_value=11000.0):
                r_up = self.client.post(
                    "/api/v1/jobs/upload",
                    headers=usr_h,
                    files={"file": ("prayer_test.wav", wav_bytes, "audio/wav")},
                    data={"mode": "merged", "title": "اختبار الفجر"},
                )

        self.assertEqual(r_up.status_code, 200)
        job_id = r_up.json()["job"]["job_id"]

        # BackgroundTasks inside TestClient executes synchronously before response returns
        r_job = self.client.get(f"/api/v1/jobs/{job_id}", headers=usr_h)
        self.assertEqual(r_job.status_code, 200)
        job = r_job.json()["job"]
        self.assertEqual(job["status"], "completed", msg=job.get("error_msg"))
        self.assertGreaterEqual(job["purity_score"], 72)
        self.assertEqual(len(job["output_files"]), 1)

        # HTTP Range streaming check
        stream_path = job["output_files"][0]["stream_path"]
        r_range = self.client.get(stream_path, headers={"Range": "bytes=0-1023"})
        self.assertEqual(r_range.status_code, 206)
        self.assertEqual(len(r_range.content), 1024)

        # Submit ML feedback
        r_fb = self.client.post(f"/api/v1/jobs/{job_id}/feedback", headers=usr_h, json={"feedback": "good"})
        self.assertEqual(r_fb.status_code, 200)

        # Admin overview + ML status check
        adm_h = {"Authorization": f"Bearer {self.admin_token}"}
        r_ov = self.client.get("/api/v1/admin/overview", headers=adm_h)
        self.assertEqual(r_ov.status_code, 200)
        self.assertGreaterEqual(r_ov.json()["overview"]["jobs_completed"], 1)

    def test_04_github_release_webhook_and_admin_sync(self):
        from unittest.mock import MagicMock, patch

        # Webhook rejects missing/invalid secret
        os.environ["RELEASE_SYNC_SECRET"] = "test-release-secret-123"
        r_bad = self.client.post(
            "/api/v1/releases/github-webhook",
            headers={"X-Release-Secret": "wrong"},
            json={"version": "v1.2.0"},
        )
        self.assertEqual(r_bad.status_code, 401)

        # Webhook accepts valid secret and pushes release URLs
        r_ok = self.client.post(
            "/api/v1/releases/github-webhook",
            headers={"X-Release-Secret": "test-release-secret-123"},
            json={
                "version": "v1.2.0",
                "release_notes": "تحديث تلقائي من GitHub Actions",
                "html_url": "https://github.com/ahmedabbas358/Naqaa-Tilawah/releases/tag/v1.2.0",
                "platform_download_urls": {
                    "android": "https://github.com/ahmedabbas358/Naqaa-Tilawah/releases/download/v1.2.0/app.apk",
                    "windows": "https://github.com/ahmedabbas358/Naqaa-Tilawah/releases/download/v1.2.0/win.zip",
                },
                "force_min": False,
            },
        )
        self.assertEqual(r_ok.status_code, 200)
        cfg = self.client.get("/api/v1/app-config?app_version=1.0.0").json()["config"]
        self.assertEqual(cfg["latest_app_version"], "1.2.0")
        self.assertIn("android", cfg["platform_download_urls"])

        # Admin GitHub Release sync endpoint parses assets cleanly
        adm_h = {"Authorization": f"Bearer {self.admin_token}"}
        fake_resp = MagicMock()
        fake_resp.status_code = 200
        fake_resp.ok = True
        fake_resp.json.return_value = {
            "tag_name": "v1.3.0",
            "html_url": "https://github.com/ahmedabbas358/Naqaa-Tilawah/releases/tag/v1.3.0",
            "body": "إصدار v1.3.0",
            "assets": [
                {"name": "naqaa-tilawah-v1.3.0-android-universal.apk", "browser_download_url": "https://example.com/app.apk"},
                {"name": "naqaa-tilawah-v1.3.0-windows-x64.zip", "browser_download_url": "https://example.com/win.zip"},
            ],
        }
        with patch("main.requests.get", return_value=fake_resp):
            r_sync = self.client.post(
                "/api/v1/admin/releases/sync-github",
                headers=adm_h,
                json={"repo": "ahmedabbas358/Naqaa-Tilawah", "force_min": True},
            )
        self.assertEqual(r_sync.status_code, 200)
        self.assertEqual(r_sync.json()["synced_version"], "1.3.0")
        app_cfg_after = self.client.get("/api/v1/app-config?app_version=1.2.0").json()
        self.assertTrue(app_cfg_after["update_required"])
        self.assertEqual(app_cfg_after["config"]["platform_download_urls"]["windows"], "https://example.com/win.zip")


if __name__ == "__main__":
    unittest.main(verbosity=2)
