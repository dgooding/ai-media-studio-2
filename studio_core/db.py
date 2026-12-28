"""Local SQLite WAL index for instant FTS5 search, rolling ETA stats, deduplication, and queue recovery."""

from __future__ import annotations

import hashlib
import json
import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .config import STUDIO_HOME

SCHEMA_VERSION = 1
_DB_LOCK = threading.Lock()


def get_db_path() -> Path:
    return STUDIO_HOME / "studio_index.db"


def make_dedupe_key(model: str, prompt: str, seed: int | None, width: int = 0, height: int = 0) -> str:
    raw = f"{(model or '').strip()}|{(prompt or '').strip()}|{seed}|{int(width or 0)}x{int(height or 0)}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:24]


def _connect(db_path: Path | None = None) -> sqlite3.Connection:
    path = db_path or get_db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path), timeout=5.0, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA synchronous=NORMAL;")
    conn.execute("PRAGMA foreign_keys=ON;")
    _ensure_schema(conn, path)
    return conn


def _ensure_schema(conn: sqlite3.Connection, db_path: Path) -> None:
    cur = conn.execute("PRAGMA user_version;").fetchone()
    version = int(cur[0]) if cur else 0
    if version > SCHEMA_VERSION:
        raise RuntimeError(f"Database schema v{version} is newer than app v{SCHEMA_VERSION}; refusing downgrade.")
    if version < SCHEMA_VERSION:
        if version > 0 and db_path.is_file():
            bak = db_path.with_name(f"{db_path.name}.v{version}.bak")
            try:
                # Use SQLite's online backup API so committed rows still in -wal
                # are included and the snapshot is consistent.
                bak_conn = sqlite3.connect(str(bak))
                try:
                    conn.backup(bak_conn)
                finally:
                    bak_conn.close()
            except (OSError, sqlite3.Error):
                try:
                    bak.unlink(missing_ok=True)
                except OSError:
                    pass
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS assets (
                id TEXT PRIMARY KEY,
                media_type TEXT,
                model TEXT,
                prompt TEXT,
                seed INTEGER,
                width INTEGER,
                height INTEGER,
                file_size_bytes INTEGER,
                favorite INTEGER DEFAULT 0,
                rating INTEGER DEFAULT 0,
                output_path TEXT,
                created_at TEXT,
                dedupe_key TEXT
            );
            CREATE INDEX IF NOT EXISTS idx_assets_dedupe ON assets(dedupe_key);
            CREATE INDEX IF NOT EXISTS idx_assets_created ON assets(created_at DESC);

            CREATE VIRTUAL TABLE IF NOT EXISTS assets_fts USING fts5(
                id UNINDEXED,
                prompt,
                model,
                media_type
            );

            CREATE TABLE IF NOT EXISTS render_stats (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                model TEXT,
                media_type TEXT,
                duration_sec REAL,
                created_at TEXT
            );
            CREATE INDEX IF NOT EXISTS idx_render_stats_lookup ON render_stats(model, media_type, id DESC);

            CREATE TABLE IF NOT EXISTS pending_queue (
                job_id TEXT PRIMARY KEY,
                kind TEXT,
                label TEXT,
                payload_json TEXT,
                created_at TEXT
            );
            """
        )
        conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION};")
        conn.commit()


def _upsert_asset_on_conn(conn: sqlite3.Connection, item: dict[str, Any]) -> bool:
    """Upsert one asset row plus its FTS row on an already-open connection.

    Returns True when a row was written, False when the item has no usable id.
    Never commits: callers own the transaction boundary so bulk callers can
    commit once for the whole batch.
    """
    asset_id = str(item.get("id") or "").strip()
    if not asset_id:
        return False
    model = str(item.get("model") or "")
    prompt = str(item.get("prompt") or "")
    media_type = str(item.get("media_type") or "")
    seed = item.get("seed")
    width = int(item.get("width") or 0)
    height = int(item.get("height") or 0)
    size_bytes = int(item.get("file_size_bytes") or 0)
    fav = 1 if item.get("favorite") else 0
    rating = max(0, min(5, int(item.get("rating") or 0)))
    output_path = str(item.get("output_path") or "")
    created_at = str(item.get("created_at") or datetime.now(timezone.utc).isoformat())
    dedupe_key = make_dedupe_key(model, prompt, seed, width, height)

    conn.execute(
        """
        INSERT INTO assets (id, media_type, model, prompt, seed, width, height, file_size_bytes, favorite, rating, output_path, created_at, dedupe_key)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(id) DO UPDATE SET
            media_type=excluded.media_type,
            model=excluded.model,
            prompt=excluded.prompt,
            seed=excluded.seed,
            width=excluded.width,
            height=excluded.height,
            file_size_bytes=excluded.file_size_bytes,
            favorite=excluded.favorite,
            rating=excluded.rating,
            output_path=excluded.output_path,
            dedupe_key=excluded.dedupe_key
        """,
        (asset_id, media_type, model, prompt, seed, width, height, size_bytes, fav, rating, output_path, created_at, dedupe_key),
    )
    conn.execute("DELETE FROM assets_fts WHERE id = ?", (asset_id,))
    conn.execute(
        "INSERT INTO assets_fts (id, prompt, model, media_type) VALUES (?, ?, ?, ?)",
        (asset_id, prompt, model, media_type),
    )
    return True


def upsert_asset(item: dict[str, Any], *, db_path: Path | None = None) -> None:
    with _DB_LOCK:
        conn = _connect(db_path)
        try:
            _upsert_asset_on_conn(conn, item)
            conn.commit()
        finally:
            conn.close()


def delete_asset(asset_id: str, *, db_path: Path | None = None) -> None:
    if not asset_id:
        return
    with _DB_LOCK:
        conn = _connect(db_path)
        try:
            conn.execute("DELETE FROM assets WHERE id = ?", (asset_id,))
            conn.execute("DELETE FROM assets_fts WHERE id = ?", (asset_id,))
            conn.commit()
        finally:
            conn.close()


def sync_history_to_db(items: list[dict[str, Any]], *, db_path: Path | None = None) -> int:
    valid = [it for it in items if isinstance(it, dict) and it.get("id")]
    if not valid:
        return 0
    count = 0
    with _DB_LOCK:
        conn = _connect(db_path)
        try:
            for it in valid:
                if _upsert_asset_on_conn(conn, it):
                    count += 1
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()
    return count


def _fts_query_string(raw: str) -> str:
    tokens = [tok.replace('"', "").strip() for tok in (raw or "").split()]
    safe = [f'"{tok}"*' for tok in tokens if tok]
    return " AND ".join(safe)


def search_assets_fts(query: str, limit: int = 100, *, db_path: Path | None = None) -> list[str]:
    fts_q = _fts_query_string(query)
    if not fts_q:
        return []
    with _DB_LOCK:
        conn = _connect(db_path)
        try:
            rows = conn.execute(
                """
                SELECT a.id FROM assets_fts f
                JOIN assets a ON a.id = f.id
                WHERE assets_fts MATCH ?
                ORDER BY bm25(assets_fts), a.created_at DESC
                LIMIT ?
                """,
                (fts_q, max(1, min(500, int(limit)))),
            ).fetchall()
            return [str(r["id"]) for r in rows]
        except sqlite3.OperationalError:
            return []
        finally:
            conn.close()


def find_duplicate_asset(
    model: str,
    prompt: str,
    seed: int | None,
    width: int = 0,
    height: int = 0,
    *,
    db_path: Path | None = None,
) -> dict[str, Any] | None:
    if seed is None or isinstance(seed, bool):
        return None
    try:
        seed_int = int(seed)
    except (TypeError, ValueError):
        return None
    if seed_int < 0:
        return None
    key = make_dedupe_key(model, prompt, seed_int, width, height)
    with _DB_LOCK:
        conn = _connect(db_path)
        try:
            row = conn.execute(
                "SELECT id, output_path, model, prompt, seed, created_at FROM assets WHERE dedupe_key = ? ORDER BY created_at DESC LIMIT 1",
                (key,),
            ).fetchone()
            return dict(row) if row else None
        finally:
            conn.close()


def record_render_stat(model: str, media_type: str, duration_sec: float, *, db_path: Path | None = None) -> None:
    if duration_sec <= 0 or not model:
        return
    with _DB_LOCK:
        conn = _connect(db_path)
        try:
            conn.execute(
                "INSERT INTO render_stats (model, media_type, duration_sec, created_at) VALUES (?, ?, ?, ?)",
                (str(model), str(media_type), float(duration_sec), datetime.now(timezone.utc).isoformat()),
            )
            conn.commit()
        finally:
            conn.close()


def get_rolling_eta(model: str, media_type: str = "", window: int = 10, *, db_path: Path | None = None) -> dict[str, Any]:
    with _DB_LOCK:
        conn = _connect(db_path)
        try:
            if media_type:
                rows = conn.execute(
                    "SELECT duration_sec FROM render_stats WHERE model = ? AND media_type = ? ORDER BY id DESC LIMIT ?",
                    (str(model), str(media_type), max(1, min(50, int(window)))),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT duration_sec FROM render_stats WHERE model = ? ORDER BY id DESC LIMIT ?",
                    (str(model), max(1, min(50, int(window)))),
                ).fetchall()
            vals = [float(r["duration_sec"]) for r in rows]
            if not vals:
                return {"model": model, "samples": 0, "avg_sec": None}
            return {
                "model": model,
                "samples": len(vals),
                "avg_sec": round(sum(vals) / len(vals), 1),
            }
        finally:
            conn.close()


def save_pending_job(job_id: str, kind: str, label: str, payload: dict[str, Any] | None = None, *, db_path: Path | None = None) -> None:
    with _DB_LOCK:
        conn = _connect(db_path)
        try:
            conn.execute(
                "INSERT OR REPLACE INTO pending_queue (job_id, kind, label, payload_json, created_at) VALUES (?, ?, ?, ?, ?)",
                (job_id, kind, label, json.dumps(payload or {}), datetime.now(timezone.utc).isoformat()),
            )
            conn.commit()
        finally:
            conn.close()


def remove_pending_job(job_id: str, *, db_path: Path | None = None) -> None:
    with _DB_LOCK:
        conn = _connect(db_path)
        try:
            conn.execute("DELETE FROM pending_queue WHERE job_id = ?", (job_id,))
            conn.commit()
        finally:
            conn.close()


def list_pending_jobs(*, db_path: Path | None = None) -> list[dict[str, Any]]:
    with _DB_LOCK:
        conn = _connect(db_path)
        try:
            rows = conn.execute("SELECT job_id, kind, label, payload_json, created_at FROM pending_queue ORDER BY created_at ASC").fetchall()
            out: list[dict[str, Any]] = []
            for r in rows:
                try:
                    payload = json.loads(r["payload_json"] or "{}")
                except Exception:
                    payload = {}
                out.append({"job_id": r["job_id"], "kind": r["kind"], "label": r["label"], "payload": payload, "created_at": r["created_at"]})
            return out
        finally:
            conn.close()


def clear_pending_jobs(*, db_path: Path | None = None) -> int:
    with _DB_LOCK:
        conn = _connect(db_path)
        try:
            cur = conn.execute("DELETE FROM pending_queue")
            conn.commit()
            return int(cur.rowcount or 0)
        finally:
            conn.close()


def optimize_db(*, db_path: Path | None = None) -> bool:
    with _DB_LOCK:
        conn = _connect(db_path)
        try:
            conn.execute("PRAGMA optimize;")
            conn.execute("VACUUM;")
            conn.commit()
            return True
        except Exception:
            return False
        finally:
            conn.close()
