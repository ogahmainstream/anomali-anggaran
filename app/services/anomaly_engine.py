from datetime import date, datetime
import json
import statistics
from typing import Any, Optional

from app.database import current_iso_time, get_db_connection, record_audit_log


def calculate_median(values: list[float]) -> float:
    if not values:
        return 0.0
    return float(statistics.median(values))


def evaluate_indicator_a(
    budget_ceiling: int,
    region: str,
    project_id: int,
    klpd_id: Optional[str] = None,
) -> dict[str, Any]:
    with get_db_connection() as conn:
        if klpd_id:
            rows = conn.execute(
                """
                SELECT budget_ceiling FROM projects
                WHERE klpd_id = ? AND id != ?
                """,
                (klpd_id, project_id),
            ).fetchall()
        else:
            rows = conn.execute(
                """
                SELECT budget_ceiling FROM projects
                WHERE region = ? AND id != ?
                """,
                (region, project_id),
            ).fetchall()

    comparison_values = [float(row["budget_ceiling"]) for row in rows if row["budget_ceiling"] > 0]
    if len(comparison_values) < 3:
        return {
            "indicator": "A",
            "name": "Anomali Nilai Anggaran",
            "points": 0,
            "max_points": 25,
            "status": "insufficient_data",
            "explanation": "Data pembanding pagu sejenis di wilayah ini belum mencapai batas minimal 3 paket.",
            "metrics": {
                "sample_count": len(comparison_values),
                "budget_ceiling": budget_ceiling,
            },
        }

    median_val = calculate_median(comparison_values)
    ratio = (budget_ceiling / median_val) if median_val > 0 else 1.0
    formatted_median = f"{int(median_val):,}".replace(",", ".")

    if ratio > 2.5:
        points = 25
        status = "review_required"
        explanation = f"Pagu anggaran signifikan di atas median proyek sejenis ({ratio:.2f}x lipat dari median Rp {formatted_median})."
    elif ratio > 1.8:
        points = 15
        status = "review_required"
        explanation = f"Pagu anggaran berada di atas rentang median proyek sejenis ({ratio:.2f}x lipat dari median Rp {formatted_median})."
    elif ratio < 0.2:
        points = 10
        status = "review_required"
        explanation = f"Pagu anggaran jauh di bawah nilai wajar median proyek sejenis ({ratio:.2f}x lipat dari median Rp {formatted_median})."
    else:
        points = 0
        status = "consistent"
        explanation = f"Pagu anggaran berada dalam rentang wajar median daerah ({ratio:.2f}x terhadap median Rp {formatted_median})."

    return {
        "indicator": "A",
        "name": "Anomali Nilai Anggaran",
        "points": points,
        "max_points": 25,
        "status": status,
        "explanation": explanation,
        "metrics": {
            "budget_ceiling": budget_ceiling,
            "median_ceiling": int(median_val),
            "ratio": round(ratio, 2),
            "sample_count": len(comparison_values),
        },
    }


