import hashlib
import json
import os
import sys
import tempfile
import time
import unittest
from unittest.mock import patch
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
os.environ["NAQAA_SKIP_DNS_MX"] = "1"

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

        # First-time admin bootstrap works once with valid real email domain, then locks
        r_bad_mail = self.client.post("/api/v1/auth/admin-setup", json={
            "display_name": "Admin Bad",
            "email": "admin@mailinator.com",
            "password": "StrongTestPassword!1",
        })
        self.assertEqual(r_bad_mail.status_code, 400)

        r2 = self.client.post("/api/v1/auth/admin-setup", json={
            "display_name": "Admin Owner",
            "email": "admin@naqaa-verify.org",
            "password": "StrongTestPassword!1",
        })
        self.assertEqual(r2.status_code, 200)
        self.__class__.admin_email = "admin@naqaa-verify.org"
        self.__class__.admin_token = r2.json()["access_token"]
        self.assertEqual(r2.json()["user"]["role"], "admin")

        r3 = self.client.post("/api/v1/auth/admin-setup", json={
            "display_name": "Rogue",
            "email": "rogue@naqaa-verify.org",
            "password": "AnotherPassword!2",
        })
        self.assertEqual(r3.status_code, 403)

    def test_02_device_session_admin_security_gates_and_ban(self):
        # 1. Public registration is disabled by default so the app runs accountlessly
        r_pub_off = self.client.post("/api/v1/auth/register", json={
            "display_name": "قارئ جديد",
            "email": "reader@naqaa-verify.org",
            "password": "UserPass1234",
        })
        self.assertEqual(r_pub_off.status_code, 403)

        # 2. Admin login succeeds with strong security headers and no-store caching
        r_adm_login = self.client.post("/api/v1/auth/login", json={
            "email": "admin@naqaa-verify.org",
            "password": "StrongTestPassword!1",
        })
        self.assertEqual(r_adm_login.status_code, 200)
        self.assertEqual(r_adm_login.headers.get("x-frame-options"), "DENY")
        self.assertEqual(r_adm_login.headers.get("x-content-type-options"), "nosniff")
        self.assertIn("no-store", r_adm_login.headers.get("cache-control", ""))

        # 3. Accountless device auth creates a persistent identity & rejects secret hijacking
        r_dev1 = self.client.post("/api/v1/auth/device", json={
            "device_id": "dev_test_device_001",
            "display_name": "قارئ الجهاز",
        })
        self.assertEqual(r_dev1.status_code, 200, msg=r_dev1.text)
        dev_tok = r_dev1.json()["access_token"]
        dev_secret = r_dev1.json()["device_secret"]
        user_id = r_dev1.json()["user"]["user_id"]
        self.assertEqual(r_dev1.json()["user"]["role"], "device")
        self.assertTrue(len(dev_secret) >= 20)

        # Re-auth with valid device_secret preserves exact same user_id
        r_dev_re = self.client.post("/api/v1/auth/device", json={
            "device_id": "dev_test_device_001",
            "device_secret": dev_secret,
        })
        self.assertEqual(r_dev_re.status_code, 200)
        self.assertEqual(r_dev_re.json()["user"]["user_id"], user_id)

        # Spoofing same device_id with wrong secret is rejected (403)
        r_dev_spoof = self.client.post("/api/v1/auth/device", json={
            "device_id": "dev_test_device_001",
            "device_secret": "wrong-secret",
        })
        self.assertEqual(r_dev_spoof.status_code, 403)

        self.__class__.user_token = dev_tok
        self.__class__.user_id = user_id

        # Non-admin device cannot hit admin endpoints
        r_forbid = self.client.get(
            "/api/v1/admin/overview",
            headers={"Authorization": f"Bearer {dev_tok}"},
        )
        self.assertEqual(r_forbid.status_code, 403)

        # Brute-force protection locks login after 6 failed password attempts
        for _ in range(6):
            r_bad_pw = self.client.post("/api/v1/auth/login", json={
                "email": "admin@naqaa-verify.org",
                "password": "WrongPassword999!",
            })
            self.assertEqual(r_bad_pw.status_code, 401)
        r_locked = self.client.post("/api/v1/auth/login", json={
            "email": "admin@naqaa-verify.org",
            "password": "StrongTestPassword!1",
        })
        self.assertEqual(r_locked.status_code, 429)

        # Admin creates broadcast announcement, adds a second admin, & tests maintenance + ban
        adm_h = {"Authorization": f"Bearer {self.admin_token}"}
        r_add_adm = self.client.post("/api/v1/admin/users/admin", headers=adm_h, json={
            "display_name": "مشرف ثانٍ",
            "email": "admin2@naqaa-verify.org",
            "password": "SecondAdminPass!12",
        })
        self.assertEqual(r_add_adm.status_code, 200)
        self.assertEqual(r_add_adm.json()["user"]["role"], "admin")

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
        self.assertFalse(app_cfg["accounts_enabled"])
        self.assertEqual(len(app_cfg["announcements"]), 1)

        # Blocked under maintenance mode
        usr_h = {"Authorization": f"Bearer {dev_tok}"}
        r_maint = self.client.post("/api/v1/jobs/url", headers=usr_h, json={"url": "https://example.com/a.mp3"})
        self.assertEqual(r_maint.status_code, 503)

        # Disable maintenance, test device ban
        self.client.patch("/api/v1/admin/config", headers=adm_h, json={"maintenance_mode": False, "min_app_version": "1.0.0"})
        self.client.patch(f"/api/v1/admin/users/{user_id}", headers=adm_h, json={"is_banned": True, "ban_reason": "تجربة الحظر"})
        r_ban = self.client.get("/api/v1/jobs", headers=usr_h)
        self.assertEqual(r_ban.status_code, 403)

        # Unban and promote device to VIP
        self.client.patch(f"/api/v1/admin/users/{user_id}", headers=adm_h, json={"is_banned": False, "role": "vip"})
        r_me = self.client.get("/api/v1/auth/me", headers=usr_h)
        self.assertEqual(r_me.status_code, 200)
        self.assertEqual(r_me.json()["user"]["role"], "vip")

        # Verify legacy opt-in registration OTP validation still enforces MX & OTP when explicitly enabled
        from unittest.mock import patch
        self.client.patch("/api/v1/admin/config", headers=adm_h, json={"user_accounts_enabled": True})
        r_fake = self.client.post("/api/v1/auth/register", json={
            "display_name": "قارئ وهمي",
            "email": "fake@mailinator.com",
            "password": "UserPass1234",
        })
        self.assertEqual(r_fake.status_code, 400)
        sent_codes = {}
        with patch.dict(os.environ, {"RESEND_API_KEY": "re_test_key_ephemeral"}), \
             patch("main.send_verification_email", side_effect=lambda to, c, **kw: (sent_codes.update({(to, kw.get("purpose")): c}) or True, "")):
            r_otp = self.client.post("/api/v1/auth/email/send-code", json={
                "email": "reader@naqaa-verify.org",
                "purpose": "register",
            })
            self.assertEqual(r_otp.status_code, 200)
            r_reg_ok = self.client.post("/api/v1/auth/register", json={
                "display_name": "قارئ اختباري",
                "email": "reader@naqaa-verify.org",
                "password": "UserPass1234",
                "verification_code": sent_codes[("reader@naqaa-verify.org", "register")],
            })
            self.assertEqual(r_reg_ok.status_code, 200)
        self.client.patch("/api/v1/admin/config", headers=adm_h, json={"user_accounts_enabled": False})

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

    def test_05_email_mx_validation_otp_security_and_verify_account(self):
        from unittest.mock import MagicMock, patch
        import emailer
        from store import app_store

        # Verify real DNS MX check rejects NXDOMAIN when NAQAA_SKIP_DNS_MX is disabled
        nx_resp = MagicMock()
        nx_resp.status_code = 200
        nx_resp.json.return_value = {"Status": 3, "Answer": []}

        mx_resp = MagicMock()
        mx_resp.status_code = 200
        mx_resp.json.return_value = {"Status": 0, "Answer": [{"type": 15, "data": "10 mx1.gmail.com."}]}

        with patch.dict(os.environ, {"NAQAA_SKIP_DNS_MX": "0"}):
            with patch("emailer.requests.get", return_value=nx_resp):
                ok_bad, _, err_bad = emailer.validate_real_email("user@nonexistent-domain-xyz123.com", check_mx=True)
                self.assertFalse(ok_bad)
                self.assertIn("غير موجود", err_bad)

            with patch("emailer.requests.get", return_value=mx_resp):
                ok_good, clean_good, _ = emailer.validate_real_email("User@Gmail.com", check_mx=True)
                self.assertTrue(ok_good)
                self.assertEqual(clean_good, "user@gmail.com")

        # Verify legacy admin account created during bootstrap can verify email cleanly via OTP
        sent = {}
        with patch.dict(os.environ, {"RESEND_API_KEY": "re_test_key_ephemeral"}), \
             patch("main.send_verification_email", side_effect=lambda to, c, **kw: (sent.update({to: c}) or True, "")):
            r_send = self.client.post("/api/v1/auth/email/send-code", json={
                "email": "admin@naqaa-verify.org",
                "purpose": "verify_account",
            })
            self.assertEqual(r_send.status_code, 200)
            adm_h = {"Authorization": f"Bearer {self.admin_token}"}
            r_ver = self.client.post("/api/v1/auth/email/verify", headers=adm_h, json={
                "verification_code": sent["admin@naqaa-verify.org"],
            })
            self.assertEqual(r_ver.status_code, 200)
            self.assertTrue(r_ver.json()["user"]["email_verified"])

        # Rate cooldown check (429 within 45s)
        code1, err1 = app_store.create_email_otp("cooldown@naqaa-verify.org", purpose="register")
        self.assertIsNotNone(code1)
        code2, err2 = app_store.create_email_otp("cooldown@naqaa-verify.org", purpose="register")
        self.assertIsNone(code2)
        self.assertIn("الانتظار", err2)

    def test_06_chunked_upload_utf8_download_url_arg_and_failed_guard(self):
        from unittest.mock import patch
        import downloader
        from store import app_store

        # 1. download_audio_from_url works with BOTH 1 arg and 2 args & survives missing yt_dlp fallback
        with patch("downloader._download_ytdlp", side_effect=ImportError("no yt_dlp")), \
             patch("downloader._download_direct_media", return_value={"path": os.path.join(_TMP, "sample.mp3"), "title": "تجربة"}):
            res_2arg = downloader.download_audio_from_url("https://example.com/recitation.mp3", _TMP)
            self.assertIsNotNone(res_2arg)
            self.assertEqual(res_2arg["title"], "تجربة")

        # 2. Failed job must NOT be overwritten as canceled when client closes dialog
        f_job = app_store.create_job("failkeep1", self.user_id, "مهمة فاشلة", "merged")
        self.assertEqual(f_job["status"], "queued")
        app_store.fail_job("failkeep1", "simulated failure")
        app_store.cancel_job("failkeep1")
        f_after = app_store.get_job("failkeep1")
        self.assertEqual(f_after["status"], "failed")

        # 3. Chunked upload + Arabic filename RFC 5987 Content-Disposition streaming check
        wav_bytes = _make_wav_bytes()
        mid = len(wav_bytes) // 2
        usr_h = {"Authorization": f"Bearer {self.user_token}"}
        adm_h = {"Authorization": f"Bearer {self.admin_token}"}
        self.client.patch("/api/v1/admin/users/" + self.user_id, headers=adm_h, json={"custom_rate_sec": 0})

        r_init = self.client.post("/api/v1/jobs/upload/init", headers=usr_h, json={
            "filename": "تلاوة_صلاة_تجربة.wav",
            "total_bytes": len(wav_bytes),
            "total_chunks": 2,
            "mode": "clean",
            "title": "تلاوة الفجر المجزأة",
        })
        self.assertEqual(r_init.status_code, 200, msg=r_init.text)
        uid = r_init.json()["upload_id"]

        r_c0 = self.client.post(f"/api/v1/jobs/upload/{uid}/chunk?index=0", headers=usr_h, files={"file": ("p0.bin", wav_bytes[:mid])})
        r_c1 = self.client.post(f"/api/v1/jobs/upload/{uid}/chunk?index=1", headers=usr_h, files={"file": ("p1.bin", wav_bytes[mid:])})
        self.assertEqual(r_c0.status_code, 200)
        self.assertEqual(r_c1.status_code, 200)

        def _complete_call():
            return self.client.post(f"/api/v1/jobs/upload/{uid}/complete", headers=usr_h)

        if shutil.which("ffmpeg") and shutil.which("ffprobe"):
            r_comp = _complete_call()
        else:
            with patch("worker.PrayerProcessor.process_clean", return_value=[]):
                # Mock export creating an Arabic named MP3 so we verify RFC 5987 header encoding
                ar_out = os.path.join(_TMP, "output", "تلاوة_منقاة.mp3")
                os.makedirs(os.path.dirname(ar_out), exist_ok=True)
                with open(ar_out, "wb") as fh:
                    fh.write(b"ID3" + b"\x00" * 1024)
                with patch("worker.PrayerProcessor.process_clean", return_value=[ar_out]), \
                     patch("worker.PrayerProcessor._get_duration_ms", return_value=24000.0):
                    r_comp = _complete_call()

        self.assertEqual(r_comp.status_code, 200, msg=r_comp.text)
        c_job_id = r_comp.json()["job"]["job_id"]
        c_job = self.client.get(f"/api/v1/jobs/{c_job_id}", headers=usr_h).json()["job"]
        self.assertEqual(c_job["status"], "completed", msg=c_job.get("error_msg"))
        dl_path = c_job["output_files"][0]["stream_path"] + "?download=true"
        r_dl = self.client.get(dl_path)
        self.assertEqual(r_dl.status_code, 200)
        self.assertIn("filename*=UTF-8''", r_dl.headers.get("content-disposition", ""))

        # 4. Local-first YouTube upload (source_type='youtube_local') respects allow_youtube and avoids server-side download
        self.client.patch("/api/v1/admin/config", headers=adm_h, json={"allow_youtube": False})
        r_yt_block = self.client.post("/api/v1/jobs/upload/init", headers=usr_h, json={
            "filename": "recitation.m4a",
            "total_bytes": len(wav_bytes),
            "total_chunks": 1,
            "mode": "merged",
            "source_type": "youtube_local",
            "source_url": "https://youtu.be/dQw4w9WgXcQ",
        })
        self.assertEqual(r_yt_block.status_code, 403)

        self.client.patch("/api/v1/admin/config", headers=adm_h, json={"allow_youtube": True})
        with patch("worker.download_audio_from_url", side_effect=AssertionError("Server MUST NOT re-download local YouTube audio!")):
            if shutil.which("ffmpeg") and shutil.which("ffprobe"):
                r_yt_loc = self.client.post(
                    "/api/v1/jobs/upload",
                    headers=usr_h,
                    files={"file": ("yt_local.wav", wav_bytes, "audio/wav")},
                    data={
                        "mode": "clean",
                        "title": "تلاوة يوتيوب مسحوبة محلياً",
                        "source_type": "youtube_local",
                        "source_url": "https://youtu.be/dQw4w9WgXcQ",
                    },
                )
            else:
                ar_yt = os.path.join(_TMP, "output", "yt_local_clean.mp3")
                os.makedirs(os.path.dirname(ar_yt), exist_ok=True)
                with open(ar_yt, "wb") as fh:
                    fh.write(b"ID3" + b"\x00" * 1024)
                with patch("worker.PrayerProcessor.process_clean", return_value=[ar_yt]), \
                     patch("worker.PrayerProcessor._get_duration_ms", return_value=24000.0):
                    r_yt_loc = self.client.post(
                        "/api/v1/jobs/upload",
                        headers=usr_h,
                        files={"file": ("yt_local.wav", wav_bytes, "audio/wav")},
                        data={
                            "mode": "clean",
                            "title": "تلاوة يوتيوب مسحوبة محلياً",
                            "source_type": "youtube_local",
                            "source_url": "https://youtu.be/dQw4w9WgXcQ",
                        },
                    )
        self.assertEqual(r_yt_loc.status_code, 200, msg=r_yt_loc.text)
        yt_job_id = r_yt_loc.json()["job"]["job_id"]
        yt_job = self.client.get(f"/api/v1/jobs/{yt_job_id}", headers=usr_h).json()["job"]
        self.assertEqual(yt_job["source_type"], "youtube_local")
        self.assertEqual(yt_job["status"], "completed", msg=yt_job.get("error_msg"))

    def test_07_freemium_pro_licenses_and_quality_quota_gating(self):
        adm_h = {"Authorization": f"Bearer {self.__class__.admin_token}"}
        r_dev = self.client.post(
            "/api/v1/auth/device",
            json={"device_id": "pro-test-device-001", "display_name": "قارئ اختبار برو"},
        )
        self.assertEqual(r_dev.status_code, 200, msg=r_dev.text)
        usr_h = {"Authorization": f"Bearer {r_dev.json()['access_token']}"}

        # Admin creates a license key
        r_lic = self.client.post(
            "/api/v1/admin/licenses",
            headers=adm_h,
            json={"plan_name": "Pro Yearly", "duration_days": 365, "max_devices": 2, "note": "VIP Tester"},
        )
        self.assertEqual(r_lic.status_code, 200, msg=r_lic.text)
        key_code = r_lic.json()["licenses"][0]["key_code"]
        self.assertTrue(key_code.startswith("NQ-PRO-"))

        r_list = self.client.get("/api/v1/admin/licenses", headers=adm_h)
        self.assertEqual(r_list.status_code, 200)
        self.assertTrue(any(k["key_code"] == key_code for k in r_list.json()["licenses"]))

        # Enable monetization mode with strict free quota = 1
        r_cfg = self.client.patch(
            "/api/v1/admin/config",
            headers=adm_h,
            json={"monetization_enabled": True, "free_daily_quota": 1},
        )
        self.assertEqual(r_cfg.status_code, 200, msg=r_cfg.text)

        wav_bytes = _make_wav_bytes()
        ar = os.path.join(_TMP, "output", "pro_clean.mp3")
        os.makedirs(os.path.dirname(ar), exist_ok=True)
        with open(ar, "wb") as fh:
            fh.write(b"ID3" + b"\x00" * 1024)

        try:
            # Free user requesting 320kbps ("high") hits 402 Payment Required
            r_high_free = self.client.post(
                "/api/v1/jobs/upload",
                headers=usr_h,
                files={"file": ("free_high.wav", wav_bytes, "audio/wav")},
                data={"mode": "clean", "quality": "high"},
            )
            self.assertEqual(r_high_free.status_code, 402, msg=r_high_free.text)

            # Free user submitting medium quality succeeds (uses quota 1/1)
            with patch("worker.PrayerProcessor.process_clean", return_value=[ar]), \
                 patch("worker.PrayerProcessor._get_duration_ms", return_value=10000.0):
                r_ok1 = self.client.post(
                    "/api/v1/jobs/upload",
                    headers=usr_h,
                    files={"file": ("free_med.wav", wav_bytes, "audio/wav")},
                    data={"mode": "clean", "quality": "medium"},
                )
            self.assertEqual(r_ok1.status_code, 200, msg=r_ok1.text)

            # Second free job exceeds free_daily_quota=1 -> 402 Payment Required
            r_quota_hit = self.client.post(
                "/api/v1/jobs/upload",
                headers=usr_h,
                files={"file": ("free_med2.wav", wav_bytes, "audio/wav")},
                data={"mode": "clean", "quality": "medium"},
            )
            self.assertEqual(r_quota_hit.status_code, 402, msg=r_quota_hit.text)

            # Redeem Pro license key -> upgrades user to Pro VIP
            r_redeem = self.client.post(
                "/api/v1/billing/redeem-license",
                headers=usr_h,
                json={"license_key": key_code},
            )
            self.assertEqual(r_redeem.status_code, 200, msg=r_redeem.text)
            self.assertTrue(r_redeem.json()["user"]["is_pro"])

            # Pro user now passes quota and 320kbps gate
            import main as backend_main
            with backend_main._rate_lock:
                backend_main._rate_map.pop(r_dev.json()["user"]["user_id"], None)
            with patch("worker.PrayerProcessor.process_clean", return_value=[ar]), \
                 patch("worker.PrayerProcessor._get_duration_ms", return_value=10000.0):
                r_pro_high = self.client.post(
                    "/api/v1/jobs/upload",
                    headers=usr_h,
                    files={"file": ("pro_high.wav", wav_bytes, "audio/wav")},
                    data={"mode": "clean", "quality": "high"},
                )
            self.assertEqual(r_pro_high.status_code, 200, msg=r_pro_high.text)

            # Admin can toggle & delete license key
            self.assertEqual(
                self.client.patch(
                    f"/api/v1/admin/licenses/{key_code}",
                    headers=adm_h,
                    json={"active": False},
                ).status_code,
                200,
            )
            self.assertEqual(
                self.client.delete(f"/api/v1/admin/licenses/{key_code}", headers=adm_h).status_code,
                200,
            )
        finally:
            # Always restore default open-access config for clean state
            self.client.patch(
                "/api/v1/admin/config",
                headers=adm_h,
                json={"monetization_enabled": False, "free_daily_quota": 5},
            )

    def test_08_unified_telegram_users_config_and_broadcast(self):
        adm_h = {"Authorization": f"Bearer {self.__class__.admin_token}"}
        from store import app_store

        # Seed a Telegram bot user in the unified app_users table
        now = time.time()
        app_store._exec(
            """
            INSERT OR REPLACE INTO app_users
            (user_id, telegram_id, telegram_username, platform, display_name, role, settings_json, created_at, last_seen)
            VALUES ('tg_990011', '990011', 'qari_tg', 'telegram', 'قارئ تيليجرام', 'user', '{}', ?, ?)
            """,
            (now, now),
        )

        r_tg = self.client.get("/api/v1/admin/users?filter_type=telegram", headers=adm_h)
        self.assertEqual(r_tg.status_code, 200, msg=r_tg.text)
        tg_users = r_tg.json()["users"]
        self.assertTrue(any(u["user_id"] == "tg_990011" and u["platform"] == "telegram" for u in tg_users))

        # Admin toggles independent bot settings via unified config API
        r_bot_cfg = self.client.patch(
            "/api/v1/admin/config",
            headers=adm_h,
            json={"bot_enabled": False, "bot_max_concurrent": 4},
        )
        self.assertEqual(r_bot_cfg.status_code, 200)
        self.assertFalse(r_bot_cfg.json()["config"]["bot_enabled"])
        self.assertEqual(r_bot_cfg.json()["config"]["bot_max_concurrent"], 4)

        # Broadcast to Telegram directly from the unified web control panel
        class _FakeResp:
            status_code = 200
            @staticmethod
            def json():
                return {"ok": True}

        with patch.dict(os.environ, {"TELEGRAM_BOT_TOKEN": "123456:fake-test-token"}), \
             patch("main.requests.post", return_value=_FakeResp()) as m_post:
            r_bcast = self.client.post(
                "/api/v1/admin/telegram/broadcast",
                headers=adm_h,
                json={"title": "إشعار موحد", "body": "تم تحديث النظام"},
            )
        self.assertEqual(r_bcast.status_code, 200, msg=r_bcast.text)
        self.assertGreaterEqual(r_bcast.json()["sent"], 1)
        m_post.assert_called()

        # Restore bot_enabled
        self.client.patch("/api/v1/admin/config", headers=adm_h, json={"bot_enabled": True, "bot_max_concurrent": 3})

    def test_09_billing_security_webhooks_signed_urls_and_cloud_retention(self):
        import hashlib
        import hmac
        import json
        from store import app_store

        adm_h = {"Authorization": f"Bearer {self.__class__.admin_token}"}
        r_dev_a = self.client.post("/api/v1/auth/device", json={"device_id": "sec_device_alpha_01"})
        r_dev_b = self.client.post("/api/v1/auth/device", json={"device_id": "sec_device_beta_02"})
        self.assertEqual(r_dev_a.status_code, 200)
        self.assertEqual(r_dev_b.status_code, 200)
        usr_a_h = {"Authorization": f"Bearer {r_dev_a.json()['access_token']}"}
        usr_b_h = {"Authorization": f"Bearer {r_dev_b.json()['access_token']}"}

        # 1. Signed audio streaming blocks anonymous/other-user scraping
        ar = os.path.join(_TMP, "output", "sec_signed_test.mp3")
        os.makedirs(os.path.dirname(ar), exist_ok=True)
        with open(ar, "wb") as fh:
            fh.write(b"ID3" + b"\x00" * 1024)
        wav_bytes = _make_wav_bytes()
        with patch("worker.PrayerProcessor.process_clean", return_value=[ar]), \
             patch("worker.PrayerProcessor._get_duration_ms", return_value=10000.0):
            r_job_up = self.client.post(
                "/api/v1/jobs/upload",
                headers=usr_a_h,
                files={"file": ("sec.wav", wav_bytes, "audio/wav")},
                data={"mode": "clean", "quality": "medium"},
            )
        self.assertEqual(r_job_up.status_code, 200)
        jid = r_job_up.json()["job"]["job_id"]
        job = self.client.get(f"/api/v1/jobs/{jid}", headers=usr_a_h).json()["job"]
        fname = job["output_files"][0]["filename"]

        # Anonymous request to raw path is rejected (401), wrong user rejected (403)
        self.assertEqual(self.client.get(f"/api/v1/files/{jid}/{fname}").status_code, 401)
        self.assertEqual(self.client.get(f"/api/v1/files/{jid}/{fname}", headers=usr_b_h).status_code, 403)
        # Signed stream_path and owner Bearer succeed (200)
        self.assertEqual(self.client.get(job["output_files"][0]["stream_path"]).status_code, 200)
        self.assertEqual(self.client.get(f"/api/v1/files/{jid}/{fname}", headers=usr_a_h).status_code, 200)

        # 2. License key brute-force lockout (after 6 bad attempts -> 429)
        for _ in range(6):
            r_bad = self.client.post(
                "/api/v1/billing/redeem-license",
                headers=usr_b_h,
                json={"license_key": "NQ-PRO-WRONG-9999"},
            )
            self.assertEqual(r_bad.status_code, 400)
        r_lock = self.client.post(
            "/api/v1/billing/redeem-license",
            headers=usr_b_h,
            json={"license_key": "NQ-PRO-WRONG-9999"},
        )
        self.assertEqual(r_lock.status_code, 429)

        # 3. Payment webhook HMAC verification + idempotent VIP provisioning
        raw_evt = json.dumps({
            "order_id": "ORD-SEC-001",
            "custom_data": {"device_id": "sec_device_alpha_01", "plan": "yearly"},
        }).encode("utf-8")

        with patch.dict(os.environ, {"BILLING_WEBHOOK_SECRET": ""}):
            self.assertEqual(
                self.client.post("/api/v1/webhooks/payment", content=raw_evt).status_code,
                503,
            )

        wh_secret = "whsec_naqaa_super_secret_987"
        bad_sig = "0" * 64
        good_sig = hmac.new(wh_secret.encode("utf-8"), raw_evt, hashlib.sha256).hexdigest()
        with patch.dict(os.environ, {"BILLING_WEBHOOK_SECRET": wh_secret}):
            self.assertEqual(
                self.client.post(
                    "/api/v1/webhooks/payment",
                    content=raw_evt,
                    headers={"X-Signature": bad_sig},
                ).status_code,
                401,
            )
            r_wh1 = self.client.post(
                "/api/v1/webhooks/payment",
                content=raw_evt,
                headers={"X-Signature": f"sha256={good_sig}"},
            )
            self.assertEqual(r_wh1.status_code, 200, msg=r_wh1.text)
            self.assertTrue(r_wh1.json()["license"].startswith("NQ-PRO-"))
            self.assertEqual(r_wh1.json()["upgraded_user_id"], r_dev_a.json()["user"]["user_id"])

            # Replay with same order_id is idempotent
            r_wh2 = self.client.post(
                "/api/v1/webhooks/payment",
                content=raw_evt,
                headers={"X-Signature": good_sig},
            )
            self.assertEqual(r_wh2.status_code, 200)
            self.assertTrue(r_wh2.json().get("idempotent"))
            self.assertEqual(r_wh2.json()["license"], r_wh1.json()["license"])

        # 4. IAP verify endpoint stays locked (403) when Google Play toggle is OFF, and fails closed (501) without secret when ON
        r_iap_locked = self.client.post(
            "/api/v1/billing/verify-iap",
            headers=usr_a_h,
            json={"platform": "android", "product_id": "naqaa_pro_yearly", "purchase_token": "fake_token_123456"},
        )
        self.assertEqual(r_iap_locked.status_code, 403)
        self.client.patch("/api/v1/admin/config", headers=adm_h, json={"google_play_enabled": True})
        r_iap = self.client.post(
            "/api/v1/billing/verify-iap",
            headers=usr_a_h,
            json={"platform": "android", "product_id": "naqaa_pro_yearly", "purchase_token": "fake_token_123456"},
        )
        self.assertEqual(r_iap.status_code, 501)
        self.client.patch("/api/v1/admin/config", headers=adm_h, json={"google_play_enabled": False})

        # 5. Free-tier expired cloud retention purge removes old non-VIP files only
        app_store._exec(
            "UPDATE app_jobs SET completed_at=?, created_at=? WHERE job_id=?",
            (time.time() - 10 * 86400, time.time() - 10 * 86400, jid),
        )
        # Re-create an old completed free user job directly
        free_uid = r_dev_b.json()["user"]["user_id"]
        old_free_job = "oldfree999"
        app_store.create_job(old_free_job, free_uid, "تلاوة قديمة", "clean")
        app_store.complete_job(
            old_free_job, 12.0, 1, [], 90, {},
            [{"filename": "old.mp3", "size_bytes": 100, "blob_url": "", "stream_path": "/api/v1/files/oldfree999/old.mp3"}],
            {}, "dsp", 10,
        )
        app_store._exec(
            "UPDATE app_jobs SET completed_at=?, created_at=? WHERE job_id=?",
            (time.time() - 10 * 86400, time.time() - 10 * 86400, old_free_job),
        )
        self.client.patch("/api/v1/admin/config", headers=adm_h, json={"free_retention_days": 7})
        r_purge = self.client.post("/api/v1/admin/storage/purge-expired", headers=adm_h)
        self.assertEqual(r_purge.status_code, 200)
        self.assertGreaterEqual(r_purge.json()["purged_jobs"], 1)
        # Pro job output_files intact, old free job cleared
        self.assertEqual(len(self.client.get(f"/api/v1/jobs/{jid}", headers=usr_a_h).json()["job"]["output_files"]), 1)
        self.assertEqual(len(self.client.get(f"/api/v1/jobs/{old_free_job}", headers=usr_b_h).json()["job"]["output_files"]), 0)

    def test_09_security_ssrf_domain_kdf_audit_logs_seat_transfer_and_refunds(self):
        import hashlib
        import hmac
        import json
        from unittest.mock import patch
        from auth import create_access_token, create_file_signature, decode_access_token, verify_file_signature

        adm_h = {"Authorization": f"Bearer {self.admin_token}"}
        dev_r = self.client.post("/api/v1/auth/device", json={"device_id": "dev_sec_seat_0001", "display_name": "قارئ أمان"})
        self.assertEqual(dev_r.status_code, 200)
        usr_h = {"Authorization": f"Bearer {dev_r.json()['access_token']}"}
        uid = dev_r.json()["user"]["user_id"]

        # 1. Domain-separated JWT & signed file tokens validate cleanly and reject alg tampering
        tok_usr = create_access_token(uid, "device")
        tok_adm = create_access_token("adm_x", "admin")
        self.assertEqual(decode_access_token(tok_usr)["v"], 2)
        self.assertEqual(decode_access_token(tok_adm)["v"], 2)
        # Swap admin payload with user signature -> rejected
        parts_a = tok_adm.split(".")
        parts_u = tok_usr.split(".")
        self.assertIsNone(decode_access_token(f"{parts_a[0]}.{parts_a[1]}.{parts_u[2]}"))
        fsig = create_file_signature("job99", "audio.mp3")
        self.assertTrue(verify_file_signature("job99", "audio.mp3", fsig))
        self.assertFalse(verify_file_signature("job99", "other.mp3", fsig))

        # 2. SSRF URL guard blocks localhost, cloud metadata, private RFC1918 & credentials
        for bad_url in (
            "http://127.0.0.1:80/api/v1/health",
            "http://localhost:8000/secret",
            "http://169.254.169.254/latest/meta-data/",
            "http://10.0.0.1/internal.mp3",
            "http://192.168.1.5/audio.mp3",
            "http://[::1]/audio.mp3",
            "http://user:pass@example.com/audio.mp3",
            "file:///etc/passwd",
        ):
            r_ssrf = self.client.post("/api/v1/jobs/url", headers=usr_h, json={"url": bad_url, "mode": "clean"})
            self.assertEqual(r_ssrf.status_code, 400, msg=f"SSRF URL was not blocked: {bad_url}")

        # 3. Billing status, seat activation, self-service seat transfer & restore-purchases
        r_lic = self.client.post(
            "/api/v1/admin/licenses",
            headers=adm_h,
            json={"plan_name": "yearly", "duration_days": 365, "max_devices": 1, "note": "Seat transfer test"},
        )
        self.assertEqual(r_lic.status_code, 200)
        key_code = r_lic.json()["licenses"][0]["key_code"]

        self.assertEqual(
            self.client.post("/api/v1/billing/redeem-license", headers=usr_h, json={"license_key": key_code}).status_code,
            200,
        )
        r_st = self.client.get("/api/v1/billing/status", headers=usr_h)
        self.assertEqual(r_st.status_code, 200)
        self.assertTrue(r_st.json()["is_pro"])
        self.assertEqual(len(r_st.json()["licenses"]), 1)
        self.assertEqual(len(r_st.json()["plans"]), 4)

        r_rest = self.client.post("/api/v1/billing/restore-purchases", headers=usr_h, json={})
        self.assertEqual(r_rest.status_code, 200)
        self.assertTrue(r_rest.json()["restored"])

        # Release seat so another device can use the 1-seat key
        r_deact = self.client.post("/api/v1/billing/deactivate-seat", headers=usr_h, json={"license_key": key_code})
        self.assertEqual(r_deact.status_code, 200)
        self.assertFalse(r_deact.json()["user"]["is_pro"])

        dev2_r = self.client.post("/api/v1/auth/device", json={"device_id": "dev_sec_seat_0002", "display_name": "جهاز جديد"})
        usr2_h = {"Authorization": f"Bearer {dev2_r.json()['access_token']}"}
        self.assertEqual(
            self.client.post("/api/v1/billing/redeem-license", headers=usr2_h, json={"license_key": key_code}).status_code,
            200,
        )

        # 4. Payment webhook refund automatically revokes issued license and downgrades device
        with patch.dict(os.environ, {"BILLING_WEBHOOK_SECRET": "whsec_refund_test_456"}):
            buy_evt = json.dumps({
                "order_id": "ord_refund_777",
                "meta": {"event_name": "order_created", "custom_data": {"plan": "yearly", "user_id": uid}},
            }).encode("utf-8")
            buy_sig = hmac.new(b"whsec_refund_test_456", buy_evt, hashlib.sha256).hexdigest()
            r_buy = self.client.post("/api/v1/webhooks/payment", content=buy_evt, headers={"X-Signature": buy_sig})
            self.assertEqual(r_buy.status_code, 200)
            self.assertTrue(self.client.get("/api/v1/billing/status", headers=usr_h).json()["is_pro"])

            ref_evt = json.dumps({
                "order_id": "ord_refund_777",
                "meta": {"event_name": "order_refunded"},
            }).encode("utf-8")
            ref_sig = hmac.new(b"whsec_refund_test_456", ref_evt, hashlib.sha256).hexdigest()
            r_ref = self.client.post("/api/v1/webhooks/payment", content=ref_evt, headers={"X-Signature": ref_sig})
            self.assertEqual(r_ref.status_code, 200)
            self.assertTrue(r_ref.json()["revoked"])
            self.assertFalse(self.client.get("/api/v1/billing/status", headers=usr_h).json()["is_pro"])

        # 5. Admin audit logs and security posture endpoints
        r_logs = self.client.get("/api/v1/admin/audit-logs", headers=adm_h)
        self.assertEqual(r_logs.status_code, 200)
        actions = [l["action"] for l in r_logs.json()["logs"]]
        self.assertIn("admin_license_create", actions)
        self.assertIn("billing_webhook_revoke", actions)

        r_posture = self.client.get("/api/v1/admin/security-posture", headers=adm_h)
        self.assertEqual(r_posture.status_code, 200)
        self.assertTrue(r_posture.json()["posture"]["ssrf_url_guard_enabled"])
        self.assertTrue(r_posture.json()["posture"]["domain_separated_kdf"])
        self.assertTrue(r_posture.json()["posture"]["public_config_allowlist_enforced"])
        self.assertTrue(r_posture.json()["posture"]["token_version_session_revocation"])

    def test_10_public_config_secret_filtering_upload_ext_and_session_revocation(self):
        from store import app_store
        import downloader

        # 1. Public /app-config never leaks unexpected/secret DB keys in app_config
        app_store._exec(
            "INSERT OR REPLACE INTO app_config (key, value_json, updated_at) VALUES (?, ?, ?)",
            ("groq_api_key", '"gsk_should_never_leak_publicly"', time.time()),
        )
        pub_cfg = self.client.get("/api/v1/app-config?app_version=1.5.0").json()["config"]
        self.assertNotIn("groq_api_key", pub_cfg)

        # 2. Downloader SSRF guard directly blocks private/loopback/metadata URLs (Bot + API)
        for bad in (
            "http://127.0.0.1/test.mp3",
            "http://169.254.169.254/latest/meta-data/",
            "http://10.0.0.5/audio.mp3",
            "http://localhost:8000/x.mp3",
            "ftp://example.com/a.mp3",
        ):
            self.assertFalse(downloader._is_safe_public_url(bad), msg=f"Downloader failed to reject {bad}")
            self.assertIsNone(downloader.download_audio_from_url(bad))

        # 3. Upload rejects non-media executable extensions cleanly
        dev = self.client.post("/api/v1/auth/device", json={"device_id": "dev_sec_upload_01", "display_name": "مختبر"})
        self.assertEqual(dev.status_code, 200)
        tok = dev.json()["access_token"]
        h = {"Authorization": f"Bearer {tok}"}

        r_bad_ext = self.client.post(
            "/api/v1/jobs/upload",
            headers=h,
            files={"file": ("exploit.sh", b"#!/bin/sh\necho hi", "text/plain")},
            data={"mode": "clean"},
        )
        self.assertEqual(r_bad_ext.status_code, 400)

        r_bad_init = self.client.post(
            "/api/v1/jobs/upload/init",
            headers=h,
            json={"filename": "payload.exe", "total_bytes": 1024, "total_chunks": 1, "mode": "clean"},
        )
        self.assertEqual(r_bad_init.status_code, 400)

        # 4. Logout-all immediately revokes active JWT via token_version bump
        self.assertEqual(self.client.get("/api/v1/auth/me", headers=h).status_code, 200)
        r_lo = self.client.post("/api/v1/auth/logout-all", headers=h)
        self.assertEqual(r_lo.status_code, 200)
        self.assertEqual(self.client.get("/api/v1/auth/me", headers=h).status_code, 401)

        # 5. Admin password change rotates hash and revokes old admin JWT immediately
        adm_h = {"Authorization": f"Bearer {self.admin_token}"}
        r_cpw = self.client.post(
            "/api/v1/admin/change-password",
            headers=adm_h,
            json={"current_password": "StrongTestPassword!1", "new_password": "NewStrongAdminPass!2026"},
        )
        self.assertEqual(r_cpw.status_code, 200)
        new_adm_tok = r_cpw.json()["access_token"]
        # Old admin token is now rejected with 401
        self.assertEqual(self.client.get("/api/v1/admin/overview", headers=adm_h).status_code, 401)
        # New admin token works cleanly
        new_adm_h = {"Authorization": f"Bearer {new_adm_tok}"}
        self.assertEqual(self.client.get("/api/v1/admin/overview", headers=new_adm_h).status_code, 200)
        # Restore original class password/token so any subsequent tests remain consistent
        r_rest = self.client.post(
            "/api/v1/admin/change-password",
            headers=new_adm_h,
            json={"current_password": "NewStrongAdminPass!2026", "new_password": "StrongTestPassword!1"},
        )
        self.assertEqual(r_rest.status_code, 200)
        self.__class__.admin_token = r_rest.json()["access_token"]

    def test_11_httponly_cookie_csrf_and_totp_mfa_lifecycle(self):
        from fastapi.testclient import TestClient
        from auth import totp_code
        from store import app_store
        import main as backend_main

        # Clear brute-force lockout seeded by earlier brute-force test_02
        app_store.clear_auth_failures("login", f"testclient|{self.admin_email}")
        app_store.clear_auth_failures("login", f"local|{self.admin_email}")

        # Isolated TestClient so cookie jar reflects browser HttpOnly cookie behavior accurately
        cookie_client = TestClient(backend_main.app)

        # 0. Scanner probe paths are rejected immediately with 403
        self.assertEqual(cookie_client.get("/api/.env").status_code, 403)
        self.assertEqual(cookie_client.get("/api/wp-login.php").status_code, 403)

        # 1. Admin login sets HttpOnly SameSite=Strict cookie (and Secure on HTTPS)
        r_login_https = cookie_client.post(
            "/api/v1/auth/login",
            headers={"X-Forwarded-Proto": "https"},
            json={"email": self.admin_email, "password": "StrongTestPassword!1"},
        )
        self.assertEqual(r_login_https.status_code, 200, msg=r_login_https.text)
        https_cookie_hdr = r_login_https.headers.get("set-cookie", "").lower()
        self.assertIn("naqaa_admin_session=", https_cookie_hdr)
        self.assertIn("httponly", https_cookie_hdr)
        self.assertIn("secure", https_cookie_hdr)
        self.assertIn("samesite=strict", https_cookie_hdr)

        # Login over plain testserver HTTP so TestClient cookie jar transmits cookie in test requests
        r_login = cookie_client.post(
            "/api/v1/auth/login",
            json={"email": self.admin_email, "password": "StrongTestPassword!1"},
        )
        self.assertEqual(r_login.status_code, 200, msg=r_login.text)
        set_cookie_hdr = r_login.headers.get("set-cookie", "").lower()
        self.assertIn("naqaa_admin_session=", set_cookie_hdr)
        self.assertIn("httponly", set_cookie_hdr)
        self.assertIn("samesite=strict", set_cookie_hdr)

        # 2. Cookie-only GET /auth/me works without any Authorization header
        r_me = cookie_client.get("/api/v1/auth/me")
        self.assertEqual(r_me.status_code, 200, msg=r_me.text)
        self.assertEqual(r_me.json()["user"]["role"], "admin")
        self.assertFalse(r_me.json()["user"].get("mfa_enabled", False))

        # 3. CSRF guard rejects state-changing cookie requests without X-Naqaa-CSRF: 1 or from disallowed Origin
        r_csrf_miss = cookie_client.patch("/api/v1/admin/config", json={"rate_limit_sec": 30})
        self.assertEqual(r_csrf_miss.status_code, 403, msg=r_csrf_miss.text)

        r_csrf_bad_origin = cookie_client.patch(
            "/api/v1/admin/config",
            headers={"X-Naqaa-CSRF": "1", "Origin": "https://evil-attacker.example"},
            json={"rate_limit_sec": 30},
        )
        self.assertEqual(r_csrf_bad_origin.status_code, 403, msg=r_csrf_bad_origin.text)

        r_csrf_ok = cookie_client.patch(
            "/api/v1/admin/config",
            headers={"X-Naqaa-CSRF": "1", "Origin": "https://naqaa-tilawah.vercel.app"},
            json={"rate_limit_sec": 30},
        )
        self.assertEqual(r_csrf_ok.status_code, 200, msg=r_csrf_ok.text)

        # 4. Full TOTP MFA enrollment, verification, recovery code single-use & disable
        csrf_h = {"X-Naqaa-CSRF": "1"}
        r_setup = cookie_client.post("/api/v1/admin/mfa/setup", headers=csrf_h)
        self.assertEqual(r_setup.status_code, 200, msg=r_setup.text)
        secret = r_setup.json()["secret"]
        self.assertTrue(r_setup.json()["otpauth_uri"].startswith("otpauth://totp/"))

        # Wrong code fails to enable MFA
        r_en_bad = cookie_client.post("/api/v1/admin/mfa/enable", headers=csrf_h, json={"code": "000000"})
        if totp_code(secret) != "000000":
            self.assertEqual(r_en_bad.status_code, 400)

        # Valid 6-digit TOTP enables MFA and returns 8 one-time recovery codes
        r_en_ok = cookie_client.post("/api/v1/admin/mfa/enable", headers=csrf_h, json={"code": totp_code(secret)})
        self.assertEqual(r_en_ok.status_code, 200, msg=r_en_ok.text)
        recovery_codes = r_en_ok.json()["recovery_codes"]
        self.assertEqual(len(recovery_codes), 8)

        # Posture reflects active Cookie+CSRF guard and Admin MFA
        r_pos = cookie_client.get("/api/v1/admin/security-posture")
        self.assertEqual(r_pos.status_code, 200)
        pos = r_pos.json()["posture"]
        self.assertTrue(pos["httponly_cookie_csrf_guard"])
        self.assertTrue(pos["totp_mfa_supported"])
        self.assertTrue(pos["admin_mfa_enabled"])

        # Logout clears HttpOnly cookie (and enforces CSRF when cookie is present)
        self.assertEqual(cookie_client.post("/api/v1/auth/logout").status_code, 403)
        self.assertEqual(cookie_client.post("/api/v1/auth/logout", headers=csrf_h).status_code, 200)
        self.assertEqual(cookie_client.get("/api/v1/auth/me").status_code, 401)

        # Password login now requires step-2 MFA challenge and returns NO access_token
        r_step1 = cookie_client.post(
            "/api/v1/auth/login",
            json={"email": self.admin_email, "password": "StrongTestPassword!1"},
        )
        self.assertEqual(r_step1.status_code, 200, msg=r_step1.text)
        self.assertTrue(r_step1.json().get("mfa_required"))
        self.assertNotIn("access_token", r_step1.json())
        challenge = r_step1.json()["mfa_challenge_token"]

        # Invalid MFA code is rejected
        r_mfa_bad = cookie_client.post(
            "/api/v1/auth/mfa/verify",
            json={"challenge_token": challenge, "code": "999999" if totp_code(secret) != "999999" else "111111"},
        )
        self.assertEqual(r_mfa_bad.status_code, 401)

        # Valid TOTP completes login and sets HttpOnly cookie
        r_mfa_ok = cookie_client.post(
            "/api/v1/auth/mfa/verify",
            json={"challenge_token": challenge, "code": totp_code(secret)},
        )
        self.assertEqual(r_mfa_ok.status_code, 200, msg=r_mfa_ok.text)
        self.assertEqual(cookie_client.get("/api/v1/auth/me").status_code, 200)

        # One-time recovery code works once and fails on replay
        rec_code = recovery_codes[0]
        r_step1_b = cookie_client.post(
            "/api/v1/auth/login",
            json={"email": self.admin_email, "password": "StrongTestPassword!1"},
        )
        ch_b = r_step1_b.json()["mfa_challenge_token"]
        r_rec_ok = cookie_client.post("/api/v1/auth/mfa/verify", json={"challenge_token": ch_b, "code": rec_code})
        self.assertEqual(r_rec_ok.status_code, 200, msg=r_rec_ok.text)
        r_rec_replay = cookie_client.post("/api/v1/auth/mfa/verify", json={"challenge_token": ch_b, "code": rec_code})
        self.assertEqual(r_rec_replay.status_code, 401)

        # Disable MFA cleanly (rotates session token_version and re-issues cookie)
        r_dis = cookie_client.post(
            "/api/v1/admin/mfa/disable",
            headers=csrf_h,
            json={"current_password": "StrongTestPassword!1", "code": totp_code(secret)},
        )
        self.assertEqual(r_dis.status_code, 200, msg=r_dis.text)
        self.assertFalse(r_dis.json()["user"]["mfa_enabled"])
        self.__class__.admin_token = r_dis.json()["access_token"]

    def test_12_admin_subscriptions_comp_free_cancel_google_play_and_reports(self):
        import hashlib
        import hmac
        import billing_gateways

        adm_h = {"Authorization": f"Bearer {self.admin_token}"}
        try:
            # 1. Google Play and Apple IAP default to locked OFF until store release
            pub_cfg = self.client.get("/api/v1/app-config?app_version=1.7.0").json()["config"]
            self.assertFalse(pub_cfg["google_play_enabled"])
            self.assertFalse(pub_cfg["apple_iap_enabled"])
            self.assertFalse(pub_cfg["payments_frozen"])

            dev_r = self.client.post(
                "/api/v1/auth/device",
                json={"device_id": "dev_billing_hub_001", "display_name": "قارئ الاشتراكات"},
            )
            self.assertEqual(dev_r.status_code, 200)
            uid = dev_r.json()["user"]["user_id"]
            usr_h = {"Authorization": f"Bearer {dev_r.json()['access_token']}"}

            # 2. Admin grants Comp Free VIP exemption to chosen user, then revokes it
            r_comp = self.client.post(
                "/api/v1/admin/billing/comp-grant",
                headers=adm_h,
                json={"user_id": uid, "duration_days": 0, "reason": "إعفاء مجاني لحافظ قرآن"},
            )
            self.assertEqual(r_comp.status_code, 200, msg=r_comp.text)
            self.assertTrue(r_comp.json()["user"]["is_pro"])
            self.assertTrue(r_comp.json()["user"]["is_comp_free"])
            self.assertEqual(r_comp.json()["user"]["vip_source"], "admin_comp")

            r_rev = self.client.post(
                "/api/v1/admin/billing/revoke-subscription",
                headers=adm_h,
                json={"user_id": uid, "reason": "انتهاء الفترة الخاصة", "deactivate_licenses": True},
            )
            self.assertEqual(r_rev.status_code, 200, msg=r_rev.text)
            self.assertFalse(r_rev.json()["user"]["is_pro"])

            # 3. Google Play purchase verification when admin turns google_play_enabled ON
            self.client.patch("/api/v1/admin/config", headers=adm_h, json={"google_play_enabled": True})
            with patch(
                "main.verify_google_play_purchase",
                return_value=(
                    True,
                    {
                        "order_id": "GPA.3311-2200-1100-99999",
                        "expires_at": time.time() + 365 * 86400,
                        "duration_days": 365,
                        "acknowledged": True,
                        "raw_state": "SUBSCRIPTION_STATE_ACTIVE",
                    },
                    "",
                ),
            ):
                r_gp = self.client.post(
                    "/api/v1/billing/verify-iap",
                    headers=usr_h,
                    json={
                        "platform": "android",
                        "product_id": "naqaa_pro_yearly",
                        "purchase_token": "gp_tok_verified_abcdef123456",
                    },
                )
            self.assertEqual(r_gp.status_code, 200, msg=r_gp.text)
            self.assertTrue(r_gp.json()["user"]["is_pro"])
            self.assertEqual(r_gp.json()["user"]["vip_source"], "google_play")

            # Cross-device purchase token replay is rejected (409)
            dev2 = self.client.post("/api/v1/auth/device", json={"device_id": "dev_billing_hub_002"}).json()
            usr2_h = {"Authorization": f"Bearer {dev2['access_token']}"}
            self.assertEqual(
                self.client.post(
                    "/api/v1/billing/verify-iap",
                    headers=usr2_h,
                    json={
                        "platform": "android",
                        "product_id": "naqaa_pro_yearly",
                        "purchase_token": "gp_tok_verified_abcdef123456",
                    },
                ).status_code,
                409,
            )

            # 4. Manual B2B payment + license issuance + admin cancellation/refund revokes VIP
            r_man = self.client.post(
                "/api/v1/admin/billing/transactions/manual",
                headers=adm_h,
                json={
                    "user_id": dev2["user"]["user_id"],
                    "gateway": "bank_transfer",
                    "plan_id": "b2b",
                    "amount_cents": 7900,
                    "currency": "USD",
                    "duration_days": 365,
                    "note": "=CMD|FormulaInjectionTest",
                    "issue_license_key": True,
                    "max_devices": 5,
                },
            )
            self.assertEqual(r_man.status_code, 200, msg=r_man.text)
            man_tx_id = r_man.json()["transaction"]["tx_id"]
            self.assertTrue(r_man.json()["user"]["is_pro"])

            r_cancel_tx = self.client.post(
                f"/api/v1/admin/billing/transactions/{man_tx_id}/cancel",
                headers=adm_h,
                json={"action": "refunded", "reason": "استرداد تجريبي"},
            )
            self.assertEqual(r_cancel_tx.status_code, 200, msg=r_cancel_tx.text)
            self.assertEqual(r_cancel_tx.json()["transaction"]["status"], "refunded")
            self.assertFalse(self.client.get("/api/v1/billing/status", headers=usr2_h).json()["is_pro"])

            # 5. Admin Billing Dashboard Reports & Formula-Safe CSV Export
            r_dash = self.client.get("/api/v1/admin/billing/dashboard", headers=adm_h)
            self.assertEqual(r_dash.status_code, 200, msg=r_dash.text)
            dash = r_dash.json()
            self.assertGreaterEqual(dash["reports"]["gross_revenue_cents"], 7900)
            self.assertGreaterEqual(dash["reports"]["refunded_cents"], 7900)
            self.assertEqual(len(dash["reports"]["daily_series"]), 14)

            r_csv = self.client.get("/api/v1/admin/billing/reports/export.csv", headers=adm_h)
            self.assertEqual(r_csv.status_code, 200)
            csv_txt = r_csv.content.decode("utf-8-sig")
            self.assertIn("'=CMD|FormulaInjectionTest", csv_txt)

            # 6. Multi-gateway signature checks (Paddle / Stripe)
            body = b'{"event":"test"}'
            ts_now = str(int(time.time()))
            p_sig = hmac.new(b"wh_multi_sec", f"{ts_now}:".encode("utf-8") + body, hashlib.sha256).hexdigest()
            self.assertTrue(
                billing_gateways.verify_web_payment_signature(
                    body, "wh_multi_sec", paddle_signature=f"ts={ts_now};h1={p_sig}"
                )[0]
            )
            s_sig = hmac.new(b"wh_multi_sec", f"{ts_now}.".encode("utf-8") + body, hashlib.sha256).hexdigest()
            self.assertTrue(
                billing_gateways.verify_web_payment_signature(
                    body, "wh_multi_sec", stripe_signature=f"t={ts_now},v1={s_sig}"
                )[0]
            )

            # 7. Emergency Payments Freeze immediately closes all gateways & Google Play
            r_frz = self.client.post(
                "/api/v1/admin/billing/emergency-freeze",
                headers=adm_h,
                json={"freeze": True, "reason": "تحضير للنشر المجاني"},
            )
            self.assertEqual(r_frz.status_code, 200)
            self.assertTrue(r_frz.json()["config"]["payments_frozen"])
            self.assertFalse(r_frz.json()["config"]["google_play_enabled"])
            self.assertEqual(
                self.client.post(
                    "/api/v1/billing/verify-iap",
                    headers=usr_h,
                    json={"platform": "android", "product_id": "naqaa_pro_yearly", "purchase_token": "another_tok_987654"},
                ).status_code,
                403,
            )
        finally:
            self.client.patch(
                "/api/v1/admin/config",
                headers=adm_h,
                json={"payments_frozen": False, "monetization_enabled": False, "google_play_enabled": False, "apple_iap_enabled": False},
            )

    def test_13_multi_cloud_portability_s3_sigv4_same_origin_and_posture(self):
        import storage

        # 1. S3-compatible (R2 / AWS / MinIO) storage detection, SigV4 signing, and trusted host guard
        s3_env = {
            "STORAGE_PROVIDER": "s3",
            "S3_ENDPOINT": "https://r2.cloudflarestorage.com",
            "S3_BUCKET": "naqaa-audio",
            "S3_REGION": "auto",
            "S3_ACCESS_KEY_ID": "AKIA_TEST_KEY",
            "S3_SECRET_ACCESS_KEY": "secret_test_key_value",
            "S3_PUBLIC_BASE_URL": "https://cdn.naqaa-custom.example",
            "BLOB_READ_WRITE_TOKEN": "",
        }
        with patch.dict(os.environ, s3_env):
            st = storage.get_storage_status()
            self.assertEqual(st["provider"], "s3")
            self.assertTrue(st["s3_configured"])
            self.assertTrue(storage.is_trusted_storage_url("https://cdn.naqaa-custom.example/audio.mp3"))
            self.assertTrue(storage.is_trusted_storage_url("https://my.public.blob.vercel-storage.com/a.mp3"))
            self.assertFalse(storage.is_trusted_storage_url("https://evil-untrusted.example/a.mp3"))

            hdrs = storage._sign_s3_v4_headers(
                "PUT",
                "https://r2.cloudflarestorage.com/naqaa-audio/test.mp3",
                storage._s3_config(),
                b"ID3",
                content_type="audio/mpeg",
            )
            self.assertTrue(hdrs["Authorization"].startswith("AWS4-HMAC-SHA256 Credential=AKIA_TEST_KEY/"))
            self.assertIn("x-amz-date", hdrs)

        # 2. Custom-domain same-origin CSRF allowance (Railway / Render / Fly.io / VPS domain portability)
        from fastapi.testclient import TestClient
        import main as backend_main
        from store import app_store

        app_store.clear_auth_failures("login", f"testclient|{self.admin_email}")
        app_store.clear_auth_failures("login", f"local|{self.admin_email}")
        c_custom = TestClient(backend_main.app)
        self.assertEqual(
            c_custom.post("/api/v1/auth/login", json={"email": self.admin_email, "password": "StrongTestPassword!1"}).status_code,
            200,
        )
        r_same_host = c_custom.patch(
            "/api/v1/admin/config",
            headers={
                "Host": "naqaa.custom-cloud.example",
                "Origin": "https://naqaa.custom-cloud.example",
                "X-Naqaa-CSRF": "1",
            },
            json={"rate_limit_sec": 10},
        )
        self.assertEqual(r_same_host.status_code, 200, msg=r_same_host.text)

        # 3. Security posture exposes active hosting_platform & storage_provider accurately
        pos = c_custom.get("/api/v1/admin/security-posture").json()["posture"]
        self.assertIn(pos["hosting_platform"], ("vercel", "railway", "render", "fly.io", "docker", "local"))
        self.assertIn(pos["storage_provider"], ("vercel_blob", "s3", "local"))

    def test_14_qa_kv_cleanup_bot_parity_and_seat_metadata(self):
        from store import app_store
        import database as bot_db_mod

        # 1. system_kv delete & clear_auth_failures actually remove rows (no dead `{}` rows left behind)
        app_store.record_auth_failure("qa_bucket", "tester_ident")
        app_store.clear_auth_failures("qa_bucket", "tester_ident")
        kv_leftover = app_store._fetchone(
            "SELECT key FROM system_kv WHERE key LIKE ?",
            ("auth_rl:qa_bucket:%",),
        )
        self.assertIsNone(kv_leftover)

        # 2. Chunked upload cleans up its upload:* row after completion
        c_dev = TestClient(app)
        r_dev = c_dev.post("/api/v1/auth/device", json={"device_id": "qa_chunk_cleanup_dev_001"})
        self.assertEqual(r_dev.status_code, 200, msg=r_dev.text)
        dev_tok = r_dev.json()["access_token"]
        wav_bytes = _make_wav_bytes()
        r_init = c_dev.post(
            "/api/v1/jobs/upload/init",
            headers={"Authorization": f"Bearer {dev_tok}"},
            json={
                "filename": "qa_chunk.wav",
                "title": "QA Chunk Cleanup",
                "mode": "clean",
                "total_bytes": len(wav_bytes),
                "total_chunks": 1,
            },
        )
        self.assertEqual(r_init.status_code, 200, msg=r_init.text)
        upload_id = r_init.json()["upload_id"]
        r_part = c_dev.post(
            f"/api/v1/jobs/upload/{upload_id}/chunk?index=0",
            headers={"Authorization": f"Bearer {dev_tok}"},
            files={"file": ("part_0.bin", wav_bytes, "application/octet-stream")},
        )
        self.assertEqual(r_part.status_code, 200, msg=r_part.text)
        with patch("main.run_audio_job"):
            r_fin = c_dev.post(
                f"/api/v1/jobs/upload/{upload_id}/complete",
                headers={"Authorization": f"Bearer {dev_tok}"},
            )
        self.assertEqual(r_fin.status_code, 200, msg=r_fin.text)
        self.assertIsNone(app_store.get_system_kv(f"upload:{upload_id}"))

        # 3. License seat deactivation clears stale vip_source / vip_plan / comp metadata
        c_admin = TestClient(app)
        app_store.clear_auth_failures("login", f"testclient|{self.admin_email}")
        self.assertEqual(
            c_admin.post("/api/v1/auth/login", json={"email": self.admin_email, "password": "StrongTestPassword!1"}).status_code,
            200,
        )
        lic = c_admin.post(
            "/api/v1/admin/licenses",
            headers={"X-Naqaa-CSRF": "1"},
            json={"plan_name": "yearly", "duration_days": 90, "max_devices": 2},
        ).json()["licenses"][0]
        code = lic["key_code"]
        r_redeem = c_dev.post(
            "/api/v1/billing/redeem-license",
            headers={"Authorization": f"Bearer {dev_tok}"},
            json={"license_key": code},
        )
        self.assertEqual(r_redeem.status_code, 200, msg=r_redeem.text)
        self.assertEqual(r_redeem.json()["user"]["vip_source"], "license_key")
        r_deact = c_dev.post(
            "/api/v1/billing/deactivate-seat",
            headers={"Authorization": f"Bearer {dev_tok}"},
            json={"license_key": code},
        )
        self.assertEqual(r_deact.status_code, 200, msg=r_deact.text)
        self.assertEqual(r_deact.json()["user"]["role"], "device")
        self.assertEqual(r_deact.json()["user"]["vip_source"], "")
        self.assertEqual(r_deact.json()["user"]["vip_plan"], "")

        # 4. BotDatabase parity: _ensure_columns, redeem_license_key sets vip_source & expires cleanly
        bot_db = bot_db_mod.BotDatabase(db_path=os.path.join(_TMP, "bot_qa_parity.db"))
        bot_db._exec(
            """
            INSERT INTO license_keys
            (key_code, plan_name, duration_days, max_devices, redeemed_count, redeemed_users_json, note, active, created_at)
            VALUES (?, ?, ?, ?, 0, '[]', '', 1, ?)
            """,
            ("NQ-PRO-BOTQA-0001", "pro", 30, 1, time.time()),
        )
        bot_u, bot_err = bot_db.redeem_license_key("NQ-PRO-BOTQA-0001", 99887766)
        self.assertEqual(bot_err, "")
        self.assertEqual(bot_u["role"], "vip")
        self.assertEqual(bot_u["vip_source"], "license_key")
        self.assertEqual(bot_u["vip_plan"], "pro")

        # Expire bot user's VIP and check stale metadata is cleared on _hydrate_user
        bot_db._exec("UPDATE app_users SET vip_expires_at=? WHERE user_id=?", (time.time() - 10, bot_u["user_id"]))
        reverted = bot_db.get_user(99887766)
        self.assertEqual(reverted["role"], "user")
        self.assertEqual(reverted["vip_source"], "")
        self.assertEqual(reverted["vip_plan"], "")

    def test_15_platform_controls_panic_lock_error_sanitization_and_formats(self):
        from errors import sanitize_public_error
        from store import app_store

        # 1. Error sanitization blocks sensitive secrets, SQL errors, paths, and tokens
        self.assertNotIn("psycopg", sanitize_public_error("psycopg.OperationalError: password auth failed"))
        self.assertNotIn("C:\\", sanitize_public_error("File C:\\Users\\secret\\db.sqlite broken"))
        self.assertNotIn("Bearer", sanitize_public_error("Authorization: Bearer eyJhbGciOiJIUzI1NiJ9.secret"))
        self.assertIn("يوتيوب", sanitize_public_error("ERROR: Sign in to confirm you’re not a bot"))

        # 2. Admin platform endpoints + SSRF deploy hook validation + masked tokens
        c_adm = TestClient(app)
        app_store.clear_auth_failures("login", f"testclient|{self.admin_email}")
        self.assertEqual(
            c_adm.post("/api/v1/auth/login", json={"email": self.admin_email, "password": "StrongTestPassword!1"}).status_code,
            200,
        )
        adm_h = {"X-Naqaa-CSRF": "1"}

        r_plat = c_adm.get("/api/v1/admin/platform", headers=adm_h)
        self.assertEqual(r_plat.status_code, 200, msg=r_plat.text)
        plat = r_plat.json()
        self.assertIn("diagnostics", plat)
        self.assertIn("m4a", plat["diagnostics"]["supported_output_formats"])
        self.assertIn("opus", plat["diagnostics"]["supported_output_formats"])

        r_bad_hook = c_adm.patch(
            "/api/v1/admin/platform",
            headers=adm_h,
            json={"vercel_deploy_hook_url": "https://evil.example/hook"},
        )
        self.assertEqual(r_bad_hook.status_code, 400)

        r_ok_hook = c_adm.patch(
            "/api/v1/admin/platform",
            headers=adm_h,
            json={
                "active_provider": "vercel",
                "standby_provider": "railway",
                "vercel_token": "vercel_secret_token_999888777",
                "vercel_deploy_hook_url": "https://api.vercel.com/v1/integrations/deploy/prj_test/hook_secret_123456",
            },
        )
        self.assertEqual(r_ok_hook.status_code, 200, msg=r_ok_hook.text)
        cfg_plat = r_ok_hook.json()["config"]
        self.assertTrue(cfg_plat["has_vercel_token"])
        self.assertTrue(cfg_plat["has_deploy_hook"])
        self.assertNotIn("999888777", cfg_plat["vercel_token_masked"])
        self.assertNotIn("hook_secret_123456", cfg_plat["deploy_hook_masked"])

        # 3. 1-click Panic Store Lock closes monetization & gateways cleanly
        try:
            r_lock = c_adm.post("/api/v1/admin/panic-lock", headers=adm_h)
            self.assertEqual(r_lock.status_code, 200, msg=r_lock.text)
            locked_cfg = r_lock.json()["config"]
            self.assertFalse(locked_cfg["monetization_enabled"])
            self.assertFalse(locked_cfg["google_play_enabled"])
            self.assertFalse(locked_cfg["apple_iap_enabled"])
            self.assertTrue(locked_cfg["payments_frozen"])

            # 4. Expanded upload extensions (.mkv) & multi-format lossless Pro gating
            c_dev = TestClient(app)
            r_dev = c_dev.post("/api/v1/auth/device", json={"device_id": "dev-fmt-test-0001", "display_name": "FormatTester"})
            self.assertEqual(r_dev.status_code, 200, msg=r_dev.text)
            dev_tok = r_dev.json()["access_token"]
            dev_h = {"Authorization": f"Bearer {dev_tok}"}

            # Expanded extension (.mkv) passes upload/init validation
            r_mkv = c_dev.post(
                "/api/v1/jobs/upload/init",
                headers=dev_h,
                json={"filename": "taraweeh.mkv", "total_bytes": 4096, "total_chunks": 1, "mode": "merged", "output_format": "m4a"},
            )
            self.assertEqual(r_mkv.status_code, 200, msg=r_mkv.text)

            # Turn on monetization to verify lossless FLAC requires VIP on upload/url endpoints
            c_adm.patch("/api/v1/admin/config", headers=adm_h, json={"monetization_enabled": True, "payments_frozen": False})
            r_flac_blocked = c_dev.post(
                "/api/v1/jobs/upload/init",
                headers=dev_h,
                json={"filename": "rec.wav", "total_bytes": 4096, "total_chunks": 1, "mode": "clean", "output_format": "flac"},
            )
            self.assertEqual(r_flac_blocked.status_code, 402, msg=r_flac_blocked.text)

            # 5. Admin user filters & overview/billing Postgres SQL compatibility (no raw LIKE '%'' error)
            for flt in ("all", "app", "telegram", "vip", "admin", "banned"):
                rf = c_adm.get(f"/api/v1/admin/users?filter_type={flt}", headers=adm_h)
                self.assertEqual(rf.status_code, 200, msg=f"filter={flt}: {rf.text}")
            self.assertEqual(c_adm.get("/api/v1/admin/overview", headers=adm_h).status_code, 200)
            self.assertEqual(c_adm.get("/api/v1/admin/billing/dashboard", headers=adm_h).status_code, 200)

            orig_pg = app_store.is_postgres
            try:
                app_store.is_postgres = True
                self.assertIn("%%", app_store._sql("SELECT COUNT(*) FROM app_users WHERE user_id LIKE 'tg_%' AND role=?"))
                self.assertIn("%s", app_store._sql("SELECT COUNT(*) FROM app_users WHERE user_id LIKE 'tg_%' AND role=?"))
                self.assertEqual(
                    app_store._sql("SELECT * FROM license_keys WHERE key_code=%s FOR UPDATE"),
                    "SELECT * FROM license_keys WHERE key_code=%s FOR UPDATE",
                )
            finally:
                app_store.is_postgres = orig_pg
        finally:
            c_adm.patch(
                "/api/v1/admin/config",
                headers=adm_h,
                json={"monetization_enabled": False, "payments_frozen": False, "google_play_enabled": False, "apple_iap_enabled": False},
            )

    def test_16_ephemeral_hygiene_google_play_rtdn_mode_switch_and_data_deletion(self):
        import base64
        from cryptography.hazmat.primitives import serialization
        from cryptography.hazmat.primitives.asymmetric import rsa
        from database import db as core_db
        from store import app_store

        c_adm = TestClient(app)
        app_store.clear_auth_failures("login", f"testclient|{self.admin_email}")
        self.assertEqual(
            c_adm.post("/api/v1/auth/login", json={"email": self.admin_email, "password": "StrongTestPassword!1"}).status_code,
            200,
        )
        adm_h = {"X-Naqaa-CSRF": "1"}

        c_dev = TestClient(app)
        r_dev = c_dev.post("/api/v1/auth/device", json={"device_id": "dev-eph-play-0001", "display_name": "EphemeralTester"})
        self.assertEqual(r_dev.status_code, 200, msg=r_dev.text)
        dev_uid = r_dev.json()["user"]["user_id"]
        dev_h = {"Authorization": f"Bearer {r_dev.json()['access_token']}"}

        # 1. Feedback triggers ML distillation & immediately strips raw `features_json` snapshot in ephemeral mode
        jid = "jobeph001"
        app_store.create_job(jid, dev_uid, "سورة الفجر", "merged")
        app_store.complete_job(
            job_id=jid,
            duration_sec=30.0,
            rakahs_detected=1,
            surahs=["الفجر"],
            purity_score=94,
            analysis={"kept_sec": 28.0, "removed_sec": 2.0},
            output_files=[{"filename": "out.mp3", "size_bytes": 12000, "blob_url": ""}],
            features_snapshot={
                "islands": [{"features": [0.1] * 8, "predicted_transition": False, "dur_ms": 4000}],
                "fatiha_gaps": [{"g_start": 14000, "g_end": 15000, "gap_dur": 1000, "t_rel": 14500, "features": [0.2] * 9, "chosen": True}],
                "boundaries": [],
            },
            engine_used="ml_acoustic",
            processing_ms=500,
        )
        r_fb = c_dev.post(f"/api/v1/jobs/{jid}/feedback", headers=dev_h, json={"feedback": "good"})
        self.assertEqual(r_fb.status_code, 200, msg=r_fb.text)
        self.assertGreaterEqual(r_fb.json()["learned_samples"], 2)
        job_after_fb = app_store.get_job(jid, include_features=True)
        self.assertEqual(job_after_fb["features"], {})

        # 2. ML pruning caps rolling experience table & Storage Purge clears orphan chunks + status telemetry
        core_db.add_ml_experiences([("transition", 0, [0.1] * 8, "test_prune", 1.0, "") for _ in range(40)])
        pruned_cnt = core_db.prune_ml_experiences(keep_latest=25)
        self.assertGreater(pruned_cnt, 0)
        self.assertLessEqual(core_db.count_ml_experiences(), 25)

        app_store.set_system_kv("upload:orphan_test_1", {"user_id": dev_uid})
        app_store._exec("UPDATE system_kv SET updated_at=? WHERE key=?", (time.time() - 9000, "upload:orphan_test_1"))
        r_st = c_adm.get("/api/v1/admin/storage/status", headers=adm_h)
        self.assertEqual(r_st.status_code, 200, msg=r_st.text)
        self.assertGreaterEqual(r_st.json()["debris"]["orphan_upload_chunks"], 1)

        r_purge = c_adm.post("/api/v1/admin/storage/purge-expired", headers=adm_h, json={"retrain_first": True, "deep": True})
        self.assertEqual(r_purge.status_code, 200, msg=r_purge.text)
        self.assertGreaterEqual(r_purge.json()["report"]["purged_orphan_chunks"], 1)

        # 3. User self-data deletion (Google Play Data Safety)
        r_del_me = c_dev.delete("/api/v1/users/me/data", headers=dev_h)
        self.assertEqual(r_del_me.status_code, 200, msg=r_del_me.text)
        self.assertIsNone(app_store.get_job(jid))

        # 4. Billing 1-click Mode Switcher + Google Play Service Account Vault + RTDN Cancellation Webhook
        try:
            r_m1 = c_adm.post("/api/v1/admin/billing/set-mode", headers=adm_h, json={"mode": "web_and_licenses"})
            self.assertEqual(r_m1.status_code, 200, msg=r_m1.text)
            self.assertTrue(r_m1.json()["config"]["monetization_enabled"])
            self.assertTrue(r_m1.json()["config"]["web_checkout_enabled"])
            self.assertFalse(r_m1.json()["config"]["google_play_enabled"])

            r_m2 = c_adm.post("/api/v1/admin/billing/set-mode", headers=adm_h, json={"mode": "google_play_live"})
            self.assertEqual(r_m2.status_code, 200, msg=r_m2.text)
            self.assertTrue(r_m2.json()["config"]["google_play_enabled"])

            # Save synthetic RSA Google Play Service Account JSON securely (masked in status, never leaked)
            priv = rsa.generate_private_key(public_exponent=65537, key_size=2048)
            pem = priv.private_bytes(
                encoding=serialization.Encoding.PEM,
                format=serialization.PrivateFormat.PKCS8,
                encryption_algorithm=serialization.NoEncryption(),
            ).decode("utf-8")
            sa_payload = json.dumps({"client_email": "play-verifier@naqaa-tilawah.iam.gserviceaccount.com", "private_key": pem})
            r_sa = c_adm.post(
                "/api/v1/admin/billing/google-play/credentials",
                headers=adm_h,
                json={"action": "save", "service_account_json": sa_payload},
            )
            self.assertEqual(r_sa.status_code, 200, msg=r_sa.text)
            self.assertTrue(r_sa.json()["gateways"]["google_play"]["credentials_configured"])
            self.assertNotIn("BEGIN PRIVATE KEY", r_sa.text)

            # Simulate existing Google Play Pro user + transaction & test RTDN CANCELED webhook revokes access
            fake_ptok = "gplay_tok_rtdn_test_99887766"
            tok_hash = hashlib.sha256(fake_ptok.encode("utf-8")).hexdigest()[:40]
            app_store.grant_vip_subscription(dev_uid, duration_days=365, vip_source="google_play", vip_plan="yearly")
            app_store.record_payment_transaction(
                user_id=dev_uid,
                platform="android",
                gateway="google_play",
                plan_id="yearly",
                amount_cents=1999,
                currency="USD",
                status="completed",
                external_order_id="GPA.1234-5678",
                purchase_token_hash=tok_hash,
            )
            rtdn_inner = json.dumps({
                "packageName": "com.naqaatilawah.naqaa_tilawah",
                "subscriptionNotification": {
                    "notificationType": 3,
                    "purchaseToken": fake_ptok,
                    "subscriptionId": "naqaa_pro_yearly",
                },
            }).encode("utf-8")
            r_rtdn = c_dev.post(
                "/api/v1/webhooks/google-play",
                json={"message": {"data": base64.b64encode(rtdn_inner).decode("ascii")}},
            )
            self.assertEqual(r_rtdn.status_code, 200, msg=r_rtdn.text)
            self.assertEqual(r_rtdn.json()["action"], "revoked")
            self.assertFalse(app_store.get_user(dev_uid)["is_pro"])
        finally:
            c_adm.post("/api/v1/admin/billing/google-play/credentials", headers=adm_h, json={"action": "clear"})
            c_adm.post("/api/v1/admin/billing/set-mode", headers=adm_h, json={"mode": "free_open"})
            c_adm.patch("/api/v1/admin/config", headers=adm_h, json={"payments_frozen": False})

    def test_99_cors_preflight_and_admin_users_app_filter(self):
        # Verify Flutter Web custom security headers pass CORS preflight cleanly (no 400 Bad Request)
        r_opt = self.client.options(
            "/api/v1/auth/device",
            headers={
                "Origin": "https://naqaa-tilawah.vercel.app",
                "Access-Control-Request-Method": "POST",
                "Access-Control-Request-Headers": "content-type,authorization,x-client-platform,x-client-timestamp,x-client-nonce",
            },
        )
        self.assertEqual(r_opt.status_code, 200, msg=r_opt.text)
        allow_hdrs = r_opt.headers.get("access-control-allow-headers", "").lower()
        for hdr in ("x-client-platform", "x-client-timestamp", "x-client-nonce"):
            self.assertIn(hdr, allow_hdrs)

        # Verify Admin Users "app" filter never throws 500
        adm_h = {"Authorization": f"Bearer {self.__class__.admin_token}"}
        for ftype in ("all", "app", "telegram", "vip", "admin", "banned"):
            r_u = self.client.get(f"/api/v1/admin/users?filter_type={ftype}", headers=adm_h)
            self.assertEqual(r_u.status_code, 200, msg=f"filter_type={ftype}: {r_u.text}")
            self.assertIn("users", r_u.json())

    def test_98_isolation_custom_trim_abort_and_blob_cleanup(self):
        import io
        import json
        import shutil
        import subprocess
        import tempfile
        import time
        from unittest.mock import patch
        import main as backend_main

        app_store = backend_main.app_store
        adm_h = {"Authorization": f"Bearer {self.__class__.admin_token}"}
        dev_r = self.client.post(
            "/api/v1/auth/device",
            json={"device_id": "dev_fix_verify_001", "display_name": "قارئ اختبار القص"},
        )
        self.assertEqual(dev_r.status_code, 200, msg=dev_r.text)
        usr_h = {"Authorization": f"Bearer {dev_r.json()['access_token']}"}

        # 1. Invalid mode rejected cleanly with 400
        bad_mode = self.client.post(
            "/api/v1/jobs/upload",
            headers=usr_h,
            data={"mode": "nonexistent_mode", "title": "x"},
            files={"file": ("a.wav", io.BytesIO(b"RIFF1234WAVE"), "audio/wav")},
        )
        self.assertEqual(bad_mode.status_code, 400)

        # 2. complete_chunked_upload enforces output_format gating for non-Pro when monetized
        self.client.patch("/api/v1/admin/config", headers=adm_h, json={"monetization_enabled": True, "payments_frozen": False})
        try:
            # Put a legacy/tampered upload KV entry requesting flac
            uid_gate = "upgateflac01"
            app_store.set_system_kv(f"upload:{uid_gate}", {
                "upload_id": uid_gate,
                "user_id": dev_r.json()["user"]["user_id"],
                "filename": "test.mp3",
                "total_bytes": 100,
                "total_chunks": 1,
                "mode": "merged",
                "title": "gate test",
                "source_type": "file",
                "settings": {"quality": "medium", "output_format": "flac"},
                "blob_urls": {},
            })
            r_comp_gate = self.client.post(f"/api/v1/jobs/upload/{uid_gate}/complete", headers=usr_h)
            self.assertEqual(r_comp_gate.status_code, 402, msg=r_comp_gate.text)
            app_store.delete_system_kv(f"upload:{uid_gate}")

            # 3. Free-user job must NEVER corrupt shared global core_db allow_ai!
            backend_main.core_db.set_config("allow_ai", True)
            with patch("worker.PrayerProcessor") as mock_proc_cls:
                inst = mock_proc_cls.return_value
                inst.remove_fatiha = True
                inst.last_run_meta = {
                    "duration_sec": 5.0, "kept_sec": 4.0, "rakahs_detected": 1,
                    "engine_used": "ml_acoustic", "surahs": [], "waveform_peaks": [20, 50, 80],
                }
                inst._get_duration_ms.return_value = 4000.0
                inst.process_recitation_only.side_effect = lambda _a, _b, od, merged=True: (
                    open(os.path.join(od, "out.mp3"), "wb").write(b"ID3test") and [os.path.join(od, "out.mp3")]
                )
                j_iso = app_store.create_job("iso_job_1", dev_r.json()["user"]["user_id"], "iso", "merged")
                backend_main.run_audio_job("iso_job_1", "", "iso", "merged", "file", "", {"quality": "high", "output_format": "flac"}, cleanup_input=False)
                passed_cfg = mock_proc_cls.call_args[0][0]
                self.assertFalse(passed_cfg["allow_ai"])
                self.assertEqual(passed_cfg["quality"], "medium")
                self.assertEqual(passed_cfg["output_format"], "mp3")
                self.assertFalse(passed_cfg["enforce_telegram_limit"])
                self.assertTrue(backend_main.core_db.get_config("allow_ai"))
                app_store.delete_job("iso_job_1")
        finally:
            self.client.patch("/api/v1/admin/config", headers=adm_h, json={"monetization_enabled": False})

        # 4. Abort chunked upload endpoint deletes local chunk dir, Blob URLs, and KV entry
        r_init = self.client.post(
            "/api/v1/jobs/upload/init",
            headers=usr_h,
            json={"filename": "abort.mp3", "total_bytes": 1000, "total_chunks": 1, "mode": "merged"},
        )
        self.assertEqual(r_init.status_code, 200, msg=r_init.text)
        ab_uid = r_init.json()["upload_id"]
        meta_ab = app_store.get_system_kv(f"upload:{ab_uid}")
        meta_ab["blob_urls"] = {"0": "https://abc.public.blob.vercel-storage.com/naqaa-tmp/test.part"}
        app_store.set_system_kv(f"upload:{ab_uid}", meta_ab)
        ab_dir = os.path.join(backend_main.DOWNLOADS_DIR, "chunks", ab_uid)
        os.makedirs(ab_dir, exist_ok=True)
        with open(os.path.join(ab_dir, "00000.part"), "wb") as fh:
            fh.write(b"abc")
        with patch("main.delete_blob_urls") as mock_del_blobs:
            r_abort = self.client.delete(f"/api/v1/jobs/upload/{ab_uid}", headers=usr_h)
            self.assertEqual(r_abort.status_code, 200, msg=r_abort.text)
            self.assertEqual(r_abort.json()["deleted_blobs"], 1)
            mock_del_blobs.assert_called_once()
        self.assertFalse(os.path.exists(ab_dir))
        self.assertIsNone(app_store.get_system_kv(f"upload:{ab_uid}"))

        # 5. Deep hygiene sweep purges abandoned chunk Blob URLs, naqaa-tmp/ prefix, and orphan app_jobs dir
        from storage import APP_JOBS_DIR
        stale_uid = "upstaleblob01"
        app_store.set_system_kv(f"upload:{stale_uid}", {
            "upload_id": stale_uid,
            "blob_urls": {"0": "https://abc.public.blob.vercel-storage.com/naqaa-tmp/stale.part"},
        })
        app_store._exec("UPDATE system_kv SET updated_at=? WHERE key=?", (time.time() - 9999, f"upload:{stale_uid}"))
        orphan_dir = os.path.join(APP_JOBS_DIR, "orphan_ghost_job_99")
        os.makedirs(orphan_dir, exist_ok=True)
        old_t = time.time() - 9999
        os.utime(orphan_dir, (old_t, old_t))
        with patch("main.delete_blob_urls") as mock_del_ab, patch("main.delete_orphaned_prefix_blobs", return_value=2) as mock_pref:
            rep = backend_main.run_ephemeral_hygiene_sweep(deep=True, retrain_first=False)
            mock_del_ab.assert_called_once()
            mock_pref.assert_called_once()
            self.assertEqual(rep["purged_orphan_chunks"], 1)
            self.assertEqual(rep["purged_cloud_tmp_blobs"], 3)
        self.assertFalse(os.path.exists(orphan_dir))

        # 6. End-to-end custom trim job API + CORP cross-origin header on audio stream
        if shutil.which("ffmpeg"):
            with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tf:
                wav_path = tf.name
            try:
                subprocess.run([
                    "ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
                    "-f", "lavfi", "-i", "sine=frequency=520:duration=6",
                    "-ar", "44100", "-ac", "1", wav_path,
                ], check=True, timeout=30)
                with open(wav_path, "rb") as fh:
                    wav_bytes = fh.read()
                r_cust = self.client.post(
                    "/api/v1/jobs/upload",
                    headers=usr_h,
                    data={
                        "mode": "custom",
                        "title": "قص مخصص API",
                        "trim_ranges": json.dumps([{"start_sec": 1.0, "end_sec": 3.0}]),
                        "custom_merged": "true",
                        "output_format": "mp3",
                    },
                    files={"file": ("clip.wav", io.BytesIO(wav_bytes), "audio/wav")},
                )
                self.assertEqual(r_cust.status_code, 200, msg=r_cust.text)
                cust_jid = r_cust.json()["job"]["job_id"]
                r_done = self.client.get(f"/api/v1/jobs/{cust_jid}", headers=usr_h)
                self.assertEqual(r_done.status_code, 200)
                j_done = r_done.json()["job"]
                self.assertEqual(j_done["status"], "completed", msg=str(j_done))
                self.assertEqual(j_done["analysis"]["engine_used"], "custom_trim")
                self.assertEqual(len(j_done["analysis"]["waveform_peaks"]), 64)
                stream_path = j_done["output_files"][0]["stream_path"]
                r_stream = self.client.get(stream_path)
                self.assertEqual(r_stream.status_code, 200)
                self.assertEqual(r_stream.headers.get("cross-origin-resource-policy"), "cross-origin")
                self.client.delete(f"/api/v1/jobs/{cust_jid}", headers=usr_h)
            finally:
                if os.path.exists(wav_path):
                    os.remove(wav_path)

        # 7. Admin ML reset accepts clear_experiences flag cleanly
        r_rst = self.client.post("/api/v1/admin/ml/reset", headers=adm_h, json={"clear_experiences": True})
        self.assertEqual(r_rst.status_code, 200, msg=r_rst.text)
        self.assertTrue(r_rst.json().get("cleared_experiences"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
