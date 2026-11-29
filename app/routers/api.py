import json
from typing import Any, Optional

from fastapi import APIRouter, Depends, File, Form, Header, HTTPException, Query, Request, UploadFile, status
from pydantic import BaseModel, Field

from app.config import CRON_SECRET_TOKEN, DEFAULT_CONFIDENCE, SIRUP_SYNC_LIMIT
from app.database import current_iso_time, get_db_connection, record_audit_log
from app.services.anomaly_engine import evaluate_all_projects
from app.services.evidence_service import process_evidence_submission
from app.services.rate_limiter import get_client_ip, limiter, sanitize_input_text
from app.services.scheduler_service import execute_cycle_by_name, get_system_status
from app.services.sirup_connector import sync_sirup_packages

router = APIRouter(prefix="/api", tags=["API"])


def verify_cron_access(x_cron_token: Optional[str] = Header(None, alias="X-Cron-Token")) -> None:
    if CRON_SECRET_TOKEN:
        if not x_cron_token or x_cron_token.strip() != CRON_SECRET_TOKEN.strip():
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Akses ditolak: Operasi server memerlukan X-Cron-Token yang valid.",
            )


class CorrectionCreate(BaseModel):
    correction_type: str = Field(..., min_length=2, max_length=50, description="Jenis koreksi data")
    description: str = Field(..., min_length=5, max_length=1000, description="Deskripsi detail koreksi")
    reference_note: Optional[str] = Field(None, max_length=500, description="Tautan atau referensi pendukung")


@router.post("/sync/sirup", dependencies=[Depends(verify_cron_access)])
def sync_sirup_endpoint(
    request: Request,
    klpd_id: str = Query("D106", description="Kode KLPD daerah di SiRUP LKPP"),
    limit: int = Query(15, ge=1, le=100, description="Batas paket jalan yang disinkronisasi"),
) -> dict[str, Any]:
    client_ip = get_client_ip(request)
    limiter.check(
        key=f"admin_sync:{client_ip}",
        max_requests=3,
        window_seconds=300,
        error_message="Batas permintaan sinkronisasi tercapai (maksimal 3 kali per 5 menit). Mohon tunggu beberapa saat.",
    )
    sync_result = sync_sirup_packages(limit=limit, klpd_id=klpd_id)
    assessments = evaluate_all_projects()

    return {
        "status": "success",
        "klpd_id": klpd_id,
        "synced_count": sync_result.get("synced_count", 0),
        "new_count": sync_result.get("new_count", 0),
        "version_changes_count": sync_result.get("version_changes_count", 0),
        "geocoded_count": sync_result.get("geocoded_count", 0),
        "evaluated_count": len(assessments),
        "message": f"Sinkronisasi data SiRUP wilayah {klpd_id} selesai ({sync_result.get('synced_count', 0)} paket diproses).",
    }


