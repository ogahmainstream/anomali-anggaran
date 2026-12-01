from calendar import monthrange
from datetime import datetime
import json
import re
import time
from typing import Any, Optional
import urllib.parse

import httpx

from app.config import (
    SIRUP_SYNC_LIMIT,
    TARGET_FISCAL_YEAR,
    TARGET_KLPD_ID,
    TARGET_PROVINCE,
    TARGET_REGION,
    get_region_info,
)
from app.database import current_iso_time, get_db_connection, record_audit_log, set_system_metadata

USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
NOMINATIM_UA = "AnomaliAnggaran-OSINT/1.0 (pantau.anggaran.publik@gmail.com)"

MONTH_MAP = {
    "januari": 1,
    "january": 1,
    "februari": 2,
    "february": 2,
    "maret": 3,
    "march": 3,
    "april": 4,
    "mei": 5,
    "may": 5,
    "juni": 6,
    "june": 6,
    "juli": 7,
    "july": 7,
    "agustus": 8,
    "august": 8,
    "september": 9,
    "oktober": 10,
    "october": 10,
    "november": 11,
    "desember": 12,
    "december": 12,
}

NON_ROAD_KEYWORDS = [
    "perjalanan",
    "perjalanan dinas",
    "konsultansi",
    "pengawasan",
    "perencanaan",
    "makanan",
    "minuman",
    "alat tulis",
    "atk",
    "honorarium",
    "jasa pengamanan",
    "kebersihan",
    "sewa",
    "pakaian",
    "komputer",
    "rekening",
    "penerangan jalan",
    "listrik",
    "tagihan",
    "pju",
]

ROAD_KEYWORDS = [
    "jalan",
    "hotmix",
    "aspal",
    "beton",
    "ruas",
    "trotoar",
    "jembatan",
    "poros desa",
    "tpt jalan",
    "drainase jalan",
]


def clean_text(text: Optional[str]) -> str:
    if not text:
        return ""
    stripped = re.sub(r"<[^>]+>", " ", text)
    stripped = re.sub(r"\s+", " ", stripped)
    return stripped.strip()


def parse_month_year(text: Optional[str], is_end: bool = False) -> Optional[str]:
    if not text:
        return None
    cleaned = clean_text(text).lower()
    match = re.search(r"([a-z]+)\s+(\d{4})", cleaned)
    if not match:
        return None
    month_name, year_str = match.group(1), match.group(2)
    month_num = MONTH_MAP.get(month_name)
    if not month_num:
        return None
    year = int(year_str)
    if is_end:
        day = monthrange(year, month_num)[1]
    else:
        day = 1
    return f"{year:04d}-{month_num:02d}-{day:02d}"


def extract_detail_location_query(location_detail: str, region: str, province: str) -> str:
    cleaned = clean_text(location_detail)
    if not cleaned:
        return f"{region}, {province}, Indonesia"

    normalized = re.sub(r"\bKec\.\s*", "Kecamatan ", cleaned, flags=re.IGNORECASE)
    normalized = re.sub(r"\bKab\.\s*", "Kabupaten ", normalized, flags=re.IGNORECASE)

    # Tangkap nama kecamatan atau desa spesifik jika tersedia
    match_kec = re.search(r"Kec(?:amatan)?\s+([A-Za-z0-9\s]+?)(?:(?:\s+dan|\s*,|\s*Kec|\s*$))", normalized, re.IGNORECASE)
    match_desa = re.search(r"Desa\s+([A-Za-z0-9\s]+?)(?:(?:\s+Kec|\s*,|\s*$))", normalized, re.IGNORECASE)

    if match_kec:
        sub_area_name = match_kec.group(1).strip()
        sub_area_name = re.sub(r"^Kecamatan\s+", "", sub_area_name, flags=re.IGNORECASE).strip()
        if sub_area_name:
            return f"{sub_area_name}, {region}, {province}, Indonesia"

    if match_desa:
        sub_area_name = match_desa.group(1).strip()
        if sub_area_name:
            return f"{sub_area_name}, {region}, {province}, Indonesia"

    # Ekstraksi nama wilayah atau titik spesifik dari pola 'Ruas Jalan A - B' atau 'Jalan A'
    match_ruas = re.search(r"(?:Ruas\s+)?Jalan\s+([A-Za-z0-9\s]+?)(?:\s*-\s*([A-Za-z0-9\s]+))?$", cleaned, re.IGNORECASE)
    if match_ruas:
        p1 = clean_text(match_ruas.group(1))
        p2 = clean_text(match_ruas.group(2)) if match_ruas.group(2) else ""
        candidate = p1 if p1 and len(p1) > 3 else p2
        candidate = re.sub(r"^Penanganan\s+Blok\s+[A-Za-z0-9]+\s+", "", candidate, flags=re.IGNORECASE).strip()
        candidate = re.sub(r"^Ruas\s+", "", candidate, flags=re.IGNORECASE).strip()
        if candidate and candidate.lower() not in ["provinsi", "kabupaten", "kota", "lingkungan", "desa"]:
            return f"{candidate}, {region}, {province}, Indonesia"

    return f"{region}, {province}, Indonesia"


