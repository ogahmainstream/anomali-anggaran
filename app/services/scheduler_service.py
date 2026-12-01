from datetime import datetime
import json
from pathlib import Path
from typing import Any, Optional
from zoneinfo import ZoneInfo

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger

from app.config import DEFAULT_CONFIDENCE, SIRUP_SYNC_LIMIT, VERIFIED_REGIONS
from app.database import (
    current_iso_time,
    get_db_connection,
    get_system_metadata,
    record_audit_log,
    set_system_metadata,
)
from app.detector import analyze_image, get_model
from app.services.anomaly_engine import evaluate_all_projects, evaluate_project
from app.services.sirup_connector import sync_sirup_packages

JAKARTA_TZ = ZoneInfo("Asia/Jakarta")

_scheduler: Optional[AsyncIOScheduler] = None


def get_scheduler() -> AsyncIOScheduler:
    global _scheduler
    if _scheduler is None:
        _scheduler = AsyncIOScheduler(
            timezone=JAKARTA_TZ,
            job_defaults={
                "coalesce": True,
                "max_instances": 1,
                "misfire_grace_time": 3600,
            },
        )
    return _scheduler


def run_data_sync_cycle(is_scheduled: bool = False, per_region_limit: Optional[int] = None) -> dict[str, Any]:
    total_synced = 0
    total_new = 0
    total_geocoded = 0
    total_versions = 0
    reachable_regions = 0
    unreachable_regions = 0
    region_summaries: list[dict[str, Any]] = []

    for reg in VERIFIED_REGIONS:
        klpd = reg["klpd_id"]
        reg_limit = per_region_limit if per_region_limit is not None else int(reg.get("sync_limit", 15))
        try:
            res = sync_sirup_packages(
                limit=reg_limit,
                klpd_id=klpd,
                region=reg.get("region"),
                province=reg.get("province"),
            )
            is_reachable = bool(res.get("reachable", False))
            if is_reachable:
                reachable_regions += 1
            else:
                unreachable_regions += 1
            s_count = res.get("synced_count", 0)
            n_count = res.get("new_count", 0)
            g_count = res.get("geocoded_count", 0)
            v_count = res.get("version_changes_count", 0)
            total_synced += s_count
            total_new += n_count
            total_geocoded += g_count
            total_versions += v_count
            region_summaries.append({
                "klpd_id": klpd,
                "region": reg.get("region"),
                "reachable": is_reachable,
                "synced_count": s_count,
                "new_count": n_count,
                "geocoded_count": g_count,
                "status": res.get("status", "success"),
            })
        except Exception as err:
            unreachable_regions += 1
            region_summaries.append({
                "klpd_id": klpd,
                "region": reg.get("region"),
                "reachable": False,
                "synced_count": 0,
                "new_count": 0,
                "geocoded_count": 0,
                "status": "error",
                "error": str(err),
            })

    checked_iso = current_iso_time()
    sync_status = "ok"
    if reachable_regions == 0:
        sync_status = "unreachable"
    elif unreachable_regions > 0:
        sync_status = "partial"

    with get_db_connection() as conn:
        set_system_metadata("last_sync_status", sync_status, conn=conn)
        if reachable_regions > 0:
            set_system_metadata("last_sync_at", checked_iso, conn=conn)

    assessments = evaluate_all_projects() if reachable_regions > 0 else []

    event_type = "SCHEDULED_DATA_SYNC" if is_scheduled else "MANUAL_DATA_SYNC"
    mode_label = "terjadwal 07:00 WIB" if is_scheduled else "manual"
    if reachable_regions == 0:
        summary = (
            f"Siklus sinkronisasi data SiRUP ({mode_label}): sumber SiRUP tidak dapat dijangkau/diblokir; "
            f"seluruh data proyek eksisting tetap dipertahankan aman (fail-safe)."
        )
    else:
        summary = (
            f"Siklus sinkronisasi data SiRUP ({mode_label}): "
            f"{total_synced} paket dari {reachable_regions}/{len(VERIFIED_REGIONS)} wilayah dicek, {len(assessments)} penilaian diperbarui."
        )

    with get_db_connection() as conn:
        record_audit_log(
            event_type=event_type,
            summary=summary,
            project_id=None,
            details={
                "is_scheduled": is_scheduled,
                "regions_count": len(VERIFIED_REGIONS),
                "reachable_regions": reachable_regions,
                "unreachable_regions": unreachable_regions,
                "sync_status": sync_status,
                "total_synced": total_synced,
                "total_new": total_new,
                "total_geocoded": total_geocoded,
                "total_versions": total_versions,
                "evaluated_count": len(assessments),
                "checked_at": checked_iso,
                "regions": region_summaries,
            },
            conn=conn,
        )

    return {
        "cycle": "data_sync",
        "status": "success" if reachable_regions > 0 else "unreachable",
        "sync_status": sync_status,
        "event_type": event_type,
        "synced_count": total_synced,
        "reachable_regions": reachable_regions,
        "unreachable_regions": unreachable_regions,
        "evaluated_count": len(assessments),
        "checked_at": checked_iso,
        "message": summary,
        "regions": region_summaries,
    }


