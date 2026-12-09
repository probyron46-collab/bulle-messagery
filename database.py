import hashlib
import hmac
import os
import secrets
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterator, List, Optional, Tuple

DB_PATH = Path(os.environ.get("BULLE_DB_PATH", str(Path(__file__).resolve().parent / "bulle.db")))
DATABASE_URL = os.environ.get("DATABASE_URL", "").strip()
USE_POSTGRES = DATABASE_URL.startswith(("postgres://", "postgresql://"))

if USE_POSTGRES:
    import psycopg
    from psycopg.rows import dict_row

    # Render / Heroku sometimes provide postgres:// instead of postgresql://
    if DATABASE_URL.startswith("postgres://"):
        DATABASE_URL = "postgresql://" + DATABASE_URL[len("postgres://"):]


class DuplicateUsernameError(Exception):
    """Raised when a username is already taken."""


AVATAR_COLORS = [
    "#6366F1",  # Indigo
    "#10B981",  # Emerald
    "#F59E0B",  # Amber
    "#EC4899",  # Pink
    "#3B82F6",  # Blue
    "#8B5CF6",  # Violet
    "#14B8A6",  # Teal
    "#EF4444",  # Coral
]


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _adapt_sql(sql: str) -> str:
    if USE_POSTGRES:
        return sql.replace("?", "%s")
    return sql


