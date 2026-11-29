import hashlib
import io
import json
import math
from pathlib import Path
import re
from typing import Any, Optional
import uuid

from fastapi import HTTPException, status
from PIL import Image

from app.config import DEFAULT_CONFIDENCE, MAX_UPLOAD_BYTES, UPLOAD_DIR
from app.database import current_iso_time, get_db_connection, record_audit_log
from app.detector import analyze_image
from app.services.anomaly_engine import evaluate_project

ORIGINALS_DIR = UPLOAD_DIR / "originals"
ANNOTATED_DIR = UPLOAD_DIR / "annotated"


def ensure_upload_dirs() -> None:
    ORIGINALS_DIR.mkdir(parents=True, exist_ok=True)
    ANNOTATED_DIR.mkdir(parents=True, exist_ok=True)


def calculate_sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def haversine_distance_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6371.0
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2.0) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2.0) ** 2
    c = 2.0 * math.atan2(math.sqrt(a), math.sqrt(1.0 - a))
    return r * c


def _dms_to_degrees(dms_values: Any) -> Optional[float]:
    try:
        deg = float(dms_values[0])
        minute = float(dms_values[1])
        sec = float(dms_values[2])
        return deg + (minute / 60.0) + (sec / 3600.0)
    except Exception:
        return None


def extract_image_exif(image_bytes: bytes) -> tuple[Optional[str], Optional[float], Optional[float]]:
    try:
        img = Image.open(io.BytesIO(image_bytes))
        exif = img.getexif()
        if not exif:
            return None, None, None

        # Ambil tanggal pemotretan dari tag DateTimeOriginal (36867) atau DateTime (306)
        raw_dt = exif.get(36867) or exif.get(306)
        capture_timestamp: Optional[str] = None
        if raw_dt:
            match = re.match(r"(\d{4})[:\-](\d{2})[:\-](\d{2})\s+(\d{2}):(\d{2}):(\d{2})", str(raw_dt))
            if match:
                capture_timestamp = f"{match.group(1)}-{match.group(2)}-{match.group(3)}T{match.group(4)}:{match.group(5)}:{match.group(6)}"
            else:
                capture_timestamp = str(raw_dt)

        gps_lat: Optional[float] = None
        gps_lon: Optional[float] = None

        gps_ifd = exif.get_ifd(0x8825)
        if gps_ifd:
            lat_ref = gps_ifd.get(1)
            lat_val = gps_ifd.get(2)
            lon_ref = gps_ifd.get(3)
            lon_val = gps_ifd.get(4)

            if lat_val and lat_ref:
                deg_lat = _dms_to_degrees(lat_val)
                if deg_lat is not None:
                    gps_lat = -deg_lat if str(lat_ref).upper() == "S" else deg_lat

            if lon_val and lon_ref:
                deg_lon = _dms_to_degrees(lon_val)
                if deg_lon is not None:
                    gps_lon = -deg_lon if str(lon_ref).upper() == "W" else deg_lon

        return capture_timestamp, gps_lat, gps_lon
    except Exception:
        return None, None, None


def save_optimized_jpeg(
    image_source: Image.Image | bytes | Path,
    target_path: Path,
    max_width: int = 1280,
    quality: int = 82,
) -> None:
    target_path.parent.mkdir(parents=True, exist_ok=True)
    should_close = False
    if isinstance(image_source, Image.Image):
        img = image_source
    elif isinstance(image_source, bytes):
        img = Image.open(io.BytesIO(image_source))
        should_close = True
    else:
        img = Image.open(image_source)
        should_close = True

    try:
        img_rgb = img.convert("RGB")
        width, height = img_rgb.size
        if width > max_width:
            new_height = int(round(height * max_width / width))
            img_rgb = img_rgb.resize((max_width, new_height), Image.Resampling.LANCZOS)
        img_rgb.save(target_path, format="JPEG", quality=quality, optimize=True)
    finally:
        if should_close:
            img.close()