@router.get("/projects")
def list_projects_endpoint(
    q: Optional[str] = Query(None, description="Pencarian nama proyek, lokasi, OPD, atau kode RUP"),
    category: Optional[str] = Query(None, description="Kategori skor: Normal, Perlu Diperhatikan, Anomali, Prioritas Pemeriksaan"),
    opd: Optional[str] = Query(None, description="Filter nama OPD"),
    klpd_id: Optional[str] = Query(None, description="Filter kode KLPD wilayah"),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
) -> dict[str, Any]:
    query_parts = [
        """
        SELECT
            p.id, p.kode_rup, p.project_name, p.opd_name, p.region, p.klpd_id, p.province, p.location_detail,
            p.budget_year, p.work_category, p.procurement_method, p.funding_source,
            p.budget_ceiling, p.schedule_selection, p.schedule_start, p.schedule_end,
            p.reported_status, p.reported_progress, p.latitude, p.longitude,
            p.location_precision, p.source_name, p.source_url, p.priority_tier,
            p.last_synced_at, p.created_at, p.updated_at,
            a.total_score, a.score_category, a.review_label, a.explanation_summary
        FROM projects p
        LEFT JOIN (
            SELECT project_id, total_score, score_category, review_label, explanation_summary
            FROM anomaly_assessments
            WHERE id IN (SELECT MAX(id) FROM anomaly_assessments GROUP BY project_id)
        ) a ON p.id = a.project_id
        WHERE 1=1
        """
    ]
    params: list[Any] = []

    if klpd_id:
        query_parts.append("AND p.klpd_id = ?")
        params.append(klpd_id)

    if q:
        like_q = f"%{q.strip()}%"
        query_parts.append(
            "AND (p.project_name LIKE ? OR p.location_detail LIKE ? OR p.opd_name LIKE ? OR p.kode_rup LIKE ?)"
        )
        params.extend([like_q, like_q, like_q, like_q])

    if category:
        query_parts.append("AND a.score_category = ?")
        params.append(category)

    if opd:
        query_parts.append("AND p.opd_name LIKE ?")
        params.append(f"%{opd.strip()}%")

    count_sql = "SELECT COUNT(*) as total FROM (" + " ".join(query_parts) + ")"
    query_parts.append("ORDER BY COALESCE(a.total_score, 0) DESC, p.budget_ceiling DESC LIMIT ? OFFSET ?")
    params_for_data = list(params) + [limit, offset]

    with get_db_connection() as conn:
        total_row = conn.execute(count_sql, params).fetchone()
        total_count = int(total_row["total"]) if total_row else 0
        rows = conn.execute(" ".join(query_parts), params_for_data).fetchall()

    items = [dict(row) for row in rows]
    return {
        "total": total_count,
        "limit": limit,
        "offset": offset,
        "items": items,
    }


@router.get("/projects/{kode_rup}")
def get_project_detail_endpoint(kode_rup: str) -> dict[str, Any]:
    with get_db_connection() as conn:
        project_row = conn.execute(
            "SELECT * FROM projects WHERE kode_rup = ?",
            (kode_rup,),
        ).fetchone()

        if not project_row:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Proyek dengan Kode RUP '{kode_rup}' tidak ditemukan.",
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

        versions_rows = conn.execute(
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
            ORDER BY created_at DESC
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

    return {
        "project": dict(project_row),
        "assessment": assessment_data,
        "budget_versions": [dict(v) for v in versions_rows],
        "progress_records": [dict(p) for p in progress_rows],
        "evidences": [dict(e) for e in evidence_rows],
        "data_corrections": [dict(c) for c in correction_rows],
        "audit_logs": [dict(a) for a in audit_rows],
    }


@router.get("/audit-logs")
def list_audit_logs_endpoint(
    limit: int = Query(50, ge=1, le=200, description="Jumlah log terbaru"),
) -> dict[str, Any]:
    with get_db_connection() as conn:
        rows = conn.execute(
            """
            SELECT id, event_type, project_id, summary, details_json, created_at
            FROM audit_logs
            ORDER BY id DESC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()

    items = []
    for r in rows:
        item = dict(r)
        if item.get("details_json"):
            try:
                item["details"] = json.loads(item["details_json"])
            except Exception:
                item["details"] = None
        else:
            item["details"] = None
        items.append(item)

    return {
        "total": len(items),
        "items": items,
    }


@router.post("/projects/{kode_rup}/corrections", status_code=status.HTTP_201_CREATED)
def submit_data_correction_endpoint(
    kode_rup: str,
    payload: CorrectionCreate,
    request: Request,
) -> dict[str, Any]:
    client_ip = get_client_ip(request)
    limiter.check(
        key=f"correction:{client_ip}",
        max_requests=15,
        window_seconds=60,
        error_message="Batas pengiriman laporan koreksi tercapai (maksimal 15 laporan per menit). Mohon tunggu beberapa saat sebelum mencoba kembali.",
    )

    clean_type = sanitize_input_text(payload.correction_type, max_len=50) or payload.correction_type
    clean_desc = sanitize_input_text(payload.description, max_len=1000) or payload.description
    clean_ref = sanitize_input_text(payload.reference_note, max_len=500)

    with get_db_connection() as conn:
        project_row = conn.execute(
            "SELECT id, project_name FROM projects WHERE kode_rup = ?",
            (kode_rup,),
        ).fetchone()

        if not project_row:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Proyek dengan Kode RUP '{kode_rup}' tidak ditemukan.",
            )

        project_id = int(project_row["id"])
        now_iso = current_iso_time()

        cur = conn.execute(
            """
            INSERT INTO data_corrections (
                project_id, correction_type, description, reference_note, status, created_at
            ) VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                project_id,
                clean_type,
                clean_desc,
                clean_ref,
                "received",
                now_iso,
            ),
        )
        correction_id = int(cur.lastrowid)

    record_audit_log(
        event_type="CITIZEN_CORRECTION_SUBMITTED",
        project_id=project_id,
        summary=f"Laporan koreksi data warga untuk proyek {kode_rup} ({clean_type}): {clean_desc[:100]}",
        details={
            "correction_id": correction_id,
            "correction_type": clean_type,
            "description": clean_desc,
            "reference_note": clean_ref,
        },
    )

    return {
        "status": "success",
        "message": "Laporan koreksi data berhasil diterima dan dicatat dalam audit log.",
        "correction_id": correction_id,
        "kode_rup": kode_rup,
        "created_at": now_iso,
    }