@contextmanager
def get_connection() -> Iterator[Any]:
    if USE_POSTGRES:
        conn = psycopg.connect(DATABASE_URL, row_factory=dict_row)
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()
    else:
        conn = sqlite3.connect(DB_PATH, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA foreign_keys=ON;")
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()


def _execute(conn: Any, sql: str, params: Tuple[Any, ...] = ()) -> Any:
    return conn.execute(_adapt_sql(sql), params)


def init_db() -> None:
    with get_connection() as conn:
        if USE_POSTGRES:
            statements = [
                """
                CREATE TABLE IF NOT EXISTS users (
                    id SERIAL PRIMARY KEY,
                    username TEXT NOT NULL UNIQUE,
                    display_name TEXT NOT NULL,
                    avatar_color TEXT NOT NULL DEFAULT '#6366F1',
                    bio TEXT NOT NULL DEFAULT '',
                    password_hash TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    last_seen TEXT NOT NULL
                )
                """,
                """
                CREATE UNIQUE INDEX IF NOT EXISTS idx_users_username_lower
                    ON users (LOWER(username))
                """,
                """
                CREATE TABLE IF NOT EXISTS sessions (
                    token TEXT PRIMARY KEY,
                    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                    created_at TEXT NOT NULL
                )
                """,
                """
                CREATE TABLE IF NOT EXISTS messages (
                    id SERIAL PRIMARY KEY,
                    sender_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                    recipient_id INTEGER REFERENCES users(id) ON DELETE CASCADE,
                    content TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    read_at TEXT
                )
                """,
                "CREATE INDEX IF NOT EXISTS idx_messages_dm ON messages(sender_id, recipient_id, id)",
                "CREATE INDEX IF NOT EXISTS idx_messages_recipient_unread ON messages(recipient_id, sender_id, read_at)",
                "CREATE INDEX IF NOT EXISTS idx_messages_general ON messages(recipient_id, id)",
            ]
            for stmt in statements:
                conn.execute(stmt)
        else:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS users (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    username TEXT NOT NULL UNIQUE COLLATE NOCASE,
                    display_name TEXT NOT NULL,
                    avatar_color TEXT NOT NULL DEFAULT '#6366F1',
                    bio TEXT NOT NULL DEFAULT '',
                    password_hash TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    last_seen TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS sessions (
                    token TEXT PRIMARY KEY,
                    user_id INTEGER NOT NULL,
                    created_at TEXT NOT NULL,
                    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS messages (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    sender_id INTEGER NOT NULL,
                    recipient_id INTEGER,
                    content TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    read_at TEXT,
                    FOREIGN KEY (sender_id) REFERENCES users(id) ON DELETE CASCADE,
                    FOREIGN KEY (recipient_id) REFERENCES users(id) ON DELETE CASCADE
                );

                CREATE INDEX IF NOT EXISTS idx_messages_dm
                    ON messages(sender_id, recipient_id, id);
                CREATE INDEX IF NOT EXISTS idx_messages_recipient_unread
                    ON messages(recipient_id, sender_id, read_at);
                CREATE INDEX IF NOT EXISTS idx_messages_general
                    ON messages(recipient_id, id);
                """
            )


def hash_password(password: str) -> str:
    salt = secrets.token_hex(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), 120_000)
    return f"{salt}${dk.hex()}"


def verify_password(password: str, stored_hash: str) -> bool:
    try:
        salt, expected_hex = stored_hash.split("$", 1)
    except ValueError:
        return False
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), 120_000)
    return hmac.compare_digest(dk.hex(), expected_hex)


def serialize_user(row: Any) -> Dict[str, Any]:
    return {
        "id": row["id"],
        "username": row["username"],
        "display_name": row["display_name"],
        "avatar_color": row["avatar_color"],
        "bio": row["bio"],
        "created_at": row["created_at"],
        "last_seen": row["last_seen"],
    }


def create_user(username: str, display_name: str, password: str) -> Dict[str, Any]:
    now = utc_now_iso()
    color = secrets.choice(AVATAR_COLORS)
    pw_hash = hash_password(password)
    try:
        with get_connection() as conn:
            if USE_POSTGRES:
                row = _execute(
                    conn,
                    """
                    INSERT INTO users (username, display_name, avatar_color, bio, password_hash, created_at, last_seen)
                    VALUES (?, ?, ?, '', ?, ?, ?)
                    RETURNING *
                    """,
                    (username, display_name, color, pw_hash, now, now),
                ).fetchone()
                return serialize_user(row)
            else:
                cur = _execute(
                    conn,
                    """
                    INSERT INTO users (username, display_name, avatar_color, bio, password_hash, created_at, last_seen)
                    VALUES (?, ?, ?, '', ?, ?, ?)
                    """,
                    (username, display_name, color, pw_hash, now, now),
                )
                row = _execute(conn, "SELECT * FROM users WHERE id = ?", (cur.lastrowid,)).fetchone()
                return serialize_user(row)
    except Exception as exc:
        if isinstance(exc, sqlite3.IntegrityError):
            raise DuplicateUsernameError() from exc
        if USE_POSTGRES and isinstance(exc, psycopg.errors.UniqueViolation):
            raise DuplicateUsernameError() from exc
        raise


def authenticate_user(username: str, password: str) -> Optional[Dict[str, Any]]:
    with get_connection() as conn:
        row = _execute(conn, "SELECT * FROM users WHERE LOWER(username) = LOWER(?)", (username,)).fetchone()
        if not row or not verify_password(password, row["password_hash"]):
            return None
        now = utc_now_iso()
        _execute(conn, "UPDATE users SET last_seen = ? WHERE id = ?", (now, row["id"]))
        row = _execute(conn, "SELECT * FROM users WHERE id = ?", (row["id"],)).fetchone()
        return serialize_user(row)


def create_session(user_id: int) -> str:
    token = secrets.token_urlsafe(32)
    with get_connection() as conn:
        _execute(
            conn,
            "INSERT INTO sessions (token, user_id, created_at) VALUES (?, ?, ?)",
            (token, user_id, utc_now_iso()),
        )
    return token


def delete_session(token: str) -> None:
    with get_connection() as conn:
        _execute(conn, "DELETE FROM sessions WHERE token = ?", (token,))


def get_user_by_token(token: str) -> Optional[Dict[str, Any]]:
    if not token:
        return None
    with get_connection() as conn:
        row = _execute(
            conn,
            """
            SELECT u.*
            FROM sessions s
            JOIN users u ON u.id = s.user_id
            WHERE s.token = ?
            """,
            (token,),
        ).fetchone()
        return serialize_user(row) if row else None


def get_user_by_id(user_id: int) -> Optional[Dict[str, Any]]:
    with get_connection() as conn:
        row = _execute(conn, "SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
        return serialize_user(row) if row else None


def update_user_profile(
    user_id: int,
    display_name: Optional[str] = None,
    bio: Optional[str] = None,
    avatar_color: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    with get_connection() as conn:
        row = _execute(conn, "SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
        if not row:
            return None
        new_name = display_name if display_name is not None else row["display_name"]
        new_bio = bio if bio is not None else row["bio"]
        new_color = avatar_color if avatar_color is not None else row["avatar_color"]
        _execute(
            conn,
            "UPDATE users SET display_name = ?, bio = ?, avatar_color = ? WHERE id = ?",
            (new_name, new_bio, new_color, user_id),
        )
        updated = _execute(conn, "SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
        return serialize_user(updated)


def touch_last_seen(user_id: int) -> str:
    now = utc_now_iso()
    with get_connection() as conn:
        _execute(conn, "UPDATE users SET last_seen = ? WHERE id = ?", (now, user_id))
    return now


def create_message(sender_id: int, recipient_id: Optional[int], content: str) -> Dict[str, Any]:
    now = utc_now_iso()
    with get_connection() as conn:
        if USE_POSTGRES:
            inserted = _execute(
                conn,
                """
                INSERT INTO messages (sender_id, recipient_id, content, created_at)
                VALUES (?, ?, ?, ?)
                RETURNING id
                """,
                (sender_id, recipient_id, content, now),
            ).fetchone()
            msg_id = inserted["id"]
        else:
            cur = _execute(
                conn,
                """
                INSERT INTO messages (sender_id, recipient_id, content, created_at)
                VALUES (?, ?, ?, ?)
                """,
                (sender_id, recipient_id, content, now),
            )
            msg_id = cur.lastrowid

        row = _execute(
            conn,
            """
            SELECT m.*, u.username AS sender_username, u.display_name AS sender_display_name,
                   u.avatar_color AS sender_avatar_color
            FROM messages m
            JOIN users u ON u.id = m.sender_id
            WHERE m.id = ?
            """,
            (msg_id,),
        ).fetchone()
        return _serialize_message(row)


def _serialize_message(row: Any) -> Dict[str, Any]:
    return {
        "id": row["id"],
        "sender_id": row["sender_id"],
        "recipient_id": row["recipient_id"],
        "content": row["content"],
        "created_at": row["created_at"],
        "read_at": row["read_at"],
        "sender": {
            "id": row["sender_id"],
            "username": row["sender_username"],
            "display_name": row["sender_display_name"],
            "avatar_color": row["sender_avatar_color"],
        },
    }


def get_general_messages(limit: int = 100) -> List[Dict[str, Any]]:
    with get_connection() as conn:
        rows = _execute(
            conn,
            """
            SELECT m.*, u.username AS sender_username, u.display_name AS sender_display_name,
                   u.avatar_color AS sender_avatar_color
            FROM messages m
            JOIN users u ON u.id = m.sender_id
            WHERE m.recipient_id IS NULL
            ORDER BY m.id DESC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()
        return [_serialize_message(r) for r in reversed(rows)]


def get_dm_messages(user_id: int, other_user_id: int, limit: int = 100) -> List[Dict[str, Any]]:
    with get_connection() as conn:
        rows = _execute(
            conn,
            """
            SELECT m.*, u.username AS sender_username, u.display_name AS sender_display_name,
                   u.avatar_color AS sender_avatar_color
            FROM messages m
            JOIN users u ON u.id = m.sender_id
            WHERE (m.sender_id = ? AND m.recipient_id = ?)
               OR (m.sender_id = ? AND m.recipient_id = ?)
            ORDER BY m.id DESC
            LIMIT ?
            """,
            (user_id, other_user_id, other_user_id, user_id, limit),
        ).fetchall()
        return [_serialize_message(r) for r in reversed(rows)]


def mark_dm_read(reader_id: int, sender_id: int) -> List[int]:
    now = utc_now_iso()
    with get_connection() as conn:
        rows = _execute(
            conn,
            """
            SELECT id FROM messages
            WHERE sender_id = ? AND recipient_id = ? AND read_at IS NULL
            """,
            (sender_id, reader_id),
        ).fetchall()
        ids = [r["id"] for r in rows]
        if ids:
            _execute(
                conn,
                """
                UPDATE messages
                SET read_at = ?
                WHERE sender_id = ? AND recipient_id = ? AND read_at IS NULL
                """,
                (now, sender_id, reader_id),
            )
        return ids


def list_directory_for_user(current_user_id: int) -> Dict[str, Any]:
    with get_connection() as conn:
        users = _execute(
            conn,
            "SELECT * FROM users WHERE id != ? ORDER BY LOWER(display_name) ASC",
            (current_user_id,),
        ).fetchall()

        user_items = []
        for u in users:
            other_id = u["id"]
            last_msg = _execute(
                conn,
                """
                SELECT id, sender_id, content, created_at, read_at
                FROM messages
                WHERE (sender_id = ? AND recipient_id = ?)
                   OR (sender_id = ? AND recipient_id = ?)
                ORDER BY id DESC
                LIMIT 1
                """,
                (current_user_id, other_id, other_id, current_user_id),
            ).fetchone()

            unread_count = _execute(
                conn,
                """
                SELECT COUNT(*) AS c
                FROM messages
                WHERE sender_id = ? AND recipient_id = ? AND read_at IS NULL
                """,
                (other_id, current_user_id),
            ).fetchone()["c"]

            item = serialize_user(u)
            item["unread_count"] = unread_count
            item["last_message"] = (
                {
                    "id": last_msg["id"],
                    "sender_id": last_msg["sender_id"],
                    "content": last_msg["content"],
                    "created_at": last_msg["created_at"],
                    "read_at": last_msg["read_at"],
                }
                if last_msg
                else None
            )
            user_items.append(item)

        last_general = _execute(
            conn,
            """
            SELECT m.id, m.sender_id, m.content, m.created_at, u.display_name AS sender_display_name
            FROM messages m
            JOIN users u ON u.id = m.sender_id
            WHERE m.recipient_id IS NULL
            ORDER BY m.id DESC
            LIMIT 1
            """,
        ).fetchone()

        total_users = _execute(conn, "SELECT COUNT(*) AS c FROM users").fetchone()["c"]

        return {
            "total_users": total_users,
            "general": {
                "last_message": (
                    {
                        "id": last_general["id"],
                        "sender_id": last_general["sender_id"],
                        "sender_display_name": last_general["sender_display_name"],
                        "content": last_general["content"],
                        "created_at": last_general["created_at"],
                    }
                    if last_general
                    else None
                )
            },
            "users": user_items,
        }
