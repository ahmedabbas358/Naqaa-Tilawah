"""
Thread-safe SQLite persistence layer for users, jobs, runtime bot configuration,
and ML training experiences.
"""

import glob
import json
import logging
import os
import sqlite3
import threading
import time
from typing import Any, Optional

from config import ADMIN_IDS, DB_PATH, DEFAULT_BOT_CONFIG, DEFAULT_SETTINGS, SETTINGS_DIR

logger = logging.getLogger(__name__)


class BotDatabase:
    """Thread-safe SQLite backend with automatic schema init & legacy JSON migration."""

    def __init__(self, db_path: str = DB_PATH):
        self.db_path = db_path
        os.makedirs(os.path.dirname(os.path.abspath(db_path)), exist_ok=True)
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(db_path, check_same_thread=False, timeout=20.0)
        self._conn.row_factory = sqlite3.Row
        with self._lock:
            self._conn.execute("PRAGMA journal_mode=WAL;")
            self._conn.execute("PRAGMA foreign_keys=ON;")
            self._init_schema()
            self._seed_bot_config()
            self._migrate_legacy_json_users()

    def _init_schema(self):
        self._conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS users (
                user_id INTEGER PRIMARY KEY,
                username TEXT DEFAULT '',
                first_name TEXT DEFAULT '',
                last_name TEXT DEFAULT '',
                role TEXT DEFAULT 'user',
                is_banned INTEGER DEFAULT 0,
                ban_reason TEXT DEFAULT '',
                custom_rate_sec INTEGER DEFAULT NULL,
                daily_quota INTEGER DEFAULT NULL,
                settings_json TEXT NOT NULL,
                jobs_count INTEGER DEFAULT 0,
                total_audio_sec REAL DEFAULT 0.0,
                first_seen REAL NOT NULL,
                last_seen REAL NOT NULL
            );

            CREATE TABLE IF NOT EXISTS jobs (
                job_id TEXT PRIMARY KEY,
                user_id INTEGER NOT NULL,
                mode TEXT NOT NULL,
                title TEXT DEFAULT '',
                source_type TEXT DEFAULT 'file',
                duration_sec REAL DEFAULT 0.0,
                rakahs_detected INTEGER DEFAULT 0,
                engine_used TEXT DEFAULT '',
                surahs_json TEXT DEFAULT '[]',
                processing_ms INTEGER DEFAULT 0,
                status TEXT DEFAULT 'success',
                error_msg TEXT DEFAULT '',
                feedback TEXT DEFAULT '',
                features_json TEXT DEFAULT '{}',
                created_at REAL NOT NULL
            );

            CREATE TABLE IF NOT EXISTS bot_config (
                key TEXT PRIMARY KEY,
                value_json TEXT NOT NULL,
                updated_at REAL NOT NULL
            );

            CREATE TABLE IF NOT EXISTS ml_experiences (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                task TEXT NOT NULL,
                label INTEGER NOT NULL,
                features_json TEXT NOT NULL,
                source TEXT DEFAULT 'user_feedback',
                weight REAL DEFAULT 1.0,
                job_id TEXT DEFAULT '',
                created_at REAL NOT NULL
            );

            CREATE INDEX IF NOT EXISTS idx_jobs_user ON jobs(user_id, created_at DESC);
            CREATE INDEX IF NOT EXISTS idx_jobs_created ON jobs(created_at DESC);
            CREATE INDEX IF NOT EXISTS idx_ml_task ON ml_experiences(task);
            """
        )
        # Safe migrations for existing DBs
        cols = {r["name"] for r in self._conn.execute("PRAGMA table_info(users)").fetchall()}
        if "pending_file" not in cols:
            self._conn.execute("ALTER TABLE users ADD COLUMN pending_file TEXT DEFAULT ''")
        if "pending_title" not in cols:
            self._conn.execute("ALTER TABLE users ADD COLUMN pending_title TEXT DEFAULT ''")
        if "pending_source" not in cols:
            self._conn.execute("ALTER TABLE users ADD COLUMN pending_source TEXT DEFAULT 'file'")
        self._conn.commit()

    def _seed_bot_config(self):
        now = time.time()
        for k, v in DEFAULT_BOT_CONFIG.items():
            self._conn.execute(
                "INSERT OR IGNORE INTO bot_config (key, value_json, updated_at) VALUES (?, ?, ?)",
                (k, json.dumps(v, ensure_ascii=False), now),
            )
        self._conn.commit()

    def _migrate_legacy_json_users(self):
        """Migrate legacy per-user JSON files from SETTINGS_DIR into SQLite once."""
        if not os.path.isdir(SETTINGS_DIR):
            return
        now = time.time()
        for path in glob.glob(os.path.join(SETTINGS_DIR, "*.json")):
            stem = os.path.splitext(os.path.basename(path))[0]
            if not stem.lstrip("-").isdigit():
                continue
            uid = int(stem)
            row = self._conn.execute("SELECT 1 FROM users WHERE user_id=?", (uid,)).fetchone()
            if row:
                continue
            try:
                with open(path, "r", encoding="utf-8") as f:
                    raw = json.load(f)
                merged = {**DEFAULT_SETTINGS, **(raw if isinstance(raw, dict) else {})}
                role = "admin" if uid in ADMIN_IDS else "user"
                self._conn.execute(
                    """
                    INSERT OR IGNORE INTO users
                    (user_id, role, settings_json, first_seen, last_seen)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (uid, role, json.dumps(merged, ensure_ascii=False), now, now),
                )
            except Exception as e:
                logger.warning(f"Failed migrating {path}: {e}")
        self._conn.commit()

    # ── Bot Runtime Config ──

    def get_config(self, key: str, default: Any = None) -> Any:
        with self._lock:
            row = self._conn.execute("SELECT value_json FROM bot_config WHERE key=?", (key,)).fetchone()
            if not row:
                return DEFAULT_BOT_CONFIG.get(key, default)
            try:
                return json.loads(row["value_json"])
            except Exception:
                return default

    def set_config(self, key: str, value: Any):
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO bot_config (key, value_json, updated_at) VALUES (?, ?, ?)
                ON CONFLICT(key) DO UPDATE SET value_json=excluded.value_json, updated_at=excluded.updated_at
                """,
                (key, json.dumps(value, ensure_ascii=False), time.time()),
            )
            self._conn.commit()

    def get_all_config(self) -> dict:
        with self._lock:
            rows = self._conn.execute("SELECT key, value_json FROM bot_config").fetchall()
            cfg = dict(DEFAULT_BOT_CONFIG)
            for r in rows:
                try:
                    cfg[r["key"]] = json.loads(r["value_json"])
                except Exception:
                    pass
            return cfg

    # ── Users ──

    def upsert_user(self, user_id: int, username: str = "", first_name: str = "", last_name: str = "") -> dict:
        now = time.time()
        with self._lock:
            row = self._conn.execute("SELECT * FROM users WHERE user_id=?", (user_id,)).fetchone()
            default_role = "admin" if user_id in ADMIN_IDS else "user"
            if not row:
                self._conn.execute(
                    """
                    INSERT INTO users (user_id, username, first_name, last_name, role, settings_json, first_seen, last_seen)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        user_id,
                        username or "",
                        first_name or "",
                        last_name or "",
                        default_role,
                        json.dumps(DEFAULT_SETTINGS, ensure_ascii=False),
                        now,
                        now,
                    ),
                )
            else:
                role = "admin" if user_id in ADMIN_IDS else row["role"]
                self._conn.execute(
                    """
                    UPDATE users
                    SET username=?, first_name=?, last_name=?, role=?, last_seen=?
                    WHERE user_id=?
                    """,
                    (username or row["username"], first_name or row["first_name"], last_name or row["last_name"], role, now, user_id),
                )
            self._conn.commit()
            return self.get_user(user_id)

    def get_user(self, user_id: int) -> Optional[dict]:
        with self._lock:
            row = self._conn.execute("SELECT * FROM users WHERE user_id=?", (user_id,)).fetchone()
            if not row:
                return None
            d = dict(row)
            try:
                d["settings"] = {**DEFAULT_SETTINGS, **json.loads(d["settings_json"])}
            except Exception:
                d["settings"] = dict(DEFAULT_SETTINGS)
            d["is_banned"] = bool(d["is_banned"])
            return d

    def get_user_settings(self, user_id: int) -> dict:
        u = self.get_user(user_id)
        if not u:
            u = self.upsert_user(user_id)
        return dict(u["settings"])

    def update_user_settings(self, user_id: int, updates: dict) -> dict:
        with self._lock:
            cur = self.get_user_settings(user_id)
            cur.update(updates)
            self._conn.execute(
                "UPDATE users SET settings_json=? WHERE user_id=?",
                (json.dumps(cur, ensure_ascii=False), user_id),
            )
            self._conn.commit()
            return cur

    def reset_user_settings(self, user_id: int) -> dict:
        with self._lock:
            if not self.get_user(user_id):
                self.upsert_user(user_id)
            fresh = dict(DEFAULT_SETTINGS)
            self._conn.execute(
                "UPDATE users SET settings_json=? WHERE user_id=?",
                (json.dumps(fresh, ensure_ascii=False), user_id),
            )
            self._conn.commit()
            return fresh

    def set_user_ban(self, user_id: int, banned: bool, reason: str = ""):
        with self._lock:
            if not self.get_user(user_id):
                self.upsert_user(user_id)
            if user_id in ADMIN_IDS:
                return
            self._conn.execute(
                "UPDATE users SET is_banned=?, ban_reason=? WHERE user_id=?",
                (1 if banned else 0, reason, user_id),
            )
            self._conn.commit()

    def set_user_role(self, user_id: int, role: str):
        with self._lock:
            if not self.get_user(user_id):
                self.upsert_user(user_id)
            if user_id in ADMIN_IDS:
                role = "admin"
            self._conn.execute("UPDATE users SET role=? WHERE user_id=?", (role, user_id))
            self._conn.commit()

    def is_admin_user(self, user_id: int) -> bool:
        if user_id in ADMIN_IDS:
            return True
        with self._lock:
            row = self._conn.execute("SELECT role, is_banned FROM users WHERE user_id=?", (user_id,)).fetchone()
            return bool(row and row["role"] == "admin" and not row["is_banned"])

    def set_user_limits(self, user_id: int, custom_rate_sec: Optional[int], daily_quota: Optional[int] = None):
        with self._lock:
            if not self.get_user(user_id):
                self.upsert_user(user_id)
            self._conn.execute(
                "UPDATE users SET custom_rate_sec=?, daily_quota=? WHERE user_id=?",
                (custom_rate_sec, daily_quota, user_id),
            )
            self._conn.commit()

    def set_user_pending(self, user_id: int, filepath: str, title: str = "", source_type: str = "file"):
        with self._lock:
            if not self.get_user(user_id):
                self.upsert_user(user_id)
            self._conn.execute(
                "UPDATE users SET pending_file=?, pending_title=?, pending_source=? WHERE user_id=?",
                (filepath or "", title or "", source_type or "file", user_id),
            )
            self._conn.commit()

    def get_user_pending(self, user_id: int) -> tuple:
        u = self.get_user(user_id)
        if not u:
            return "", "", "file"
        return (
            u.get("pending_file") or "",
            u.get("pending_title") or "",
            u.get("pending_source") or "file",
        )

    def list_users(self, offset: int = 0, limit: int = 10, filter_type: str = "all") -> tuple:
        where = ""
        if filter_type == "banned":
            where = "WHERE is_banned=1"
        elif filter_type == "vip":
            where = "WHERE role='vip'"
        elif filter_type == "admin":
            where = "WHERE role='admin'"
        with self._lock:
            total = self._conn.execute(f"SELECT COUNT(*) AS c FROM users {where}").fetchone()["c"]
            rows = self._conn.execute(
                f"SELECT * FROM users {where} ORDER BY last_seen DESC LIMIT ? OFFSET ?",
                (limit, offset),
            ).fetchall()
            return [dict(r) for r in rows], total

    def search_users(self, query: str, limit: int = 10) -> list:
        q = query.strip().lstrip("@")
        with self._lock:
            if q.isdigit():
                rows = self._conn.execute(
                    "SELECT * FROM users WHERE user_id=? OR username LIKE ? LIMIT ?",
                    (int(q), f"%{q}%", limit),
                ).fetchall()
            else:
                rows = self._conn.execute(
                    "SELECT * FROM users WHERE username LIKE ? OR first_name LIKE ? OR last_name LIKE ? ORDER BY last_seen DESC LIMIT ?",
                    (f"%{q}%", f"%{q}%", f"%{q}%", limit),
                ).fetchall()
            return [dict(r) for r in rows]

    def get_active_user_ids(self) -> list:
        with self._lock:
            rows = self._conn.execute("SELECT user_id FROM users WHERE is_banned=0").fetchall()
            return [r["user_id"] for r in rows]

    def count_user_jobs_today(self, user_id: int) -> int:
        day_start = time.time() - 86400
        with self._lock:
            row = self._conn.execute(
                "SELECT COUNT(*) AS c FROM jobs WHERE user_id=? AND created_at>=? AND status='success'",
                (user_id, day_start),
            ).fetchone()
            return row["c"]

    # ── Jobs & Experiments ──

    def log_job(self, job_id: str, user_id: int, mode: str, title: str = "", source_type: str = "file",
                duration_sec: float = 0.0, rakahs_detected: int = 0, engine_used: str = "",
                surahs: list = None, processing_ms: int = 0, status: str = "success",
                error_msg: str = "", features_snapshot: dict = None):
        now = time.time()
        with self._lock:
            self._conn.execute(
                """
                INSERT OR REPLACE INTO jobs
                (job_id, user_id, mode, title, source_type, duration_sec, rakahs_detected,
                 engine_used, surahs_json, processing_ms, status, error_msg, features_json, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    job_id,
                    user_id,
                    mode,
                    title or "",
                    source_type,
                    float(duration_sec or 0.0),
                    int(rakahs_detected or 0),
                    engine_used,
                    json.dumps(surahs or [], ensure_ascii=False),
                    int(processing_ms or 0),
                    status,
                    (error_msg or "")[:500],
                    json.dumps(features_snapshot or {}, ensure_ascii=False),
                    now,
                ),
            )
            if status == "success":
                self._conn.execute(
                    "UPDATE users SET jobs_count = jobs_count + 1, total_audio_sec = total_audio_sec + ?, last_seen=? WHERE user_id=?",
                    (float(duration_sec or 0.0), now, user_id),
                )
            self._conn.commit()

    def get_job(self, job_id: str) -> Optional[dict]:
        with self._lock:
            row = self._conn.execute("SELECT * FROM jobs WHERE job_id=?", (job_id,)).fetchone()
            if not row:
                return None
            d = dict(row)
            try:
                d["surahs"] = json.loads(d["surahs_json"])
            except Exception:
                d["surahs"] = []
            try:
                d["features"] = json.loads(d["features_json"])
            except Exception:
                d["features"] = {}
            return d

    def set_job_feedback(self, job_id: str, feedback: str):
        with self._lock:
            self._conn.execute("UPDATE jobs SET feedback=? WHERE job_id=?", (feedback, job_id))
            self._conn.commit()

    def list_recent_jobs(self, limit: int = 15, user_id: Optional[int] = None, only_errors: bool = False, only_bad_feedback: bool = False) -> list:
        clauses = []
        params = []
        if user_id is not None:
            clauses.append("user_id=?")
            params.append(user_id)
        if only_errors:
            clauses.append("status!='success'")
        if only_bad_feedback:
            clauses.append("feedback!='' AND feedback!='good'")
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        params.append(limit)
        with self._lock:
            rows = self._conn.execute(
                f"SELECT * FROM jobs {where} ORDER BY created_at DESC LIMIT ?",
                tuple(params),
            ).fetchall()
            return [dict(r) for r in rows]

    # ── ML Experiences ──

    def add_ml_experiences(self, items: list):
        """items: list of (task, label, features_list, source, weight, job_id)"""
        if not items:
            return
        now = time.time()
        with self._lock:
            self._conn.executemany(
                """
                INSERT INTO ml_experiences (task, label, features_json, source, weight, job_id, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                [
                    (task, int(label), json.dumps(feats), source, float(weight), job_id or "", now)
                    for task, label, feats, source, weight, job_id in items
                ],
            )
            self._conn.commit()

    def get_ml_experiences(self, task: Optional[str] = None, limit: int = 5000) -> list:
        with self._lock:
            if task:
                rows = self._conn.execute(
                    "SELECT * FROM ml_experiences WHERE task=? ORDER BY id DESC LIMIT ?",
                    (task, limit),
                ).fetchall()
            else:
                rows = self._conn.execute(
                    "SELECT * FROM ml_experiences ORDER BY id DESC LIMIT ?",
                    (limit,),
                ).fetchall()
            out = []
            for r in rows:
                d = dict(r)
                try:
                    d["features"] = json.loads(d["features_json"])
                    out.append(d)
                except Exception:
                    pass
            return out

    def get_ml_stats(self) -> dict:
        with self._lock:
            by_task = {}
            for r in self._conn.execute(
                "SELECT task, source, COUNT(*) AS c FROM ml_experiences GROUP BY task, source"
            ).fetchall():
                by_task.setdefault(r["task"], {})[r["source"]] = r["c"]
            fb_counts = {}
            for r in self._conn.execute(
                "SELECT feedback, COUNT(*) AS c FROM jobs WHERE feedback!='' GROUP BY feedback"
            ).fetchall():
                fb_counts[r["feedback"]] = r["c"]
            return {"by_task": by_task, "feedback_counts": fb_counts}

    # ── Dashboard Stats ──

    def get_dashboard_stats(self) -> dict:
        now = time.time()
        day_ago = now - 86400
        week_ago = now - 7 * 86400
        with self._lock:
            u_total = self._conn.execute("SELECT COUNT(*) AS c FROM users").fetchone()["c"]
            u_24h = self._conn.execute("SELECT COUNT(*) AS c FROM users WHERE last_seen>=?", (day_ago,)).fetchone()["c"]
            u_7d = self._conn.execute("SELECT COUNT(*) AS c FROM users WHERE last_seen>=?", (week_ago,)).fetchone()["c"]
            u_banned = self._conn.execute("SELECT COUNT(*) AS c FROM users WHERE is_banned=1").fetchone()["c"]
            u_vip = self._conn.execute("SELECT COUNT(*) AS c FROM users WHERE role='vip'").fetchone()["c"]

            j_total = self._conn.execute("SELECT COUNT(*) AS c FROM jobs").fetchone()["c"]
            j_ok = self._conn.execute("SELECT COUNT(*) AS c FROM jobs WHERE status='success'").fetchone()["c"]
            j_err = self._conn.execute("SELECT COUNT(*) AS c FROM jobs WHERE status!='success'").fetchone()["c"]
            aud_sec = self._conn.execute("SELECT COALESCE(SUM(duration_sec), 0) AS s FROM jobs WHERE status='success'").fetchone()["s"]

            modes = {}
            for r in self._conn.execute("SELECT mode, COUNT(*) AS c FROM jobs GROUP BY mode").fetchall():
                modes[r["mode"]] = r["c"]

            return {
                "users_total": u_total,
                "users_24h": u_24h,
                "users_7d": u_7d,
                "users_banned": u_banned,
                "users_vip": u_vip,
                "jobs_total": j_total,
                "jobs_success": j_ok,
                "jobs_error": j_err,
                "total_audio_min": round(float(aud_sec) / 60.0, 1),
                "modes": modes,
            }


db = BotDatabase()
