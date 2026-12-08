"""
Lightweight per-user authentication and personal lecture archive backed by SQLite
(with optional Upstash Redis snapshot sync for ephemeral cloud containers).
"""

import os
import re
import json
import time
import hmac
import hashlib
import base64
import secrets
import sqlite3
import threading
import urllib.request
from contextlib import contextmanager
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional
from werkzeug.security import generate_password_hash, check_password_hash


def get_or_create_secret_key(data_root: str) -> str:
    """Return a stable Flask secret key shared across all Gunicorn workers."""
    env_secret = (os.environ.get("FLASK_SECRET_KEY") or os.environ.get("SECRET_KEY") or "").strip()
    if env_secret:
        return env_secret

    os.makedirs(data_root, exist_ok=True)
    key_path = os.path.join(data_root, ".flask_secret")
    if os.path.exists(key_path):
        try:
            with open(key_path, "r", encoding="utf-8") as f:
                val = f.read().strip()
                if val:
                    return val
        except Exception:
            pass

    # Prefer deterministic key across restarts/workers when cloud env vars exist
    seed = (os.environ.get("RENDER_SERVICE_ID") or "") + "|" + (os.environ.get("GEMINI_API_KEY") or "")
    candidate = (
        hmac.new(b"sight-one-session-key", seed.encode("utf-8"), hashlib.sha256).hexdigest()
        if seed != "|"
        else secrets.token_hex(32)
    )

    try:
        # Atomic exclusive create so two booting workers never overwrite each other
        fd = os.open(key_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        try:
            os.write(fd, candidate.encode("utf-8"))
        finally:
            os.close(fd)
        return candidate
    except FileExistsError:
        try:
            with open(key_path, "r", encoding="utf-8") as f:
                val = f.read().strip()
                if val:
                    return val
        except Exception:
            pass
    except Exception:
        pass
    return candidate


def _upstash_config():
    url = (os.environ.get("UPSTASH_REDIS_REST_URL") or "").strip().rstrip("/")
    token = (os.environ.get("UPSTASH_REDIS_REST_TOKEN") or "").strip()
    return (url, token) if (url and token) else None


class UserStore:
    """Thread-safe SQLite store for user accounts and per-user captured lectures."""

    def __init__(self, db_path: str):
        self.db_path = db_path
        os.makedirs(os.path.dirname(os.path.abspath(db_path)), exist_ok=True)
        self._lock = threading.RLock()
        self._init_db()
        self._maybe_restore_from_upstash()

    @contextmanager
    def _connect(self):
        conn = sqlite3.connect(self.db_path, check_same_thread=False, timeout=15.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA busy_timeout=15000;")
        conn.execute("PRAGMA foreign_keys=ON;")
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def _init_db(self):
        with self._lock:
            with self._connect() as conn:
                conn.execute("PRAGMA journal_mode=WAL;")
                conn.executescript(
                    """
                    CREATE TABLE IF NOT EXISTS users (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        username TEXT NOT NULL UNIQUE,
                        email TEXT UNIQUE,
                        full_name TEXT NOT NULL,
                        role TEXT NOT NULL DEFAULT 'Student',
                        password_hash TEXT NOT NULL,
                        created_at REAL NOT NULL
                    );

                    CREATE TABLE IF NOT EXISTS user_lectures (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        user_id INTEGER NOT NULL,
                        lesson_title TEXT NOT NULL,
                        subject_area TEXT NOT NULL DEFAULT 'General',
                        two_sentence_summary TEXT NOT NULL DEFAULT '',
                        lesson_json TEXT NOT NULL,
                        practice_json TEXT,
                        media_json TEXT,
                        source_type TEXT NOT NULL DEFAULT 'live',
                        duration_sec INTEGER NOT NULL DEFAULT 0,
                        snap_count INTEGER NOT NULL DEFAULT 0,
                        created_at REAL NOT NULL,
                        FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
                    );

                    CREATE INDEX IF NOT EXISTS idx_lectures_user_created
                        ON user_lectures(user_id, created_at DESC);
                    """
                )
                cols = {r[1] for r in conn.execute("PRAGMA table_info(user_lectures)").fetchall()}
                if "media_json" not in cols:
                    conn.execute("ALTER TABLE user_lectures ADD COLUMN media_json TEXT")

    def _maybe_restore_from_upstash(self):
        """Restore SQLite database snapshot from Upstash Redis on empty boot if configured."""
        cfg = _upstash_config()
        if not cfg:
            return
        with self._lock:
            with self._connect() as conn:
                count = conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]
                if count > 0:
                    return
        url, token = cfg
        try:
            req = urllib.request.Request(
                f"{url}/get/sight_one:users_db_b64",
                headers={"Authorization": f"Bearer {token}"},
                method="GET",
            )
            with urllib.request.urlopen(req, timeout=3) as resp:
                raw = json.loads(resp.read().decode("utf-8"))
            b64_val = raw.get("result")
            if isinstance(b64_val, str) and b64_val.strip():
                db_bytes = base64.b64decode(b64_val.encode("ascii"))
                with self._lock:
                    tmp = f"{self.db_path}.restore.tmp"
                    with open(tmp, "wb") as f:
                        f.write(db_bytes)
                    os.replace(tmp, self.db_path)
        except Exception as e:
            print(f"[UserStore Upstash Restore Warning] {e}")

    def _sync_to_upstash_async(self):
        """Best-effort snapshot backup to Upstash Redis when configured."""
        cfg = _upstash_config()
        if not cfg:
            return
        url, token = cfg

        def _worker():
            try:
                with self._lock:
                    with self._connect() as conn:
                        conn.execute("PRAGMA wal_checkpoint(TRUNCATE);")
                    with open(self.db_path, "rb") as f:
                        b64_data = base64.b64encode(f.read()).decode("ascii")
                req = urllib.request.Request(
                    f"{url}/set/sight_one:users_db_b64",
                    data=b64_data.encode("ascii"),
                    headers={"Authorization": f"Bearer {token}", "Content-Type": "text/plain"},
                    method="POST",
                )
                with urllib.request.urlopen(req, timeout=4):
                    pass
            except Exception as e:
                print(f"[UserStore Upstash Backup Warning] {e}")

        threading.Thread(target=_worker, daemon=True).start()

    @staticmethod
    def _safe_user(row: Optional[sqlite3.Row]) -> Optional[Dict[str, Any]]:
        if not row:
            return None
        name = (row["full_name"] or row["username"] or "User").strip()
        parts = [p[0].upper() for p in name.split() if p][:2]
        initials = "".join(parts) or name[:2].upper()
        return {
            "id": row["id"],
            "username": row["username"],
            "email": row["email"] or "",
            "full_name": name,
            "role": row["role"] or "Student",
            "initials": initials,
            "created_at": row["created_at"],
        }

    def create_user(
        self,
        username: str,
        password: str,
        full_name: str = "",
        email: str = "",
        role: str = "Student",
    ) -> Dict[str, Any]:
        raw_user = (username or "").strip().lower()
        if not re.fullmatch(r"[a-z0-9_.-]{3,32}", raw_user):
            raise ValueError("Username must be 3-32 characters (letters, numbers, dot, underscore, or hyphen — no spaces).")
        clean_user = raw_user
        clean_email = (email or "").strip().lower() or None
        clean_name = (full_name or clean_user).strip()
        clean_role = role.strip() if role and role.strip() in ("Student", "Teacher") else "Student"

        if not password or len(password) < 4:
            raise ValueError("Password must be at least 4 characters.")

        pw_hash = generate_password_hash(password)
        now = time.time()

        with self._lock:
            try:
                with self._connect() as conn:
                    cur = conn.execute(
                        """
                        INSERT INTO users (username, email, full_name, role, password_hash, created_at)
                        VALUES (?, ?, ?, ?, ?, ?)
                        """,
                        (clean_user, clean_email, clean_name, clean_role, pw_hash, now),
                    )
                    user_id = cur.lastrowid
                    row = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
            except sqlite3.IntegrityError as e:
                msg = str(e).lower()
                if "email" in msg:
                    raise ValueError("An account with that email already exists.")
                raise ValueError("That username is already taken. Please choose another.")

        self._sync_to_upstash_async()
        return self._safe_user(row)

    def authenticate(self, identifier: str, password: str) -> Optional[Dict[str, Any]]:
        ident = (identifier or "").strip().lower()
        if not ident or not password:
            return None
        with self._lock:
            with self._connect() as conn:
                row = conn.execute(
                    "SELECT * FROM users WHERE LOWER(username) = ? OR LOWER(email) = ?",
                    (ident, ident),
                ).fetchone()
        if not row or not check_password_hash(row["password_hash"], password):
            return None
        return self._safe_user(row)

    def get_user_by_id(self, user_id: Optional[int]) -> Optional[Dict[str, Any]]:
        if not user_id:
            return None
        with self._lock:
            with self._connect() as conn:
                row = conn.execute("SELECT * FROM users WHERE id = ?", (int(user_id),)).fetchone()
        return self._safe_user(row)

    def save_lecture(
        self,
        user_id: int,
        lesson_data: Dict[str, Any],
        practice_data: Optional[Dict[str, Any]] = None,
        media_meta: Optional[Dict[str, Any]] = None,
        source_type: str = "live",
        duration_sec: int = 0,
        snap_count: int = 0,
    ) -> Dict[str, Any]:
        title = (lesson_data.get("lesson_title") or "Classroom Lecture").strip()
        subject = (lesson_data.get("subject_area") or "General").strip()
        summary = (lesson_data.get("two_sentence_summary") or "").strip()
        now = time.time()
        lesson_str = json.dumps(lesson_data, ensure_ascii=False)
        practice_str = json.dumps(practice_data, ensure_ascii=False) if practice_data else None
        media_str = json.dumps(media_meta, ensure_ascii=False) if media_meta else None

        with self._lock:
            with self._connect() as conn:
                cur = conn.execute(
                    """
                    INSERT INTO user_lectures (
                        user_id, lesson_title, subject_area, two_sentence_summary,
                        lesson_json, practice_json, media_json, source_type, duration_sec, snap_count, created_at
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        int(user_id),
                        title,
                        subject,
                        summary,
                        lesson_str,
                        practice_str,
                        media_str,
                        source_type,
                        int(duration_sec or 0),
                        int(snap_count or 0),
                        now,
                    ),
                )
                row = conn.execute(
                    "SELECT * FROM user_lectures WHERE id = ?", (cur.lastrowid,)
                ).fetchone()

        self._sync_to_upstash_async()
        return self._lecture_summary(row)

    @staticmethod
    def _parse_media(row: sqlite3.Row) -> Dict[str, Any]:
        raw = row["media_json"] if "media_json" in row.keys() else None
        if not raw:
            return {"original_audio": None, "original_audio_mime": "", "images": []}
        try:
            parsed = json.loads(raw)
            orig = parsed.get("original_audio") or parsed.get("original_audio_file")
            imgs = list(parsed.get("images") or parsed.get("captured_images") or [])
            return {
                "original_audio": orig,
                "original_audio_mime": parsed.get("original_audio_mime") or "",
                "images": imgs,
            }
        except Exception:
            return {"original_audio": None, "original_audio_mime": "", "images": []}

    @staticmethod
    def _lecture_summary(row: sqlite3.Row) -> Dict[str, Any]:
        created_ts = float(row["created_at"])
        dt = datetime.fromtimestamp(created_ts)
        media = UserStore._parse_media(row)
        return {
            "id": row["id"],
            "user_id": row["user_id"],
            "lesson_title": row["lesson_title"],
            "subject_area": row["subject_area"],
            "two_sentence_summary": row["two_sentence_summary"],
            "source_type": row["source_type"],
            "duration_sec": row["duration_sec"],
            "snap_count": max(int(row["snap_count"] or 0), len(media["images"])),
            "has_practice": bool(row["practice_json"]),
            "has_original_audio": bool(media.get("original_audio")),
            "captured_images": media.get("images", []),
            "created_at": created_ts,
            "created_display": dt.strftime("%b %d, %I:%M %p"),
        }

    def list_lectures(self, user_id: int, search_query: str = "") -> List[Dict[str, Any]]:
        q = (search_query or "").strip().lower()
        with self._lock:
            with self._connect() as conn:
                if q:
                    like = f"%{q}%"
                    rows = conn.execute(
                        """
                        SELECT * FROM user_lectures
                        WHERE user_id = ?
                          AND (LOWER(lesson_title) LIKE ? OR LOWER(subject_area) LIKE ? OR LOWER(two_sentence_summary) LIKE ?)
                        ORDER BY created_at DESC
                        """,
                        (int(user_id), like, like, like),
                    ).fetchall()
                else:
                    rows = conn.execute(
                        "SELECT * FROM user_lectures WHERE user_id = ? ORDER BY created_at DESC",
                        (int(user_id),),
                    ).fetchall()
        return [self._lecture_summary(r) for r in rows]

    def get_lecture(self, user_id: int, lecture_id: int) -> Optional[Dict[str, Any]]:
        with self._lock:
            with self._connect() as conn:
                row = conn.execute(
                    "SELECT * FROM user_lectures WHERE id = ? AND user_id = ?",
                    (int(lecture_id), int(user_id)),
                ).fetchone()
        if not row:
            return None
        item = self._lecture_summary(row)
        item["lesson_data"] = json.loads(row["lesson_json"])
        item["practice_data"] = json.loads(row["practice_json"]) if row["practice_json"] else None
        item["media"] = self._parse_media(row)
        return item

    def update_lecture_media(self, user_id: int, lecture_id: int, media_meta: Dict[str, Any]) -> bool:
        media_str = json.dumps(media_meta, ensure_ascii=False)
        with self._lock:
            with self._connect() as conn:
                cur = conn.execute(
                    "UPDATE user_lectures SET media_json = ? WHERE id = ? AND user_id = ?",
                    (media_str, int(lecture_id), int(user_id)),
                )
                updated = cur.rowcount > 0
        if updated:
            self._sync_to_upstash_async()
        return updated

    def update_lecture_practice(self, user_id: int, lecture_id: int, practice_data: Dict[str, Any]) -> bool:
        practice_str = json.dumps(practice_data, ensure_ascii=False)
        with self._lock:
            with self._connect() as conn:
                cur = conn.execute(
                    "UPDATE user_lectures SET practice_json = ? WHERE id = ? AND user_id = ?",
                    (practice_str, int(lecture_id), int(user_id)),
                )
                updated = cur.rowcount > 0
        if updated:
            self._sync_to_upstash_async()
        return updated

    def delete_lecture(self, user_id: int, lecture_id: int) -> bool:
        with self._lock:
            with self._connect() as conn:
                cur = conn.execute(
                    "DELETE FROM user_lectures WHERE id = ? AND user_id = ?",
                    (int(lecture_id), int(user_id)),
                )
                deleted = cur.rowcount > 0
        if deleted:
            self._sync_to_upstash_async()
        return deleted

    def get_user_stats(self, user_id: int) -> Dict[str, Any]:
        with self._lock:
            with self._connect() as conn:
                rows = conn.execute(
                    "SELECT created_at, practice_json, subject_area FROM user_lectures WHERE user_id = ?",
                    (int(user_id),),
                ).fetchall()

        total = len(rows)
        practice_count = sum(1 for r in rows if r["practice_json"])
        subjects = sorted({(r["subject_area"] or "General").strip() for r in rows})

        today = datetime.now().date()
        day_buckets = [(today - timedelta(days=offset)) for offset in range(4, -1, -1)]
        counts_by_day = {d: 0 for d in day_buckets}
        for r in rows:
            d = datetime.fromtimestamp(float(r["created_at"])).date()
            if d in counts_by_day:
                counts_by_day[d] += 1

        max_val = max(counts_by_day.values() or [1]) or 1
        bars = [
            {
                "label": d.strftime("%a"),
                "count": counts_by_day[d],
                "pct": max(14, int((counts_by_day[d] / max_val) * 100)) if counts_by_day[d] > 0 else 10,
            }
            for d in day_buckets
        ]

        return {
            "total_lectures": total,
            "total_practice_sets": practice_count,
            "subject_count": len(subjects),
            "weekly_bars": bars,
        }