@router.post("/projects/{kode_rup}/evidences", status_code=status.HTTP_201_CREATED)
async def submit_evidence_endpoint(
    kode_rup: str,
    request: Request,
    photo: UploadFile = File(..., description="Berkas foto lapangan"),
    reporter_note: Optional[str] = Form(None, description="Catatan warga"),
    conf_threshold: Optional[float] = Form(None, description="Diabaikan dari publik, dikunci konstan di server"),
    gps_latitude: Optional[float] = Form(None, description="Koordinat latitude perangkat warga"),
    gps_longitude: Optional[float] = Form(None, description="Koordinat longitude perangkat warga"),
) -> dict[str, Any]:
    client_ip = get_client_ip(request)
    limiter.check(
        key=f"evidence:{client_ip}",
        max_requests=10,
        window_seconds=60,
        error_message="Batas pengunggahan foto tercapai (maksimal 10 foto per menit). Mohon tunggu beberapa saat sebelum mencoba kembali.",
    )

    file_bytes = await photo.read()
    if not file_bytes:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="File foto yang diunggah kosong.",
        )

    clean_note = sanitize_input_text(reporter_note, max_len=500)

    # Kunci ambang batas YOLOv8 secara konstan di server (0.25)
    return process_evidence_submission(
        kode_rup=kode_rup,
        file_bytes=file_bytes,
        original_filename=photo.filename or "bukti_warga.jpg",
        reporter_note=clean_note,
        conf_threshold=0.25,
        browser_lat=gps_latitude,
        browser_lon=gps_longitude,
    )


@router.post("/cycles/{cycle_name}", dependencies=[Depends(verify_cron_access)])
def trigger_cycle_endpoint(cycle_name: str, request: Request) -> dict[str, Any]:
    client_ip = get_client_ip(request)
    limiter.check(
        key=f"admin_cycle:{client_ip}",
        max_requests=3,
        window_seconds=300,
        error_message="Batas permintaan pemicu siklus tercapai (maksimal 3 kali per 5 menit). Mohon tunggu beberapa saat.",
    )
    try:
        result = execute_cycle_by_name(cycle_name)
        return {
            "status": "success",
            "cycle_result": result,
        }
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        )
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        )


@router.get("/system/status")
def system_status_endpoint() -> dict[str, Any]:
    return get_system_status()
