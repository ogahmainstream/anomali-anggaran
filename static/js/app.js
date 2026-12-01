const LABEL_MAPPING_JS = {
  review_required: 'Perlu Tinjauan',
  insufficient_data: 'Data Belum Tersedia',
  consistent: 'Sesuai Data',
  inconclusive: 'Belum Dapat Disimpulkan',
  pending_human_verification: 'Menunggu Tinjauan Manusia',
  confirmed_data_discrepancy: 'Discrepancy Terkonfirmasi',
  corrected_discrepancy: 'Discrepancy Telah Dikoreksi',
  high_priority: 'Prioritas Komputasi Tinggi',
  passive_monitoring: 'Pemantauan Rutin',
  geocoded_area: 'Titik Wilayah Otomatis (OSM)',
  verified_gps: 'GPS Terverifikasi Lapangan',
  unknown: 'Lokasi Belum Terpetakan',
  terverifikasi_spasial_dan_exif: 'GPS & Metadata Foto Lengkap',
  terverifikasi_spasial: 'Lokasi GPS Cocok (Tanpa EXIF)',
  lokasi_jauh_perlu_tinjauan: 'Lokasi GPS Jauh dari Proyek',
  metadata_tidak_lengkap: 'Tanpa GPS & Metadata EXIF',
  SYNC_NEW_PROJECT: 'Proyek Baru Masuk',
  ASSESSMENT_CALCULATED: 'Skor Anomali Diperbarui',
  EVIDENCE_SUBMITTED: 'Bukti Foto Warga Masuk',
  AI_VISION_ANALYZED: 'Analisis AI Vision Selesai',
  CITIZEN_CORRECTION_SUBMITTED: 'Koreksi Data Warga',
  SYNC_VERSION_CHANGE: 'Perubahan Versi Anggaran',
  VERSION_CHANGE: 'Perubahan Versi Anggaran',
  SCHEDULE_TRIGGER: 'Pemicu Jadwal Otomatis',
  SYNC_ERROR: 'Kendala Sinkronisasi',
  SYNC_WARN: 'Peringatan Sinkronisasi',
  SYNC_COMPLETED: 'Sinkronisasi SiRUP Selesai',
  MANUAL_EVIDENCE_CHECK: 'Pemeriksaan Bukti Visual',
  MANUAL_DEEP_ANALYSIS: 'Analisis Mendalam 5 Indikator',
};

function formatLabelJs(code) {
  if (!code) return 'Belum ditentukan';
  return LABEL_MAPPING_JS[code] || code;
}

function formatRupiahJs(number) {
  if (number === null || number === undefined) return 'Rp 0';
  return 'Rp ' + Math.round(number).toString().replace(/\B(?=(\d{3})+(?!\d))/g, '.');
}

function formatDateTimeWib(isoStr) {
  if (!isoStr) return 'Belum tersedia';
  try {
    const cleanIso = isoStr.endsWith('Z') ? isoStr : (isoStr.includes('+') ? isoStr : isoStr + 'Z');
    const d = new Date(cleanIso);
    if (isNaN(d.getTime())) return isoStr;
    const months = [
      'Januari', 'Februari', 'Maret', 'April', 'Mei', 'Juni',
      'Juli', 'Agustus', 'September', 'Oktober', 'November', 'Desember'
    ];
    const utc = d.getTime() + (d.getTimezoneOffset() * 60000);
    const wib = new Date(utc + (3600000 * 7));
    const day = wib.getDate();
    const month = months[wib.getMonth()];
    const year = wib.getFullYear();
    const hours = String(wib.getHours()).padStart(2, '0');
    const minutes = String(wib.getMinutes()).padStart(2, '0');
    return `${day} ${month} ${year}, ${hours}:${minutes} WIB`;
  } catch (e) {
    return isoStr;
  }
}

function getScoreCategoryColor(score) {
  if (score >= 80) return '#8B1A1A';
  if (score >= 60) return '#B8432F';
  if (score >= 30) return '#C4890F';
  return '#2D7A4F';
}

