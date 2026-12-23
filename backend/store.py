"""
Unified Dual Persistence Store for the Cross-Platform App & Vercel Control Plane.

Supports:
  - PostgreSQL (`DATABASE_URL` via psycopg3 — Neon / Supabase / Prisma on Vercel)
  - Local SQLite (`BACKEND_DB_PATH` — zero-setup local execution)
"""

import hashlib
import hmac
import json
import os
import re
import secrets
import sqlite3
import threading
import time
import uuid
from typing import Any, Optional

from auth import get_jwt_secret_bytes, set_runtime_jwt_secret
from config import DEFAULT_SETTINGS, SETTINGS_DIR

DEFAULT_APP_DB_PATH = os.getenv(
    "BACKEND_DB_PATH", os.path.join(SETTINGS_DIR, "app_backend.db")
)

DEFAULT_REMOTE_CONFIG = {
    "maintenance_mode": False,
    "maintenance_msg": "نقاء التلاوة في صيانة مجدولة قصيرة لتحسين الجودة. سنعود قريباً بإذن الله.",
    "min_app_version": "1.0.0",
    "latest_app_version": "1.0.0",
    "force_update_url": "",
    "release_notes": "",
    "github_repo": "ahmedabbas358/Naqaa-Tilawah",
    "platform_download_urls": {},
    "allow_youtube": True,
    "allow_ai": True,
    "ml_enabled": True,
    "ml_blend_weight": 0.45,
    "max_upload_mb": 120,
    "rate_limit_sec": 10,
    "default_daily_quota": 50,
    "free_daily_quota": 5,
    "free_offline_limit": 5,
    "free_retention_days": 1,
    "pro_retention_days": 0,
    "ephemeral_mode": True,
    "ml_experience_max_rows": 150,
    "job_history_max_days": 14,
    "monetization_enabled": False,
    "payments_frozen": False,
    "google_play_enabled": False,
    "google_play_package_name": "com.naqaatilawah.naqaa_tilawah",
    "google_play_sku_monthly": "naqaa_pro_monthly",
    "google_play_sku_yearly": "naqaa_pro_yearly",
    "google_play_sku_lifetime": "naqaa_pro_lifetime",
    "google_play_sku_b2b": "naqaa_pro_mosque_b2b",
    "apple_iap_enabled": False,
    "apple_sku_monthly": "com.naqaatilawah.pro.monthly",
    "apple_sku_yearly": "com.naqaatilawah.pro.yearly",
    "apple_sku_lifetime": "com.naqaatilawah.pro.lifetime",
    "web_checkout_enabled": False,
    "web_payment_provider": "lemonsqueezy",
    "license_keys_enabled": True,
    "pro_price_monthly_label": "$2.99 / شهر",
    "pro_price_yearly_label": "$19.99 / سنة",
    "pro_price_lifetime_label": "$34.99 / مدى الحياة",
    "pro_price_b2b_label": "$79 / سنة",
    "pro_checkout_url": "",
    "pro_checkout_monthly_url": "",
    "pro_checkout_yearly_url": "",
    "pro_checkout_lifetime_url": "",
    "pro_checkout_b2b_url": "",
    "pro_contact_url": "",
    "bot_enabled": True,
    "bot_maintenance_msg": "🤖 بوت تيليجرام في صيانة مجدولة قصيرة؛ يمكنك استخدام تطبيق نقاء التلاوة أو المحاولة لاحقاً.",
    "bot_max_concurrent": 3,
    "bot_auto_retrain_every": 5,
    "guest_enabled": True,
    "user_accounts_enabled": False,
    "email_verification_required": True,
    "default_output_format": "mp3",
}


def _safe_json_loads(raw: Any, fallback: Any):
    if isinstance(raw, (dict, list)):
        return raw
    if not raw:
        return fallback
    try:
        return json.loads(raw)
    except Exception:
        return fallback