def evaluate_indicator_b(
    schedule_end_str: Optional[str],
    reported_status: Optional[str],
) -> dict[str, Any]:
    if not schedule_end_str:
        return {
            "indicator": "B",
            "name": "Keterlambatan Waktu",
            "points": 0,
            "max_points": 20,
            "status": "insufficient_data",
            "explanation": "Jadwal akhir penyelesaian pekerjaan belum tercantum pada data publik resmi.",
            "metrics": {"schedule_end": None},
        }

    try:
        end_date = datetime.strptime(schedule_end_str, "%Y-%m-%d").date()
    except Exception:
        return {
            "indicator": "B",
            "name": "Keterlambatan Waktu",
            "points": 0,
            "max_points": 20,
            "status": "insufficient_data",
            "explanation": f"Format tanggal jadwal akhir ({schedule_end_str}) tidak valid.",
            "metrics": {"schedule_end": schedule_end_str},
        }

    today = date.today()
    status_lower = (reported_status or "").lower()
    is_completed = "selesai" in status_lower or "pho" in status_lower

    if today > end_date and not is_completed:
        days_overdue = (today - end_date).days
        if days_overdue > 60:
            points = 20
            status = "review_required"
            explanation = f"Waktu pelaksanaan telah melewati batas target akhir lebih dari 60 hari ({days_overdue} hari keterlambatan)."
        else:
            points = 10
            status = "review_required"
            explanation = f"Waktu pelaksanaan telah melewati batas target akhir yang direncanakan ({days_overdue} hari keterlambatan)."
    else:
        points = 0
        status = "consistent"
        days_remaining = (end_date - today).days if end_date >= today else 0
        explanation = f"Jadwal pelaksanaan masih berjalan dalam batas waktu resmi ({days_remaining} hari tersisa)."

    return {
        "indicator": "B",
        "name": "Keterlambatan Waktu",
        "points": points,
        "max_points": 20,
        "status": status,
        "explanation": explanation,
        "metrics": {
            "schedule_end": schedule_end_str,
            "is_completed": is_completed,
            "days_overdue": max(0, (today - end_date).days) if today > end_date else 0,
        },
    }


def evaluate_indicator_c(project_id: int) -> dict[str, Any]:
    with get_db_connection() as conn:
        records = conn.execute(
            """
            SELECT report_date, planned_progress, actual_progress
            FROM progress_records
            WHERE project_id = ?
            ORDER BY report_date ASC
            """,
            (project_id,),
        ).fetchall()

    if len(records) < 2:
        return {
            "indicator": "C",
            "name": "Progres Stagnan",
            "points": 0,
            "max_points": 25,
            "status": "insufficient_data",
            "explanation": "Belum tersedia riwayat progres fisik berkala minimal 2 titik pelaporan dari sumber resmi.",
            "metrics": {"record_count": len(records)},
        }

    prev_rec = records[-2]
    curr_rec = records[-1]

    try:
        d_prev = datetime.strptime(prev_rec["report_date"], "%Y-%m-%d").date()
        d_curr = datetime.strptime(curr_rec["report_date"], "%Y-%m-%d").date()
        days_gap = (d_curr - d_prev).days
    except Exception:
        days_gap = 0

    p_prev = float(prev_rec["actual_progress"] or 0.0)
    p_curr = float(curr_rec["actual_progress"] or 0.0)
    progress_delta = p_curr - p_prev

    plan_curr = float(curr_rec["planned_progress"] or 0.0)
    deviation = plan_curr - p_curr

    if days_gap >= 30 and progress_delta < 1.0:
        points = 25
        status = "review_required"
        explanation = f"Progres fisik stagnan dengan kenaikan hanya {progress_delta:.1f}% dalam periode {days_gap} hari."
    elif deviation > 20.0:
        points = 15
        status = "review_required"
        explanation = f"Terdapat deviasi keterlambatan progres fisik sebesar {deviation:.1f}% di bawah target rencana."
    else:
        points = 0
        status = "consistent"
        explanation = f"Progres fisik bergerak wajar (penambahan {progress_delta:.1f}% dalam {days_gap} hari)."

    return {
        "indicator": "C",
        "name": "Progres Stagnan",
        "points": points,
        "max_points": 25,
        "status": status,
        "explanation": explanation,
        "metrics": {
            "days_gap": days_gap,
            "progress_delta": round(progress_delta, 2),
            "deviation": round(deviation, 2),
        },
    }


