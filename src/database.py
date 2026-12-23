"""
Unified Persistence Adapter shared by the Telegram Bot and Web Control Plane.

Reads and writes directly to the unified `app_users`, `app_jobs`, `app_config`,
`license_keys`, `system_kv`, and `ml_experiences` schema — using PostgreSQL
(`DATABASE_URL`) in production or the shared local SQLite file (`app_backend.db`)
so there is one Single Source of Truth across Web, Mobile, and Telegram Bot.
"""

import glob
import json
import logging
import os
import re
import sqlite3
import threading
import time
import urllib.request
from typing import Any, Optional

from config import ADMIN_IDS, ADMIN_PANEL_URL, DB_PATH, DEFAULT_BOT_CONFIG, DEFAULT_SETTINGS, SETTINGS_DIR

logger = logging.getLogger(__name__)

_SHARED_KEY_ALIASES = {
    "max_concurrent": "bot_max_concurrent",
    "auto_retrain_every": "bot_auto_retrain_every",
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


class BotDatabase:
    """Thread-safe Postgres/SQLite adapter over the unified Naqaa platform schema."""

    def __init__(self, db_path: str = DB_PATH, database_url: str = ""):
        explicit_test_sqlite = bool(os.getenv("DB_PATH", "").strip()) and not database_url
        env_db_url = "" if explicit_test_sqlite else os.getenv("DATABASE_URL", "").strip()
        self.database_url = (database_url or env_db_url).strip()
        self.is_postgres = self.database_url.startswith(("postgres://", "postgresql://"))
        self.db_path = db_path
        self._lock = threading.RLock()
        self._conn = None
        self._remote_cache: dict = {}
        self._remote_cache_at: float = 0.0

        if self.is_postgres:
            self._connect_postgres()
        else:
            os.makedirs(os.path.dirname(os.path.abspath(db_path)), exist_ok=True)
            self._conn = sqlite3.connect(db_path, check_same_thread=False, timeout=20.0)
            self._conn.row_factory = sqlite3.Row
            self._conn.execute("PRAGMA journal_mode=WAL;")

        self._init_schema()
        self._seed_bot_config()
        self._migrate_legacy_bot_tables()
        self._migrate_legacy_json_users()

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
        exp_id = "SERIAL PRIMARY KEY" if self.is_postgres else "INTEGER PRIMARY KEY AUTOINCREMENT"
        ddl = [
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
                settings_json TEXT NOT NULL,
                jobs_count INTEGER DEFAULT 0,
                total_audio_sec DOUBLE PRECISION DEFAULT 0.0,
                created_at DOUBLE PRECISION NOT NULL,
                last_seen DOUBLE PRECISION NOT NULL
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
                id {exp_id},
                task TEXT NOT NULL,
                label INTEGER NOT NULL,
                features_json TEXT NOT NULL,
                source TEXT DEFAULT 'user_feedback',
                weight DOUBLE PRECISION DEFAULT 1.0,
                job_id TEXT DEFAULT '',
                created_at DOUBLE PRECISION NOT NULL
            )
            """,
            "CREATE INDEX IF NOT EXISTS idx_app_jobs_user ON app_jobs(user_id, created_at DESC)",
            "CREATE INDEX IF NOT EXISTS idx_app_jobs_created ON app_jobs(created_at DESC)",
            "CREATE INDEX IF NOT EXISTS idx_ml_task ON ml_experiences(task)",
        ]
        for stmt in ddl:
            self._exec(stmt)
        self._ensure_columns()

    def _ensure_columns(self):
        if self.is_postgres:
            for col_sql in (
                "ALTER TABLE app_users ADD COLUMN IF NOT EXISTS telegram_id TEXT DEFAULT NULL",
                "ALTER TABLE app_users ADD COLUMN IF NOT EXISTS telegram_username TEXT DEFAULT ''",
                "ALTER TABLE app_users ADD COLUMN IF NOT EXISTS platform TEXT DEFAULT 'app'",
                "ALTER TABLE app_users ADD COLUMN IF NOT EXISTS vip_expires_at DOUBLE PRECISION DEFAULT NULL",
                "ALTER TABLE app_users ADD COLUMN IF NOT EXISTS vip_source TEXT DEFAULT ''",
                "ALTER TABLE app_users ADD COLUMN IF NOT EXISTS vip_plan TEXT DEFAULT ''",
                "ALTER TABLE app_users ADD COLUMN IF NOT EXISTS is_comp_free INTEGER DEFAULT 0",
                "ALTER TABLE app_users ADD COLUMN IF NOT EXISTS comp_reason TEXT DEFAULT ''",
                "ALTER TABLE app_users ADD COLUMN IF NOT EXISTS comp_granted_by TEXT DEFAULT ''",
                "ALTER TABLE app_users ADD COLUMN IF NOT EXISTS token_version INTEGER DEFAULT 1",
                "CREATE UNIQUE INDEX IF NOT EXISTS idx_app_users_telegram_id ON app_users(telegram_id)",
            ):
                self._exec(col_sql)
        else:
            cols = {r["name"] for r in self._fetchall("PRAGMA table_info(app_users)")}
            if "telegram_id" not in cols:
                self._exec("ALTER TABLE app_users ADD COLUMN telegram_id TEXT DEFAULT NULL")
            if "telegram_username" not in cols:
                self._exec("ALTER TABLE app_users ADD COLUMN telegram_username TEXT DEFAULT ''")
            if "platform" not in cols:
                self._exec("ALTER TABLE app_users ADD COLUMN platform TEXT DEFAULT 'app'")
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
            if "token_version" not in cols:
                self._exec("ALTER TABLE app_users ADD COLUMN token_version INTEGER DEFAULT 1")
            self._exec("CREATE UNIQUE INDEX IF NOT EXISTS idx_app_users_telegram_id ON app_users(telegram_id)")

    def _seed_bot_config(self):
        now = time.time()
        defaults = {
            **DEFAULT_BOT_CONFIG,
            "bot_enabled": True,
            "bot_maintenance_msg": DEFAULT_BOT_CONFIG["maintenance_msg"],
            "bot_max_concurrent": DEFAULT_BOT_CONFIG.get("max_concurrent", 3),
            "bot_auto_retrain_every": DEFAULT_BOT_CONFIG.get("auto_retrain_every", 5),
        }
        for k, v in defaults.items():
            if not self._fetchone("SELECT key FROM app_config WHERE key=?", (k,)):
                self._exec(
                    "INSERT INTO app_config (key, value_json, updated_at) VALUES (?, ?, ?)",
                    (k, json.dumps(v, ensure_ascii=False), now),
                )

    def _migrate_legacy_bot_tables(self):
        """One-time copy from legacy SQLite bot tables (`users`/`jobs`/`bot_config`) if present."""
        if self.is_postgres:
            return
        try:
            tables = {
                r["name"]
                for r in self._fetchall("SELECT name FROM sqlite_master WHERE type='table'")
            }
            now = time.time()
            if "users" in tables:
                for u in self._fetchall("SELECT * FROM users"):
                    tg_id = str(u["user_id"])
                    canon = f"tg_{tg_id}"
                    if not self._fetchone("SELECT 1 FROM app_users WHERE user_id=? OR telegram_id=?", (canon, tg_id)):
                        name = " ".join(x for x in (u.get("first_name", ""), u.get("last_name", "")) if x).strip()
                        if not name:
                            name = f"@{u['username']}" if u.get("username") else f"Telegram #{tg_id}"
                        self._exec(
                            """
                            INSERT INTO app_users
                            (user_id, telegram_id, telegram_username, platform, display_name, role,
                             is_banned, ban_reason, custom_rate_sec, daily_quota, settings_json,
                             jobs_count, total_audio_sec, created_at, last_seen)
                            VALUES (?, ?, ?, 'telegram', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                            """,
                            (
                                canon, tg_id, u.get("username", ""), name, u.get("role", "user"),
                                int(u.get("is_banned", 0)), u.get("ban_reason", ""),
                                u.get("custom_rate_sec"), u.get("daily_quota"),
                                u.get("settings_json") or json.dumps(DEFAULT_SETTINGS),
                                int(u.get("jobs_count", 0)), float(u.get("total_audio_sec", 0.0)),
                                float(u.get("first_seen", now)), float(u.get("last_seen", now)),
                            ),
                        )
            if "jobs" in tables:
                for j in self._fetchall("SELECT * FROM jobs"):
                    if not self._fetchone("SELECT 1 FROM app_jobs WHERE job_id=?", (j["job_id"],)):
                        status_mapped = "completed" if j.get("status") == "success" else ("failed" if j.get("status") == "error" else j.get("status", "completed"))
                        src = j.get("source_type") or "telegram"
                        if not src.startswith("telegram"):
                            src = f"telegram_{src}"
                        self._exec(
                            """
                            INSERT INTO app_jobs
                            (job_id, user_id, title, mode, source_type, status, progress,
                             duration_sec, rakahs_detected, surahs_json, feedback, error_msg,
                             features_json, engine_used, processing_ms, created_at, completed_at)
                            VALUES (?, ?, ?, ?, ?, ?, 100, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                            """,
                            (
                                j["job_id"], f"tg_{j['user_id']}", j.get("title", ""), j.get("mode", "merged"),
                                src, status_mapped, float(j.get("duration_sec", 0.0)),
                                int(j.get("rakahs_detected", 0)), j.get("surahs_json", "[]"),
                                j.get("feedback", ""), j.get("error_msg", ""), j.get("features_json", "{}"),
                                j.get("engine_used", ""), int(j.get("processing_ms", 0)),
                                float(j.get("created_at", now)), float(j.get("created_at", now)),
                            ),
                        )
        except Exception as exc:
            logger.debug(f"Legacy migration skipped: {exc}")

    def _migrate_legacy_json_users(self):
        """Migrate legacy per-user JSON files from SETTINGS_DIR once."""
        if not os.path.isdir(SETTINGS_DIR):
            return
        now = time.time()
        for path in glob.glob(os.path.join(SETTINGS_DIR, "*.json")):
            stem = os.path.splitext(os.path.basename(path))[0]
            if not stem.lstrip("-").isdigit():
                continue
            uid_int = int(stem)
            canon = self._canon_uid(uid_int)
            if self._fetchone("SELECT 1 FROM app_users WHERE user_id=? OR telegram_id=?", (canon, str(uid_int))):
                continue
            try:
                with open(path, "r", encoding="utf-8") as f:
                    raw = json.load(f)
                merged = {**DEFAULT_SETTINGS, **(raw if isinstance(raw, dict) else {})}
                role = "admin" if uid_int in ADMIN_IDS else "user"
                self._exec(
                    """
                    INSERT INTO app_users
                    (user_id, telegram_id, platform, display_name, role, settings_json, created_at, last_seen)
                    VALUES (?, ?, 'telegram', ?, ?, ?, ?, ?)
                    """,
                    (canon, str(uid_int), f"Telegram #{uid_int}", role, json.dumps(merged, ensure_ascii=False), now, now),
                )
            except Exception as e:
                logger.warning(f"Failed migrating {path}: {e}")

    # ── Helpers ──

    @staticmethod
    def _canon_uid(user_id: Any) -> str:
        s = str(user_id).strip()
        if s.lstrip("-").isdigit():
            return f"tg_{int(s)}"
        return s

    @staticmethod
    def _raw_tg_id(user_id: Any) -> Optional[str]:
        s = str(user_id).strip()
        if s.lstrip("-").isdigit():
            return str(int(s))
        if s.startswith("tg_") and s[3:].lstrip("-").isdigit():
            return str(int(s[3:]))
        return None

    def _hydrate_user(self, row: Optional[dict]) -> Optional[dict]:
        if not row:
            return None
        d = dict(row)
        d.pop("password_hash", None)
        d.pop("device_secret_hash", None)
        d["settings"] = {**DEFAULT_SETTINGS, **_safe_json_loads(d.pop("settings_json", "{}"), {})}
        d["is_banned"] = bool(d.get("is_banned", 0))
        d["username"] = d.get("telegram_username", "")
        exp = d.get("vip_expires_at")
        role = d.get("role", "user")
        if role == "vip" and exp is not None and float(exp) <= time.time():
            self._exec(
                "UPDATE app_users SET role='user', vip_expires_at=NULL, is_comp_free=0, vip_source='', vip_plan='', comp_reason='' WHERE user_id=?",
                (d["user_id"],),
            )
            d["role"] = "user"
            d["vip_expires_at"] = None
            d["is_comp_free"] = False
            d["vip_source"] = ""
            d["vip_plan"] = ""
            d["comp_reason"] = ""
            role = "user"
        d["is_pro"] = bool(role == "admin" or (role == "vip" and (d.get("vip_expires_at") is None or float(d["vip_expires_at"]) > time.time())))
        d["canonical_user_id"] = d["user_id"]
        tg_id = d.get("telegram_id")
        if tg_id and str(tg_id).lstrip("-").isdigit():
            d["telegram_id_int"] = int(tg_id)
        return d

    # ── Unified Config + Optional Remote Sync ──

    def _fetch_remote_config_cached(self) -> dict:
        if self.is_postgres or os.getenv("NAQAA_REMOTE_SYNC", "1") == "0":
            return {}
        # Never hit external network during unit tests (when DB_PATH points to temp)
        if os.getenv("DB_PATH"):
            return {}
        now = time.time()
        if now - self._remote_cache_at < 45.0 and self._remote_cache:
            return self._remote_cache
        try:
            url = f"{ADMIN_PANEL_URL}/api/v1/app-config"
            with urllib.request.urlopen(url, timeout=2.5) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            cfg = data.get("config") or {}
            if isinstance(cfg, dict) and cfg:
                self._remote_cache = cfg
                self._remote_cache_at = now
        except Exception:
            self._remote_cache_at = now
        return self._remote_cache

    def get_config(self, key: str, default: Any = None) -> Any:
        canon_key = _SHARED_KEY_ALIASES.get(key, key)
        remote = self._fetch_remote_config_cached()
        if canon_key in remote:
            return remote[canon_key]
        if key in remote:
            return remote[key]
        row = self._fetchone("SELECT value_json FROM app_config WHERE key=?", (canon_key,))
        if not row and canon_key != key:
            row = self._fetchone("SELECT value_json FROM app_config WHERE key=?", (key,))
        if not row:
            return DEFAULT_BOT_CONFIG.get(key, default)
        return _safe_json_loads(row["value_json"], DEFAULT_BOT_CONFIG.get(key, default))

    def set_config(self, key: str, value: Any):
        canon_key = _SHARED_KEY_ALIASES.get(key, key)
        now = time.time()
        for target_key in ({key, canon_key}):
            payload = json.dumps(value, ensure_ascii=False)
            if self._fetchone("SELECT key FROM app_config WHERE key=?", (target_key,)):
                self._exec(
                    "UPDATE app_config SET value_json=?, updated_at=? WHERE key=?",
                    (payload, now, target_key),
                )
            else:
                self._exec(
                    "INSERT INTO app_config (key, value_json, updated_at) VALUES (?, ?, ?)",
                    (target_key, payload, now),
                )

    def get_all_config(self) -> dict:
        cfg = dict(DEFAULT_BOT_CONFIG)
        for r in self._fetchall("SELECT key, value_json FROM app_config"):
            cfg[r["key"]] = _safe_json_loads(r["value_json"], cfg.get(r["key"]))
        remote = self._fetch_remote_config_cached()
        if remote:
            cfg.update(remote)
        return cfg

    # ── Users ──

    def upsert_user(self, user_id: Any, username: str = "", first_name: str = "", last_name: str = "") -> dict:
        now = time.time()
        canon = self._canon_uid(user_id)
        tg_id = self._raw_tg_id(user_id)
        is_owner = bool(tg_id and int(tg_id) in ADMIN_IDS)
        clean_name = " ".join(x for x in (first_name, last_name) if x).strip()
        row = self._fetchone("SELECT * FROM app_users WHERE user_id=? OR telegram_id=?", (canon, tg_id or canon))
        if not row:
            display = clean_name or (f"@{username}" if username else f"Telegram #{tg_id or canon}")
            role = "admin" if is_owner else "user"
            self._exec(
                """
                INSERT INTO app_users
                (user_id, telegram_id, telegram_username, platform, display_name, role, settings_json, created_at, last_seen)
                VALUES (?, ?, ?, 'telegram', ?, ?, ?, ?, ?)
                """,
                (canon, tg_id, username or "", display, role, json.dumps(DEFAULT_SETTINGS, ensure_ascii=False), now, now),
            )
        else:
            role = "admin" if is_owner else row["role"]
            display = clean_name or row.get("display_name") or (f"@{username}" if username else canon)
            self._exec(
                """
                UPDATE app_users
                SET telegram_id=COALESCE(telegram_id, ?),
                    telegram_username=?,
                    display_name=?,
                    role=?,
                    last_seen=?
                WHERE user_id=?
                """,
                (tg_id, username or row.get("telegram_username", ""), display, role, now, row["user_id"]),
            )
        return self.get_user(canon)

    def get_user(self, user_id: Any) -> Optional[dict]:
        canon = self._canon_uid(user_id)
        tg_id = self._raw_tg_id(user_id)
        row = self._fetchone(
            "SELECT * FROM app_users WHERE user_id=? OR telegram_id=?",
            (canon, tg_id or canon),
        )
        return self._hydrate_user(row)

    def get_user_settings(self, user_id: Any) -> dict:
        u = self.get_user(user_id)
        if not u:
            u = self.upsert_user(user_id)
        return dict(u["settings"])

    def update_user_settings(self, user_id: Any, updates: dict) -> dict:
        u = self.get_user(user_id) or self.upsert_user(user_id)
        cur = dict(u["settings"])
        cur.update(updates)
        self._exec(
            "UPDATE app_users SET settings_json=?, last_seen=? WHERE user_id=?",
            (json.dumps(cur, ensure_ascii=False), time.time(), u["user_id"]),
        )
        return cur

    def reset_user_settings(self, user_id: Any) -> dict:
        u = self.get_user(user_id) or self.upsert_user(user_id)
        fresh = dict(DEFAULT_SETTINGS)
        self._exec(
            "UPDATE app_users SET settings_json=? WHERE user_id=?",
            (json.dumps(fresh, ensure_ascii=False), u["user_id"]),
        )
        return fresh

    def set_user_ban(self, user_id: Any, banned: bool, reason: str = ""):
        u = self.get_user(user_id) or self.upsert_user(user_id)
        tg_id = self._raw_tg_id(user_id)
        if tg_id and int(tg_id) in ADMIN_IDS:
            return
        self._exec(
            "UPDATE app_users SET is_banned=?, ban_reason=? WHERE user_id=?",
            (1 if banned else 0, reason, u["user_id"]),
        )

    def set_user_role(self, user_id: Any, role: str):
        u = self.get_user(user_id) or self.upsert_user(user_id)
        tg_id = self._raw_tg_id(user_id)
        if tg_id and int(tg_id) in ADMIN_IDS:
            role = "admin"
        self._exec("UPDATE app_users SET role=? WHERE user_id=?", (role, u["user_id"]))

    def is_admin_user(self, user_id: Any) -> bool:
        tg_id = self._raw_tg_id(user_id)
        if tg_id and int(tg_id) in ADMIN_IDS:
            return True
        u = self.get_user(user_id)
        return bool(u and u["role"] == "admin" and not u["is_banned"])

    def set_user_limits(self, user_id: Any, custom_rate_sec: Optional[int], daily_quota: Optional[int] = None):
        u = self.get_user(user_id) or self.upsert_user(user_id)
        self._exec(
            "UPDATE app_users SET custom_rate_sec=?, daily_quota=? WHERE user_id=?",
            (custom_rate_sec, daily_quota, u["user_id"]),
        )

    def set_user_pending(self, user_id: Any, filepath: str, title: str = "", source_type: str = "file"):
        canon = self._canon_uid(user_id)
        kv_key = f"tg_pending:{canon}"
        payload = json.dumps({"filepath": filepath or "", "title": title or "", "source_type": source_type or "file"}, ensure_ascii=False)
        now = time.time()
        if self._fetchone("SELECT key FROM system_kv WHERE key=?", (kv_key,)):
            self._exec("UPDATE system_kv SET value_json=?, updated_at=? WHERE key=?", (payload, now, kv_key))
        else:
            self._exec("INSERT INTO system_kv (key, value_json, updated_at) VALUES (?, ?, ?)", (kv_key, payload, now))

    def get_user_pending(self, user_id: Any) -> tuple:
        canon = self._canon_uid(user_id)
        row = self._fetchone("SELECT value_json FROM system_kv WHERE key=?", (f"tg_pending:{canon}",))
        if not row:
            return "", "", "file"
        d = _safe_json_loads(row["value_json"], {})
        return d.get("filepath", ""), d.get("title", ""), d.get("source_type", "file")

    def redeem_license_key(self, key_code: str, user_id: Any) -> tuple[Optional[dict], str]:
        """Allow Telegram users to redeem any unified NQ-PRO-... license key."""
        clean_code = (key_code or "").strip().upper()
        if not clean_code or len(clean_code) < 6:
            return None, "يرجى إدخال رمز ترخيص صحيح."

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
                lic = dict(row) if row else None
            else:
                lic = self._fetchone("SELECT * FROM license_keys WHERE key_code=?", (clean_code,))

            if not lic:
                return None, "رمز الترخيص غير موجود."
            if not bool(lic.get("active", 1)):
                return None, "رمز الترخيص معطّل من الإدارة."
            u = self.get_user(user_id) or self.upsert_user(user_id)
            uid = u["user_id"]
            redeemed = _safe_json_loads(lic.get("redeemed_users_json", "[]"), [])
            if uid not in redeemed:
                if len(redeemed) >= int(lic.get("max_devices", 1)):
                    return None, "تم استهلاك الحد الأقصى للأجهزة المسموح بها لهذا المفتاح."
                redeemed.append(uid)
                self._exec(
                    "UPDATE license_keys SET redeemed_count=?, redeemed_users_json=? WHERE key_code=?",
                    (len(redeemed), json.dumps(redeemed), clean_code),
                )
            dur_days = int(lic.get("duration_days", 365))
            if dur_days <= 0:
                new_exp = None
            else:
                now = time.time()
                cur_exp = u.get("vip_expires_at")
                base = max(now, float(cur_exp)) if (cur_exp is not None and float(cur_exp) > now) else now
                new_exp = base + dur_days * 86400
            if u.get("role") != "admin":
                self._exec(
                    "UPDATE app_users SET role='vip', vip_expires_at=?, vip_source='license_key', vip_plan=?, is_comp_free=0, comp_reason='' WHERE user_id=?",
                    (new_exp, str(lic.get("plan_name") or "pro")[:32], uid),
                )
            return self.get_user(uid), ""

        return self._run_with_retry(_tx)

    def list_users(self, offset: int = 0, limit: int = 10, filter_type: str = "all") -> tuple:
        clauses = []
        if filter_type == "banned":
            clauses.append("is_banned=1")
        elif filter_type == "vip":
            clauses.append("role='vip'")
        elif filter_type == "admin":
            clauses.append("role='admin'")
        elif filter_type == "telegram":
            clauses.append("(platform='telegram' OR SUBSTR(user_id, 1, 3)='tg_')")
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        total = int(self._fetchone(f"SELECT COUNT(*) AS c FROM app_users {where}")["c"])
        rows = self._fetchall(
            f"SELECT * FROM app_users {where} ORDER BY last_seen DESC LIMIT ? OFFSET ?",
            (limit, offset),
        )
        return [self._hydrate_user(r) for r in rows], total

    def get_active_user_ids(self) -> list:
        rows = self._fetchall(
            "SELECT telegram_id, user_id FROM app_users WHERE is_banned=0 AND (platform='telegram' OR SUBSTR(user_id, 1, 3)='tg_')"
        )
        out = []
        for r in rows:
            tg = self._raw_tg_id(r.get("telegram_id") or r.get("user_id"))
            if tg:
                out.append(int(tg))
        return out

    def count_user_jobs_today(self, user_id: Any) -> int:
        day_start = time.time() - 86400
        canon = self._canon_uid(user_id)
        row = self._fetchone(
            "SELECT COUNT(*) AS c FROM app_jobs WHERE user_id=? AND created_at>=? AND status IN ('completed', 'success')",
            (canon, day_start),
        )
        return int(row["c"]) if row else 0

    # ── Jobs & Experiments ──

    def log_job(self, job_id: str, user_id: Any, mode: str, title: str = "", source_type: str = "file",
                duration_sec: float = 0.0, rakahs_detected: int = 0, engine_used: str = "",
                surahs: list = None, processing_ms: int = 0, status: str = "success",
                error_msg: str = "", features_snapshot: dict = None):
        now = time.time()
        canon = self._canon_uid(user_id)
        norm_status = "completed" if status == "success" else ("failed" if status == "error" else status)
        norm_source = source_type if str(source_type).startswith("telegram") else f"telegram_{source_type}"
        existing = self._fetchone("SELECT job_id FROM app_jobs WHERE job_id=?", (job_id,))
        if existing:
            self._exec(
                """
                UPDATE app_jobs
                SET user_id=?, title=?, mode=?, source_type=?, status=?, progress=100,
                    duration_sec=?, rakahs_detected=?, surahs_json=?, error_msg=?,
                    features_json=?, engine_used=?, processing_ms=?, completed_at=?
                WHERE job_id=?
                """,
                (
                    canon, title or "", mode, norm_source, norm_status,
                    float(duration_sec or 0.0), int(rakahs_detected or 0),
                    json.dumps(surahs or [], ensure_ascii=False), (error_msg or "")[:500],
                    json.dumps(features_snapshot or {}, ensure_ascii=False),
                    engine_used, int(processing_ms or 0), now, job_id,
                ),
            )
        else:
            self._exec(
                """
                INSERT INTO app_jobs
                (job_id, user_id, title, mode, source_type, status, progress,
                 duration_sec, rakahs_detected, surahs_json, error_msg,
                 features_json, engine_used, processing_ms, created_at, completed_at)
                VALUES (?, ?, ?, ?, ?, ?, 100, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    job_id, canon, title or "", mode, norm_source, norm_status,
                    float(duration_sec or 0.0), int(rakahs_detected or 0),
                    json.dumps(surahs or [], ensure_ascii=False), (error_msg or "")[:500],
                    json.dumps(features_snapshot or {}, ensure_ascii=False),
                    engine_used, int(processing_ms or 0), now, now,
                ),
            )
        if norm_status == "completed":
            self._exec(
                "UPDATE app_users SET jobs_count = jobs_count + 1, total_audio_sec = total_audio_sec + ?, last_seen=? WHERE user_id=?",
                (float(duration_sec or 0.0), now, canon),
            )

    def get_job(self, job_id: str) -> Optional[dict]:
        row = self._fetchone("SELECT * FROM app_jobs WHERE job_id=?", (job_id,))
        if not row:
            return None
        d = dict(row)
        d["surahs"] = _safe_json_loads(d.get("surahs_json", "[]"), [])
        d["features"] = _safe_json_loads(d.get("features_json", "{}"), {})
        return d

    def set_job_feedback(self, job_id: str, feedback: str):
        self._exec("UPDATE app_jobs SET feedback=? WHERE job_id=?", (feedback, job_id))

    # ── ML Experiences ──

    def add_ml_experiences(self, items: list):
        """items: list of (task, label, features_list, source, weight, job_id)"""
        if not items:
            return
        now = time.time()
        for task, label, feats, source, weight, job_id in items:
            self._exec(
                """
                INSERT INTO ml_experiences (task, label, features_json, source, weight, job_id, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (task, int(label), json.dumps(feats), source, float(weight), job_id or "", now),
            )

    def get_ml_experiences(self, task: Optional[str] = None, limit: int = 5000) -> list:
        if task:
            rows = self._fetchall(
                "SELECT * FROM ml_experiences WHERE task=? ORDER BY id DESC LIMIT ?",
                (task, limit),
            )
        else:
            rows = self._fetchall(
                "SELECT * FROM ml_experiences ORDER BY id DESC LIMIT ?",
                (limit,),
            )
        out = []
        for r in rows:
            d = dict(r)
            try:
                d["features"] = _safe_json_loads(d["features_json"], [])
                out.append(d)
            except Exception:
                pass
        return out

    def count_ml_experiences(self) -> int:
        row = self._fetchone("SELECT COUNT(*) AS c FROM ml_experiences")
        return int(row["c"]) if row else 0

    def prune_ml_experiences(self, keep_latest: int = 150) -> int:
        """Delete older ML experience rows already distilled into weights, keeping a compact rolling window."""
        keep = max(20, min(1000, int(keep_latest)))
        total = self.count_ml_experiences()
        if total <= keep:
            return 0
        rows = self._fetchall("SELECT id FROM ml_experiences ORDER BY id DESC LIMIT 1 OFFSET ?", (keep - 1,))
        if not rows:
            return 0
        cutoff_id = int(rows[0]["id"])
        cur = self._exec("DELETE FROM ml_experiences WHERE id < ?", (cutoff_id,))
        return int(getattr(cur, "rowcount", 0) or 0)

    def clear_ml_experiences(self) -> int:
        """Delete all accumulated ML experience rows for a clean factory reset."""
        cur = self._exec("DELETE FROM ml_experiences")
        return int(getattr(cur, "rowcount", 0) or 0)

    def get_ml_stats(self) -> dict:
        by_task = {}
        for r in self._fetchall("SELECT task, source, COUNT(*) AS c FROM ml_experiences GROUP BY task, source"):
            by_task.setdefault(r["task"], {})[r["source"]] = int(r["c"])
        fb_counts = {}
        for r in self._fetchall("SELECT feedback, COUNT(*) AS c FROM app_jobs WHERE feedback!='' GROUP BY feedback"):
            fb_counts[r["feedback"]] = int(r["c"])
        return {"by_task": by_task, "feedback_counts": fb_counts}

    # ── Dashboard Summary ──

    def get_dashboard_stats(self) -> dict:
        now = time.time()
        day_ago = now - 86400
        week_ago = now - 7 * 86400
        u_total = int(self._fetchone("SELECT COUNT(*) AS c FROM app_users")["c"])
        u_24h = int(self._fetchone("SELECT COUNT(*) AS c FROM app_users WHERE last_seen>=?", (day_ago,))["c"])
        u_7d = int(self._fetchone("SELECT COUNT(*) AS c FROM app_users WHERE last_seen>=?", (week_ago,))["c"])
        u_banned = int(self._fetchone("SELECT COUNT(*) AS c FROM app_users WHERE is_banned=1")["c"])
        u_vip = int(self._fetchone("SELECT COUNT(*) AS c FROM app_users WHERE role='vip'")["c"])

        j_total = int(self._fetchone("SELECT COUNT(*) AS c FROM app_jobs")["c"])
        j_ok = int(self._fetchone("SELECT COUNT(*) AS c FROM app_jobs WHERE status IN ('completed', 'success')")["c"])
        j_err = int(self._fetchone("SELECT COUNT(*) AS c FROM app_jobs WHERE status IN ('failed', 'error')")["c"])
        aud_sec = self._fetchone("SELECT COALESCE(SUM(duration_sec), 0.0) AS s FROM app_jobs WHERE status IN ('completed', 'success')")["s"]

        modes = {}
        for r in self._fetchall("SELECT mode, COUNT(*) AS c FROM app_jobs GROUP BY mode"):
            modes[r["mode"]] = int(r["c"])

        return {
            "users_total": u_total,
            "users_24h": u_24h,
            "users_7d": u_7d,
            "users_banned": u_banned,
            "users_vip": u_vip,
            "jobs_total": j_total,
            "jobs_success": j_ok,
            "jobs_error": j_err,
            "total_audio_min": round(float(aud_sec or 0.0) / 60.0, 1),
            "modes": modes,
        }


db = BotDatabase()