def process_evidence_submission(
    kode_rup: str,
    file_bytes: bytes,
    original_filename: str,
    reporter_note: Optional[str] = None,
    conf_threshold: float = 0.25,
    browser_lat: Optional[float] = None,
    browser_lon: Optional[float] = None,
) -> dict[str, Any]:
    ensure_upload_dirs()

    # Kunci ambang deteksi secara objektif pada 0.25 (mengabaikan manipulasi eksternal)
    conf_threshold = 0.25

    # Bersihkan karakter kontrol berbahaya dari catatan warga
    if reporter_note:
        reporter_note = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", "", reporter_note).strip()[:500]
        if not reporter_note:
            reporter_note = None

    if len(file_bytes) > MAX_UPLOAD_BYTES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Ukuran file melebihi batas maksimal {MAX_UPLOAD_BYTES // (1024 * 1024)} MB.",
        )

    # Validasi gambar melalui Pillow (magic bytes & integritas struktur berkas)
    try:
        with Image.open(io.BytesIO(file_bytes)) as pil_img:
            format_name = (pil_img.format or "").upper()
            if format_name not in ["JPEG", "JPG", "PNG", "WEBP"]:
                raise ValueError(f"Format gambar '{format_name}' tidak didukung. Harap unggah JPEG, PNG, atau WEBP.")
            pil_img.verify()
    except Exception:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="File yang diunggah bukan gambar valid (JPEG, PNG, atau WEBP) atau berkas mengalami kerusakan.",
        )

    with get_db_connection() as conn:
        project_row = conn.execute(
            "SELECT id, project_name, latitude, longitude FROM projects WHERE kode_rup = ?",
            (kode_rup,),
        ).fetchone()

        if not project_row:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Proyek pengadaan dengan Kode RUP '{kode_rup}' tidak ditemukan.",
            )

        project_id = int(project_row["id"])
        project_lat = project_row["latitude"]
        project_lon = project_row["longitude"]

        # Batas wajar anti-spam: maksimal 25 bukti foto per proyek
        existing_count = conn.execute(
            "SELECT COUNT(*) as cnt FROM evidences WHERE project_id = ?",
            (project_id,),
        ).fetchone()["cnt"]

        if existing_count >= 25:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Batas maksimal 25 bukti foto untuk proyek ini telah tercapai demi keamanan penyimpanan.",
            )

        # Lapis 1: Cek hash SHA-256 global di seluruh database untuk anti-duplikasi foto (lintas seluruh proyek)
        file_sha256 = calculate_sha256(file_bytes)
        existing_dup = conn.execute(
            "SELECT id, project_id FROM evidences WHERE file_hash_sha256 = ?",
            (file_sha256,),
        ).fetchone()

        if existing_dup:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Foto identik ini sudah pernah diunggah sebelumnya pada sistem. Mohon gunakan foto lapangan asli yang berbeda.",
            )

    # Lapis 2: Ekstraksi metadata waktu dan spasial dari file asli sebelum kompresi
    exif_timestamp, exif_lat, exif_lon = extract_image_exif(file_bytes)
    server_timestamp = current_iso_time()

    # Simpan salinan terkompresi (maks 1280px, JPEG quality 82) untuk efisiensi penyimpanan
    unique_stem = uuid.uuid4().hex
    saved_orig_name = f"{unique_stem}.jpg"
    saved_ann_name = f"{unique_stem}_ann.jpg"

    orig_disk_path = ORIGINALS_DIR / saved_orig_name
    ann_disk_path = ANNOTATED_DIR / saved_ann_name

    save_optimized_jpeg(file_bytes, orig_disk_path, max_width=1280, quality=82)

    # Tentukan koordinat GPS efektif (prioritas GPS peramban, lalu GPS EXIF)
    effective_lat = browser_lat if browser_lat is not None else exif_lat
    effective_lon = browser_lon if browser_lon is not None else exif_lon

    spatial_match: Optional[bool] = None
    distance_km: Optional[float] = None

    if effective_lat is not None and effective_lon is not None and project_lat is not None and project_lon is not None:
        distance_km = haversine_distance_km(effective_lat, effective_lon, project_lat, project_lon)
        spatial_match = (distance_km <= 5.0)

    # Lapis 3: Pembobotan kepercayaan otomatis (trust_weight)
    if spatial_match is True and exif_timestamp is not None:
        metadata_status = "terverifikasi_spasial_dan_exif"
        trust_weight = 1.00
    elif spatial_match is True and exif_timestamp is None:
        metadata_status = "terverifikasi_spasial"
        trust_weight = 0.75
    elif spatial_match is False:
        metadata_status = "lokasi_jauh_perlu_tinjauan"
        trust_weight = 0.30
    else:
        metadata_status = "metadata_tidak_lengkap"
        trust_weight = 0.35

    # Jalankan inferensi AI Vision YOLOv8
    ai_result = analyze_image(
        input_path=orig_disk_path,
        output_annotated_path=ann_disk_path,
        conf_threshold=conf_threshold,
    )

    # Pastikan salinan anotasi juga terkompresi optimal (maks 1280px, quality 82)
    if ann_disk_path.exists():
        save_optimized_jpeg(ann_disk_path, ann_disk_path, max_width=1280, quality=82)

    url_original = f"/static/uploads/originals/{saved_orig_name}"
    url_annotated = f"/static/uploads/annotated/{saved_ann_name}"

    with get_db_connection() as conn:
        cursor = conn.execute(
            """
            INSERT INTO evidences (
                project_id, file_path_original, file_path_annotated, file_hash_sha256,
                exif_capture_timestamp, server_received_timestamp,
                gps_latitude, gps_longitude, reporter_note,
                metadata_status, trust_weight, ai_detections_json,
                visual_summary, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                project_id,
                url_original,
                url_annotated,
                file_sha256,
                exif_timestamp,
                server_timestamp,
                effective_lat,
                effective_lon,
                reporter_note.strip() if reporter_note else None,
                metadata_status,
                trust_weight,
                json.dumps(ai_result, ensure_ascii=False),
                ai_result.get("visual_summary"),
                server_timestamp,
            ),
        )
        evidence_id = int(cursor.lastrowid)

        # Smart Priority Queue: perbarui proyek menjadi high_priority
        conn.execute(
            "UPDATE projects SET priority_tier = 'high_priority', updated_at = ? WHERE id = ?",
            (server_timestamp, project_id),
        )

        # Catat audit log terbuka
        record_audit_log(
            event_type="EVIDENCE_SUBMITTED",
            summary=f"Bukti visual warga tercatat untuk RUP {kode_rup} (Hash: {file_sha256[:16]}..., Status: {metadata_status}, Bobot: {trust_weight:.2f}).",
            project_id=project_id,
            details={
                "evidence_id": evidence_id,
                "file_hash_sha256": file_sha256,
                "metadata_status": metadata_status,
                "trust_weight": trust_weight,
                "has_exif": exif_timestamp is not None,
                "distance_km": round(distance_km, 2) if distance_km is not None else None,
            },
            conn=conn,
        )

        record_audit_log(
            event_type="AI_VISION_ANALYZED",
            summary=f"Analisis YOLOv8 selesai untuk bukti #{evidence_id}: {ai_result.get('visual_summary')}.",
            project_id=project_id,
            details={
                "evidence_id": evidence_id,
                "conf_threshold": conf_threshold,
                "total_detections": ai_result.get("total_detections", 0),
                "counts_by_class": ai_result.get("counts_by_class", {}),
            },
            conn=conn,
        )

    # Hitung ulang skor anomali proyek
    new_assessment = evaluate_project(project_id)

    return {
        "status": "success",
        "evidence_id": evidence_id,
        "kode_rup": kode_rup,
        "file_hash_sha256": file_sha256,
        "url_original": url_original,
        "url_annotated": url_annotated,
        "reporter_note": reporter_note.strip() if reporter_note else None,
        "exif_capture_timestamp": exif_timestamp,
        "server_received_timestamp": server_timestamp,
        "metadata_status": metadata_status,
        "trust_weight": trust_weight,
        "distance_km": round(distance_km, 2) if distance_km is not None else None,
        "ai_analysis": ai_result,
        "new_anomaly_assessment": {
            "total_score": new_assessment.get("total_score"),
            "score_category": new_assessment.get("score_category"),
            "review_label": new_assessment.get("review_label"),
            "explanation_summary": new_assessment.get("explanation_summary"),
            "indicators": new_assessment.get("indicators", []),
        },
    }