function initMainMap(mapElementId, points) {
  const mapEl = document.getElementById(mapElementId);
  if (!mapEl || typeof L === 'undefined') return;

  const defaultCenter = [-6.9175, 107.6191];
  const map = L.map(mapElementId, {
    scrollWheelZoom: false,
  }).setView(defaultCenter, 9);

  L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', {
    attribution: '&copy; <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener">OpenStreetMap</a> kontributor',
    maxZoom: 18,
    opacity: 1,
  }).addTo(map);

  const validPoints = points.filter((p) => p.latitude !== null && p.longitude !== null && !isNaN(p.latitude) && !isNaN(p.longitude));
  const coordGroups = {};

  validPoints.forEach((p) => {
    const key = `${p.latitude.toFixed(6)},${p.longitude.toFixed(6)}`;
    if (!coordGroups[key]) coordGroups[key] = [];
    coordGroups[key].push(p);
  });

  const markers = [];

  Object.keys(coordGroups).forEach((key) => {
    const group = coordGroups[key];
    const n = group.length;
    const radius = 0.004; // Sekitar 400 meter

    group.forEach((p, idx) => {
      let renderLat = p.latitude;
      let renderLon = p.longitude;

      if (n > 1) {
        const angle = (2 * Math.PI * idx) / n;
        renderLat = p.latitude + (radius * Math.cos(angle));
        renderLon = p.longitude + (radius * Math.sin(angle));
      }

      const color = getScoreCategoryColor(p.total_score);
      const marker = L.circleMarker([renderLat, renderLon], {
        radius: 8,
        fillColor: color,
        color: '#FFFFFF',
        weight: 2,
        opacity: 1,
        fillOpacity: 0.9,
      }).addTo(map);

      const textColor = p.total_score >= 30 && p.total_score < 60 ? '#1A1A1A' : '#FFFFFF';
      const popupHtml = `
        <div style="font-family: inherit; font-size: 13px; max-width: 260px; line-height: 1.4;">
          <div style="font-family: 'Source Serif 4', Georgia, serif; font-size: 15px; font-weight: 700; color: #1B3A5C; margin-bottom: 4px;">
            ${escapeHtml(p.project_name)}
          </div>
          <div style="color: #5C5C5C; font-size: 12px; margin-bottom: 4px;">
            ${escapeHtml(p.opd_name)} (${escapeHtml(p.region || '')})
          </div>
          <div style="font-weight: 600; color: #1A1A1A; margin-bottom: 4px;">
            Pagu: ${formatRupiahJs(p.budget_ceiling)}
          </div>
          <div style="margin-bottom: 8px;">
            <span style="display: inline-block; background-color: ${color}; color: ${textColor}; font-size: 11px; font-weight: 600; padding: 2px 6px; border-radius: 4px;">
              Skor: ${p.total_score}/100 (${escapeHtml(p.score_category)})
            </span>
          </div>
          <div>
            <a href="/proyek/${p.kode_rup}" style="color: #1B3A5C; font-weight: 600; text-decoration: underline;">
              Buka Rincian Kasus 5W+1H &rarr;
            </a>
          </div>
        </div>
      `;

      marker.bindPopup(popupHtml);
      markers.push(marker);
    });
  });

  if (markers.length > 0) {
    const featureGroup = L.featureGroup(markers);
    map.fitBounds(featureGroup.getBounds(), { padding: [32, 32], maxZoom: 12 });
  }
}

function initDetailMiniMap(mapElementId, lat, lon, title) {
  const mapEl = document.getElementById(mapElementId);
  if (!mapEl || typeof L === 'undefined' || !lat || !lon) return;

  const map = L.map(mapElementId, {
    scrollWheelZoom: false,
    zoomControl: true,
  }).setView([lat, lon], 13);

  L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', {
    attribution: '&copy; <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener">OpenStreetMap</a>',
    maxZoom: 18,
    opacity: 1,
  }).addTo(map);

  const marker = L.circleMarker([lat, lon], {
    radius: 9,
    fillColor: '#1B3A5C',
    color: '#FFFFFF',
    weight: 2,
    opacity: 1,
    fillOpacity: 0.9,
  }).addTo(map);

  marker.bindPopup(`<strong style="font-size: 12px;">${escapeHtml(title)}</strong>`).openPopup();
}

function initRegionSelector(selectId) {
  const select = document.getElementById(selectId);
  if (!select) return;

  select.addEventListener('change', () => {
    const val = select.value.trim();
    if (val) {
      window.location.href = `/?klpd_id=${encodeURIComponent(val)}`;
    } else {
      window.location.href = '/';
    }
  });
}


function initCorrectionForm(formId, feedbackId, listContainerId, kodeRup) {
  const form = document.getElementById(formId);
  const feedback = document.getElementById(feedbackId);
  const listContainer = document.getElementById(listContainerId);
  if (!form) return;

  form.addEventListener('submit', async (e) => {
    e.preventDefault();
    const submitBtn = form.querySelector('button[type="submit"]');
    if (submitBtn) submitBtn.disabled = true;

    const correctionType = document.getElementById('correction_type')?.value || 'Lainnya';
    const description = document.getElementById('description')?.value || '';
    const referenceNote = document.getElementById('reference_note')?.value || '';

    if (feedback) {
      feedback.className = 'text-xs text-[#1B3A5C] mb-3';
      feedback.textContent = 'Mengirimkan laporan koreksi ke audit log...';
      feedback.classList.remove('hidden');
    }

    try {
      const res = await fetch(`/api/projects/${kodeRup}/corrections`, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
        },
        body: JSON.stringify({
          correction_type: correctionType,
          description: description,
          reference_note: referenceNote ? referenceNote : null,
        }),
      });

      const data = await res.json();
      if (res.ok && data.status === 'success') {
        if (feedback) {
          feedback.className = 'text-xs font-semibold text-[#2D7A4F] mb-3';
          feedback.textContent = 'Laporan koreksi data berhasil dicatat dalam audit log terbuka.';
        }
        form.reset();
        const correctionInput = document.getElementById('correction_type');
        const correctionBtn = document.getElementById('btn-correction-type');
        const correctionLabel = correctionBtn ? correctionBtn.querySelector('.custom-dropdown-label') : null;
        if (correctionInput) correctionInput.value = 'Koreksi Lokasi Geografis';
        if (correctionLabel) correctionLabel.textContent = 'Koreksi Lokasi Geografis (Kecamatan / Desa / Ruas)';

        if (listContainer) {
          const emptyState = listContainer.querySelector('.empty-corrections-placeholder');
          if (emptyState) emptyState.remove();

          const card = document.createElement('div');
          card.className = 'p-4 bg-white border border-[#D4D2CC] rounded-sm mb-3';
          card.innerHTML = `
            <div class="flex items-center justify-between mb-1 text-xs">
              <span class="font-bold text-[#1B3A5C]">${escapeHtml(correctionType)}</span>
              <span class="text-[#5C5C5C]">Baru saja diajukan</span>
            </div>
            <p class="text-xs text-[#1A1A1A] leading-relaxed mb-1">${escapeHtml(description)}</p>
            ${referenceNote ? `<div class="text-[11px] text-[#5C5C5C]">Referensi: ${escapeHtml(referenceNote)}</div>` : ''}
            <div class="mt-2 text-[11px] text-[#2D7A4F] font-semibold">Status: Dicatat dalam Audit Log Publik</div>
          `;
          listContainer.prepend(card);
        }
      } else {
        throw new Error(data.detail || data.message || 'Gagal mengirim koreksi.');
      }
    } catch (err) {
      if (feedback) {
        feedback.className = 'text-xs font-semibold text-[#B8432F] mb-3';
        feedback.textContent = 'Terjadi kesalahan: ' + err.message;
      }
    } finally {
      if (submitBtn) submitBtn.disabled = false;
    }
  });
}

