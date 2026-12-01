from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import re
from typing import Any, Optional

from fastapi import APIRouter, HTTPException, Query, Request, status
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates

from app.config import (
    BASE_DIR,
    DEFAULT_KLPD_ID,
    TARGET_FISCAL_YEAR,
    VERIFIED_REGIONS,
    get_region_info,
)
from app.database import get_db_connection, get_system_metadata
from app.services.scheduler_service import get_system_status

router = APIRouter(tags=["Pages"])

templates_dir = BASE_DIR / "templates"
templates = Jinja2Templates(directory=str(templates_dir))

WIB_TZ = timezone(timedelta(hours=7))

LABEL_MAPPING = {
    # Status Penilaian Anomali
    "review_required": "Perlu Tinjauan",
    "insufficient_data": "Data Belum Tersedia",
    "consistent": "Sesuai Data",
    "inconclusive": "Belum Dapat Disimpulkan",
    "pending_human_verification": "Menunggu Tinjauan Manusia",
    "confirmed_data_discrepancy": "Discrepancy Terkonfirmasi",
    "corrected_discrepancy": "Discrepancy Telah Dikoreksi",
    # Tingkat Prioritas Komputasi
    "high_priority": "Prioritas Komputasi Tinggi",
    "passive_monitoring": "Pemantauan Rutin",
    # Presisi Lokasi Spasial
    "geocoded_area": "Titik Wilayah Otomatis (OSM)",
    "verified_gps": "GPS Terverifikasi Lapangan",
    "unknown": "Lokasi Belum Terpetakan",
    # Status Metadata Bukti Foto
    "terverifikasi_spasial_dan_exif": "GPS & Metadata Foto Lengkap",
    "terverifikasi_spasial": "Lokasi GPS Cocok (Tanpa EXIF)",
    "lokasi_jauh_perlu_tinjauan": "Lokasi GPS Jauh dari Proyek",
    "metadata_tidak_lengkap": "Tanpa GPS & Metadata EXIF",
    # Jenis Peristiwa Audit Log
    "SYNC_NEW_PROJECT": "Proyek Baru Masuk",
    "ASSESSMENT_CALCULATED": "Skor Anomali Diperbarui",
    "EVIDENCE_SUBMITTED": "Bukti Foto Warga Masuk",
    "AI_VISION_ANALYZED": "Analisis AI Vision Selesai",
    "CITIZEN_CORRECTION_SUBMITTED": "Koreksi Data Warga",
    "SYNC_VERSION_CHANGE": "Perubahan Versi Anggaran",
    "VERSION_CHANGE": "Perubahan Versi Anggaran",
    "SCHEDULE_TRIGGER": "Pemicu Jadwal Otomatis",
    "SYNC_ERROR": "Kendala Sinkronisasi",
    "SYNC_WARN": "Peringatan Sinkronisasi",
    "SYNC_COMPLETED": "Sinkronisasi SiRUP Selesai",
    "SCHEDULED_DATA_SYNC": "Sinkronisasi Data Terjadwal",
    "MANUAL_DATA_SYNC": "Sinkronisasi Data Manual",
    "SCHEDULED_EVIDENCE_CHECK": "Pemeriksaan Bukti Terjadwal",
    "MANUAL_EVIDENCE_CHECK": "Pemeriksaan Bukti Visual",
    "SCHEDULED_DEEP_ANALYSIS": "Analisis Mendalam Terjadwal",
    "MANUAL_DEEP_ANALYSIS": "Analisis Mendalam 5 Indikator",
}


def filter_format_rupiah(value: Optional[int | float]) -> str:
    if value is None:
        return "Rp 0"
    try:
        val_int = int(round(value))
        formatted = f"{val_int:,}".replace(",", ".")
        return f"Rp {formatted}"
    except Exception:
        return f"Rp {value}"