def evaluate_indicator_d(
    project_id: int,
    reported_status: Optional[str],
    schedule_start_str: Optional[str] = None,
    schedule_end_str: Optional[str] = None,
) -> dict[str, Any]:
    with get_db_connection() as conn:
        evidence_rows = conn.execute(
            """
            SELECT id, trust_weight, ai_detections_json, metadata_status, visual_summary, created_at
            FROM evidences
            WHERE project_id = ?
            ORDER BY id DESC
            """,
            (project_id,),
        ).fetchall()

    if not evidence_rows:
        return {
            "indicator": "D",
            "name": "Laporan vs Realitas Visual",
            "points": 0,
            "max_points": 20,
            "status": "insufficient_data",
            "explanation": "Belum ada laporan bukti visual atau foto lapangan yang diverifikasi dari masyarakat.",
            "metrics": {
                "evidence_count": 0,
                "severe_discrepancy": False,
                "damage_detections": 0,
                "equipment_detections": 0,
                "max_trust_weight": 0.0,
                "avg_trust_weight": 0.0,
                "has_conflict": False,
            },
        }

    total_damage_detections = 0
    total_equipment_detections = 0
    max_trust = 0.0
    sum_trust = 0.0
    detected_damage_classes: set[str] = set()
    detected_equipment_classes: set[str] = set()

    n_evidence = len(evidence_rows)
    damage_evidence_count = 0
    equip_evidence_count = 0
    clean_high_trust_count = 0
    weighted_damage_sum = 0.0

    for row in evidence_rows:
        tw = float(row["trust_weight"] or 0.35)
        sum_trust += tw
        if tw > max_trust:
            max_trust = tw

        damages_here = 0
        equip_here = 0
        raw_ai = row["ai_detections_json"]
        if raw_ai:
            try:
                ai_data = json.loads(raw_ai)
                counts = ai_data.get("counts_by_class", {})
                damages_here = counts.get("jalan_berlubang", 0) + counts.get("jalan_retak", 0)
                equip_here = counts.get("alat_excavator", 0) + counts.get("alat_roller", 0)
                total_damage_detections += damages_here
                total_equipment_detections += equip_here
                if counts.get("jalan_berlubang", 0) > 0:
                    detected_damage_classes.add("jalan berlubang")
                if counts.get("jalan_retak", 0) > 0:
                    detected_damage_classes.add("jalan retak")
                if counts.get("alat_excavator", 0) > 0:
                    detected_equipment_classes.add("excavator")
                if counts.get("alat_roller", 0) > 0:
                    detected_equipment_classes.add("roller/stoom")
            except Exception:
                pass

        if damages_here > 0:
            damage_evidence_count += 1
            weighted_damage_sum += tw
        elif equip_here > 0:
            equip_evidence_count += 1
        elif tw >= 0.70:
            clean_high_trust_count += 1

    avg_trust = sum_trust / n_evidence if n_evidence > 0 else 0.0
    damage_str = ", ".join(sorted(detected_damage_classes)) if detected_damage_classes else "kerusakan jalan"
    equip_str = ", ".join(sorted(detected_equipment_classes)) if detected_equipment_classes else "alat berat"

    # Deteksi konflik temuan antar-bukti (misal ada kerusakan vs ada alat berat/kondisi normal terverifikasi)
    has_conflict = False
    conflict_desc = ""
    if n_evidence > 1 and damage_evidence_count > 0:
        if equip_evidence_count > 0:
            has_conflict = True
            conflict_desc = f"terdeteksi {total_damage_detections} titik {damage_str} namun bukti lain mendeteksi {total_equipment_detections} unit alat berat aktif ({equip_str})"
        elif clean_high_trust_count > 0:
            has_conflict = True
            conflict_desc = f"terdeteksi {total_damage_detections} titik {damage_str} namun bukti terverifikasi GPS lain menunjukkan kondisi jalan normal"

    today = date.today()
    status_lower = (reported_status or "").lower()
    is_claimed_done = "selesai" in status_lower or "pho" in status_lower

    end_date = None
    if schedule_end_str:
        try:
            end_date = datetime.strptime(schedule_end_str, "%Y-%m-%d").date()
        except Exception:
            pass

    start_date = None
    if schedule_start_str:
        try:
            start_date = datetime.strptime(schedule_start_str, "%Y-%m-%d").date()
        except Exception:
            pass

    is_past_end = (end_date is not None and today >= end_date)
    is_active_window = (
        (start_date is not None and end_date is not None and start_date <= today <= end_date)
        or ("pengerjaan" in status_lower or "pelaksanaan" in status_lower)
    )

    if is_claimed_done or is_past_end:
        if has_conflict:
            # Konflik temuan lapangan: kurangi poin dan tandai transparan untuk tinjauan manusia
            points = min(10, max(5, int(round(8 * (weighted_damage_sum / sum_trust)))))
            status = "review_required"
            explanation = (
                f"Terdapat perbedaan temuan lapangan dari {n_evidence} bukti foto warga (bobot rata-rata {avg_trust:.2f}): "
                f"{conflict_desc}. Poin anomali visual disesuaikan ke {points}/20 dan memerlukan peninjauan langsung petugas audit."
            )
        elif total_damage_detections > 0:
            if n_evidence >= 2 and damage_evidence_count >= 2:
                # Konsensus multi-bukti: penguatan konsensus hingga batas maksimal 20 poin
                points = min(20, max(15, int(round(20 * min(1.0, weighted_damage_sum / 1.5)))))
                status = "review_required"
                explanation = (
                    f"Konsensus multi-bukti: {damage_evidence_count} dari {n_evidence} foto warga secara konsisten mendeteksi "
                    f"{total_damage_detections} titik {damage_str} pada proyek yang melewati jadwal kontrak (bobot rata-rata {avg_trust:.2f}). "
                    f"Penguatan konsensus visual memberikan indikasi deviasi maksimal."
                )
            else:
                base_points = 20 if total_damage_detections >= 2 else 15
                points = min(20, max(5, int(round(base_points * max_trust))))
                status = "review_required"
                explanation = (
                    f"Terdeteksi {total_damage_detections} titik {damage_str} pada {n_evidence} foto warga "
                    f"(bobot rata-rata {avg_trust:.2f}, bobot tertinggi {max_trust:.2f}). Kondisi ini tidak selaras dengan fase proyek "
                    f"yang melewati jadwal akhir atau dilaporkan selesai."
                )
        else:
            points = 0
            status = "consistent"
            explanation = (
                f"Hasil pemindaian konsensus terhadap {n_evidence} foto warga (bobot rata-rata {avg_trust:.2f}) tidak mendeteksi "
                f"kerusakan jalan pada fase akhir/penyelesaian. Kondisi visual selaras dengan pelaporan resmi."
            )
    elif is_active_window:
        if has_conflict:
            points = 5
            status = "review_required"
            explanation = (
                f"Terdapat perbedaan temuan lapangan pada {n_evidence} bukti foto warga (bobot rata-rata {avg_trust:.2f}): "
                f"{conflict_desc}. Peninjauan lapangan disarankan untuk memastikan perbaikan jalan terlaksana."
            )
        elif total_equipment_detections > 0:
            points = 0
            status = "consistent"
            explanation = (
                f"Aktivitas alat berat ({equip_str}) terkonfirmasi pada {n_evidence} foto warga (bobot rata-rata {avg_trust:.2f}), "
                f"konsisten dengan periode pelaksanaan kontrak yang sedang berjalan aktif."
            )
        elif total_damage_detections > 0:
            points = min(15, max(5, int(round(12 * avg_trust))))
            status = "review_required"
            explanation = (
                f"Terdeteksi {total_damage_detections} titik {damage_str} pada {n_evidence} foto warga (bobot rata-rata {avg_trust:.2f}) "
                f"pada masa pelaksanaan tanpa aktivitas alat berat. Perlu peninjauan progres lapangan."
            )
        else:
            if avg_trust >= 0.70:
                points = int(round(5 * avg_trust))
            else:
                points = 0
            status = "inconclusive"
            explanation = (
                f"Tidak terdeteksi aktivitas alat berat maupun kerusakan jalan pada {n_evidence} foto warga "
                f"(bobot rata-rata {avg_trust:.2f}). Sudut foto terbatas tidak membuktikan pekerjaan terhenti total."
            )
    else:
        if total_damage_detections > 0:
            points = min(12, int(round(10 * avg_trust)))
            status = "review_required"
            explanation = (
                f"Terdeteksi {total_damage_detections} titik {damage_str} pada {n_evidence} foto warga "
                f"(bobot rata-rata {avg_trust:.2f}) sebelum periode kontrak utama berjalan, berguna sebagai baseline pra-konstruksi."
            )
        else:
            points = 0
            status = "consistent"
            explanation = (
                f"Hasil analisis konsensus terhadap {n_evidence} foto warga (bobot rata-rata {avg_trust:.2f}) tidak menemukan anomali visual yang "
                f"bertentangan dengan rencana pengadaan."
            )

    return {
        "indicator": "D",
        "name": "Laporan vs Realitas Visual",
        "points": points,
        "max_points": 20,
        "status": status,
        "explanation": explanation,
        "metrics": {
            "evidence_count": n_evidence,
            "severe_discrepancy": (points >= 15),
            "damage_detections": total_damage_detections,
            "equipment_detections": total_equipment_detections,
            "max_trust_weight": round(max_trust, 2),
            "avg_trust_weight": round(avg_trust, 2),
            "has_conflict": has_conflict,
        },
    }