def run_evidence_check_cycle(is_scheduled: bool = False) -> dict[str, Any]:
    with get_db_connection() as conn:
        high_rows = conn.execute(
            "SELECT id, kode_rup, project_name FROM projects WHERE priority_tier = 'high_priority'"
        ).fetchall()

        evidence_rows = conn.execute(
            """
            SELECT e.id, e.project_id, e.file_path_original, e.file_path_annotated,
                   e.ai_detections_json, e.trust_weight, p.kode_rup
            FROM evidences e
            JOIN projects p ON e.project_id = p.id
            WHERE p.priority_tier = 'high_priority'
            ORDER BY e.id DESC
            """
        ).fetchall()

    checked_count = len(evidence_rows)
    reanalyzed_count = 0

    from app.config import BASE_DIR

    for ev in evidence_rows:
        if not ev["ai_detections_json"] or ev["ai_detections_json"] == "{}":
            orig_rel = ev["file_path_original"].lstrip("/")
            ann_rel = (ev["file_path_annotated"] or "").lstrip("/")
            orig_path = BASE_DIR / orig_rel
            ann_path = BASE_DIR / ann_rel if ann_rel else (BASE_DIR / orig_rel).with_name(f"{Path(orig_rel).stem}_ann.jpg")

            if orig_path.exists():
                try:
                    res = analyze_image(orig_path, ann_path, DEFAULT_CONFIDENCE)
                    reanalyzed_count += 1
                    with get_db_connection() as conn:
                        conn.execute(
                            """
                            UPDATE evidences SET
                                file_path_annotated = ?,
                                ai_detections_json = ?,
                                visual_summary = ?
                            WHERE id = ?
                            """,
                            (
                                f"/{ann_path.relative_to(BASE_DIR).as_posix()}",
                                json.dumps(res, ensure_ascii=False),
                                res.get("visual_summary"),
                                ev["id"],
                            ),
                        )
                except Exception:
                    pass

    event_type = "SCHEDULED_EVIDENCE_CHECK" if is_scheduled else "MANUAL_EVIDENCE_CHECK"
    summary = (
        f"Siklus pemeriksaan bukti visual ({'terjadwal 12:00 WIB' if is_scheduled else 'manual'}): "
        f"{checked_count} bukti diperiksa pada {len(high_rows)} proyek prioritas tinggi ({reanalyzed_count} dipindai ulang)."
    )

    with get_db_connection() as conn:
        record_audit_log(
            event_type=event_type,
            summary=summary,
            project_id=None,
            details={
                "is_scheduled": is_scheduled,
                "high_priority_projects": len(high_rows),
                "evidences_checked": checked_count,
                "reanalyzed_count": reanalyzed_count,
            },
            conn=conn,
        )

    return {
        "cycle": "evidence_check",
        "status": "success",
        "event_type": event_type,
        "high_priority_projects_count": len(high_rows),
        "evidences_checked": checked_count,
        "reanalyzed_count": reanalyzed_count,
        "message": summary,
    }


def run_deep_analysis_cycle(is_scheduled: bool = False) -> dict[str, Any]:
    with get_db_connection() as conn:
        high_rows = conn.execute(
            "SELECT id FROM projects WHERE priority_tier = 'high_priority' ORDER BY budget_ceiling DESC"
        ).fetchall()
        passive_rows = conn.execute(
            "SELECT id FROM projects WHERE priority_tier != 'high_priority' ORDER BY budget_ceiling DESC"
        ).fetchall()

    high_ids = [int(r["id"]) for r in high_rows]
    passive_ids = [int(r["id"]) for r in passive_rows]

    # Evaluasi antrean prioritas tinggi terlebih dahulu
    for pid in high_ids:
        evaluate_project(pid)

    # Selanjutnya evaluasi antrean pemantauan pasif
    for pid in passive_ids:
        evaluate_project(pid)

    total_evaluated = len(high_ids) + len(passive_ids)
    event_type = "SCHEDULED_DEEP_ANALYSIS" if is_scheduled else "MANUAL_DEEP_ANALYSIS"
    summary = (
        f"Siklus analisis mendalam 24 jam ({'terjadwal 21:00 WIB' if is_scheduled else 'manual'}): "
        f"{len(high_ids)} proyek prioritas tinggi dan {len(passive_ids)} proyek pasif selesai dievaluasi."
    )

    with get_db_connection() as conn:
        record_audit_log(
            event_type=event_type,
            summary=summary,
            project_id=None,
            details={
                "is_scheduled": is_scheduled,
                "high_priority_count": len(high_ids),
                "passive_count": len(passive_ids),
                "total_evaluated": total_evaluated,
            },
            conn=conn,
        )

    return {
        "cycle": "deep_analysis",
        "status": "success",
        "event_type": event_type,
        "high_priority_evaluated": len(high_ids),
        "passive_evaluated": len(passive_ids),
        "total_evaluated": total_evaluated,
        "message": summary,
    }