function escapeHtml(text) {
  if (!text) return '';
  const div = document.createElement('div');
  div.textContent = text;
  return div.innerHTML;
}

function initEvidenceForm(formId, feedbackId, kodeRup) {
  const form = document.getElementById(formId);
  const feedback = document.getElementById(feedbackId);
  if (!form) return;

  const cameraInput = document.getElementById('evidence-photo-camera');
  const galleryInput = document.getElementById('evidence-photo-gallery');
  const selectedPhotoName = document.getElementById('selected-photo-name');
  const previewContainer = document.getElementById('photo-preview-container');
  const previewImg = document.getElementById('photo-preview');
  const clearPreviewBtn = document.getElementById('btn-clear-preview');
  const getGpsBtn = document.getElementById('btn-get-gps');
  const gpsStatus = document.getElementById('gps-status');
  const gpsLatInput = document.getElementById('gps-lat');
  const gpsLonInput = document.getElementById('gps-lon');
  const slider = document.getElementById('conf-threshold-slider');
  const sliderVal = document.getElementById('conf-threshold-val');
  const gallery = document.getElementById('evidence-gallery');
  const countBadge = document.getElementById('evidence-count-badge');
  const emptyPlaceholder = document.getElementById('evidence-empty-placeholder');

  let selectedFile = null;

  function isSupportedImageFile(file) {
    if (!file) return false;
    const allowedMime = ['image/jpeg', 'image/jpg', 'image/png', 'image/webp'];
    const mime = (file.type || '').toLowerCase();
    if (allowedMime.includes(mime)) return true;
    const name = (file.name || '').toLowerCase();
    return /\.(jpe?g|png|webp)$/.test(name);
  }

  function clearSelectedPhoto() {
    selectedFile = null;
    if (cameraInput) cameraInput.value = '';
    if (galleryInput) galleryInput.value = '';
    if (selectedPhotoName) {
      selectedPhotoName.textContent = 'Belum ada foto yang dipilih';
      selectedPhotoName.className = 'text-xs text-[#5C5C5C] truncate flex-1';
    }
    if (previewImg) previewImg.src = '#';
    if (previewContainer) previewContainer.classList.add('hidden');
  }

  function handlePhotoInputChange(sourceInput, otherInput, sourceLabel) {
    const file = sourceInput.files && sourceInput.files[0];
    if (!file) {
      return;
    }

    if (!isSupportedImageFile(file)) {
      sourceInput.value = '';
      if (feedback) {
        feedback.className = 'p-3 bg-red-50 border border-red-300 rounded-sm text-xs font-semibold text-[#B8432F] mb-3';
        feedback.textContent = 'Format foto tidak didukung. Harap pilih berkas gambar JPEG, PNG, atau WEBP.';
        feedback.classList.remove('hidden');
      }
      return;
    }

    if (otherInput) {
      otherInput.value = '';
    }

    selectedFile = file;

    if (feedback && (feedback.textContent.includes('Format foto') || feedback.textContent.includes('terlebih dahulu'))) {
      feedback.classList.add('hidden');
    }

    if (selectedPhotoName) {
      const sizeKb = Math.max(1, Math.round(file.size / 1024));
      selectedPhotoName.textContent = `${file.name} (${sizeKb} KB) - ${sourceLabel}`;
      selectedPhotoName.className = 'text-xs text-[#1B3A5C] font-semibold truncate flex-1';
    }

    if (previewContainer && previewImg) {
      const reader = new FileReader();
      reader.onload = (e) => {
        previewImg.src = e.target.result;
        previewContainer.classList.remove('hidden');
      };
      reader.readAsDataURL(file);
    }
  }

  if (cameraInput) {
    cameraInput.addEventListener('change', () => {
      handlePhotoInputChange(cameraInput, galleryInput, 'Kamera');
    });
  }

  if (galleryInput) {
    galleryInput.addEventListener('change', () => {
      handlePhotoInputChange(galleryInput, cameraInput, 'Galeri');
    });
  }

  if (clearPreviewBtn) {
    clearPreviewBtn.addEventListener('click', () => {
      clearSelectedPhoto();
    });
  }

  if (slider && sliderVal) {
    slider.addEventListener('input', () => {
      sliderVal.textContent = parseFloat(slider.value).toFixed(2);
    });
  }

  if (getGpsBtn && gpsStatus) {
    getGpsBtn.addEventListener('click', () => {
      if (!navigator.geolocation) {
        gpsStatus.textContent = 'Peramban tidak mendukung GPS.';
        gpsStatus.className = 'text-[11px] text-[#B8432F]';
        return;
      }
      gpsStatus.textContent = 'Mencari sinyal GPS perangkat...';
      gpsStatus.className = 'text-[11px] text-[#1B3A5C] animate-pulse';

      navigator.geolocation.getCurrentPosition(
        (pos) => {
          const lat = pos.coords.latitude;
          const lon = pos.coords.longitude;
          const acc = Math.round(pos.coords.accuracy);
          if (gpsLatInput) gpsLatInput.value = lat;
          if (gpsLonInput) gpsLonInput.value = lon;
          gpsStatus.textContent = `Tersimpan: ${lat.toFixed(5)}, ${lon.toFixed(5)} (±${acc}m)`;
          gpsStatus.className = 'text-[11px] text-[#2D7A4F] font-semibold';
        },
        (err) => {
          let msg = 'Gagal mengakses GPS.';
          if (err.code === 1) msg = 'Izin akses lokasi tidak diizinkan oleh pengguna.';
          else if (err.code === 2) msg = 'Posisi perangkat tidak dapat ditentukan.';
          else if (err.code === 3) msg = 'Permintaan lokasi melebihi batas waktu.';
          gpsStatus.textContent = msg;
          gpsStatus.className = 'text-[11px] text-[#B8432F]';
        },
        { enableHighAccuracy: true, timeout: 10000, maximumAge: 0 }
      );
    });
  }

  form.addEventListener('submit', async (e) => {
    e.preventDefault();

    if (!selectedFile) {
      if (feedback) {
        feedback.className = 'p-3 bg-amber-50 border border-amber-300 rounded-sm text-xs font-semibold text-amber-900 mb-3';
        feedback.textContent = 'Silakan ambil foto dari kamera atau pilih foto dari galeri terlebih dahulu.';
        feedback.classList.remove('hidden');
      }
      return;
    }

    const submitBtn = document.getElementById('btn-submit-evidence') || form.querySelector('button[type="submit"]');
    if (submitBtn) {
      submitBtn.disabled = true;
      submitBtn.innerHTML = '<span class="inline-block animate-pulse">Mengunggah & menganalisis via YOLOv8 CPU...</span>';
    }

    if (feedback) {
      feedback.className = 'p-3 bg-blue-50 border border-blue-200 rounded-sm text-xs text-[#1B3A5C] mb-3';
      feedback.textContent = 'Memverifikasi integritas file, metadata EXIF, dan memproses AI Vision...';
      feedback.classList.remove('hidden');
    }

    try {
      const formData = new FormData(form);
      formData.set('photo', selectedFile, selectedFile.name || 'bukti_lapangan.jpg');
      const submittedNote = (formData.get('reporter_note') || '').toString().trim();
      const res = await fetch(`/api/projects/${kodeRup}/evidences`, {
        method: 'POST',
        body: formData,
      });

      const data = await res.json();

      if (res.status === 201 && data.status === 'success') {
        if (feedback) {
          feedback.className = 'p-3 bg-emerald-50 border border-emerald-300 rounded-sm text-xs font-semibold text-[#2D7A4F] mb-3';
          feedback.textContent = `Bukti visual #${data.evidence_id} berhasil diproses. ${data.ai_analysis?.visual_summary || ''}`;
        }

        form.reset();
        clearSelectedPhoto();
        if (gpsStatus) {
          gpsStatus.textContent = 'Belum diambil';
          gpsStatus.className = 'text-[11px] text-[#5C5C5C]';
        }
        if (gpsLatInput) gpsLatInput.value = '';
        if (gpsLonInput) gpsLonInput.value = '';
        if (sliderVal) sliderVal.textContent = '0.25';

        if (countBadge) {
          const currentCount = parseInt(countBadge.textContent || '0', 10);
          countBadge.textContent = currentCount + 1;
        }

        if (emptyPlaceholder) emptyPlaceholder.remove();

        // 1. Masukkan kartu bukti baru ke galeri dengan waktu WIB dan label ramah
        if (gallery) {
          const newCard = document.createElement('div');
          newCard.className = 'p-4 sm:p-5 bg-white border border-[#D4D2CC] rounded-sm shadow-sm space-y-4';
          const aiSummary = data.ai_analysis?.visual_summary || 'Pemindaian visual selesai.';
          const noteVal = (data.reporter_note !== undefined && data.reporter_note !== null)
            ? data.reporter_note
            : submittedNote;
          const noteText = noteVal
            ? `<div class="text-[#5C5C5C]">Catatan Warga: <span class="text-[#1A1A1A] italic">"${escapeHtml(noteVal)}"</span></div>`
            : '';
          const formattedServerTime = formatDateTimeWib(data.server_received_timestamp);
          const formattedMetadataStatus = formatLabelJs(data.metadata_status);

          newCard.innerHTML = `
            <div class="flex flex-wrap items-center justify-between gap-2 border-b border-[#D4D2CC] pb-2 text-xs">
              <div class="flex flex-wrap items-center gap-2">
                <span class="font-bold text-[#1B3A5C]">Bukti #${data.evidence_id} (Baru Saja)</span>
                <span class="px-2 py-0.5 rounded text-[11px] font-semibold bg-emerald-100 text-[#2D7A4F] border border-emerald-300">
                  ${escapeHtml(formattedMetadataStatus)}
                </span>
                <span class="px-2 py-0.5 rounded text-[11px] font-mono bg-stone-100 text-slate-800 border border-stone-200">
                  Bobot Kepercayaan: ${Math.round(data.trust_weight * 100)}% (${data.trust_weight})
                </span>
              </div>
              <div class="font-mono text-[11px] text-[#5C5C5C]" title="SHA-256: ${escapeHtml(data.file_hash_sha256)}">
                Hash: ${escapeHtml(data.file_hash_sha256.substring(0, 16))}...
              </div>
            </div>

            <div class="grid grid-cols-1 md:grid-cols-2 gap-4 items-start">
              <div class="space-y-1">
                <div class="text-[11px] font-bold text-[#1B3A5C] uppercase tracking-wider">Foto Asli Warga</div>
                <div class="border border-[#D4D2CC] rounded-sm overflow-hidden bg-slate-100">
                  <a href="${data.url_original}" target="_blank" rel="noopener noreferrer">
                    <img src="${data.url_original}" alt="Foto Asli" class="w-full max-h-64 object-contain mx-auto">
                  </a>
                </div>
              </div>

              <div class="space-y-1">
                <div class="text-[11px] font-bold text-[#B8432F] uppercase tracking-wider">Hasil Anotasi AI Vision (YOLOv8)</div>
                <div class="border border-[#D4D2CC] rounded-sm overflow-hidden bg-slate-100">
                  <a href="${data.url_annotated}" target="_blank" rel="noopener noreferrer">
                    <img src="${data.url_annotated}" alt="Hasil AI" class="w-full max-h-64 object-contain mx-auto">
                  </a>
                </div>
              </div>
            </div>

            <div class="p-3 bg-[#FAFAF8] border border-[#D4D2CC] rounded-sm text-xs space-y-1.5">
              <div class="font-semibold text-[#1B3A5C]">
                Temuan AI: <span class="font-normal text-[#1A1A1A]">${escapeHtml(aiSummary)}</span>
              </div>
              ${noteText}
            </div>

            <div class="grid grid-cols-1 sm:grid-cols-3 gap-2 text-[11px] text-[#5C5C5C] bg-[#F0EFEB] p-2.5 rounded-sm">
              <div>
                <span class="font-semibold text-slate-700">Waktu EXIF Foto:</span>
                <div class="font-mono text-slate-800">${escapeHtml(data.exif_capture_timestamp || 'Tidak tersedia di berkas')}</div>
              </div>
              <div>
                <span class="font-semibold text-slate-700">Waktu Diterima Server:</span>
                <div class="font-mono text-slate-800">${escapeHtml(formattedServerTime)}</div>
              </div>
              <div>
                <span class="font-semibold text-slate-700">Jarak Spasial:</span>
                <div class="font-mono text-slate-800">${data.distance_km !== null ? data.distance_km + ' km ke koordinat proyek' : 'Tidak dihitung'}</div>
              </div>
            </div>
          `;
          gallery.prepend(newCard);
        }

        // 2. Sinkronisasi penuh elemen halaman detail tanpa refresh
        if (data.new_anomaly_assessment) {
          const ass = data.new_anomaly_assessment;
          const newScore = ass.total_score;
          const newCat = ass.score_category;
          const newReview = ass.review_label;
          const newSummary = ass.explanation_summary;

          // A. Skor promimen di panel kanan
          const scoreValEl = document.getElementById('project-score-val');
          const scoreCatEl = document.getElementById('project-score-cat');
          if (scoreValEl) {
            scoreValEl.innerHTML = `${newScore}<span class="text-base text-[#5C5C5C] font-normal">/100</span>`;
            scoreValEl.className = `text-3xl sm:text-4xl font-bold font-sans mt-1 ${
              newScore >= 80 ? 'text-[#8B1A1A]' : newScore >= 60 ? 'text-[#B8432F]' : newScore >= 30 ? 'text-[#C4890F]' : 'text-[#2D7A4F]'
            }`;
          }
          if (scoreCatEl) {
            scoreCatEl.textContent = newCat;
          }

          // B. Badge Skor & Status di Header Kasus
          const headerScoreCatEl = document.getElementById('project-header-score-cat');
          if (headerScoreCatEl) {
            headerScoreCatEl.textContent = newCat;
            headerScoreCatEl.className = `px-2.5 py-0.5 rounded text-xs font-bold ${
              newScore >= 80 ? 'bg-[#8B1A1A] text-white' : newScore >= 60 ? 'bg-[#B8432F] text-white' : newScore >= 30 ? 'bg-[#C4890F] text-stone-900' : 'bg-[#2D7A4F] text-white'
            }`;
          }

          const reviewBadgeEl = document.getElementById('project-review-badge');
          if (reviewBadgeEl) {
            reviewBadgeEl.textContent = `Status Tinjauan: ${formatLabelJs(newReview)}`;
          }

          // C. Kotak Kesimpulan Penilaian Sistem
          const conclusionEl = document.getElementById('system-conclusion-text');
          if (conclusionEl) {
            conclusionEl.textContent = newSummary;
          }

          // D. Kartu Indikator D pada Breakdown 5 Indikator
          const indCardD = document.getElementById('indicator-card-D');
          if (indCardD && ass.indicators_breakdown) {
            const indD = ass.indicators_breakdown.find((item) => item.indicator === 'D');
            if (indD) {
              const pointsEl = indCardD.querySelector('.indicator-points');
              if (pointsEl) {
                pointsEl.textContent = `Poin: ${indD.points} / ${indD.max_points}`;
                pointsEl.className = `indicator-points font-mono text-xs sm:text-sm font-bold ${
                  indD.points > 0 ? 'text-[#B8432F]' : 'text-slate-600'
                }`;
              }

              const badgeEl = indCardD.querySelector('.indicator-status-badge');
              if (badgeEl) {
                badgeEl.textContent = formatLabelJs(indD.status);
                badgeEl.className = `indicator-status-badge text-xs font-mono px-2 py-0.5 rounded border ${
                  indD.status === 'review_required'
                    ? 'bg-red-100 text-[#B8432F] border-red-300 font-bold'
                    : indD.status === 'consistent'
                    ? 'bg-emerald-100 text-[#2D7A4F] border-emerald-300'
                    : 'bg-stone-100 text-stone-600 border-stone-300'
                }`;
              }

              const explEl = indCardD.querySelector('.indicator-explanation');
              if (explEl) {
                explEl.textContent = indD.explanation;
              }

              if (indD.points > 0) {
                indCardD.className = 'p-4 border rounded-sm border-red-200 bg-red-50/40';
              } else {
                indCardD.className = 'p-4 border rounded-sm border-[#D4D2CC] bg-[#FAFAF8]';
              }
            }
          }
        }
      } else if (res.status === 409) {
        if (feedback) {
          feedback.className = 'p-3 bg-amber-50 border border-amber-300 rounded-sm text-xs font-semibold text-amber-900 mb-3';
          feedback.textContent = data.detail || 'Foto identik dengan hash SHA-256 ini sudah pernah tercatat pada proyek ini (Anti-Duplikasi Aktif).';
        }
      } else {
        throw new Error(data.detail || data.message || 'Gagal memproses bukti foto.');
      }
    } catch (err) {
      if (feedback) {
        feedback.className = 'p-3 bg-red-50 border border-red-300 rounded-sm text-xs font-semibold text-[#B8432F] mb-3';
        feedback.textContent = 'Terjadi kesalahan: ' + err.message;
      }
    } finally {
      if (submitBtn) {
        submitBtn.disabled = false;
        submitBtn.innerHTML = 'Kirim Bukti & Analisis AI Vision';
      }
    }
  });
}