def filter_format_rupiah_ringkas(value: Optional[int | float]) -> str:
    if value is None:
        return "Rp 0"
    try:
        val = float(value)
        if abs(val) >= 1_000_000_000:
            formatted_m = f"{val / 1_000_000_000:.2f}".rstrip("0").rstrip(".").replace(".", ",")
            return f"Rp {formatted_m} M"
        elif abs(val) >= 1_000_000:
            formatted_jt = f"{val / 1_000_000:.2f}".rstrip("0").rstrip(".").replace(".", ",")
            return f"Rp {formatted_jt} Jt"
        return filter_format_rupiah(value)
    except Exception:
        return str(value)


def filter_format_datetime(iso_str: Optional[str]) -> str:
    if not iso_str:
        return "Belum tersedia"
    try:
        clean_iso = iso_str.replace("Z", "+00:00")
        dt = datetime.fromisoformat(clean_iso)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        dt_wib = dt.astimezone(WIB_TZ)
        bulan = [
            "", "Januari", "Februari", "Maret", "April", "Mei", "Juni",
            "Juli", "Agustus", "September", "Oktober", "November", "Desember"
        ]
        return f"{dt_wib.day} {bulan[dt_wib.month]} {dt_wib.year}, {dt_wib.hour:02d}:{dt_wib.minute:02d} WIB"
    except Exception:
        return str(iso_str)


def filter_format_datetime_ringkas(iso_str: Optional[str]) -> str:
    if not iso_str:
        return "Belum tersedia"
    try:
        clean_iso = iso_str.replace("Z", "+00:00")
        dt = datetime.fromisoformat(clean_iso)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        dt_wib = dt.astimezone(WIB_TZ)
        bulan_singkat = [
            "", "Jan", "Feb", "Mar", "Apr", "Mei", "Jun",
            "Jul", "Agu", "Sep", "Okt", "Nov", "Des"
        ]
        return f"{dt_wib.day} {bulan_singkat[dt_wib.month]} {dt_wib.year}, {dt_wib.hour:02d}:{dt_wib.minute:02d} WIB"
    except Exception:
        return str(iso_str)


def filter_format_date(date_str: Optional[str]) -> str:
    if not date_str:
        return "Belum ditentukan"
    try:
        dt = datetime.strptime(date_str, "%Y-%m-%d")
        bulan = [
            "", "Januari", "Februari", "Maret", "April", "Mei", "Juni",
            "Juli", "Agustus", "September", "Oktober", "November", "Desember"
        ]
        return f"{dt.day} {bulan[dt.month]} {dt.year}"
    except Exception:
        return str(date_str)


def filter_format_label(key: Optional[str]) -> str:
    if not key:
        return "Belum ditentukan"
    return LABEL_MAPPING.get(key, str(key))


# Daftarkan filter Jinja2
templates.env.filters["format_rupiah"] = filter_format_rupiah
templates.env.filters["format_rupiah_ringkas"] = filter_format_rupiah_ringkas
templates.env.filters["format_datetime"] = filter_format_datetime
templates.env.filters["format_datetime_ringkas"] = filter_format_datetime_ringkas
templates.env.filters["format_date"] = filter_format_date
templates.env.filters["format_label"] = filter_format_label


def get_asset_version() -> str:
    try:
        js_path = BASE_DIR / "static" / "js" / "app.js"
        css_path = BASE_DIR / "static" / "css" / "app.css"
        js_mtime = int(js_path.stat().st_mtime) if js_path.exists() else 0
        css_mtime = int(css_path.stat().st_mtime) if css_path.exists() else 0
        return f"{max(js_mtime, css_mtime, 1)}"
    except Exception:
        return "1.0.0"


def get_common_context(request: Request, active_page: str = "", selected_klpd_id: Optional[str] = None) -> dict[str, Any]:
    return {
        "request": request,
        "active_page": active_page,
        "VERIFIED_REGIONS": VERIFIED_REGIONS,
        "DEFAULT_KLPD_ID": DEFAULT_KLPD_ID,
        "selected_klpd_id": selected_klpd_id or "",
        "TARGET_FISCAL_YEAR": TARGET_FISCAL_YEAR,
        "LABEL_MAPPING": LABEL_MAPPING,
        "asset_version": get_asset_version(),
    }