def evaluate_indicator_e(project_id: int) -> dict[str, Any]:
    with get_db_connection() as conn:
        versions = conn.execute(
            """
            SELECT version_number, budget_ceiling, schedule_start, schedule_end, change_summary
            FROM budget_versions
            WHERE project_id = ?
            ORDER BY version_number ASC
            """,
            (project_id,),
        ).fetchall()

    if len(versions) <= 1:
        return {
            "indicator": "E",
            "name": "Perubahan Mendadak",
            "points": 0,
            "max_points": 10,
            "status": "consistent",
            "explanation": "Data anggaran dan jadwal masih merupakan versi awal tanpa catatan revisi.",
            "metrics": {"version_count": len(versions)},
        }

    v_first = versions[0]
    v_last = versions[-1]

    p_first = float(v_first["budget_ceiling"] or 0.0)
    p_last = float(v_last["budget_ceiling"] or 0.0)
    pagu_diff_pct = abs(p_last - p_first) / p_first * 100.0 if p_first > 0 else 0.0

    schedule_changed = (v_first["schedule_end"] != v_last["schedule_end"])

    if pagu_diff_pct > 15.0 or schedule_changed:
        points = 10
        status = "review_required"
        explanation = f"Terdapat penyesuaian signifikan antarversi (perubahan pagu {pagu_diff_pct:.1f}% atau pergeseran jadwal)."
    else:
        points = 5
        status = "consistent"
        explanation = f"Terdapat pembaruan data antarversi dengan penyesuaian nilai minor ({pagu_diff_pct:.1f}%)."

    return {
        "indicator": "E",
        "name": "Perubahan Mendadak",
        "points": points,
        "max_points": 10,
        "status": status,
        "explanation": explanation,
        "metrics": {
            "version_count": len(versions),
            "pagu_diff_pct": round(pagu_diff_pct, 2),
            "schedule_changed": schedule_changed,
        },
    }