function initCustomDropdowns() {
  const containers = document.querySelectorAll('.custom-dropdown-container');
  containers.forEach((container) => {
    if (container.dataset.dropdownInit === 'true') return;
    container.dataset.dropdownInit = 'true';

    const btn = container.querySelector('.custom-dropdown-btn');
    const menu = container.querySelector('.custom-dropdown-menu');
    const hiddenInput = container.querySelector('input[type="hidden"]');
    const labelSpan = container.querySelector('.custom-dropdown-label');
    const options = container.querySelectorAll('.custom-dropdown-option');

    if (!btn || !menu || !hiddenInput) return;

    function openMenu() {
      document.querySelectorAll('.custom-dropdown-menu:not(.hidden)').forEach((m) => {
        if (m !== menu) {
          m.classList.add('hidden');
          const siblingBtn = m.parentElement ? m.parentElement.querySelector('.custom-dropdown-btn') : null;
          if (siblingBtn) siblingBtn.setAttribute('aria-expanded', 'false');
        }
      });
      menu.classList.remove('hidden');
      btn.setAttribute('aria-expanded', 'true');
    }

    function closeMenu() {
      menu.classList.add('hidden');
      btn.setAttribute('aria-expanded', 'false');
    }

    btn.addEventListener('click', (e) => {
      e.preventDefault();
      const isExpanded = btn.getAttribute('aria-expanded') === 'true';
      if (isExpanded) {
        closeMenu();
      } else {
        openMenu();
      }
    });

    options.forEach((opt) => {
      opt.addEventListener('click', (e) => {
        e.preventDefault();
        const val = opt.getAttribute('data-value') || '';
        hiddenInput.value = val;
        if (labelSpan) {
          labelSpan.textContent = opt.textContent.trim();
        }
        options.forEach((o) => {
          o.classList.remove('bg-blue-50', 'text-[#1B3A5C]', 'font-semibold');
        });
        opt.classList.add('bg-blue-50', 'text-[#1B3A5C]', 'font-semibold');
        closeMenu();
        btn.focus();

        if (hiddenInput.id === 'select-region') {
          if (val) {
            window.location.href = `/?klpd_id=${encodeURIComponent(val)}`;
          } else {
            window.location.href = '/';
          }
        }
      });

      opt.addEventListener('keydown', (e) => {
        if (e.key === 'Enter' || e.key === ' ') {
          e.preventDefault();
          opt.click();
        }
      });
    });

    btn.addEventListener('keydown', (e) => {
      if (e.key === 'Escape') {
        closeMenu();
      } else if (e.key === 'ArrowDown') {
        e.preventDefault();
        openMenu();
        const firstOpt = menu.querySelector('.custom-dropdown-option');
        if (firstOpt) firstOpt.focus();
      }
    });

    if (menu && typeof menu.addEventListener === 'function') {
      menu.addEventListener('keydown', (e) => {
        if (e.key === 'Escape') {
          closeMenu();
          btn.focus();
        }
      });
    }
  });

  if (!window._dropdownGlobalClickAttached) {
    window._dropdownGlobalClickAttached = true;
    document.addEventListener('click', (e) => {
      document.querySelectorAll('.custom-dropdown-container').forEach((container) => {
        if (!container.contains(e.target)) {
          const menu = container.querySelector('.custom-dropdown-menu');
          const btn = container.querySelector('.custom-dropdown-btn');
          if (menu && !menu.classList.contains('hidden')) {
            menu.classList.add('hidden');
          }
          if (btn) btn.setAttribute('aria-expanded', 'false');
        }
      });
    });

    document.addEventListener('keydown', (e) => {
      if (e.key === 'Escape') {
        document.querySelectorAll('.custom-dropdown-menu:not(.hidden)').forEach((menu) => {
          menu.classList.add('hidden');
          const btn = menu.parentElement ? menu.parentElement.querySelector('.custom-dropdown-btn') : null;
          if (btn) btn.setAttribute('aria-expanded', 'false');
        });
      }
    });
  }
}