def resolve_last_synced_at(conn: Any, klpd_id: Optional[str] = None) -> Optional[str]:
    candidates: list[str] = []
    if klpd_id:
        row = conn.execute(
            "SELECT MAX(last_synced_at) as last_sync FROM projects WHERE klpd_id = ?",
            (klpd_id,),
        ).fetchone()
        if row and row["last_sync"]:
            candidates.append(str(row["last_sync"]))
        try:
            meta_reg = get_system_metadata(f"last_sync_at:{klpd_id}", conn=conn)
            if meta_reg:
                candidates.append(meta_reg)
        except Exception:
            pass
    else:
        row = conn.execute("SELECT MAX(last_synced_at) as last_sync FROM projects").fetchone()
        if row and row["last_sync"]:
            candidates.append(str(row["last_sync"]))
        try:
            meta_global = get_system_metadata("last_sync_at", conn=conn)
            if meta_global:
                candidates.append(meta_global)
        except Exception:
            pass
    return max(candidates) if candidates else None


@router.get("/", response_class=HTMLResponse)
def index_page(
    request: Request,
    klpd_id: Optional[str] = Query(None),
    q: Optional[str] = Query(None),
    category: Optional[str] = Query(None),
    opd: Optional[str] = Query(None),
):
    selected_klpd = klpd_id.strip() if klpd_id and klpd_id.strip() and klpd_id.strip().lower() != "semua" else None

    with get_db_connection() as conn:
        # Daftar wilayah dinamis dari proyek yang aktif tersedia di basis data SiRUP LKPP
        dynamic_regions = conn.execute(
            """
            SELECT klpd_id, region, COUNT(*) as project_count
            FROM projects
            WHERE klpd_id IS NOT NULL AND region IS NOT NULL
            GROUP BY klpd_id, region
            HAVING COUNT(*) > 0
            """
        ).fetchall()

        def get_core_region_name(region_name: str) -> str:
            # Mengabaikan awalan 'Kabupaten ' atau 'Kota ' untuk pengurutan alfabetis alami
            return re.sub(r"^(kabupaten|kota)\s+", "", region_name, flags=re.IGNORECASE).strip().lower()

        available_regions = [
            {
                "klpd_id": r["klpd_id"],
                "region": r["region"],
                "project_count": int(r["project_count"]),
            }
            for r in dynamic_regions
        ]
        available_regions.sort(key=lambda x: get_core_region_name(x["region"]))

        selected_region_info = None
        if selected_klpd:
            for reg in available_regions:
                if reg["klpd_id"] == selected_klpd:
                    selected_region_info = reg
                    break
            if not selected_region_info:
                selected_region_info = get_region_info(selected_klpd)

        # 1. Ringkasan statistik nyata dari database (difilter per wilayah bila dipilih)
        if selected_klpd:
            total_projects_row = conn.execute(
                "SELECT COUNT(*) as cnt, COALESCE(SUM(budget_ceiling), 0) as total_pagu FROM projects WHERE klpd_id = ?",
                (selected_klpd,),
            ).fetchone()
            mapped_row = conn.execute(
                "SELECT COUNT(*) as cnt FROM projects WHERE latitude IS NOT NULL AND klpd_id = ?",
                (selected_klpd,),
            ).fetchone()
            last_synced_at = resolve_last_synced_at(conn, klpd_id=selected_klpd)
            attention_row = conn.execute(
                """
                SELECT COUNT(*) as cnt FROM projects p
                JOIN (
                    SELECT project_id, total_score
                    FROM anomaly_assessments
                    WHERE id IN (SELECT MAX(id) FROM anomaly_assessments GROUP BY project_id)
                ) a ON p.id = a.project_id
                WHERE a.total_score >= 30 AND p.klpd_id = ?
                """,
                (selected_klpd,),
            ).fetchone()
        else:
            total_projects_row = conn.execute(
                "SELECT COUNT(*) as cnt, COALESCE(SUM(budget_ceiling), 0) as total_pagu FROM projects"
            ).fetchone()
            mapped_row = conn.execute(
                "SELECT COUNT(*) as cnt FROM projects WHERE latitude IS NOT NULL"
            ).fetchone()
            last_synced_at = resolve_last_synced_at(conn, klpd_id=None)
            attention_row = conn.execute(
                """
                SELECT COUNT(*) as cnt FROM projects p
                JOIN (
                    SELECT project_id, total_score
                    FROM anomaly_assessments
                    WHERE id IN (SELECT MAX(id) FROM anomaly_assessments GROUP BY project_id)
                ) a ON p.id = a.project_id
                WHERE a.total_score >= 30
                """
            ).fetchone()

        total_projects = int(total_projects_row["cnt"]) if total_projects_row else 0
        total_budget = int(total_projects_row["total_pagu"]) if total_projects_row else 0
        mapped_count = int(mapped_row["cnt"]) if mapped_row else 0
        unmapped_count = max(0, total_projects - mapped_count)
        attention_count = int(attention_row["cnt"]) if attention_row else 0

        # Daftar OPD unik untuk filter dropdown
        if selected_klpd:
            opd_rows = conn.execute(
                "SELECT DISTINCT opd_name FROM projects WHERE klpd_id = ? AND opd_name IS NOT NULL AND opd_name != '' ORDER BY opd_name ASC",
                (selected_klpd,),
            ).fetchall()
        else:
            opd_rows = conn.execute(
                "SELECT DISTINCT opd_name FROM projects WHERE opd_name IS NOT NULL AND opd_name != '' ORDER BY opd_name ASC"
            ).fetchall()
        opd_list = [r["opd_name"] for r in opd_rows]

        # 2. Data peta interaktif (proyek dengan koordinat terverifikasi)
        map_sql = """
        SELECT
            p.id, p.kode_rup, p.project_name, p.opd_name, p.region, p.klpd_id, p.location_detail,
            p.budget_ceiling, p.latitude, p.longitude, p.location_precision,
            COALESCE(a.total_score, 0) as total_score,
            COALESCE(a.score_category, 'Normal') as score_category,
            COALESCE(a.review_label, 'consistent') as review_label
        FROM projects p
        LEFT JOIN (
            SELECT project_id, total_score, score_category, review_label
            FROM anomaly_assessments
            WHERE id IN (SELECT MAX(id) FROM anomaly_assessments GROUP BY project_id)
        ) a ON p.id = a.project_id
        WHERE p.latitude IS NOT NULL AND p.longitude IS NOT NULL
        """
        map_params: list[Any] = []
        if selected_klpd:
            map_sql += " AND p.klpd_id = ?"
            map_params.append(selected_klpd)

        map_rows = conn.execute(map_sql, map_params).fetchall()
        map_points = [dict(r) for r in map_rows]

        # 3. News Feed Proyek terfilter
        query_parts = [
            """
            SELECT
                p.id, p.kode_rup, p.project_name, p.opd_name, p.region, p.klpd_id, p.province, p.location_detail,
                p.budget_year, p.work_category, p.procurement_method, p.funding_source,
                p.budget_ceiling, p.schedule_selection, p.schedule_start, p.schedule_end,
                p.reported_status, p.latitude, p.longitude, p.location_precision,
                p.source_name, p.source_url, p.priority_tier, p.last_synced_at,
                COALESCE(a.total_score, 0) as total_score,
                COALESCE(a.score_category, 'Normal') as score_category,
                COALESCE(a.review_label, 'consistent') as review_label,
                a.explanation_summary, a.indicators_breakdown_json,
                COALESCE(e.evidence_count, 0) as evidence_count
            FROM projects p
            LEFT JOIN (
                SELECT project_id, total_score, score_category, review_label,
                       explanation_summary, indicators_breakdown_json
                FROM anomaly_assessments
                WHERE id IN (SELECT MAX(id) FROM anomaly_assessments GROUP BY project_id)
            ) a ON p.id = a.project_id
            LEFT JOIN (
                SELECT project_id, COUNT(*) as evidence_count
                FROM evidences
                GROUP BY project_id
            ) e ON p.id = e.project_id
            WHERE 1=1
            """
        ]
        params: list[Any] = []

        if selected_klpd:
            query_parts.append("AND p.klpd_id = ?")
            params.append(selected_klpd)

        if q and q.strip():
            clean_q = f"%{q.strip()}%"
            query_parts.append(
                "AND (p.project_name LIKE ? OR p.location_detail LIKE ? OR p.opd_name LIKE ? OR p.kode_rup LIKE ?)"
            )
            params.extend([clean_q, clean_q, clean_q, clean_q])

        if category and category.strip():
            query_parts.append("AND a.score_category = ?")
            params.append(category.strip())

        if opd and opd.strip():
            query_parts.append("AND p.opd_name = ?")
            params.append(opd.strip())

        query_parts.append("ORDER BY COALESCE(a.total_score, 0) DESC, p.budget_ceiling DESC")
        project_rows = conn.execute(" ".join(query_parts), params).fetchall()

        projects = []
        for r in project_rows:
            item = dict(r)
            if item.get("indicators_breakdown_json"):
                try:
                    item["indicators"] = json.loads(item["indicators_breakdown_json"])
                except Exception:
                    item["indicators"] = []
            else:
                item["indicators"] = []
            projects.append(item)

    context = get_common_context(request, active_page="beranda", selected_klpd_id=selected_klpd)
    context.update({
        "selected_klpd_id": selected_klpd or "",
        "selected_region_info": selected_region_info,
        "available_regions": available_regions,
        "stats": {
            "total_projects": total_projects,
            "total_budget": total_budget,
            "attention_projects": attention_count,
            "mapped_count": mapped_count,
            "unmapped_count": unmapped_count,
            "last_synced_at": last_synced_at,
        },
        "map_points_json": json.dumps(map_points, ensure_ascii=False),
        "projects": projects,
        "opd_list": opd_list,
        "filter_q": q or "",
        "filter_category": category or "",
        "filter_opd": opd or "",
    })

    return templates.TemplateResponse(request=request, name="index.html", context=context)