def geocode_location(query_text: str, force_refresh_if_null: bool = True) -> tuple[Optional[float], Optional[float], str]:
    normalized_query = clean_text(query_text)
    if not normalized_query:
        return None, None, "unknown"

    with get_db_connection() as conn:
        row = conn.execute(
            "SELECT latitude, longitude FROM geocode_cache WHERE query_text = ?",
            (normalized_query,),
        ).fetchone()
        if row:
            lat, lon = row["latitude"], row["longitude"]
            if lat is not None and lon is not None:
                return lat, lon, "geocoded_area"
            if not force_refresh_if_null:
                return None, None, "unknown"

    time.sleep(1.0)

    encoded_q = urllib.parse.quote(normalized_query)
    url = f"https://nominatim.openstreetmap.org/search?format=json&limit=1&countrycodes=id&q={encoded_q}"
    headers = {"User-Agent": NOMINATIM_UA}

    lat: Optional[float] = None
    lon: Optional[float] = None
    display_name: Optional[str] = None
    precision = "unknown"

    try:
        with httpx.Client(timeout=8.0, headers=headers) as client:
            response = client.get(url)
            if response.status_code == 200:
                results = response.json()
                if results and isinstance(results, list):
                    lat = float(results[0]["lat"])
                    lon = float(results[0]["lon"])
                    display_name = results[0].get("display_name")
                    precision = "geocoded_area"
    except Exception:
        lat, lon = None, None
        precision = "unknown"

    with get_db_connection() as conn:
        conn.execute(
            """
            INSERT OR REPLACE INTO geocode_cache (query_text, latitude, longitude, display_name, cached_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (normalized_query, lat, lon, display_name, current_iso_time()),
        )

    return lat, lon, precision


def parse_detail_html(html_text: str) -> dict[str, Any]:
    detail_data: dict[str, Any] = {
        "location_detail": "",
        "volume_text": "",
        "specification_text": "",
        "mak_code": "",
        "schedule_selection": "",
        "schedule_start": None,
        "schedule_end": None,
    }

    m_lok = re.search(
        r"Lokasi Pekerjaan</td>\s*<td>.*?<tr>.*?<td[^>]*>.*?</td>\s*<td[^>]*>.*?</td>\s*<td[^>]*>.*?</td>\s*<td[^>]*>(.*?)</td>",
        html_text,
        re.DOTALL | re.IGNORECASE,
    )
    if m_lok:
        detail_data["location_detail"] = clean_text(m_lok.group(1))

    m_mak = re.search(
        r"Sumber Dana</td>\s*<td>.*?<tr>.*?<td[^>]*>.*?</td>\s*<td[^>]*>.*?</td>\s*<td[^>]*>.*?</td>\s*<td[^>]*>.*?</td>\s*<td[^>]*>(.*?)</td>",
        html_text,
        re.DOTALL | re.IGNORECASE,
    )
    if m_mak:
        detail_data["mak_code"] = clean_text(m_mak.group(1))

    m_vol = re.search(r"Volume Pekerjaan\s*</td>\s*<td[^>]*>(.*?)</td>", html_text, re.DOTALL | re.IGNORECASE)
    if m_vol:
        detail_data["volume_text"] = clean_text(m_vol.group(1))

    m_spek = re.search(r"Spesifikasi Pekerjaan\s*</td>\s*<td[^>]*>(.*?)</td>", html_text, re.DOTALL | re.IGNORECASE)
    if m_spek:
        detail_data["specification_text"] = clean_text(m_spek.group(1))

    m_pilih = re.search(
        r"Jadwal Pemilihan Penyedia.*?Mulai\s*</th>\s*<th[^>]*>Akhir.*?<tr>\s*<td[^>]*>(.*?)</td>\s*<td[^>]*>(.*?)</td>",
        html_text,
        re.DOTALL | re.IGNORECASE,
    )
    if m_pilih:
        start_sel = clean_text(m_pilih.group(1))
        end_sel = clean_text(m_pilih.group(2))
        detail_data["schedule_selection"] = f"{start_sel} s/d {end_sel}".strip()

    m_kontrak = re.search(
        r"Jadwal Pelaksanaan Kontrak.*?Mulai\s*</th>\s*<th[^>]*>Akhir.*?<tr>\s*<td[^>]*>(.*?)</td>\s*<td[^>]*>(.*?)</td>",
        html_text,
        re.DOTALL | re.IGNORECASE,
    )
    if m_kontrak:
        start_str = clean_text(m_kontrak.group(1))
        end_str = clean_text(m_kontrak.group(2))
        detail_data["schedule_start"] = parse_month_year(start_str, is_end=False)
        detail_data["schedule_end"] = parse_month_year(end_str, is_end=True)

    return detail_data


def is_physical_road_package(package_name: str) -> bool:
    name_lower = package_name.lower()
    if any(keyword in name_lower for keyword in NON_ROAD_KEYWORDS):
        return False
    return any(keyword in name_lower for keyword in ROAD_KEYWORDS)


def fetch_sirup_candidate_packages_with_status(
    klpd_id: str = TARGET_KLPD_ID,
    year: int = TARGET_FISCAL_YEAR,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    client_headers = {"User-Agent": USER_AGENT}
    candidate_dict: dict[str, dict[str, Any]] = {}
    search_keywords = ["hotmix", "aspal", "beton", "ruas", "jalan"]
    success_requests = 0
    failed_requests = 0
    last_error: Optional[str] = None

    with httpx.Client(timeout=30.0, headers=client_headers) as client:
        for kw in search_keywords:
            url = "https://sirup.inaproc.id/sirup/datatablectr/dataruppenyediakldi"
            params = {
                "idKldi": klpd_id,
                "tahun": str(year),
                "sEcho": "1",
                "iDisplayStart": "0",
                "iDisplayLength": "200",
                "sSearch": kw,
            }
            try:
                response = client.get(url, params=params)
                if response.status_code != 200:
                    failed_requests += 1
                    last_error = f"HTTP {response.status_code}"
                    continue
                data = response.json()
                if not isinstance(data, dict) or "aaData" not in data:
                    failed_requests += 1
                    last_error = "Format respons SiRUP tidak valid"
                    continue
                success_requests += 1
                rows = data.get("aaData", [])
                for row in rows:
                    if len(row) < 8:
                        continue
                    kode_rup = str(row[0]).strip()
                    opd_name = clean_text(row[1])
                    project_name = clean_text(row[2])
                    pagu_str = re.sub(r"[^\d]", "", str(row[3]))
                    budget_ceiling = int(pagu_str) if pagu_str else 0
                    procurement_method = clean_text(row[4])
                    funding_source = clean_text(row[5])
                    schedule_raw = clean_text(row[7])

                    if not is_physical_road_package(project_name):
                        continue

                    if kode_rup not in candidate_dict:
                        candidate_dict[kode_rup] = {
                            "kode_rup": kode_rup,
                            "opd_name": opd_name,
                            "project_name": project_name,
                            "budget_ceiling": budget_ceiling,
                            "procurement_method": procurement_method,
                            "funding_source": funding_source,
                            "schedule_selection": schedule_raw,
                            "source_url": f"https://sirup.inaproc.id/sirup/home/detailPaketPenyediaPublic2017/{kode_rup}",
                        }
            except Exception as err:
                failed_requests += 1
                last_error = str(err)
                record_audit_log(
                    event_type="SYNC_ERROR",
                    summary=f"Gagal mengambil daftar paket SiRUP keyword '{kw}' ({klpd_id}): {str(err)}",
                    details={"klpd_id": klpd_id, "keyword": kw, "error": str(err)},
                )

    candidates = list(candidate_dict.values())
    candidates.sort(key=lambda item: item["budget_ceiling"], reverse=True)
    fetch_meta = {
        "reachable": success_requests > 0,
        "success_requests": success_requests,
        "failed_requests": failed_requests,
        "last_error": last_error,
    }
    return candidates, fetch_meta


def fetch_sirup_candidate_packages(
    klpd_id: str = TARGET_KLPD_ID,
    year: int = TARGET_FISCAL_YEAR,
) -> list[dict[str, Any]]:
    candidates, _ = fetch_sirup_candidate_packages_with_status(klpd_id=klpd_id, year=year)
    return candidates


def sync_sirup_packages(
    limit: int = 15,
    klpd_id: str = TARGET_KLPD_ID,
    year: int = TARGET_FISCAL_YEAR,
    region: Optional[str] = None,
    province: Optional[str] = None,
) -> dict[str, Any]:
    reg_info = get_region_info(klpd_id)
    if not region:
        region = reg_info["region"]
    if not province:
        province = reg_info["province"]

    candidates, fetch_meta = fetch_sirup_candidate_packages_with_status(klpd_id=klpd_id, year=year)

    # Mekanisme fail-safe: bila SiRUP timeout atau diblokir firewall, pertahankan seluruh data eksisting SQLite
    if not fetch_meta["reachable"]:
        err_msg = fetch_meta.get("last_error") or "Koneksi timeout atau ditolak"
        record_audit_log(
            event_type="SYNC_WARN",
            summary=f"Sinkronisasi SiRUP wilayah {region} ({klpd_id}) tertahan ({err_msg}). Data proyek eksisting tetap dipertahankan aman.",
            details={
                "klpd_id": klpd_id,
                "region": region,
                "error": err_msg,
                "fail_safe": True,
            },
        )
        return {
            "status": "unreachable",
            "reachable": False,
            "synced_count": 0,
            "new_count": 0,
            "version_changes_count": 0,
            "geocoded_count": 0,
            "project_ids": [],
            "error": err_msg,
        }

    selected_packages = candidates[:limit]

    synced_count = 0
    new_count = 0
    version_changes_count = 0
    geocoded_count = 0
    project_ids: list[int] = []

    client_headers = {"User-Agent": USER_AGENT}

    with httpx.Client(timeout=20.0, headers=client_headers) as client:
        for pkg in selected_packages:
            kode_rup = pkg["kode_rup"]
            detail_url = pkg["source_url"]

            detail_info: dict[str, Any] = {
                "location_detail": "",
                "volume_text": "",
                "specification_text": "",
                "mak_code": "",
                "schedule_selection": pkg.get("schedule_selection", ""),
                "schedule_start": None,
                "schedule_end": None,
            }

            try:
                detail_resp = client.get(detail_url)
                if detail_resp.status_code == 200:
                    detail_info = parse_detail_html(detail_resp.text)
                    if not detail_info.get("schedule_selection"):
                        detail_info["schedule_selection"] = pkg.get("schedule_selection", "")
            except Exception as err:
                record_audit_log(
                    event_type="SYNC_WARN",
                    summary=f"Gagal memuat detail paket {kode_rup}: {str(err)}",
                    details={"kode_rup": kode_rup, "error": str(err)},
                )

            location_detail = detail_info.get("location_detail") or region
            geo_query = extract_detail_location_query(location_detail, region, province)
            lat, lon, precision = geocode_location(geo_query)
            if lat is not None and lon is not None:
                geocoded_count += 1

            now_iso = current_iso_time()
            work_category = "Pekerjaan Konstruksi Jalan"

            with get_db_connection() as conn:
                existing = conn.execute(
                    "SELECT id, budget_ceiling, schedule_start, schedule_end, latitude, longitude, location_precision FROM projects WHERE kode_rup = ?",
                    (kode_rup,),
                ).fetchone()

                if existing:
                    proj_id = int(existing["id"])
                    old_pagu = int(existing["budget_ceiling"])
                    old_start = existing["schedule_start"]
                    old_end = existing["schedule_end"]
                    new_pagu = pkg["budget_ceiling"]
                    new_start = detail_info["schedule_start"]
                    new_end = detail_info["schedule_end"]

                    has_pagu_change = old_pagu != new_pagu
                    has_schedule_change = (old_start != new_start) or (old_end != new_end)
                    needs_coord_update = existing["latitude"] is None and lat is not None

                    if has_pagu_change or has_schedule_change:
                        max_v_row = conn.execute(
                            "SELECT COALESCE(MAX(version_number), 1) as max_v FROM budget_versions WHERE project_id = ?",
                            (proj_id,),
                        ).fetchone()
                        next_version = int(max_v_row["max_v"]) + 1

                        changes = []
                        if has_pagu_change:
                            changes.append(f"Pagu disesuaikan dari Rp {old_pagu:,} menjadi Rp {new_pagu:,}")
                        if has_schedule_change:
                            changes.append(f"Jadwal disesuaikan ({old_start} - {old_end} -> {new_start} - {new_end})")
                        change_summary = "; ".join(changes)

                        conn.execute(
                            """
                            INSERT INTO budget_versions (
                                project_id, version_number, budget_ceiling, schedule_start,
                                schedule_end, reported_status, change_summary, recorded_at, source_url
                            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                            """,
                            (
                                proj_id,
                                next_version,
                                new_pagu,
                                new_start,
                                new_end,
                                "Terumumkan",
                                change_summary,
                                now_iso,
                                detail_url,
                            ),
                        )

                        conn.execute(
                            """
                            UPDATE projects SET
                                region = COALESCE(?, region),
                                klpd_id = COALESCE(?, klpd_id),
                                province = COALESCE(?, province),
                                budget_ceiling = ?,
                                schedule_start = ?,
                                schedule_end = ?,
                                location_detail = COALESCE(?, location_detail),
                                latitude = COALESCE(?, latitude),
                                longitude = COALESCE(?, longitude),
                                location_precision = CASE WHEN ? IS NOT NULL THEN ? ELSE location_precision END,
                                updated_at = ?,
                                last_synced_at = ?
                            WHERE id = ?
                            """,
                            (region, klpd_id, province, new_pagu, new_start, new_end, location_detail, lat, lon, lat, precision, now_iso, now_iso, proj_id),
                        )

                        record_audit_log(
                            event_type="VERSION_CHANGE",
                            project_id=proj_id,
                            summary=f"Pembaruan versi anggaran proyek {kode_rup}: {change_summary}",
                            details={"version": next_version, "changes": change_summary},
                            conn=conn,
                        )
                        version_changes_count += 1
                    else:
                        if needs_coord_update or lat is not None:
                            conn.execute(
                                """
                                UPDATE projects SET
                                    location_detail = COALESCE(?, location_detail),
                                    latitude = COALESCE(?, latitude),
                                    longitude = COALESCE(?, longitude),
                                    location_precision = CASE WHEN ? IS NOT NULL THEN ? ELSE location_precision END,
                                    last_synced_at = ?
                                WHERE id = ?
                                """,
                                (location_detail, lat, lon, lat, precision, now_iso, proj_id),
                            )
                        else:
                            conn.execute(
                                "UPDATE projects SET last_synced_at = ? WHERE id = ?",
                                (now_iso, proj_id),
                            )

                    project_ids.append(proj_id)
                    synced_count += 1

                else:
                    cur = conn.execute(
                        """
                        INSERT INTO projects (
                            kode_rup, project_name, opd_name, region, klpd_id, province, location_detail,
                            budget_year, work_category, procurement_method, funding_source,
                            mak_code, specification_text, volume_text, budget_ceiling,
                            schedule_selection, schedule_start, schedule_end, reported_status,
                            reported_progress, latitude, longitude, location_precision,
                            source_name, source_url, priority_tier, last_synced_at,
                            created_at, updated_at
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            kode_rup,
                            pkg["project_name"],
                            pkg["opd_name"],
                            region,
                            klpd_id,
                            province,
                            location_detail,
                            year,
                            work_category,
                            pkg["procurement_method"],
                            pkg["funding_source"],
                            detail_info["mak_code"],
                            detail_info["specification_text"],
                            detail_info["volume_text"],
                            pkg["budget_ceiling"],
                            detail_info["schedule_selection"],
                            detail_info["schedule_start"],
                            detail_info["schedule_end"],
                            "Terumumkan",
                            0.0,
                            lat,
                            lon,
                            precision,
                            "SIRUP LKPP",
                            detail_url,
                            "passive_monitoring",
                            now_iso,
                            now_iso,
                            now_iso,
                        ),
                    )
                    proj_id = int(cur.lastrowid)

                    conn.execute(
                        """
                        INSERT INTO budget_versions (
                            project_id, version_number, budget_ceiling, schedule_start,
                            schedule_end, reported_status, change_summary, recorded_at, source_url
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            proj_id,
                            1,
                            pkg["budget_ceiling"],
                            detail_info["schedule_start"],
                            detail_info["schedule_end"],
                            "Terumumkan",
                            "Sinkronisasi awal dari portal SiRUP LKPP",
                            now_iso,
                            detail_url,
                        ),
                    )

                    record_audit_log(
                        event_type="SYNC_NEW_PROJECT",
                        project_id=proj_id,
                        summary=f"Proyek pengadaan jalan baru terdaftar dari SiRUP: {pkg['project_name']} (RUP: {kode_rup})",
                        details={"kode_rup": kode_rup, "pagu": pkg["budget_ceiling"], "opd": pkg["opd_name"]},
                        conn=conn,
                    )
                    new_count += 1
                    synced_count += 1
                    project_ids.append(proj_id)

    checked_iso = current_iso_time()
    with get_db_connection() as conn:
        set_system_metadata(f"last_sync_at:{klpd_id}", checked_iso, conn=conn)
        set_system_metadata("last_sync_at", checked_iso, conn=conn)
        record_audit_log(
            event_type="SYNC_COMPLETED",
            summary=f"Sinkronisasi SiRUP {region} selesai: {synced_count} paket diproses ({new_count} baru, {version_changes_count} revisi, {geocoded_count} koordinat terisi).",
            details={
                "klpd_id": klpd_id,
                "region": region,
                "synced_count": synced_count,
                "new_count": new_count,
                "version_changes_count": version_changes_count,
                "geocoded_count": geocoded_count,
                "checked_at": checked_iso,
            },
            conn=conn,
        )

    return {
        "status": "success",
        "reachable": True,
        "synced_count": synced_count,
        "new_count": new_count,
        "version_changes_count": version_changes_count,
        "geocoded_count": geocoded_count,
        "checked_at": checked_iso,
        "project_ids": project_ids,
    }