function initSchedulerTelemetry() {
  const clockEl = document.getElementById('telemetry-clock');
  const nextCycleNameEl = document.getElementById('telemetry-next-cycle-name');
  const countdownEl = document.getElementById('telemetry-countdown');
  const progressBarEl = document.getElementById('telemetry-progress-bar');
  const badge07 = document.getElementById('badge-status-07');
  const badge12 = document.getElementById('badge-status-12');
  const badge21 = document.getElementById('badge-status-21');
  const card07 = document.getElementById('card-cycle-07');
  const card12 = document.getElementById('card-cycle-12');
  const card21 = document.getElementById('card-cycle-21');

  if (!clockEl && !countdownEl) return;

  function updateTelemetry() {
    try {
      const now = new Date();
      const utcMs = now.getTime() + (now.getTimezoneOffset() * 60000);
      const wibDate = new Date(utcMs + (7 * 3600000));

      const hours = wibDate.getHours();
      const minutes = wibDate.getMinutes();
      const seconds = wibDate.getSeconds();

      if (clockEl) {
        const timeStr = `${String(hours).padStart(2, '0')}:${String(minutes).padStart(2, '0')}:${String(seconds).padStart(2, '0')} WIB`;
        clockEl.textContent = timeStr;
      }

      const currentSeconds = (hours * 3600) + (minutes * 60) + seconds;

      if (progressBarEl) {
        const pct = (currentSeconds / 86400) * 100;
        progressBarEl.style.width = pct.toFixed(2) + '%';
      }

      const cycle07Seconds = 7 * 3600;   // 07:00 WIB
      const cycle12Seconds = 12 * 3600;  // 12:00 WIB
      const cycle21Seconds = 21 * 3600;  // 21:00 WIB

      let nextCycleName = '';
      let diffSeconds = 0;
      let status07 = 'Terjadwal';
      let status12 = 'Terjadwal';
      let status21 = 'Terjadwal';

      if (currentSeconds < cycle07Seconds) {
        nextCycleName = 'DATA_SYNC (07:00 WIB)';
        diffSeconds = cycle07Seconds - currentSeconds;
        status07 = 'Siklus Berikutnya';
        status12 = 'Terjadwal';
        status21 = 'Terjadwal';
      } else if (currentSeconds < cycle12Seconds) {
        nextCycleName = 'EVIDENCE_CHECK (12:00 WIB)';
        diffSeconds = cycle12Seconds - currentSeconds;
        status07 = 'Selesai Hari Ini';
        status12 = 'Siklus Berikutnya';
        status21 = 'Terjadwal';
      } else if (currentSeconds < cycle21Seconds) {
        nextCycleName = 'DEEP_ANALYSIS (21:00 WIB)';
        diffSeconds = cycle21Seconds - currentSeconds;
        status07 = 'Selesai Hari Ini';
        status12 = 'Selesai Hari Ini';
        status21 = 'Siklus Berikutnya';
      } else {
        nextCycleName = 'DATA_SYNC Besok (07:00 WIB)';
        diffSeconds = (86400 - currentSeconds) + cycle07Seconds;
        status07 = 'Selesai Hari Ini';
        status12 = 'Selesai Hari Ini';
        status21 = 'Selesai Hari Ini';
      }

      if (nextCycleNameEl) {
        nextCycleNameEl.textContent = nextCycleName;
      }
      if (countdownEl) {
        const remH = Math.floor(diffSeconds / 3600);
        const remM = Math.floor((diffSeconds % 3600) / 60);
        const remS = diffSeconds % 60;
        countdownEl.textContent = `${String(remH).padStart(2, '0')}j ${String(remM).padStart(2, '0')}m ${String(remS).padStart(2, '0')}d`;
      }

      function applyStatus(badgeEl, cardEl, statusText) {
        if (!badgeEl) return;
        badgeEl.textContent = statusText;
        if (statusText === 'Selesai Hari Ini') {
          badgeEl.className = 'text-[10px] font-mono px-2 py-0.5 rounded border bg-emerald-50 text-[#2D7A4F] border-emerald-300 font-semibold';
          if (cardEl) {
            cardEl.classList.remove('border-amber-400', 'bg-amber-50/20');
          }
        } else if (statusText === 'Siklus Berikutnya') {
          badgeEl.className = 'text-[10px] font-mono px-2 py-0.5 rounded border bg-amber-100 text-amber-900 border-amber-300 font-bold';
          if (cardEl) {
            cardEl.classList.add('border-amber-400', 'bg-amber-50/20');
          }
        } else {
          badgeEl.className = 'text-[10px] font-mono px-2 py-0.5 rounded border bg-stone-100 text-stone-600 border-stone-300';
          if (cardEl) {
            cardEl.classList.remove('border-amber-400', 'bg-amber-50/20');
          }
        }
      }

      applyStatus(badge07, card07, status07);
      applyStatus(badge12, card12, status12);
      applyStatus(badge21, card21, status21);
    } catch (err) {
      console.error('Error updateTelemetry:', err);
    }
  }

  if (window._telemetryInterval) {
    clearInterval(window._telemetryInterval);
  }
  updateTelemetry();
  window._telemetryInterval = setInterval(updateTelemetry, 1000);
}