@router.get("/proyek/{kode_rup}", response_class=HTMLResponse)
def project_detail_page(request: Request, kode_rup: str):
    with get_db_connection() as conn:
        project_row = conn.execute(
            "SELECT * FROM projects WHERE kode_rup = ?",
            (kode_rup,),
        ).fetchone()

        if not project_row:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Proyek pengadaan dengan Kode RUP '{kode_rup}' tidak ditemukan.",
            )

        project_id = int(project_row["id"])

        assessment_row = conn.execute(
            """
            SELECT * FROM anomaly_assessments
            WHERE project_id = ?
            ORDER BY id DESC LIMIT 1
            """,
            (project_id,),
        ).fetchone()

        version_rows = conn.execute(
            """
            SELECT * FROM budget_versions
            WHERE project_id = ?
            ORDER BY version_number ASC
            """,
            (project_id,),
        ).fetchall()

        progress_rows = conn.execute(
            """
            SELECT * FROM progress_records
            WHERE project_id = ?
            ORDER BY report_date ASC
            """,
            (project_id,),
        ).fetchall()

        evidence_rows = conn.execute(
            """
            SELECT * FROM evidences
            WHERE project_id = ?
            ORDER BY created_at DESC
            """,
            (project_id,),
        ).fetchall()

        correction_rows = conn.execute(
            """
            SELECT * FROM data_corrections
            WHERE project_id = ?
            ORDER BY created_at DESC
            """,
            (project_id,),
        ).fetchall()

        audit_rows = conn.execute(
            """
            SELECT * FROM audit_logs
            WHERE project_id = ?
            ORDER BY id DESC
            """,
            (project_id,),
        ).fetchall()

    assessment_data = None
    if assessment_row:
        assessment_data = dict(assessment_row)
        try:
            assessment_data["indicators_breakdown"] = json.loads(assessment_data["indicators_breakdown_json"])
        except Exception:
            assessment_data["indicators_breakdown"] = []

    audit_logs = []
    for r in audit_rows:
        item = dict(r)
        if item.get("details_json"):
            try:
                item["details"] = json.loads(item["details_json"])
            except Exception:
                item["details"] = None
        else:
            item["details"] = None
        audit_logs.append(item)

    context = get_common_context(request, active_page="detail", selected_klpd_id=project_row["klpd_id"] if "klpd_id" in project_row.keys() else None)
    context.update({
        "project": dict(project_row),
        "assessment": assessment_data,
        "budget_versions": [dict(v) for v in version_rows],
        "progress_records": [dict(p) for p in progress_rows],
        "evidences": [dict(e) for e in evidence_rows],
        "data_corrections": [dict(c) for c in correction_rows],
        "audit_logs": audit_logs,
    })

    return templates.TemplateResponse(request=request, name="project_detail.html", context=context)


