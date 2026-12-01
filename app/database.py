from contextlib import contextmanager
from datetime import datetime, timezone
import json
from pathlib import Path
import sqlite3
from typing import Any, Generator, Optional

from app.config import DATABASE_PATH

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS projects (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    kode_rup TEXT UNIQUE NOT NULL,
    project_name TEXT NOT NULL,
    opd_name TEXT NOT NULL,
    region TEXT NOT NULL,
    klpd_id TEXT NOT NULL DEFAULT 'D106',
    province TEXT NOT NULL DEFAULT 'Jawa Barat',
    location_detail TEXT,
    budget_year INTEGER NOT NULL,
    work_category TEXT NOT NULL,
    procurement_method TEXT,
    funding_source TEXT,
    mak_code TEXT,
    specification_text TEXT,
    volume_text TEXT,
    budget_ceiling INTEGER NOT NULL,
    schedule_selection TEXT,
    schedule_start TEXT,
    schedule_end TEXT,
    reported_status TEXT,
    reported_progress REAL,
    latitude REAL,
    longitude REAL,
    location_precision TEXT NOT NULL DEFAULT 'unknown',
    source_name TEXT NOT NULL DEFAULT 'SIRUP LKPP',
    source_url TEXT NOT NULL,
    priority_tier TEXT NOT NULL DEFAULT 'passive_monitoring',
    last_synced_at TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS budget_versions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    version_number INTEGER NOT NULL,
    budget_ceiling INTEGER NOT NULL,
    schedule_start TEXT,
    schedule_end TEXT,
    reported_status TEXT,
    change_summary TEXT,
    recorded_at TEXT NOT NULL,
    source_url TEXT
);

CREATE TABLE IF NOT EXISTS progress_records (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    report_date TEXT NOT NULL,
    planned_progress REAL,
    actual_progress REAL,
    financial_progress REAL,
    source_reference TEXT,
    recorded_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS evidences (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    file_path_original TEXT NOT NULL,
    file_path_annotated TEXT,
    file_hash_sha256 TEXT NOT NULL,
    exif_capture_timestamp TEXT,
    server_received_timestamp TEXT NOT NULL,
    gps_latitude REAL,
    gps_longitude REAL,
    reporter_note TEXT,
    metadata_status TEXT NOT NULL,
    trust_weight REAL NOT NULL DEFAULT 0.0,
    ai_detections_json TEXT,
    visual_summary TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS anomaly_assessments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    total_score INTEGER NOT NULL,
    score_category TEXT NOT NULL,
    review_label TEXT NOT NULL,
    indicators_breakdown_json TEXT NOT NULL,
    explanation_summary TEXT NOT NULL,
    calculated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS audit_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    event_type TEXT NOT NULL,
    project_id INTEGER,
    summary TEXT NOT NULL,
    details_json TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS data_corrections (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    correction_type TEXT NOT NULL,
    description TEXT NOT NULL,
    reference_note TEXT,
    status TEXT NOT NULL DEFAULT 'received',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS geocode_cache (
    query_text TEXT PRIMARY KEY,
    latitude REAL,
    longitude REAL,
    display_name TEXT,
    cached_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS system_metadata (
    key TEXT PRIMARY KEY,
    value TEXT,
    updated_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_projects_kode_rup ON projects(kode_rup);
CREATE INDEX IF NOT EXISTS idx_projects_priority ON projects(priority_tier);
CREATE INDEX IF NOT EXISTS idx_projects_region ON projects(region);
CREATE INDEX IF NOT EXISTS idx_budget_versions_project ON budget_versions(project_id);
CREATE INDEX IF NOT EXISTS idx_anomaly_project ON anomaly_assessments(project_id);
CREATE INDEX IF NOT EXISTS idx_audit_logs_event ON audit_logs(event_type);
CREATE INDEX IF NOT EXISTS idx_audit_logs_created_at ON audit_logs(created_at);
"""


def current_iso_time() -> str:
    return datetime.now(timezone.utc).isoformat()


@contextmanager
def get_db_connection() -> Generator[sqlite3.Connection, None, None]:
    DATABASE_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(DATABASE_PATH), timeout=30.0, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    conn.execute("PRAGMA journal_mode = WAL;")
    conn.execute("PRAGMA synchronous = NORMAL;")
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db() -> None:
    DATABASE_PATH.parent.mkdir(parents=True, exist_ok=True)
    with get_db_connection() as conn:
        conn.executescript(SCHEMA_SQL)

        # Migrasi aman skema multi-wilayah: tambahkan klpd_id dan province jika belum ada
        cursor = conn.execute("PRAGMA table_info(projects)")
        existing_cols = [row["name"] for row in cursor.fetchall()]

        if "klpd_id" not in existing_cols:
            conn.execute("ALTER TABLE projects ADD COLUMN klpd_id TEXT DEFAULT 'D106'")
        if "province" not in existing_cols:
            conn.execute("ALTER TABLE projects ADD COLUMN province TEXT DEFAULT 'Jawa Barat'")

        # Backfill data proyek Kabupaten Kuningan yang sudah ada di database
        conn.execute(
            """
            UPDATE projects
            SET klpd_id = 'D106', province = 'Jawa Barat'
            WHERE (klpd_id IS NULL OR klpd_id = '' OR klpd_id = 'D106')
              AND region = 'Kabupaten Kuningan'
            """
        )

        # Pastikan kolom province terisi default bila masih kosong
        conn.execute("UPDATE projects SET province = 'Jawa Barat' WHERE province IS NULL OR province = ''")

        # Indeks untuk efisiensi kueri per wilayah
        conn.execute("CREATE INDEX IF NOT EXISTS idx_projects_klpd_id ON projects(klpd_id)")


def record_audit_log(
    event_type: str,
    summary: str,
    project_id: Optional[int] = None,
    details: Optional[dict[str, Any]] = None,
    conn: Optional[sqlite3.Connection] = None,
) -> int:
    details_json = json.dumps(details, ensure_ascii=False) if details else None
    created_at = current_iso_time()
    sql = """
    INSERT INTO audit_logs (event_type, project_id, summary, details_json, created_at)
    VALUES (?, ?, ?, ?, ?)
    """
    params = (event_type, project_id, summary, details_json, created_at)

    if conn is not None:
        cursor = conn.execute(sql, params)
        return int(cursor.lastrowid)

    with get_db_connection() as local_conn:
        cursor = local_conn.execute(sql, params)
        return int(cursor.lastrowid)


def set_system_metadata(
    key: str,
    value: Optional[str],
    conn: Optional[sqlite3.Connection] = None,
) -> None:
    updated_at = current_iso_time()
    sql = """
    INSERT INTO system_metadata (key, value, updated_at)
    VALUES (?, ?, ?)
    ON CONFLICT(key) DO UPDATE SET
        value = excluded.value,
        updated_at = excluded.updated_at
    """
    params = (key, value, updated_at)

    if conn is not None:
        conn.execute(sql, params)
        return

    with get_db_connection() as local_conn:
        local_conn.execute(sql, params)


def get_system_metadata(
    key: str,
    conn: Optional[sqlite3.Connection] = None,
) -> Optional[str]:
    sql = "SELECT value FROM system_metadata WHERE key = ?"
    if conn is not None:
        row = conn.execute(sql, (key,)).fetchone()
        return str(row["value"]) if row and row["value"] is not None else None

    with get_db_connection() as local_conn:
        row = local_conn.execute(sql, (key,)).fetchone()
        return str(row["value"]) if row and row["value"] is not None else None