function initJsonModal() {
  const modal = document.getElementById('json-modal');
  if (!modal) return;

  const titleEl = document.getElementById('json-modal-title');
  const badgeEl = document.getElementById('json-modal-badge');
  const preEl = document.getElementById('json-modal-pre');
  const closeBtn = document.getElementById('btn-close-json-modal');
  const closeFooterBtn = document.getElementById('btn-close-json-modal-footer');

  function closeModal() {
    modal.classList.add('hidden');
    document.body.classList.remove('overflow-hidden');
  }

  function openModal(logId, eventType) {
    let scriptEl = document.getElementById(`audit-json-${logId}`);
    if (!scriptEl) {
      scriptEl = document.getElementById(`audit-json-mob-${logId}`);
    }
    let formattedJson = '{}';
    if (scriptEl && scriptEl.textContent) {
      try {
        const parsed = JSON.parse(scriptEl.textContent);
        formattedJson = JSON.stringify(parsed, null, 2);
      } catch (e) {
        formattedJson = scriptEl.textContent;
      }
    }

    if (titleEl) titleEl.textContent = `Rincian Log #${logId}`;
    if (badgeEl) badgeEl.textContent = eventType || 'Audit Log';
    if (preEl) preEl.textContent = formattedJson;

    modal.classList.remove('hidden');
    document.body.classList.add('overflow-hidden');
  }

  document.querySelectorAll('.btn-view-json').forEach((btn) => {
    btn.addEventListener('click', (e) => {
      e.preventDefault();
      const logId = btn.getAttribute('data-log-id');
      const eventType = btn.getAttribute('data-event-type');
      openModal(logId, eventType);
    });
  });

  if (closeBtn) closeBtn.addEventListener('click', closeModal);
  if (closeFooterBtn) closeFooterBtn.addEventListener('click', closeModal);

  modal.addEventListener('click', (e) => {
    if (e.target === modal) closeModal();
  });

  document.addEventListener('keydown', (e) => {
    if (e.key === 'Escape' && !modal.classList.contains('hidden')) {
      closeModal();
    }
  });
}

// Window Aliases untuk kompatibilitas pemanggilan
window.initMainMap = initMainMap;
window.initLeafletMap = initMainMap;
window.initDetailMiniMap = initDetailMiniMap;
window.initDetailMap = initDetailMiniMap;
window.initRegionSelector = initRegionSelector;
window.initEvidenceForm = initEvidenceForm;
window.initEvidenceUpload = initEvidenceForm;
window.initCorrectionForm = initCorrectionForm;
window.initCustomDropdowns = initCustomDropdowns;
window.initSchedulerTelemetry = initSchedulerTelemetry;
window.initJsonModal = initJsonModal;

// Auto-run pada DOM Ready dengan isolasi try-catch
(function() {
  function autoRun() {
    try {
      initCustomDropdowns();
    } catch (e) {
      console.error('AutoRun initCustomDropdowns error:', e);
    }
    try {
      initSchedulerTelemetry();
    } catch (e) {
      console.error('AutoRun initSchedulerTelemetry error:', e);
    }
    try {
      initJsonModal();
    } catch (e) {
      console.error('AutoRun initJsonModal error:', e);
    }
  }

  if (document.readyState !== 'loading') {
    autoRun();
  } else {
    document.addEventListener('DOMContentLoaded', autoRun);
  }
})();