@router.get("/audit-log", response_class=HTMLResponse)
def audit_log_page(
    request: Request,
    event_type: Optional[str] = Query(None),
    limit: int = Query(100, ge=1, le=500),
):
    with get_db_connection() as conn:
        event_type_rows = conn.execute(
            "SELECT DISTINCT event_type FROM audit_logs ORDER BY event_type ASC"
        ).fetchall()
        event_types = [r["event_type"] for r in event_type_rows]

        query = """
        SELECT a.id, a.event_type, a.project_id, a.summary, a.details_json, a.created_at,
               p.kode_rup, p.project_name
        FROM audit_logs a
        LEFT JOIN projects p ON a.project_id = p.id
        WHERE 1=1
        """
        params: list[Any] = []

        if event_type and event_type.strip():
            query += " AND a.event_type = ?"
            params.append(event_type.strip())

        query += " ORDER BY a.id DESC LIMIT ?"
        params.append(limit)

        rows = conn.execute(query, params).fetchall()

    logs = []
    for r in rows:
        item = dict(r)
        if item.get("details_json"):
            try:
                item["details"] = json.loads(item["details_json"])
            except Exception:
                item["details"] = None
        else:
            item["details"] = None
        logs.append(item)

    system_status = get_system_status()

    context = get_common_context(request, active_page="audit")
    context.update({
        "logs": logs,
        "event_types": event_types,
        "selected_event_type": event_type or "",
        "total_records": len(logs),
        "system_status": system_status,
    })

    return templates.TemplateResponse(request=request, name="audit_log.html", context=context)


@router.get("/status", response_class=HTMLResponse)
def status_page(request: Request):
    with get_db_connection() as conn:
        total_projects = conn.execute("SELECT COUNT(*) FROM projects").fetchone()[0]
        total_regions = conn.execute("SELECT COUNT(DISTINCT klpd_id) FROM projects WHERE klpd_id IS NOT NULL").fetchone()[0]
        total_evidences = conn.execute("SELECT COUNT(*) FROM evidences").fetchone()[0]
        total_logs = conn.execute("SELECT COUNT(*) FROM audit_logs").fetchone()[0]
        last_sync = resolve_last_synced_at(conn, klpd_id=None)

    system_status = get_system_status()

    context = get_common_context(request, active_page="status")
    context.update({
        "system_status": system_status,
        "metrics": {
            "total_projects": total_projects,
            "total_regions": total_regions,
            "total_evidences": total_evidences,
            "total_logs": total_logs,
            "last_sync": last_sync,
        },
    })
    return templates.TemplateResponse(request=request, name="status.html", context=context)


@router.get("/tentang", response_class=HTMLResponse)
def tentang_page(request: Request):
    context = get_common_context(request, active_page="tentang")
    return templates.TemplateResponse(request=request, name="tentang.html", context=context)