class AppControlStore:
    """Thread-safe Postgres/SQLite store for users, jobs, config, and broadcasts."""

    def __init__(self, db_path: str = DEFAULT_APP_DB_PATH, database_url: str = ""):
        self.database_url = (database_url or os.getenv("DATABASE_URL", "")).strip()
        self.is_postgres = self.database_url.startswith(("postgres://", "postgresql://"))
        self.db_path = db_path
        self._lock = threading.RLock()
        self._conn = None

        if self.is_postgres:
            self._connect_postgres()
        else:
            os.makedirs(os.path.dirname(os.path.abspath(db_path)), exist_ok=True)
            self._conn = sqlite3.connect(db_path, check_same_thread=False, timeout=20.0)
            self._conn.row_factory = sqlite3.Row
            self._conn.execute("PRAGMA journal_mode=WAL;")

        self._init_schema()
        self._seed_defaults()

    def _connect_postgres(self):
        import psycopg
        from psycopg.rows import dict_row

        if self._conn is not None:
            try:
                self._conn.close()
            except Exception:
                pass
        self._conn = psycopg.connect(
            self.database_url, row_factory=dict_row, autocommit=True
        )

    def _sql(self, query: str) -> str:
        if not self.is_postgres:
            return query
        # Escape literal '%' (e.g., inside SQL strings) while keeping '%s'/'%b'/'%t'/'%%' intact
        return re.sub(r"%%|%(?![sbt]\b)", "%%", query).replace("?", "%s")

    def _run_with_retry(self, fn):
        with self._lock:
            try:
                return fn()
            except Exception as exc:
                if self.is_postgres and exc.__class__.__name__ in ("OperationalError", "InterfaceError", "DatabaseError"):
                    self._connect_postgres()
                    return fn()
                raise

    def _exec(self, query: str, params: tuple = ()):
        def _do():
            cur = self._conn.cursor()
            sql_q = self._sql(query)
            if params:
                cur.execute(sql_q, params)
            else:
                cur.execute(sql_q)
            if not self.is_postgres:
                self._conn.commit()
            return cur
        return self._run_with_retry(_do)

    def _fetchone(self, query: str, params: tuple = ()) -> Optional[dict]:
        def _do():
            cur = self._conn.cursor()
            sql_q = self._sql(query)
            if params:
                cur.execute(sql_q, params)
            else:
                cur.execute(sql_q)
            row = cur.fetchone()
            return dict(row) if row is not None else None
        return self._run_with_retry(_do)

    def _fetchall(self, query: str, params: tuple = ()) -> list:
        def _do():
            cur = self._conn.cursor()
            sql_q = self._sql(query)
            if params:
                cur.execute(sql_q, params)
            else:
                cur.execute(sql_q)
            return [dict(r) for r in cur.fetchall()]
        return self._run_with_retry(_do)

    def _init_schema(self):
        exp_id_col = "SERIAL PRIMARY KEY" if self.is_postgres else "INTEGER PRIMARY KEY AUTOINCREMENT"
        ddl_statements = [
            """
            CREATE TABLE IF NOT EXISTS app_users (
                user_id TEXT PRIMARY KEY,
                email TEXT UNIQUE DEFAULT NULL,
                email_verified INTEGER DEFAULT 0,
                email_verified_at DOUBLE PRECISION DEFAULT NULL,
                password_hash TEXT DEFAULT '',
                device_id TEXT UNIQUE DEFAULT NULL,
                device_secret_hash TEXT DEFAULT '',
                telegram_id TEXT UNIQUE DEFAULT NULL,
                telegram_username TEXT DEFAULT '',
                platform TEXT DEFAULT 'app',
                display_name TEXT DEFAULT '',
                role TEXT DEFAULT 'user',
                is_banned INTEGER DEFAULT 0,
                ban_reason TEXT DEFAULT '',
                custom_rate_sec INTEGER DEFAULT NULL,
                daily_quota INTEGER DEFAULT NULL,
                vip_expires_at DOUBLE PRECISION DEFAULT NULL,
                vip_source TEXT DEFAULT '',
                vip_plan TEXT DEFAULT '',
                is_comp_free INTEGER DEFAULT 0,
                comp_reason TEXT DEFAULT '',
                comp_granted_by TEXT DEFAULT '',
                token_version INTEGER DEFAULT 1,
                mfa_enabled INTEGER DEFAULT 0,
                mfa_secret TEXT DEFAULT '',
                mfa_pending_secret TEXT DEFAULT '',
                mfa_recovery_hashes_json TEXT DEFAULT '[]',
                settings_json TEXT NOT NULL,
                jobs_count INTEGER DEFAULT 0,
                total_audio_sec DOUBLE PRECISION DEFAULT 0.0,
                created_at DOUBLE PRECISION NOT NULL,
                last_seen DOUBLE PRECISION NOT NULL
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS app_email_verifications (
                verification_id TEXT PRIMARY KEY,
                email TEXT NOT NULL,
                purpose TEXT NOT NULL,
                code_hash TEXT NOT NULL,
                attempts INTEGER DEFAULT 0,
                max_attempts INTEGER DEFAULT 5,
                expires_at DOUBLE PRECISION NOT NULL,
                consumed_at DOUBLE PRECISION DEFAULT NULL,
                created_at DOUBLE PRECISION NOT NULL
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS app_jobs (
                job_id TEXT PRIMARY KEY,
                user_id TEXT NOT NULL,
                title TEXT DEFAULT '',
                mode TEXT NOT NULL,
                source_type TEXT DEFAULT 'file',
                source_url TEXT DEFAULT '',
                status TEXT DEFAULT 'queued',
                progress INTEGER DEFAULT 0,
                stage TEXT DEFAULT 'preparing',
                stage_msg TEXT DEFAULT '',
                duration_sec DOUBLE PRECISION DEFAULT 0.0,
                rakahs_detected INTEGER DEFAULT 0,
                surahs_json TEXT DEFAULT '[]',
                purity_score INTEGER DEFAULT 0,
                analysis_json TEXT DEFAULT '{}',
                output_files_json TEXT DEFAULT '[]',
                feedback TEXT DEFAULT '',
                error_msg TEXT DEFAULT '',
                features_json TEXT DEFAULT '{}',
                engine_used TEXT DEFAULT '',
                processing_ms INTEGER DEFAULT 0,
                created_at DOUBLE PRECISION NOT NULL,
                completed_at DOUBLE PRECISION DEFAULT NULL
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS app_config (
                key TEXT PRIMARY KEY,
                value_json TEXT NOT NULL,
                updated_at DOUBLE PRECISION NOT NULL
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS announcements (
                id TEXT PRIMARY KEY,
                title TEXT NOT NULL,
                body TEXT NOT NULL,
                level TEXT DEFAULT 'info',
                active INTEGER DEFAULT 1,
                created_at DOUBLE PRECISION NOT NULL
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS system_kv (
                key TEXT PRIMARY KEY,
                value_json TEXT NOT NULL,
                updated_at DOUBLE PRECISION NOT NULL
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS license_keys (
                key_code TEXT PRIMARY KEY,
                plan_name TEXT DEFAULT 'pro',
                duration_days INTEGER DEFAULT 365,
                max_devices INTEGER DEFAULT 3,
                redeemed_count INTEGER DEFAULT 0,
                redeemed_users_json TEXT DEFAULT '[]',
                note TEXT DEFAULT '',
                active INTEGER DEFAULT 1,
                created_at DOUBLE PRECISION NOT NULL
            )
            """,
            f"""
            CREATE TABLE IF NOT EXISTS ml_experiences (
                id {exp_id_col},
                task TEXT NOT NULL,
                label INTEGER NOT NULL,
                features_json TEXT NOT NULL,
                source TEXT DEFAULT 'user_feedback',
                weight DOUBLE PRECISION DEFAULT 1.0,
                job_id TEXT DEFAULT '',
                created_at DOUBLE PRECISION NOT NULL
            )
            """,
            f"""
            CREATE TABLE IF NOT EXISTS admin_audit_logs (
                id {exp_id_col},
                actor_id TEXT DEFAULT '',
                actor_email TEXT DEFAULT '',
                action TEXT NOT NULL,
                target TEXT DEFAULT '',
                details_json TEXT DEFAULT '{{}}',
                ip_addr TEXT DEFAULT '',
                created_at DOUBLE PRECISION NOT NULL
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS payment_transactions (
                tx_id TEXT PRIMARY KEY,
                user_id TEXT DEFAULT '',
                platform TEXT DEFAULT 'app',
                gateway TEXT NOT NULL,
                plan_id TEXT DEFAULT 'yearly',
                amount_cents INTEGER DEFAULT 0,
                currency TEXT DEFAULT 'USD',
                status TEXT DEFAULT 'completed',
                external_order_id TEXT DEFAULT '',
                purchase_token_hash TEXT DEFAULT '',
                license_key TEXT DEFAULT '',
                note TEXT DEFAULT '',
                actor_admin TEXT DEFAULT '',
                created_at DOUBLE PRECISION NOT NULL,
                updated_at DOUBLE PRECISION NOT NULL
            )
            """,
            "CREATE INDEX IF NOT EXISTS idx_ml_task ON ml_experiences(task)",
            "CREATE INDEX IF NOT EXISTS idx_audit_created ON admin_audit_logs(created_at DESC)",
            "CREATE INDEX IF NOT EXISTS idx_pay_tx_created ON payment_transactions(created_at DESC)",
            "CREATE INDEX IF NOT EXISTS idx_pay_tx_user ON payment_transactions(user_id, created_at DESC)",
            "CREATE INDEX IF NOT EXISTS idx_pay_tx_order ON payment_transactions(external_order_id)",
            "CREATE INDEX IF NOT EXISTS idx_app_jobs_user ON app_jobs(user_id, created_at DESC)",
            "CREATE INDEX IF NOT EXISTS idx_app_jobs_created ON app_jobs(created_at DESC)",
            "CREATE INDEX IF NOT EXISTS idx_email_verif_lookup ON app_email_verifications(email, purpose, created_at DESC)",
        ]
        for stmt in ddl_statements:
            self._exec(stmt)
        self._ensure_user_email_columns()

    def _ensure_user_email_columns(self):
        if self.is_postgres:
            self._exec("ALTER TABLE app_users ADD COLUMN IF NOT EXISTS email_verified INTEGER DEFAULT 0")
            self._exec("ALTER TABLE app_users ADD COLUMN IF NOT EXISTS email_verified_at DOUBLE PRECISION DEFAULT NULL")
            self._exec("ALTER TABLE app_users ADD COLUMN IF NOT EXISTS device_id TEXT DEFAULT NULL")
            self._exec("ALTER TABLE app_users ADD COLUMN IF NOT EXISTS device_secret_hash TEXT DEFAULT ''")
            self._exec("ALTER TABLE app_users ADD COLUMN IF NOT EXISTS vip_expires_at DOUBLE PRECISION DEFAULT NULL")
            self._exec("ALTER TABLE app_users ADD COLUMN IF NOT EXISTS vip_source TEXT DEFAULT ''")
            self._exec("ALTER TABLE app_users ADD COLUMN IF NOT EXISTS vip_plan TEXT DEFAULT ''")
            self._exec("ALTER TABLE app_users ADD COLUMN IF NOT EXISTS is_comp_free INTEGER DEFAULT 0")
            self._exec("ALTER TABLE app_users ADD COLUMN IF NOT EXISTS comp_reason TEXT DEFAULT ''")
            self._exec("ALTER TABLE app_users ADD COLUMN IF NOT EXISTS comp_granted_by TEXT DEFAULT ''")
            self._exec("ALTER TABLE app_users ADD COLUMN IF NOT EXISTS telegram_id TEXT DEFAULT NULL")
            self._exec("ALTER TABLE app_users ADD COLUMN IF NOT EXISTS telegram_username TEXT DEFAULT ''")
            self._exec("ALTER TABLE app_users ADD COLUMN IF NOT EXISTS platform TEXT DEFAULT 'app'")
            self._exec("ALTER TABLE app_users ADD COLUMN IF NOT EXISTS token_version INTEGER DEFAULT 1")
            self._exec("ALTER TABLE app_users ADD COLUMN IF NOT EXISTS mfa_enabled INTEGER DEFAULT 0")
            self._exec("ALTER TABLE app_users ADD COLUMN IF NOT EXISTS mfa_secret TEXT DEFAULT ''")
            self._exec("ALTER TABLE app_users ADD COLUMN IF NOT EXISTS mfa_pending_secret TEXT DEFAULT ''")
            self._exec("ALTER TABLE app_users ADD COLUMN IF NOT EXISTS mfa_recovery_hashes_json TEXT DEFAULT '[]'")
            self._exec("CREATE UNIQUE INDEX IF NOT EXISTS idx_app_users_device_id ON app_users(device_id)")
            self._exec("CREATE UNIQUE INDEX IF NOT EXISTS idx_app_users_telegram_id ON app_users(telegram_id)")
        else:
            cols = {r["name"] for r in self._fetchall("PRAGMA table_info(app_users)")}
            if "email_verified" not in cols:
                self._exec("ALTER TABLE app_users ADD COLUMN email_verified INTEGER DEFAULT 0")
            if "email_verified_at" not in cols:
                self._exec("ALTER TABLE app_users ADD COLUMN email_verified_at DOUBLE PRECISION DEFAULT NULL")
            if "device_id" not in cols:
                self._exec("ALTER TABLE app_users ADD COLUMN device_id TEXT DEFAULT NULL")
            if "device_secret_hash" not in cols:
                self._exec("ALTER TABLE app_users ADD COLUMN device_secret_hash TEXT DEFAULT ''")
            if "vip_expires_at" not in cols:
                self._exec("ALTER TABLE app_users ADD COLUMN vip_expires_at DOUBLE PRECISION DEFAULT NULL")
            if "vip_source" not in cols:
                self._exec("ALTER TABLE app_users ADD COLUMN vip_source TEXT DEFAULT ''")
            if "vip_plan" not in cols:
                self._exec("ALTER TABLE app_users ADD COLUMN vip_plan TEXT DEFAULT ''")
            if "is_comp_free" not in cols:
                self._exec("ALTER TABLE app_users ADD COLUMN is_comp_free INTEGER DEFAULT 0")
            if "comp_reason" not in cols:
                self._exec("ALTER TABLE app_users ADD COLUMN comp_reason TEXT DEFAULT ''")
            if "comp_granted_by" not in cols:
                self._exec("ALTER TABLE app_users ADD COLUMN comp_granted_by TEXT DEFAULT ''")
            if "telegram_id" not in cols:
                self._exec("ALTER TABLE app_users ADD COLUMN telegram_id TEXT DEFAULT NULL")
            if "telegram_username" not in cols:
                self._exec("ALTER TABLE app_users ADD COLUMN telegram_username TEXT DEFAULT ''")
            if "platform" not in cols:
                self._exec("ALTER TABLE app_users ADD COLUMN platform TEXT DEFAULT 'app'")
            if "token_version" not in cols:
                self._exec("ALTER TABLE app_users ADD COLUMN token_version INTEGER DEFAULT 1")
            if "mfa_enabled" not in cols:
                self._exec("ALTER TABLE app_users ADD COLUMN mfa_enabled INTEGER DEFAULT 0")
            if "mfa_secret" not in cols:
                self._exec("ALTER TABLE app_users ADD COLUMN mfa_secret TEXT DEFAULT ''")
            if "mfa_pending_secret" not in cols:
                self._exec("ALTER TABLE app_users ADD COLUMN mfa_pending_secret TEXT DEFAULT ''")
            if "mfa_recovery_hashes_json" not in cols:
                self._exec("ALTER TABLE app_users ADD COLUMN mfa_recovery_hashes_json TEXT DEFAULT '[]'")
            self._exec("CREATE UNIQUE INDEX IF NOT EXISTS idx_app_users_device_id ON app_users(device_id)")
            self._exec("CREATE UNIQUE INDEX IF NOT EXISTS idx_app_users_telegram_id ON app_users(telegram_id)")

    def _seed_defaults(self):
        if not os.getenv("JWT_SECRET", "").strip():
            existing_secret = self.get_system_kv("jwt_signing_secret")
            if isinstance(existing_secret, str) and len(existing_secret) >= 24:
                set_runtime_jwt_secret(existing_secret)
            else:
                new_secret = secrets.token_urlsafe(48)
                self.set_system_kv("jwt_signing_secret", new_secret)
                set_runtime_jwt_secret(new_secret)
        now = time.time()
        for k, v in DEFAULT_REMOTE_CONFIG.items():
            existing = self._fetchone("SELECT key FROM app_config WHERE key=?", (k,))
            if not existing:
                self._exec(
                    "INSERT INTO app_config (key, value_json, updated_at) VALUES (?, ?, ?)",
                    (k, json.dumps(v, ensure_ascii=False), now),
                )

    # ── Remote Config ──

    def get_config(self, key: str, default: Any = None) -> Any:
        row = self._fetchone("SELECT value_json FROM app_config WHERE key=?", (key,))
        if not row:
            return DEFAULT_REMOTE_CONFIG.get(key, default)
        return _safe_json_loads(row["value_json"], DEFAULT_REMOTE_CONFIG.get(key, default))

    def get_all_config(self) -> dict:
        cfg = dict(DEFAULT_REMOTE_CONFIG)
        for r in self._fetchall("SELECT key, value_json FROM app_config"):
            cfg[r["key"]] = _safe_json_loads(r["value_json"], cfg.get(r["key"]))
        return cfg

    def update_config(self, updates: dict) -> dict:
        now = time.time()
        for k, v in updates.items():
            if k not in DEFAULT_REMOTE_CONFIG:
                continue
            payload = json.dumps(v, ensure_ascii=False)
            if self._fetchone("SELECT key FROM app_config WHERE key=?", (k,)):
                self._exec(
                    "UPDATE app_config SET value_json=?, updated_at=? WHERE key=?",
                    (payload, now, k),
                )
            else:
                self._exec(
                    "INSERT INTO app_config (key, value_json, updated_at) VALUES (?, ?, ?)",
                    (k, payload, now),
                )
        return self.get_all_config()

    def set_system_kv(self, key: str, value: Any):
        payload = json.dumps(value, ensure_ascii=False)
        now = time.time()
        if self._fetchone("SELECT key FROM system_kv WHERE key=?", (key,)):
            self._exec(
                "UPDATE system_kv SET value_json=?, updated_at=? WHERE key=?",
                (payload, now, key),
            )
        else:
            self._exec(
                "INSERT INTO system_kv (key, value_json, updated_at) VALUES (?, ?, ?)",
                (key, payload, now),
            )

    def get_system_kv(self, key: str, default: Any = None) -> Any:
        row = self._fetchone("SELECT value_json FROM system_kv WHERE key=?", (key,))
        if not row:
            return default
        return _safe_json_loads(row["value_json"], default)

    def delete_system_kv(self, key: str):
        self._exec("DELETE FROM system_kv WHERE key=?", (key,))

    # ── Users ──

    def _hydrate_user(self, row: Optional[dict]) -> Optional[dict]:
        if not row:
            return None
        d = dict(row)
        d.pop("password_hash", None)
        d.pop("device_secret_hash", None)
        d.pop("mfa_secret", None)
        d.pop("mfa_pending_secret", None)
        d.pop("mfa_recovery_hashes_json", None)
        d["settings"] = {**DEFAULT_SETTINGS, **_safe_json_loads(d.pop("settings_json", "{}"), {})}
        d["is_banned"] = bool(d.get("is_banned", 0))
        d["email_verified"] = bool(d.get("email_verified", 0))
        d["mfa_enabled"] = bool(d.get("mfa_enabled", 0))
        d["is_comp_free"] = bool(d.get("is_comp_free", 0))
        d["vip_source"] = str(d.get("vip_source") or "")
        d["vip_plan"] = str(d.get("vip_plan") or "")
        d["comp_reason"] = str(d.get("comp_reason") or "")
        d["comp_granted_by"] = str(d.get("comp_granted_by") or "")
        d["token_version"] = int(d.get("token_version") or 1)
        exp = d.get("vip_expires_at")
        role = d.get("role", "user")
        if role == "vip" and exp is not None and float(exp) <= time.time():
            # Auto-revert expired timed VIP subscription back to free tier for that platform
            revert_role = "user" if (d.get("platform") == "telegram" or str(d.get("user_id", "")).startswith("tg_")) else "device"
            self._exec(
                "UPDATE app_users SET role=?, vip_expires_at=NULL, is_comp_free=0, vip_source='', vip_plan='', comp_reason='' WHERE user_id=?",
                (revert_role, d["user_id"]),
            )
            d["role"] = revert_role
            d["vip_expires_at"] = None
            d["is_comp_free"] = False
            d["vip_source"] = ""
            d["vip_plan"] = ""
            d["comp_reason"] = ""
            role = revert_role
        d["is_pro"] = bool(role == "admin" or (role == "vip" and (d.get("vip_expires_at") is None or float(d["vip_expires_at"]) > time.time())))
        uid_str = str(d.get("user_id", ""))
        if not d.get("platform"):
            if uid_str.startswith("tg_") or d.get("telegram_id"):
                d["platform"] = "telegram"
            elif role == "admin":
                d["platform"] = "admin"
            else:
                d["platform"] = "app"
        return d

    @staticmethod
    def _hash_device_secret(secret: str) -> str:
        key = hmac.new(get_jwt_secret_bytes(), b"naqaa:device_secret:v2", hashlib.sha256).digest()
        mac = hmac.new(key, (secret or "").encode("utf-8"), hashlib.sha256).hexdigest()
        return f"hmac${mac}"

    @classmethod
    def _verify_device_secret(cls, provided: str, stored_hash: str) -> bool:
        if not provided or not stored_hash:
            return False
        if stored_hash.startswith("hmac$"):
            return hmac.compare_digest(cls._hash_device_secret(provided), stored_hash)
        # Backward compatibility for legacy plain SHA-256 device secret hashes
        legacy = hashlib.sha256(provided.encode("utf-8")).hexdigest()
        return hmac.compare_digest(legacy, stored_hash)

    def get_or_create_device_user(
        self,
        device_id: str,
        device_secret: str = "",
        display_name: str = "قارئ",
    ) -> tuple[Optional[dict], str, str]:
        """Bind or authenticate an accountless app device session safely."""
        clean_id = "".join(ch for ch in (device_id or "").strip() if ch.isalnum() or ch in "-_")[:64]
        if len(clean_id) < 8:
            return None, "", "معرّف الجهاز غير صالح."
        row = self._fetchone("SELECT * FROM app_users WHERE device_id=?", (clean_id,))
        now = time.time()
        if row:
            stored_hash = row.get("device_secret_hash") or ""
            if not self._verify_device_secret(device_secret, stored_hash):
                return None, "", "تعذر التحقق من جلسة هذا الجهاز."
            if not stored_hash.startswith("hmac$"):
                self._exec(
                    "UPDATE app_users SET device_secret_hash=? WHERE user_id=?",
                    (self._hash_device_secret(device_secret), row["user_id"]),
                )
            self.touch_user(row["user_id"])
            return self._hydrate_user(row), "", ""

        raw_secret = secrets.token_urlsafe(32)
        uid = uuid.uuid4().hex[:16]
        self._exec(
            """
            INSERT INTO app_users
            (user_id, device_id, device_secret_hash, display_name, role, settings_json, created_at, last_seen)
            VALUES (?, ?, ?, ?, 'device', ?, ?, ?)
            """,
            (
                uid,
                clean_id,
                self._hash_device_secret(raw_secret),
                (display_name or "").strip()[:40] or "قارئ",
                json.dumps(DEFAULT_SETTINGS, ensure_ascii=False),
                now,
                now,
            ),
        )
        return self.get_user(uid), raw_secret, ""

    def check_auth_rate_limit(self, bucket: str, identifier: str,
                              max_attempts: int = 6, window_sec: int = 900) -> tuple[bool, int]:
        """Return (allowed, retry_after_sec) for brute-force auth protection."""
        key = f"auth_rl:{bucket}:{hashlib.sha256(identifier.encode('utf-8')).hexdigest()[:24]}"
        rec = self.get_system_kv(key)
        if not isinstance(rec, dict):
            return True, 0
        now = time.time()
        attempts = [float(t) for t in rec.get("ts", []) if now - float(t) < window_sec]
        if len(attempts) >= max_attempts:
            oldest = min(attempts)
            retry = max(1, int(window_sec - (now - oldest)))
            return False, retry
        return True, 0

    def record_auth_failure(self, bucket: str, identifier: str, window_sec: int = 900):
        key = f"auth_rl:{bucket}:{hashlib.sha256(identifier.encode('utf-8')).hexdigest()[:24]}"
        rec = self.get_system_kv(key)
        now = time.time()
        attempts = [float(t) for t in (rec.get("ts", []) if isinstance(rec, dict) else []) if now - float(t) < window_sec]
        attempts.append(now)
        self.set_system_kv(key, {"ts": attempts[-20:]})

    def clear_auth_failures(self, bucket: str, identifier: str):
        key = f"auth_rl:{bucket}:{hashlib.sha256(identifier.encode('utf-8')).hexdigest()[:24]}"
        self.delete_system_kv(key)

    def count_admins(self) -> int:
        row = self._fetchone("SELECT COUNT(*) AS c FROM app_users WHERE role='admin'")
        return int(row["c"]) if row else 0

    def create_user(self, display_name: str, email: Optional[str] = None,
                    password_hash: str = "", role: str = "user",
                    email_verified: bool = False) -> dict:
        now = time.time()
        uid = uuid.uuid4().hex[:16]
        norm_email = email.strip().lower() if email else None
        ev_int = 1 if email_verified else 0
        ev_at = now if email_verified else None
        self._exec(
            """
            INSERT INTO app_users
            (user_id, email, email_verified, email_verified_at, password_hash, display_name, role, settings_json, created_at, last_seen)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                uid,
                norm_email,
                ev_int,
                ev_at,
                password_hash,
                display_name.strip() or "مستخدم نقاء",
                role,
                json.dumps(DEFAULT_SETTINGS, ensure_ascii=False),
                now,
                now,
            ),
        )
        return self.get_user(uid)

    def mark_email_verified(self, user_id: str) -> Optional[dict]:
        now = time.time()
        self._exec(
            "UPDATE app_users SET email_verified=1, email_verified_at=? WHERE user_id=?",
            (now, user_id),
        )
        return self.get_user(user_id)

    @staticmethod
    def _hash_email_otp(email: str, purpose: str, code: str) -> str:
        msg = f"{email.strip().lower()}:{purpose.strip()}:{code.strip()}".encode("utf-8")
        return hmac.new(get_jwt_secret_bytes(), msg, hashlib.sha256).hexdigest()

    def create_email_otp(self, email: str, purpose: str = "register",
                         ttl_sec: int = 600, cooldown_sec: int = 45) -> tuple[Optional[str], str]:
        """Issue a cryptographic 6-digit email OTP with resend throttling. Returns (code, error_msg)."""
        norm = email.strip().lower()
        now = time.time()
        recent = self._fetchone(
            """
            SELECT created_at FROM app_email_verifications
            WHERE email=? AND purpose=? AND consumed_at IS NULL
            ORDER BY created_at DESC LIMIT 1
            """,
            (norm, purpose),
        )
        if recent and (now - float(recent["created_at"])) < cooldown_sec:
            wait = max(1, int(cooldown_sec - (now - float(recent["created_at"]))))
            return None, f"يرجى الانتظار {wait} ثانية قبل إعادة إرسال الرمز."

        window_row = self._fetchone(
            """
            SELECT COUNT(*) AS c FROM app_email_verifications
            WHERE email=? AND purpose=? AND created_at>=?
            """,
            (norm, purpose, now - 900),
        )
        if window_row and int(window_row["c"]) >= 5:
            return None, "تم تجاوز الحد الأقصى لمحاولات إرسال الرمز؛ حاول بعد 15 دقيقة."

        # Invalidate any older unconsumed codes for this email/purpose cleanly
        self._exec(
            "UPDATE app_email_verifications SET consumed_at=? WHERE email=? AND purpose=? AND consumed_at IS NULL",
            (now, norm, purpose),
        )
        code = f"{secrets.randbelow(1000000):06d}"
        vid = uuid.uuid4().hex[:16]
        self._exec(
            """
            INSERT INTO app_email_verifications
            (verification_id, email, purpose, code_hash, attempts, max_attempts, expires_at, created_at)
            VALUES (?, ?, ?, ?, 0, 5, ?, ?)
            """,
            (vid, norm, purpose, self._hash_email_otp(norm, purpose, code), now + ttl_sec, now),
        )
        return code, ""

    def verify_email_otp(self, email: str, purpose: str, code: str) -> tuple[bool, str]:
        """Verify and consume a 6-digit OTP code securely."""
        norm = email.strip().lower()
        clean_code = (code or "").strip()
        if not clean_code or len(clean_code) != 6 or not clean_code.isdigit():
            return False, "يرجى إدخال رمز التحقق المكون من 6 أرقام."

        row = self._fetchone(
            """
            SELECT * FROM app_email_verifications
            WHERE email=? AND purpose=? AND consumed_at IS NULL
            ORDER BY created_at DESC LIMIT 1
            """,
            (norm, purpose),
        )
        now = time.time()
        if not row:
            return False, "لا يوجد رمز تحقق نشط؛ اطلب إرسال رمز جديد."
        if now > float(row["expires_at"]):
            self._exec("UPDATE app_email_verifications SET consumed_at=? WHERE verification_id=?", (now, row["verification_id"]))
            return False, "انتهت صلاحية رمز التحقق؛ اطلب رمزاً جديداً."

        expected = self._hash_email_otp(norm, purpose, clean_code)
        if not hmac.compare_digest(expected, row["code_hash"]):
            attempts = int(row.get("attempts", 0)) + 1
            max_att = int(row.get("max_attempts", 5))
            if attempts >= max_att:
                self._exec(
                    "UPDATE app_email_verifications SET attempts=?, consumed_at=? WHERE verification_id=?",
                    (attempts, now, row["verification_id"]),
                )
                return False, "تم استنفاد محاولات الرمز؛ اطلب رمزاً جديداً."
            self._exec(
                "UPDATE app_email_verifications SET attempts=? WHERE verification_id=?",
                (attempts, row["verification_id"]),
            )
            return False, f"رمز التحقق غير صحيح (المتبقي {max_att - attempts} محاولات)."

        self._exec("UPDATE app_email_verifications SET consumed_at=? WHERE verification_id=?", (now, row["verification_id"]))
        return True, ""

    def invalidate_email_otp(self, email: str, purpose: str):
        now = time.time()
        self._exec(
            "DELETE FROM app_email_verifications WHERE email=? AND purpose=? AND consumed_at IS NULL AND created_at>=?",
            (email.strip().lower(), purpose, now - 60),
        )

    def get_user_with_secret_by_email(self, email: str) -> Optional[dict]:
        return self._fetchone("SELECT * FROM app_users WHERE email=?", (email.strip().lower(),))

    def get_user(self, user_id: str) -> Optional[dict]:
        return self._hydrate_user(
            self._fetchone("SELECT * FROM app_users WHERE user_id=?", (user_id,))
        )

    def touch_user(self, user_id: str):
        self._exec("UPDATE app_users SET last_seen=? WHERE user_id=?", (time.time(), user_id))

    def update_user_settings(self, user_id: str, updates: dict) -> Optional[dict]:
        u = self.get_user(user_id)
        if not u:
            return None
        clean_updates = dict(updates or {})
        if "output_format" in clean_updates:
            fmt = str(clean_updates["output_format"] or "mp3").strip().lower()
            clean_updates["output_format"] = fmt if fmt in ("mp3", "m4a", "opus", "flac", "wav") else "mp3"
        if "quality" in clean_updates:
            q = str(clean_updates["quality"] or "medium").strip().lower()
            clean_updates["quality"] = q if q in ("high", "medium", "low") else "medium"
        merged = {**u["settings"], **clean_updates}
        self._exec(
            "UPDATE app_users SET settings_json=?, last_seen=? WHERE user_id=?",
            (json.dumps(merged, ensure_ascii=False), time.time(), user_id),
        )
        return self.get_user(user_id)

    def update_user_admin(self, user_id: str, updates: dict) -> Optional[dict]:
        allowed = {"role", "is_banned", "ban_reason", "daily_quota", "custom_rate_sec", "display_name", "vip_expires_at"}
        valid_roles = {"device", "guest", "user", "vip", "admin"}
        existing = self.get_user(user_id)
        if not existing:
            return None
        sets = []
        vals = []
        revoke_sessions = False
        for k, v in updates.items():
            if k not in allowed:
                continue
            if k == "role":
                if str(v) not in valid_roles:
                    continue
                # Immediately invalidate sessions when revoking admin privileges
                if existing.get("role") == "admin" and str(v) != "admin":
                    revoke_sessions = True
            if k == "is_banned":
                v = 1 if v else 0
            sets.append(f"{k}=?")
            vals.append(v)
        if not sets:
            return existing
        if revoke_sessions:
            sets.append("token_version = COALESCE(token_version, 1) + 1")
        vals.append(user_id)
        self._exec(f"UPDATE app_users SET {', '.join(sets)} WHERE user_id=?", tuple(vals))
        return self.get_user(user_id)

    def bump_token_version(self, user_id: str) -> Optional[dict]:
        self._exec(
            "UPDATE app_users SET token_version = COALESCE(token_version, 1) + 1 WHERE user_id=?",
            (user_id,),
        )
        return self.get_user(user_id)

    def update_user_password(self, user_id: str, new_password_hash: str) -> Optional[dict]:
        """Atomically rotate password hash and invalidate all prior JWT sessions."""
        self._exec(
            """
            UPDATE app_users
            SET password_hash=?, token_version = COALESCE(token_version, 1) + 1
            WHERE user_id=?
            """,
            (new_password_hash, user_id),
        )
        return self.get_user(user_id)

    # ── TOTP MFA Storage ──

    def get_user_mfa_record(self, user_id: str) -> Optional[dict]:
        row = self._fetchone(
            "SELECT user_id, mfa_enabled, mfa_secret, mfa_pending_secret, mfa_recovery_hashes_json FROM app_users WHERE user_id=?",
            (user_id,),
        )
        if not row:
            return None
        d = dict(row)
        d["mfa_enabled"] = bool(d.get("mfa_enabled", 0))
        d["recovery_hashes"] = _safe_json_loads(d.pop("mfa_recovery_hashes_json", "[]"), [])
        return d

    def set_mfa_pending_secret(self, user_id: str, secret: str):
        self._exec("UPDATE app_users SET mfa_pending_secret=? WHERE user_id=?", (secret, user_id))

    def enable_user_mfa(self, user_id: str, secret: str, recovery_hashes: list[str]) -> Optional[dict]:
        self._exec(
            """
            UPDATE app_users
            SET mfa_enabled=1, mfa_secret=?, mfa_pending_secret='', mfa_recovery_hashes_json=?
            WHERE user_id=?
            """,
            (secret, json.dumps(recovery_hashes), user_id),
        )
        return self.get_user(user_id)

    def consume_mfa_recovery_hash(self, user_id: str, target_hash: str) -> bool:
        rec = self.get_user_mfa_record(user_id)
        if not rec:
            return False
        hashes = list(rec.get("recovery_hashes") or [])
        for idx, h in enumerate(hashes):
            if hmac.compare_digest(str(h), target_hash):
                hashes.pop(idx)
                self._exec(
                    "UPDATE app_users SET mfa_recovery_hashes_json=? WHERE user_id=?",
                    (json.dumps(hashes), user_id),
                )
                return True
        return False

    def disable_user_mfa(self, user_id: str) -> Optional[dict]:
        self._exec(
            """
            UPDATE app_users
            SET mfa_enabled=0, mfa_secret='', mfa_pending_secret='', mfa_recovery_hashes_json='[]',
                token_version = COALESCE(token_version, 1) + 1
            WHERE user_id=?
            """,
            (user_id,),
        )
        return self.get_user(user_id)

    # ── Pro License Keys ──

    @staticmethod
    def _format_license_code() -> str:
        alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
        parts = ["".join(secrets.choice(alphabet) for _ in range(4)) for _ in range(3)]
        return f"NQ-PRO-{'-'.join(parts)}"

    def create_license_key(
        self,
        plan_name: str = "pro",
        duration_days: int = 365,
        max_devices: int = 3,
        note: str = "",
        custom_code: str = "",
    ) -> dict:
        code = (custom_code or "").strip().upper() or self._format_license_code()
        now = time.time()
        self._exec(
            """
            INSERT INTO license_keys
            (key_code, plan_name, duration_days, max_devices, redeemed_count, redeemed_users_json, note, active, created_at)
            VALUES (?, ?, ?, ?, 0, '[]', ?, 1, ?)
            """,
            (code, plan_name.strip() or "pro", int(duration_days), max(1, int(max_devices)), (note or "").strip()[:120], now),
        )
        return self.get_license_key(code)

    def get_license_key(self, key_code: str) -> Optional[dict]:
        row = self._fetchone("SELECT * FROM license_keys WHERE key_code=?", (key_code.strip().upper(),))
        if not row:
            return None
        d = dict(row)
        d["active"] = bool(d.get("active", 1))
        d["redeemed_users"] = _safe_json_loads(d.pop("redeemed_users_json", "[]"), [])
        return d

    def list_license_keys(self, limit: int = 100) -> list:
        rows = self._fetchall("SELECT * FROM license_keys ORDER BY created_at DESC LIMIT ?", (limit,))
        out = []
        for r in rows:
            d = dict(r)
            d["active"] = bool(d.get("active", 1))
            d["redeemed_users"] = _safe_json_loads(d.pop("redeemed_users_json", "[]"), [])
            out.append(d)
        return out

    def toggle_license_key(self, key_code: str, active: bool):
        self._exec("UPDATE license_keys SET active=? WHERE key_code=?", (1 if active else 0, key_code.strip().upper()))

    def delete_license_key(self, key_code: str):
        self._exec("DELETE FROM license_keys WHERE key_code=?", (key_code.strip().upper(),))

    def get_user_licenses(self, user_id: str) -> list:
        """Return license keys currently bound to the given user/device."""
        out = []
        for lic in self.list_license_keys(limit=500):
            if user_id in (lic.get("redeemed_users") or []):
                out.append({
                    "key_code": lic["key_code"],
                    "plan_name": lic["plan_name"],
                    "duration_days": lic["duration_days"],
                    "max_devices": lic["max_devices"],
                    "redeemed_count": lic["redeemed_count"],
                    "active": lic["active"],
                    "created_at": lic["created_at"],
                })
        return out

    def deactivate_license_seat(self, key_code: str, user_id: str) -> tuple[Optional[dict], str]:
        """Release a device seat from a license key atomically so it can be reused elsewhere."""
        clean_code = (key_code or "").strip().upper()
        if not clean_code:
            return None, "رمز الترخيص مطلوب."

        def _tx():
            if self.is_postgres:
                with self._conn.transaction():
                    return _tx_body()
            return _tx_body()

        def _tx_body():
            if self.is_postgres:
                cur = self._conn.cursor()
                cur.execute(
                    "SELECT * FROM license_keys WHERE key_code=%s FOR UPDATE",
                    (clean_code,),
                )
                row = cur.fetchone()
                lic_row = dict(row) if row else None
            else:
                lic_row = self._conn.execute(
                    "SELECT * FROM license_keys WHERE key_code=?",
                    (clean_code,),
                ).fetchone()
                lic_row = dict(lic_row) if lic_row else None

            if not lic_row:
                return None, "رمز الترخيص غير موجود."

            redeemed = list(_safe_json_loads(lic_row.get("redeemed_users_json", "[]"), []))
            if user_id not in redeemed:
                return None, "هذا الجهاز غير مرتبط برمز الترخيص المحدد."

            redeemed = [uid for uid in redeemed if uid != user_id]
            self._exec(
                "UPDATE license_keys SET redeemed_count=?, redeemed_users_json=? WHERE key_code=?",
                (len(redeemed), json.dumps(redeemed), clean_code),
            )
            user = self.get_user(user_id)
            if user and user.get("role") == "vip":
                # Keep VIP if another active license is still bound to this user
                other_active = [
                    l for l in self.get_user_licenses(user_id)
                    if l["key_code"] != clean_code and l.get("active")
                ]
                if not other_active:
                    fallback_role = "device" if user.get("device_id") else "user"
                    self._exec(
                        "UPDATE app_users SET role=?, vip_expires_at=NULL, is_comp_free=0, vip_source='', vip_plan='', comp_reason='' WHERE user_id=?",
                        (fallback_role, user_id),
                    )
            return self.get_user(user_id), ""

        return self._run_with_retry(_tx)

    def revoke_license_and_users(self, key_code: str) -> int:
        """Disable a license (e.g. on refund/chargeback) and downgrade non-admin users who hold only this key."""
        lic = self.get_license_key(key_code)
        if not lic:
            return 0
        self.toggle_license_key(key_code, False)
        affected = 0
        for uid in lic.get("redeemed_users") or []:
            u = self.get_user(uid)
            if not u or u.get("role") != "vip" or u.get("is_comp_free"):
                continue
            other_active = [
                l for l in self.get_user_licenses(uid)
                if l["key_code"] != lic["key_code"] and l.get("active")
            ]
            if not other_active:
                fallback_role = "device" if u.get("device_id") else "user"
                self._exec(
                    "UPDATE app_users SET role=?, vip_expires_at=NULL, is_comp_free=0, vip_source='', vip_plan='', comp_reason='' WHERE user_id=?",
                    (fallback_role, uid),
                )
                affected += 1
        return affected

    # ── Security Audit Logs ──

    def record_audit_log(
        self,
        action: str,
        actor_id: str = "",
        actor_email: str = "",
        target: str = "",
        details: Optional[dict] = None,
        ip_addr: str = "",
    ):
        """Record an immutable security/admin audit trail entry (never stores secrets)."""
        try:
            safe_details = {}
            for k, v in (details or {}).items():
                kl = str(k).lower()
                if any(s in kl for s in ("password", "secret", "token", "key_hash", "authorization")):
                    continue
                safe_details[str(k)[:48]] = v
            self._exec(
                """
                INSERT INTO admin_audit_logs
                (actor_id, actor_email, action, target, details_json, ip_addr, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    (actor_id or "")[:64],
                    (actor_email or "")[:120],
                    (action or "")[:80],
                    (target or "")[:120],
                    json.dumps(safe_details, ensure_ascii=False)[:1000],
                    (ip_addr or "")[:64],
                    time.time(),
                ),
            )
        except Exception as exc:
            logger.debug("Audit log write skipped: %s", exc)

    def list_audit_logs(self, limit: int = 80) -> list:
        rows = self._fetchall(
            "SELECT * FROM admin_audit_logs ORDER BY created_at DESC LIMIT ?",
            (max(1, min(250, int(limit))),),
        )
        out = []
        for r in rows:
            d = dict(r)
            d["details"] = _safe_json_loads(d.pop("details_json", "{}"), {})
            out.append(d)
        return out

    def redeem_license_key(self, key_code: str, user_id: str) -> tuple[Optional[dict], str]:
        clean_code = (key_code or "").strip().upper()
        if (
            not clean_code
            or len(clean_code) < 6
            or len(clean_code) > 48
            or not all(ch.isalnum() or ch == "-" for ch in clean_code)
        ):
            return None, "صيغة رمز الترخيص غير صالحة."

        def _tx():
            if self.is_postgres:
                with self._conn.transaction():
                    return _tx_body()
            return _tx_body()

        def _tx_body():
            if self.is_postgres:
                cur = self._conn.cursor()
                cur.execute(
                    "SELECT * FROM license_keys WHERE key_code=%s FOR UPDATE",
                    (clean_code,),
                )
                row = cur.fetchone()
                lic_row = dict(row) if row else None
            else:
                lic_row = self._conn.execute(
                    "SELECT * FROM license_keys WHERE key_code=?",
                    (clean_code,),
                ).fetchone()
                lic_row = dict(lic_row) if lic_row else None

            if not lic_row:
                return None, "رمز الترخيص غير موجود."
            if not bool(lic_row.get("active", 1)):
                return None, "رمز الترخيص هذا تم تعطيله من الإدارة."

            user = self.get_user(user_id)
            if not user:
                return None, "تعذر العثور على جلسة الجهاز."

            redeemed = list(_safe_json_loads(lic_row.get("redeemed_users_json", "[]"), []))
            if user_id not in redeemed:
                if len(redeemed) >= int(lic_row.get("max_devices", 1)):
                    return None, "تم استهلاك الحد الأقصى للأجهزة المسموح بها لهذا المفتاح."
                redeemed.append(user_id)
                self._exec(
                    "UPDATE license_keys SET redeemed_count=?, redeemed_users_json=? WHERE key_code=?",
                    (len(redeemed), json.dumps(redeemed), clean_code),
                )

            dur_days = int(lic_row.get("duration_days", 365))
            if dur_days <= 0:
                new_exp = None
            else:
                now = time.time()
                cur_exp = user.get("vip_expires_at")
                base = max(now, float(cur_exp)) if (cur_exp is not None and float(cur_exp) > now) else now
                new_exp = base + dur_days * 86400

            if user.get("role") != "admin":
                self._exec(
                    "UPDATE app_users SET role='vip', vip_expires_at=?, vip_source='license_key', vip_plan=?, is_comp_free=0, comp_reason='' WHERE user_id=?",
                    (new_exp, str(lic_row.get("plan_name") or "pro")[:32], user_id),
                )
            return self.get_user(user_id), ""

        return self._run_with_retry(_tx)

    def grant_vip_subscription(
        self,
        user_id: str,
        duration_days: int = 365,
        *,
        vip_source: str = "paid",
        vip_plan: str = "yearly",
        expires_at: Optional[float] = None,
    ) -> Optional[dict]:
        """Grant or extend VIP membership for an existing user (e.g. verified billing webhook/IAP)."""
        user = self.get_user(user_id)
        if not user:
            return None
        if expires_at is not None:
            new_exp = float(expires_at)
        elif int(duration_days) <= 0:
            new_exp = None
        else:
            now = time.time()
            cur_exp = user.get("vip_expires_at")
            base = max(now, float(cur_exp)) if (cur_exp is not None and float(cur_exp) > now) else now
            new_exp = base + int(duration_days) * 86400
        if user.get("role") != "admin":
            self._exec(
                "UPDATE app_users SET role='vip', vip_expires_at=?, vip_source=?, vip_plan=? WHERE user_id=?",
                (new_exp, (vip_source or "paid")[:32], (vip_plan or "pro")[:32], user_id),
            )
        return self.get_user(user_id)

    def grant_comp_free_vip(
        self,
        user_id: str,
        *,
        duration_days: int = 0,
        reason: str = "إعفاء مجاني من الإدارة",
        granted_by: str = "",
        custom_daily_quota: Optional[int] = None,
        custom_rate_sec: Optional[int] = None,
    ) -> Optional[dict]:
        """Grant admin-controlled free VIP / complete paywall exemption to any chosen user."""
        user = self.get_user(user_id)
        if not user:
            return None
        now = time.time()
        new_exp = None if int(duration_days) <= 0 else (now + int(duration_days) * 86400)
        plan_label = "comp_lifetime" if int(duration_days) <= 0 else f"comp_{int(duration_days)}d"
        if user.get("role") != "admin":
            self._exec(
                """
                UPDATE app_users
                SET role='vip', vip_expires_at=?, vip_source='admin_comp', vip_plan=?,
                    is_comp_free=1, comp_reason=?, comp_granted_by=?
                WHERE user_id=?
                """,
                (new_exp, plan_label, (reason or "")[:200], (granted_by or "")[:120], user_id),
            )
        if custom_daily_quota is not None:
            self._exec("UPDATE app_users SET daily_quota=? WHERE user_id=?", (int(custom_daily_quota), user_id))
        if custom_rate_sec is not None:
            self._exec("UPDATE app_users SET custom_rate_sec=? WHERE user_id=?", (int(custom_rate_sec), user_id))

        self.record_payment_transaction(
            user_id=user_id,
            platform=str(user.get("platform") or "app"),
            gateway="admin_comp",
            plan_id=plan_label,
            amount_cents=0,
            currency="USD",
            status="comp_free",
            note=(reason or "إعفاء مجاني VIP من الإدارة")[:240],
            actor_admin=granted_by,
        )
        return self.get_user(user_id)

    def revoke_user_subscription(
        self,
        user_id: str,
        *,
        reason: str = "",
        actor_admin: str = "",
        deactivate_licenses: bool = True,
    ) -> Optional[dict]:
        """Immediately cancel/revoke a user's VIP/Comp subscription and optionally release bound license seats."""
        user = self.get_user(user_id)
        if not user:
            return None
        if user.get("role") == "admin":
            return user

        if deactivate_licenses:
            for lic in self.get_user_licenses(user_id):
                self.deactivate_license_seat(lic["key_code"], user_id)

        fallback_role = "user" if (user.get("platform") == "telegram" or str(user_id).startswith("tg_")) else ("device" if user.get("device_id") else "user")
        self._exec(
            """
            UPDATE app_users
            SET role=?, vip_expires_at=NULL, vip_source='', vip_plan='',
                is_comp_free=0, comp_reason='', comp_granted_by=''
            WHERE user_id=?
            """,
            (fallback_role, user_id),
        )
        self.record_payment_transaction(
            user_id=user_id,
            platform=str(user.get("platform") or "app"),
            gateway=str(user.get("vip_source") or "admin_revoke") or "admin_revoke",
            plan_id=str(user.get("vip_plan") or "vip"),
            amount_cents=0,
            currency="USD",
            status="revoked",
            note=(reason or "إلغاء الاشتراك وسحب صلاحية VIP من لوحة التحكم")[:240],
            actor_admin=actor_admin,
        )
        return self.get_user(user_id)

    # ── Payment Transactions Ledger & Financial Reports ──

    def record_payment_transaction(
        self,
        *,
        user_id: str = "",
        platform: str = "app",
        gateway: str = "manual",
        plan_id: str = "yearly",
        amount_cents: int = 0,
        currency: str = "USD",
        status: str = "completed",
        external_order_id: str = "",
        purchase_token_hash: str = "",
        license_key: str = "",
        note: str = "",
        actor_admin: str = "",
    ) -> dict:
        now = time.time()
        tx_id = f"tx_{uuid.uuid4().hex[:14]}"
        self._exec(
            """
            INSERT INTO payment_transactions
            (tx_id, user_id, platform, gateway, plan_id, amount_cents, currency, status,
             external_order_id, purchase_token_hash, license_key, note, actor_admin, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                tx_id,
                (user_id or "")[:64],
                (platform or "app")[:24],
                (gateway or "manual")[:32],
                (plan_id or "yearly")[:40],
                max(0, int(amount_cents or 0)),
                (currency or "USD").strip().upper()[:8] or "USD",
                (status or "completed")[:24],
                (external_order_id or "")[:120],
                (purchase_token_hash or "")[:80],
                (license_key or "")[:64],
                (note or "")[:300],
                (actor_admin or "")[:120],
                now,
                now,
            ),
        )
        return self.get_payment_transaction(tx_id)

    def find_latest_transaction_by_token_hash(self, token_hash: str) -> Optional[dict]:
        clean = (token_hash or "").strip()
        if not clean:
            return None
        return self._fetchone(
            "SELECT * FROM payment_transactions WHERE purchase_token_hash=? ORDER BY created_at DESC LIMIT 1",
            (clean,),
        )

    def get_payment_transaction(self, tx_id: str) -> Optional[dict]:
        return self._fetchone("SELECT * FROM payment_transactions WHERE tx_id=?", (tx_id,))

    def list_payment_transactions(
        self,
        *,
        status: str = "all",
        gateway: str = "all",
        search: str = "",
        limit: int = 120,
    ) -> list:
        clauses = []
        params = []
        if status and status != "all":
            clauses.append("t.status=?")
            params.append(status)
        if gateway and gateway != "all":
            clauses.append("t.gateway=?")
            params.append(gateway)
        if search.strip():
            q = f"%{search.strip()}%"
            clauses.append(
                "(t.tx_id LIKE ? OR t.user_id LIKE ? OR t.external_order_id LIKE ? OR t.license_key LIKE ? OR t.note LIKE ? OR COALESCE(u.display_name, '') LIKE ?)"
            )
            params.extend([q, q, q, q, q, q])
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        rows = self._fetchall(
            f"""
            SELECT t.*, COALESCE(u.display_name, '') AS user_display_name,
                   COALESCE(u.telegram_username, '') AS user_telegram_username
            FROM payment_transactions t
            LEFT JOIN app_users u ON t.user_id = u.user_id
            {where}
            ORDER BY t.created_at DESC
            LIMIT ?
            """,
            tuple(params + [max(1, min(500, int(limit)))]),
        )
        return rows

    def mark_order_transactions_refunded(self, external_order_id: str, reason: str = ""):
        if not external_order_id:
            return
        self._exec(
            "UPDATE payment_transactions SET status='refunded', note=?, updated_at=? WHERE external_order_id=? AND status='completed'",
            ((reason or "استرداد تلقائي عبر Webhook")[:300], time.time(), external_order_id[:120]),
        )

    def cancel_or_refund_transaction(
        self,
        tx_id: str,
        *,
        action: str = "refunded",
        reason: str = "",
        actor_admin: str = "",
    ) -> tuple[Optional[dict], int, str]:
        """Cancel or refund a recorded payment transaction and revoke linked license & VIP access."""
        tx = self.get_payment_transaction(tx_id)
        if not tx:
            return None, 0, "المعاملة المالية غير موجودة."
        new_status = "cancelled" if action == "cancelled" else "refunded"
        if tx.get("status") in ("refunded", "cancelled", "revoked"):
            return tx, 0, "تم إلغاء أو استرداد هذه المعاملة مسبقاً."

        now = time.time()
        note_text = f"{tx.get('note') or ''} | {reason or ('إلغاء إداري' if new_status == 'cancelled' else 'استرداد إداري')}".strip(" |")[:300]
        self._exec(
            "UPDATE payment_transactions SET status=?, note=?, actor_admin=?, updated_at=? WHERE tx_id=?",
            (new_status, note_text, (actor_admin or "")[:120], now, tx_id),
        )
        affected = 0
        if tx.get("license_key"):
            affected += self.revoke_license_and_users(tx["license_key"])
        if tx.get("user_id"):
            u = self.get_user(tx["user_id"])
            if u and u.get("role") == "vip":
                # Downgrade if no other active license remains
                other_active = [
                    l for l in self.get_user_licenses(tx["user_id"])
                    if l.get("active") and l.get("key_code") != tx.get("license_key")
                ]
                if not other_active:
                    fallback_role = "user" if (u.get("platform") == "telegram" or str(u["user_id"]).startswith("tg_")) else ("device" if u.get("device_id") else "user")
                    self._exec(
                        "UPDATE app_users SET role=?, vip_expires_at=NULL, vip_source='', vip_plan='', is_comp_free=0, comp_reason='' WHERE user_id=?",
                        (fallback_role, tx["user_id"]),
                    )
                    affected += 1
        return self.get_payment_transaction(tx_id), affected, ""

    def list_subscribers(self, filter_mode: str = "all_pro", search: str = "", limit: int = 100) -> list:
        now = time.time()
        clauses = ["role != 'admin'"]
        params = []
        if filter_mode == "all_pro":
            clauses.append("role='vip'")
        elif filter_mode == "comp_free":
            clauses.append("role='vip' AND is_comp_free=1")
        elif filter_mode == "paid":
            clauses.append("role='vip' AND (is_comp_free IS NULL OR is_comp_free=0)")
        elif filter_mode == "expiring_soon":
            clauses.append("role='vip' AND vip_expires_at IS NOT NULL AND vip_expires_at > ? AND vip_expires_at <= ?")
            params.extend([now, now + 7 * 86400])
        elif filter_mode == "free_users":
            clauses.append("role != 'vip'")
        if search.strip():
            q = f"%{search.strip()}%"
            clauses.append("(display_name LIKE ? OR email LIKE ? OR user_id LIKE ? OR telegram_username LIKE ? OR telegram_id LIKE ? OR comp_reason LIKE ?)")
            params.extend([q, q, q, q, q, q])
        where = f"WHERE {' AND '.join(clauses)}"
        rows = self._fetchall(
            f"SELECT * FROM app_users {where} ORDER BY last_seen DESC LIMIT ?",
            tuple(params + [max(1, min(250, int(limit)))]),
        )
        return [self._hydrate_user(r) for r in rows]

    def get_billing_reports(self, days: int = 30) -> dict:
        now = time.time()
        window_days = max(7, min(90, int(days)))
        since = now - window_days * 86400

        total_users = int(self._fetchone("SELECT COUNT(*) AS c FROM app_users WHERE role != 'admin'")["c"])
        active_pro = int(
            self._fetchone(
                "SELECT COUNT(*) AS c FROM app_users WHERE role='vip' AND (vip_expires_at IS NULL OR vip_expires_at > ?)",
                (now,),
            )["c"]
        )
        comp_free_pro = int(
            self._fetchone(
                "SELECT COUNT(*) AS c FROM app_users WHERE role='vip' AND is_comp_free=1 AND (vip_expires_at IS NULL OR vip_expires_at > ?)",
                (now,),
            )["c"]
        )
        paid_pro = max(0, active_pro - comp_free_pro)
        expiring_7d = int(
            self._fetchone(
                "SELECT COUNT(*) AS c FROM app_users WHERE role='vip' AND vip_expires_at IS NOT NULL AND vip_expires_at > ? AND vip_expires_at <= ?",
                (now, now + 7 * 86400),
            )["c"]
        )

        txs = self._fetchall("SELECT * FROM payment_transactions ORDER BY created_at DESC LIMIT 2000")
        gross_cents = 0
        refunded_cents = 0
        completed_count = 0
        refunded_count = 0
        comp_tx_count = 0
        by_gateway: dict = {}
        by_plan: dict = {}

        # Daily buckets for the last 14 days
        daily_map: dict = {}
        for i in range(13, -1, -1):
            day_str = time.strftime("%Y-%m-%d", time.gmtime(now - i * 86400))
            daily_map[day_str] = {"date": day_str, "revenue_cents": 0, "paid_count": 0, "comp_count": 0, "refund_count": 0}

        for t in txs:
            st = str(t.get("status") or "")
            gw = str(t.get("gateway") or "other")
            pl = str(t.get("plan_id") or "other")
            amt = int(t.get("amount_cents") or 0)
            created = float(t.get("created_at") or 0.0)
            day_str = time.strftime("%Y-%m-%d", time.gmtime(created)) if created > 0 else ""

            gw_entry = by_gateway.setdefault(gw, {"gateway": gw, "count": 0, "revenue_cents": 0, "refunded_cents": 0})
            pl_entry = by_plan.setdefault(pl, {"plan_id": pl, "count": 0, "revenue_cents": 0})

            if st == "completed":
                gross_cents += amt
                completed_count += 1
                gw_entry["count"] += 1
                gw_entry["revenue_cents"] += amt
                pl_entry["count"] += 1
                pl_entry["revenue_cents"] += amt
                if day_str in daily_map:
                    daily_map[day_str]["revenue_cents"] += amt
                    daily_map[day_str]["paid_count"] += 1
            elif st in ("refunded", "cancelled"):
                gross_cents += amt
                refunded_cents += amt
                refunded_count += 1
                gw_entry["refunded_cents"] += amt
                if day_str in daily_map:
                    daily_map[day_str]["refund_count"] += 1
            elif st == "comp_free":
                comp_tx_count += 1
                gw_entry["count"] += 1
                if day_str in daily_map:
                    daily_map[day_str]["comp_count"] += 1

        recent_tx_count = sum(1 for t in txs if float(t.get("created_at") or 0.0) >= since)
        conv_pct = round((active_pro / total_users) * 100.0, 2) if total_users > 0 else 0.0
        paid_conv_pct = round((paid_pro / total_users) * 100.0, 2) if total_users > 0 else 0.0

        return {
            "window_days": window_days,
            "total_users": total_users,
            "active_pro": active_pro,
            "paid_pro": paid_pro,
            "comp_free_pro": comp_free_pro,
            "expiring_7d": expiring_7d,
            "conversion_pct": conv_pct,
            "paid_conversion_pct": paid_conv_pct,
            "gross_revenue_cents": gross_cents,
            "refunded_cents": refunded_cents,
            "net_revenue_cents": max(0, gross_cents - refunded_cents),
            "completed_tx_count": completed_count,
            "refunded_tx_count": refunded_count,
            "comp_tx_count": comp_tx_count,
            "recent_tx_count": recent_tx_count,
            "by_gateway": sorted(by_gateway.values(), key=lambda x: (x["revenue_cents"], x["count"]), reverse=True),
            "by_plan": sorted(by_plan.values(), key=lambda x: (x["revenue_cents"], x["count"]), reverse=True),
            "daily_series": list(daily_map.values()),
        }

    def get_user_by_device_id(self, device_id: str) -> Optional[dict]:
        clean = (device_id or "").strip()
        if not clean:
            return None
        return self._hydrate_user(self._fetchone("SELECT * FROM app_users WHERE device_id=?", (clean,)))

    def list_expired_free_jobs(self, older_than_days: int, limit: int = 100, older_than_hours: Optional[int] = None) -> list:
        """Return completed jobs owned by non-Pro users whose cloud audio outputs expired."""
        if older_than_hours is not None and older_than_hours > 0:
            cutoff = time.time() - int(older_than_hours) * 3600
        elif older_than_days <= 0:
            # Strict 0-day ephemeral mode still gives a short 2h grace window to stream/download before purging
            cutoff = time.time() - 7200
        else:
            cutoff = time.time() - int(older_than_days) * 86400
        rows = self._fetchall(
            """
            SELECT j.* FROM app_jobs j
            LEFT JOIN app_users u ON j.user_id = u.user_id
            WHERE j.status='completed'
              AND j.output_files_json != '[]'
              AND COALESCE(j.completed_at, j.created_at) < ?
              AND (u.role IS NULL OR u.role NOT IN ('vip', 'admin'))
            ORDER BY j.created_at ASC
            LIMIT ?
            """,
            (cutoff, int(limit)),
        )
        return [self._hydrate_job(r) for r in rows]

    def clear_job_features(self, job_id: str):
        """Strip heavy raw acoustic snapshot JSON once ML training/distillation has ingested it."""
        self._exec("UPDATE app_jobs SET features_json='{}' WHERE job_id=?", (job_id,))

    def clear_stale_trained_features(self, max_age_hours: int = 24) -> int:
        """Remove unconsumed raw feature snapshots older than `max_age_hours` or already evaluated via feedback."""
        cutoff = time.time() - max(0, int(max_age_hours)) * 3600
        cur = self._exec(
            """
            UPDATE app_jobs
            SET features_json='{}'
            WHERE features_json != '{}' AND features_json != ''
              AND (feedback != '' OR COALESCE(completed_at, created_at) < ?)
            """,
            (cutoff,),
        )
        return int(getattr(cur, "rowcount", 0) or 0)

    def pop_abandoned_upload_chunks(self, max_age_sec: int = 7200) -> list:
        """
        Remove expired `upload:*` KV rows and return their metadata (upload_id + blob_urls)
        so callers can purge mirrored Vercel Blob/S3 chunks and local chunk directories.
        """
        cutoff = time.time() - max(60, int(max_age_sec))
        rows = self._fetchall(
            "SELECT key, value_json FROM system_kv WHERE SUBSTR(key, 1, 7)='upload:' AND updated_at < ?",
            (cutoff,),
        )
        popped = []
        for r in rows:
            meta = _safe_json_loads(r.get("value_json"), {})
            if not isinstance(meta, dict):
                meta = {}
            uid = str(meta.get("upload_id") or str(r.get("key", ""))[7:]).strip()
            blobs_raw = meta.get("blob_urls") or {}
            if isinstance(blobs_raw, dict):
                b_urls = [str(u) for u in blobs_raw.values() if u]
            elif isinstance(blobs_raw, list):
                b_urls = [str(u) for u in blobs_raw if u]
            else:
                b_urls = []
            popped.append({"upload_id": uid, "blob_urls": b_urls})
        if rows:
            self._exec(
                "DELETE FROM system_kv WHERE SUBSTR(key, 1, 7)='upload:' AND updated_at < ?",
                (cutoff,),
            )
        return popped

    def purge_abandoned_upload_chunks(self, max_age_sec: int = 7200) -> int:
        return len(self.pop_abandoned_upload_chunks(max_age_sec=max_age_sec))

    def list_all_job_ids_with_outputs(self) -> set:
        """Return job_ids that still have output_files recorded in DB (safe guard for disk orphan cleanup)."""
        rows = self._fetchall(
            "SELECT job_id FROM app_jobs WHERE output_files_json != '[]' AND output_files_json != ''"
        )
        return {str(r["job_id"]) for r in rows if r.get("job_id")}

    def purge_expired_verifs_and_rate_limits(self, max_age_sec: int = 86400) -> int:
        now = time.time()
        c1 = self._exec(
            "DELETE FROM app_email_verifications WHERE expires_at < ? OR (consumed_at IS NOT NULL AND consumed_at < ?)",
            (now - max(60, int(max_age_sec)), now - 3600),
        )
        c2 = self._exec(
            "DELETE FROM system_kv WHERE SUBSTR(key, 1, 8)='auth_rl:' AND updated_at < ?",
            (now - max(300, int(max_age_sec)),),
        )
        return int(getattr(c1, "rowcount", 0) or 0) + int(getattr(c2, "rowcount", 0) or 0)

    def list_prunable_old_jobs(self, history_max_days: int = 14, failed_max_hours: int = 48, limit: int = 200) -> list:
        """Identify failed/canceled or expired non-VIP history rows whose DB records can be retired."""
        now = time.time()
        hist_cutoff = now - max(1, int(history_max_days)) * 86400
        fail_cutoff = now - max(1, int(failed_max_hours)) * 3600
        rows = self._fetchall(
            """
            SELECT j.job_id, j.output_files_json, j.status
            FROM app_jobs j
            LEFT JOIN app_users u ON j.user_id = u.user_id
            WHERE (j.status IN ('failed', 'canceled') AND COALESCE(j.completed_at, j.created_at) < ?)
               OR (
                 j.status = 'completed'
                 AND j.output_files_json = '[]'
                 AND COALESCE(j.completed_at, j.created_at) < ?
                 AND (u.role IS NULL OR u.role NOT IN ('vip', 'admin'))
               )
            ORDER BY j.created_at ASC
            LIMIT ?
            """,
            (fail_cutoff, hist_cutoff, int(limit)),
        )
        return [self._hydrate_job(r) for r in rows]

    def get_storage_debris_metrics(self) -> dict:
        total_jobs = int(self._fetchone("SELECT COUNT(*) AS c FROM app_jobs")["c"])
        feat_jobs = int(
            self._fetchone("SELECT COUNT(*) AS c FROM app_jobs WHERE features_json != '{}' AND features_json != ''")["c"]
        )
        cloud_jobs = int(self._fetchone("SELECT COUNT(*) AS c FROM app_jobs WHERE output_files_json != '[]'")["c"])
        orphan_chunks = int(
            self._fetchone("SELECT COUNT(*) AS c FROM system_kv WHERE SUBSTR(key, 1, 7)='upload:'")["c"]
        )
        expired_verifs = int(
            self._fetchone("SELECT COUNT(*) AS c FROM app_email_verifications WHERE expires_at < ?", (time.time(),))["c"]
        )
        stale_rl = int(
            self._fetchone("SELECT COUNT(*) AS c FROM system_kv WHERE SUBSTR(key, 1, 8)='auth_rl:'")["c"]
        )
        return {
            "total_jobs": total_jobs,
            "jobs_with_features": feat_jobs,
            "jobs_with_cloud_outputs": cloud_jobs,
            "orphan_upload_chunks": orphan_chunks,
            "expired_verifications": expired_verifs,
            "rate_limit_entries": stale_rl,
        }

    def list_user_all_jobs(self, user_id: str) -> list:
        rows = self._fetchall("SELECT * FROM app_jobs WHERE user_id=?", (user_id,))
        return [self._hydrate_job(r) for r in rows]

    def delete_user_all_jobs(self, user_id: str) -> int:
        cur = self._exec("DELETE FROM app_jobs WHERE user_id=?", (user_id,))
        return int(getattr(cur, "rowcount", 0) or 0)

    def mark_job_cloud_expired(self, job_id: str):
        self._exec(
            "UPDATE app_jobs SET output_files_json='[]', stage_msg='انتهت مدة الحفظ السحابي للباقة المجانية (تتوفر الأرشفة الدائمة في نقاء برو VIP)' WHERE job_id=?",
            (job_id,),
        )

    def list_telegram_active_ids(self) -> list:
        rows = self._fetchall(
            "SELECT telegram_id, user_id FROM app_users WHERE is_banned=0 AND (platform='telegram' OR SUBSTR(user_id, 1, 3)='tg_' OR (telegram_id IS NOT NULL AND telegram_id!=''))"
        )
        out = []
        for r in rows:
            raw = str(r.get("telegram_id") or "").strip()
            if not raw and str(r.get("user_id", "")).startswith("tg_"):
                raw = str(r["user_id"])[3:]
            if raw.lstrip("-").isdigit():
                out.append(int(raw))
        return out

    def list_users(self, search: str = "", filter_type: str = "all",
                   limit: int = 50, offset: int = 0) -> tuple:
        clauses = []
        params = []
        if filter_type == "banned":
            clauses.append("is_banned=1")
        elif filter_type == "guest":
            clauses.append("role IN ('guest', 'device')")
        elif filter_type == "app":
            clauses.append("(platform='app' OR (device_id IS NOT NULL AND SUBSTR(user_id, 1, 3) != 'tg_'))")
        elif filter_type == "telegram":
            clauses.append("(platform='telegram' OR SUBSTR(user_id, 1, 3)='tg_' OR (telegram_id IS NOT NULL AND telegram_id!=''))")
        elif filter_type in ("vip", "admin", "user", "device"):
            clauses.append("role=?")
            params.append(filter_type)
        if search.strip():
            q = f"%{search.strip()}%"
            clauses.append("(display_name LIKE ? OR email LIKE ? OR user_id LIKE ? OR telegram_username LIKE ? OR telegram_id LIKE ?)")
            params.extend([q, q, q, q, q])
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        total_row = self._fetchone(f"SELECT COUNT(*) AS c FROM app_users {where}", tuple(params))
        rows = self._fetchall(
            f"SELECT * FROM app_users {where} ORDER BY last_seen DESC LIMIT ? OFFSET ?",
            tuple(params + [limit, offset]),
        )
        return [self._hydrate_user(r) for r in rows], int(total_row["c"] if total_row else 0)

    def count_user_jobs_today(self, user_id: str) -> int:
        day_start = time.time() - 86400
        row = self._fetchone(
            "SELECT COUNT(*) AS c FROM app_jobs WHERE user_id=? AND created_at>=? AND status!='failed' AND status!='canceled'",
            (user_id, day_start),
        )
        return int(row["c"]) if row else 0

    # ── Jobs & Real Analysis ──

    def _hydrate_job(self, row: Optional[dict], include_features: bool = False) -> Optional[dict]:
        if not row:
            return None
        d = dict(row)
        d["surahs"] = _safe_json_loads(d.pop("surahs_json", "[]"), [])
        d["analysis"] = _safe_json_loads(d.pop("analysis_json", "{}"), {})
        d["output_files"] = _safe_json_loads(d.pop("output_files_json", "[]"), [])
        raw_feats = d.pop("features_json", "{}")
        if include_features:
            d["features"] = _safe_json_loads(raw_feats, {})
        return d

    def create_job(self, job_id: str, user_id: str, title: str, mode: str,
                   source_type: str = "file", source_url: str = "") -> dict:
        now = time.time()
        self._exec(
            """
            INSERT INTO app_jobs
            (job_id, user_id, title, mode, source_type, source_url, status, progress, stage, stage_msg, created_at)
            VALUES (?, ?, ?, ?, ?, ?, 'queued', 5, 'preparing', 'جاري استلام وتجهيز التسجيل...', ?)
            """,
            (job_id, user_id, title or "تلاوة صلاة", mode, source_type, source_url, now),
        )
        return self.get_job(job_id)

    def update_job_progress(self, job_id: str, progress: int, stage: str, stage_msg: str):
        self._exec(
            "UPDATE app_jobs SET status='processing', progress=?, stage=?, stage_msg=? WHERE job_id=? AND status!='canceled'",
            (int(progress), stage, stage_msg, job_id),
        )

    def complete_job(self, job_id: str, duration_sec: float, rakahs_detected: int,
                     surahs: list, purity_score: int, analysis: dict, output_files: list,
                     features_snapshot: dict, engine_used: str, processing_ms: int):
        now = time.time()
        row = self._fetchone("SELECT user_id, status FROM app_jobs WHERE job_id=?", (job_id,))
        if row and row.get("status") == "canceled":
            return
        self._exec(
            """
            UPDATE app_jobs
            SET status='completed', progress=100, stage='completed', stage_msg='تمت المعالجة بنجاح',
                duration_sec=?, rakahs_detected=?, surahs_json=?, purity_score=?,
                analysis_json=?, output_files_json=?, features_json=?, engine_used=?,
                processing_ms=?, completed_at=?
            WHERE job_id=?
            """,
            (
                float(duration_sec),
                int(rakahs_detected),
                json.dumps(surahs or [], ensure_ascii=False),
                int(purity_score),
                json.dumps(analysis or {}, ensure_ascii=False),
                json.dumps(output_files or [], ensure_ascii=False),
                json.dumps(features_snapshot or {}, ensure_ascii=False),
                engine_used,
                int(processing_ms),
                now,
                job_id,
            ),
        )
        if row:
            self._exec(
                "UPDATE app_users SET jobs_count = jobs_count + 1, total_audio_sec = total_audio_sec + ?, last_seen=? WHERE user_id=?",
                (float(duration_sec), now, row["user_id"]),
            )

    def fail_job(self, job_id: str, error_msg: str):
        self._exec(
            """
            UPDATE app_jobs
            SET status='failed', stage='failed', stage_msg=?, error_msg=?, completed_at=?
            WHERE job_id=? AND status!='canceled'
            """,
            ((error_msg or "")[:300], (error_msg or "")[:500], time.time(), job_id),
        )

    def cancel_job(self, job_id: str):
        self._exec(
            """
            UPDATE app_jobs
            SET status='canceled', stage='canceled', stage_msg='تم إلغاء المعالجة', completed_at=?
            WHERE job_id=? AND status IN ('queued', 'processing')
            """,
            (time.time(), job_id),
        )

    def set_job_feedback(self, job_id: str, feedback: str):
        self._exec("UPDATE app_jobs SET feedback=? WHERE job_id=?", (feedback, job_id))

    def delete_job(self, job_id: str):
        self._exec("DELETE FROM app_jobs WHERE job_id=?", (job_id,))

    def get_job(self, job_id: str, include_features: bool = False) -> Optional[dict]:
        return self._hydrate_job(
            self._fetchone("SELECT * FROM app_jobs WHERE job_id=?", (job_id,)),
            include_features=include_features,
        )

    def list_jobs(self, user_id: Optional[str] = None, status: str = "",
                  limit: int = 40, offset: int = 0) -> list:
        clauses = []
        params = []
        if user_id:
            clauses.append("user_id=?")
            params.append(user_id)
        if status and status != "all":
            clauses.append("status=?")
            params.append(status)
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        rows = self._fetchall(
            f"SELECT * FROM app_jobs {where} ORDER BY created_at DESC LIMIT ? OFFSET ?",
            tuple(params + [limit, offset]),
        )
        return [self._hydrate_job(r) for r in rows]

    # ── Announcements ──

    def create_announcement(self, title: str, body: str, level: str = "info") -> dict:
        aid = uuid.uuid4().hex[:12]
        now = time.time()
        self._exec(
            "INSERT INTO announcements (id, title, body, level, active, created_at) VALUES (?, ?, ?, ?, 1, ?)",
            (aid, title.strip(), body.strip(), level, now),
        )
        return self._fetchone("SELECT * FROM announcements WHERE id=?", (aid,))

    def list_announcements(self, active_only: bool = True, limit: int = 20) -> list:
        where = "WHERE active=1" if active_only else ""
        rows = self._fetchall(
            f"SELECT * FROM announcements {where} ORDER BY created_at DESC LIMIT ?",
            (limit,),
        )
        for r in rows:
            r["active"] = bool(r.get("active", 1))
        return rows

    def toggle_announcement(self, ann_id: str, active: bool):
        self._exec("UPDATE announcements SET active=? WHERE id=?", (1 if active else 0, ann_id))

    def delete_announcement(self, ann_id: str):
        self._exec("DELETE FROM announcements WHERE id=?", (ann_id,))

    # ── Analytics & Admin Overview ──

    def get_user_analytics(self, user_id: str) -> dict:
        jobs = self.list_jobs(user_id=user_id, limit=200)
        completed = [j for j in jobs if j["status"] == "completed"]
        purities = [j["purity_score"] for j in completed if j.get("purity_score", 0) > 0]
        avg_purity = round(sum(purities) / len(purities)) if purities else 0
        total_rakahs = sum(int(j.get("rakahs_detected", 0)) for j in completed)
        total_audio_min = round(sum(float(j.get("duration_sec", 0.0)) for j in completed) / 60.0, 1)
        removed_sec = sum(float((j.get("analysis") or {}).get("removed_sec", 0.0)) for j in completed)
        trend = [
            {
                "label": (j.get("title") or "تلاوة")[:14],
                "purity": int(j.get("purity_score", 0)),
                "created_at": j["created_at"],
            }
            for j in reversed(completed[:10])
        ]
        dist = {
            "excellent": sum(1 for p in purities if p >= 90),
            "very_good": sum(1 for p in purities if 75 <= p < 90),
            "good": sum(1 for p in purities if p < 75),
        }
        return {
            "total_jobs": len(jobs),
            "completed_jobs": len(completed),
            "avg_purity": avg_purity,
            "total_rakahs": total_rakahs,
            "total_audio_min": total_audio_min,
            "removed_non_recitation_min": round(removed_sec / 60.0, 1),
            "trend": trend,
            "distribution": dist,
        }

    def get_admin_overview(self) -> dict:
        now = time.time()
        day_ago = now - 86400
        u_total = int(self._fetchone("SELECT COUNT(*) AS c FROM app_users")["c"])
        u_24h = int(self._fetchone("SELECT COUNT(*) AS c FROM app_users WHERE last_seen>=?", (day_ago,))["c"])
        u_vip = int(self._fetchone("SELECT COUNT(*) AS c FROM app_users WHERE role='vip'")["c"])
        u_banned = int(self._fetchone("SELECT COUNT(*) AS c FROM app_users WHERE is_banned=1")["c"])
        u_telegram = int(self._fetchone("SELECT COUNT(*) AS c FROM app_users WHERE platform='telegram' OR SUBSTR(user_id, 1, 3)='tg_'")["c"])
        u_app = int(self._fetchone("SELECT COUNT(*) AS c FROM app_users WHERE (platform='app' OR device_id IS NOT NULL) AND SUBSTR(user_id, 1, 3) != 'tg_' AND role!='admin'")["c"])

        j_total = int(self._fetchone("SELECT COUNT(*) AS c FROM app_jobs")["c"])
        j_ok = int(self._fetchone("SELECT COUNT(*) AS c FROM app_jobs WHERE status='completed'")["c"])
        j_fail = int(self._fetchone("SELECT COUNT(*) AS c FROM app_jobs WHERE status='failed'")["c"])
        j_active = int(self._fetchone("SELECT COUNT(*) AS c FROM app_jobs WHERE status IN ('queued','processing')")["c"])
        j_tg = int(self._fetchone("SELECT COUNT(*) AS c FROM app_jobs WHERE SUBSTR(source_type, 1, 8)='telegram' OR SUBSTR(user_id, 1, 3)='tg_'")["c"])
        dur_row = self._fetchone("SELECT COALESCE(SUM(duration_sec), 0.0) AS s FROM app_jobs WHERE status='completed'")
        pur_row = self._fetchone("SELECT COALESCE(AVG(purity_score), 0.0) AS p FROM app_jobs WHERE status='completed' AND purity_score>0")

        lic_active = int(self._fetchone("SELECT COUNT(*) AS c FROM license_keys WHERE active=1")["c"])
        lic_redemptions = int(self._fetchone("SELECT COALESCE(SUM(redeemed_count), 0) AS s FROM license_keys")["s"])

        modes = {}
        for r in self._fetchall("SELECT mode, COUNT(*) AS c FROM app_jobs GROUP BY mode"):
            modes[r["mode"]] = int(r["c"])

        return {
            "users_total": u_total,
            "users_24h": u_24h,
            "users_vip": u_vip,
            "users_banned": u_banned,
            "users_app": u_app,
            "users_telegram": u_telegram,
            "licenses_active": lic_active,
            "licenses_redeemptions": lic_redemptions,
            "jobs_total": j_total,
            "jobs_completed": j_ok,
            "jobs_failed": j_fail,
            "jobs_active": j_active,
            "jobs_telegram": j_tg,
            "total_audio_min": round(float(dur_row["s"] if dur_row else 0.0) / 60.0, 1),
            "avg_purity": round(float(pur_row["p"] if pur_row else 0.0), 1),
            "modes": modes,
        }


app_store = AppControlStore()