def execute_cycle_by_name(cycle_name: str) -> dict[str, Any]:
    normalized = cycle_name.strip().lower()
    if normalized in ["data_sync", "sync"]:
        return run_data_sync_cycle(is_scheduled=False)
    elif normalized in ["evidence_check", "evidence"]:
        return run_evidence_check_cycle(is_scheduled=False)
    elif normalized in ["deep_analysis", "analysis"]:
        return run_deep_analysis_cycle(is_scheduled=False)
    else:
        raise ValueError(
            f"Nama siklus '{cycle_name}' tidak dikenal. Pilih salah satu: 'data_sync', 'evidence_check', atau 'deep_analysis'."
        )


def get_system_status() -> dict[str, Any]:
    scheduler = get_scheduler()
    is_running = scheduler.running if scheduler else False

    jobs_info = []
    if scheduler:
        for job in scheduler.get_jobs():
            next_run = job.next_run_time.isoformat() if job.next_run_time else None
            jobs_info.append({
                "id": job.id,
                "name": job.name,
                "next_run_time": next_run,
            })

    with get_db_connection() as conn:
        p_row = conn.execute(
            """
            SELECT
                COUNT(*) as total,
                SUM(CASE WHEN priority_tier = 'high_priority' THEN 1 ELSE 0 END) as high_cnt,
                SUM(CASE WHEN priority_tier != 'high_priority' THEN 1 ELSE 0 END) as passive_cnt
            FROM projects
            """
        ).fetchone()

        ev_row = conn.execute("SELECT COUNT(*) as total FROM evidences").fetchone()
        proj_sync_row = conn.execute("SELECT MAX(last_synced_at) as last_sync FROM projects").fetchone()
        meta_sync_at = get_system_metadata("last_sync_at", conn=conn)
        meta_sync_status = get_system_metadata("last_sync_status", conn=conn) or "ok"

        total_projects = int(p_row["total"]) if p_row else 0
        high_priority = int(p_row["high_cnt"] or 0) if p_row else 0
        passive = int(p_row["passive_cnt"] or 0) if p_row else 0
        total_evidences = int(ev_row["total"]) if ev_row else 0
        proj_last_sync = proj_sync_row["last_sync"] if proj_sync_row else None
        candidates = [ts for ts in (proj_last_sync, meta_sync_at) if ts]
        last_sync_at = max(candidates) if candidates else None

    model = get_model()
    model_loaded = model is not None
    classes = model.names if model else {}

    return {
        "scheduler": {
            "is_running": is_running,
            "timezone": "Asia/Jakarta",
            "last_sync_at": last_sync_at,
            "last_sync_status": meta_sync_status,
            "jobs": jobs_info,
            "schedule_plan": [
                {"time": "07:00 WIB", "name": "DATA_SYNC", "description": "Sinkronisasi data proyek SiRUP LKPP"},
                {"time": "12:00 WIB", "name": "EVIDENCE_CHECK", "description": "Pemeriksaan bukti foto warga dan inferensi AI Vision"},
                {"time": "21:00 WIB", "name": "DEEP_ANALYSIS", "description": "Kalkulasi ulang skor anomali antrean prioritas tinggi dan pasif"},
            ],
        },
        "priority_queue": {
            "high_priority_count": high_priority,
            "passive_monitoring_count": passive,
            "total_projects": total_projects,
            "total_evidences": total_evidences,
        },
        "ai_model": {
            "loaded": model_loaded,
            "device": "cpu",
            "class_count": len(classes),
            "classes": classes,
        },
        "server_time": datetime.now(JAKARTA_TZ).isoformat(),
    }


def start_scheduler() -> None:
    scheduler = get_scheduler()
    if scheduler.running:
        return

    # 1. 07:00 WIB Data Sync
    scheduler.add_job(
        func=run_data_sync_cycle,
        trigger=CronTrigger(hour=7, minute=0, timezone=JAKARTA_TZ),
        id="cycle_data_sync",
        name="07:00 WIB Data Sync",
        replace_existing=True,
        coalesce=True,
        max_instances=1,
        misfire_grace_time=3600,
        kwargs={"is_scheduled": True},
    )

    # 2. 12:00 WIB Evidence Check
    scheduler.add_job(
        func=run_evidence_check_cycle,
        trigger=CronTrigger(hour=12, minute=0, timezone=JAKARTA_TZ),
        id="cycle_evidence_check",
        name="12:00 WIB Evidence Check",
        replace_existing=True,
        coalesce=True,
        max_instances=1,
        misfire_grace_time=3600,
        kwargs={"is_scheduled": True},
    )

    # 3. 21:00 WIB Deep Analysis
    scheduler.add_job(
        func=run_deep_analysis_cycle,
        trigger=CronTrigger(hour=21, minute=0, timezone=JAKARTA_TZ),
        id="cycle_deep_analysis",
        name="21:00 WIB Deep Analysis",
        replace_existing=True,
        coalesce=True,
        max_instances=1,
        misfire_grace_time=3600,
        kwargs={"is_scheduled": True},
    )

    scheduler.start()


def stop_scheduler() -> None:
    global _scheduler
    if _scheduler and _scheduler.running:
        _scheduler.shutdown(wait=False)
        _scheduler = None