def evaluate_project(project_id: int) -> dict[str, Any]:
    with get_db_connection() as conn:
        project = conn.execute(
            "SELECT * FROM projects WHERE id = ?",
            (project_id,),
        ).fetchone()

    if not project:
        raise ValueError(f"Project dengan ID {project_id} tidak ditemukan.")

    klpd_id = project["klpd_id"] if "klpd_id" in project.keys() else None
    ind_a = evaluate_indicator_a(
        budget_ceiling=int(project["budget_ceiling"]),
        region=str(project["region"]),
        project_id=project_id,
        klpd_id=klpd_id,
    )
    ind_b = evaluate_indicator_b(
        schedule_end_str=project["schedule_end"],
        reported_status=project["reported_status"],
    )
    ind_c = evaluate_indicator_c(project_id=project_id)
    ind_d = evaluate_indicator_d(
        project_id=project_id,
        reported_status=project["reported_status"],
        schedule_start_str=project["schedule_start"],
        schedule_end_str=project["schedule_end"],
    )
    ind_e = evaluate_indicator_e(project_id=project_id)

    indicators = [ind_a, ind_b, ind_c, ind_d, ind_e]
    total_score = sum(int(item["points"]) for item in indicators)
    total_score = max(0, min(100, total_score))

    if total_score >= 80:
        score_category = "Prioritas Pemeriksaan"
    elif total_score >= 60:
        score_category = "Anomali"
    elif total_score >= 30:
        score_category = "Perlu Diperhatikan"
    else:
        score_category = "Normal"

    all_insufficient = all(item["status"] == "insufficient_data" for item in indicators)
    any_review = any(item["status"] == "review_required" for item in indicators)

    if all_insufficient:
        review_label = "insufficient_data"
    elif any_review or total_score >= 30:
        review_label = "review_required"
    else:
        review_label = "consistent"

    with get_db_connection() as conn:
        evidence_count_row = conn.execute(
            "SELECT COUNT(*) as cnt FROM evidences WHERE project_id = ?",
            (project_id,),
        ).fetchone()
        evidence_count = int(evidence_count_row["cnt"]) if evidence_count_row else 0

    if total_score >= 60 or evidence_count > 0:
        priority_tier = "high_priority"
    else:
        priority_tier = "passive_monitoring"

    reasons: list[str] = []
    for item in indicators:
        if item["points"] > 0:
            reasons.append(item["explanation"])
    if not reasons:
        explanation_summary = f"Skor anomali {total_score}/100 ({score_category}). Data pengadaan terpantau konsisten dengan parameter umum."
    else:
        explanation_summary = f"Skor anomali {total_score}/100 ({score_category}). Indikasi perhatian: " + " ".join(reasons)

    indicators_json = json.dumps(indicators, ensure_ascii=False)
    now_iso = current_iso_time()

    with get_db_connection() as conn:
        # Cek penilaian terakhir untuk mencegah log duplikat jika skor dan label tidak berubah
        last_assessment = conn.execute(
            """
            SELECT total_score, score_category, review_label
            FROM anomaly_assessments
            WHERE project_id = ?
            ORDER BY id DESC LIMIT 1
            """,
            (project_id,),
        ).fetchone()

        is_score_changed = True
        if last_assessment:
            if (
                last_assessment["total_score"] == total_score
                and last_assessment["score_category"] == score_category
                and last_assessment["review_label"] == review_label
            ):
                is_score_changed = False

        conn.execute(
            """
            INSERT INTO anomaly_assessments (
                project_id, total_score, score_category, review_label,
                indicators_breakdown_json, explanation_summary, calculated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                project_id,
                total_score,
                score_category,
                review_label,
                indicators_json,
                explanation_summary,
                now_iso,
            ),
        )

        conn.execute(
            """
            UPDATE projects SET
                priority_tier = ?,
                updated_at = ?
            WHERE id = ?
            """,
            (priority_tier, now_iso, project_id),
        )

        if is_score_changed:
            record_audit_log(
                event_type="ASSESSMENT_CALCULATED",
                project_id=project_id,
                summary=f"Penilaian anomali proyek {project['kode_rup']} dihitung: Skor {total_score} ({score_category})",
                details={
                    "total_score": total_score,
                    "category": score_category,
                    "review_label": review_label,
                    "priority_tier": priority_tier,
                },
                conn=conn,
            )

    return {
        "project_id": project_id,
        "kode_rup": project["kode_rup"],
        "project_name": project["project_name"],
        "total_score": total_score,
        "score_category": score_category,
        "review_label": review_label,
        "priority_tier": priority_tier,
        "explanation_summary": explanation_summary,
        "indicators": indicators,
    }


def evaluate_all_projects() -> list[dict[str, Any]]:
    with get_db_connection() as conn:
        rows = conn.execute("SELECT id FROM projects").fetchall()
    results = []
    for r in rows:
        results.append(evaluate_project(int(r["id"])))
    return results
