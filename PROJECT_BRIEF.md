# PROJECT_BRIEF.md - ANOMALI ANGGARAN (MVP v1.0)

## 1. Identitas & Visi Proyek
- **Nama Sistem:** ANOMALI ANGGARAN - Sistem Pemantauan Proyek Publik dan Deteksi Anomali Berbasis AI
- **Visi:** Menjadi alat bantu transparansi publik yang terbuka, cepat, dan mudah dipahami masyarakat Indonesia. Warga tidak perlu menelusuri ribuan dokumen APBD/pengadaan secara manual; AI bertindak sebagai asisten penyaring tanpa lelah yang menghubungkan **Rencana (Anggaran & Jadwal)**, **Realisasi (Progres & Perubahan)**, dan **Kondisi Lapangan (Bukti Visual Warga)**.
- **Pengalaman Pengguna Target:** Portal publik bergaya **News Feed + Peta Interaktif** (seperti umpan berita modern di HP/desktop). Begitu situs dibuka **tanpa login**, masyarakat langsung melihat kabar terbaru proyek anggaran pemerintah nyata yang diurutkan berdasarkan urgensi pengawasan.

---

## 2. Prinsip Etika & Batasan Mutlak (Hard Rules)
Setiap baris kode, copywriting UI, dan hasil analisis WAJIB mematuhi aturan berikut:
1. **"Deteksi Anomali, Bukan Menuduh":** Sistem hanya menyajikan **indikasi ketidaksesuaian** untuk pemeriksaan lebih lanjut. DILARANG melabeli proyek atau pihak mana pun sebagai "korupsi", "penipuan", atau "pelanggaran hukum".
2. **Bukan Pengganti Manusia:** Hasil AI tidak menggantikan auditor, insinyur, pengawas teknis, laboratorium, atau aparat berwenang.
3. **Dilarang Mengarang Data (Zero Hallucination / Zero Fiksi):**
   - Seluruh data proyek di sistem berasal dari data publik resmi pemerintah (bukan data simulasi/karangan).
   - Jika data lokasi GPS, tanggal pengambilan foto, progres fisik, atau dokumen belum tersedia di sumber publik, WAJIB disimpan sebagai `null`/`unknown` dan ditampilkan jujur sebagai `insufficient_data` atau `inconclusive`.
4. **Keterbatasan Visual & Metadata:**
   - Foto biasa tidak dapat membuktikan ketebalan aspal, kepadatan, mutu beton, atau keamanan struktur.
   - Metadata EXIF foto dapat hilang atau diubah; sistem WAJIB memisahkan dan menampilkan secara jelas **"Tanggal Metadata EXIF"** vs **"Waktu Diterima Server"**.
5. **Privasi & Hak Koreksi:** Fokus murni pada data proyek, bukan menuduh individu. Dilarang meminta atau memublikasikan data pribadi pelapor yang tidak perlu. Setiap halaman proyek menyediakan fitur **"Laporkan Kesalahan Data"** agar koreksi tercatat transparan.

---

## 3. Prinsip Arsitektur Core (Zero-Admin & Full Otomatis)
- **100% Publik Tanpa Login & Zero-Admin Core:** Tidak ada halaman login dan tidak ada peran admin manusia yang berwenang menghapus, menyembunyikan, atau memanipulasi data secara sepihak di dalam aplikasi.
- **Automated Evidence Trust Engine (Pengganti Validator Manusia):**
  - Warga dapat mengirim bukti foto melalui fitur **"Kirim Bukti Proyek"** tanpa mendaftar akun.
  - Integritas dijaga otomatis lewat 3 lapis:
    1. **Anti-Duplikat & Integritas File:** Hitung hash `SHA-256` pada setiap file foto asli (simpan file asli terpisah dari hasil anotasi AI) untuk mencegah unggahan berulang atau modifikasi diam-diam.
    2. **Verifikasi Spasial & Waktu:** Catat `server_received_timestamp` secara terpisah dari EXIF `capture_timestamp`, serta bandingkan GPS perangkat (jika diizinkan) terhadap koordinat proyek.
    3. **Pembobotan Kepercayaan Otomatis:** Bukti dengan GPS cocok + EXIF utuh + deteksi AI berkeyakinan tinggi mendapat bobot penuh dalam perhitungan skor; bukti tanpa GPS/EXIF tetap tampil transparan dengan label `metadata_tidak_lengkap` namun berbobot rendah agar satu unggahan iseng tidak bisa merekayasa status proyek.
- **Audit Log Terbuka:** Setiap tarikan data pemerintah, perubahan nilai anggaran/jadwal, unggahan foto (beserta hash), waktu proses AI, dan perhitungan skor dicatat ke Audit Log yang dapat dilihat publik.

---

## 4. Tiga Pilar Data & Sumber Resmi
1. **Pilar 1 - Data Resmi Publik (Real Government Data):**
   - Sumber terbuka yang sah: SIRUP INAPROC (`sirup.inaproc.id`), Portal Data LKPP (`data.lkpp.go.id`), Satu Data Indonesia (`data.go.id`), dan Portal Open Data Pemerintah Daerah.
   - Patuh hukum: Tidak melewati login, paywall, atau CAPTCHA.
   - Jejak sumber wajib (*Full Provenance*): Kode RUP / ID paket asli, instansi/OPD, nama paket, nilai pagu/kontrak, metode pengadaan, jadwal, URL sumber resmi, dan waktu sinkronisasi terakhir.
   - Riwayat versi: Perubahan pagu atau jadwal dicatat sebagai versi baru tanpa menimpa data awal.
2. **Pilar 2 - Bukti Lapangan Masyarakat:**
   - Foto lapangan dari warga melalui fitur "Kirim Bukti Proyek" (beserta keterangan singkat, GPS bila tersedia, EXIF, server timestamp, dan SHA-256 hash).
3. **Pilar 3 - Dokumentasi Resmi & Referensi Teknis:**
   - Dokumen publik (PDF RAB/Kontrak/Spesifikasi jika tersedia) dan data pembanding proyek sejenis (benchmark) sesuai spesifikasi, wilayah, dan tahun yang setara.

---

## 5. Mesin AI Vision & Anomaly Score (0-100)
### A. AI Vision (Custom Model)
- **Model:** YOLOv8s custom terlatih mandiri di `models/best.pt` (CPU-ready, dimuat sekali saat startup/singleton).
- **4 Kelas Deteksi MVP v1.0:** `alat_excavator`, `alat_roller`, `jalan_berlubang`, `jalan_retak`.
- **Confidence Threshold:** Rentang `0.15 - 0.70`, default `0.25` (agar objek tipis seperti `jalan_retak` tetap tertangkap baik).
- **Peran Logis:** AI Vision tidak berdiri sendiri-hasil deteksinya dicocokkan dengan fase jadwal dan klaim status proyek.

### B. Lima Indikator Deteksi Anomali
1. **Indikator A - Anomali Nilai Anggaran:** Perbandingan nilai pagu/biaya per satuan terhadap proyek jalan pembanding yang setara (wilayah, tahun, dan jenis pekerjaan mirip).
2. **Indikator B - Keterlambatan Waktu:** Tenggat penyelesaian resmi sudah terlewati namun pekerjaan belum selesai.
3. **Indikator C - Progres Stagnan:** Persentase progres atau bukti perkembangan tidak bergerak signifikan dalam periode lama.
4. **Indikator D - Laporan vs Realitas Visual:** Ketidaksesuaian antara status resmi (misal klaim selesai/PHO atau sedang dikerjakan) dengan hasil deteksi objek pada foto lapangan oleh YOLOv8.
5. **Indikator E - Perubahan Mendadak:** Revisi ekstrem pada pagu anggaran, jadwal, atau spesifikasi proyek antar versi data.

### C. Skala Anomaly Score (Aturan Prototipe - Bukan Standar Resmi Pemerintah)
- `0 - 29` : **Normal**
- `30 - 59` : **Perlu Diperhatikan**
- `60 - 79` : **Anomali**
- `80 - 100` : **Prioritas Pemeriksaan**
- *Wajib menampilkan rincian penjumlahan poin tiap indikator secara transparan. Jika indikator belum memiliki data memadai, tandai komponen sebagai `insufficient_data` tanpa memaksa skor.*
- **Label Status Tinjauan Terstandar:** `consistent`, `review_required`, `confirmed_data_discrepancy`, `corrected_discrepancy`, `insufficient_data`, `pending_human_verification`, `inconclusive`.

---

## 6. Siklus Otomatisasi 24 Jam & Prioritas Komputasi
Sistem menjalankan 3 siklus harian terjadwal (dengan Audit Log terbuka):
- **07:00 WIB - Data Sync:** Menarik dan memeriksa pembaruan data proyek jalan dari sumber resmi pemerintah (proyek baru, perubahan pagu, jadwal, atau status).
- **12:00 WIB - Evidence Check:** Memproses unggahan bukti foto warga, memverifikasi metadata & hash, lalu memicu analisis AI Vision (`best.pt`).
- **21:00 WIB - Deep Analysis:** Menggabungkan seluruh variabel (anggaran, jadwal, progres, bukti visual, riwayat perubahan) untuk menghitung ulang Anomaly Score dan memperbarui urutan feed publik.

**Efisiensi Komputasi (Smart Priority Queue):**
- **Prioritas Komputasi Tinggi:** Proyek mendekati/melewati tenggat waktu, baru menerima bukti foto warga, atau memiliki riwayat anomali.
- **Pemantauan Pasif:** Proyek dengan jadwal masih panjang dan tanpa perubahan data baru.

---

## 7. Tech Stack, Isolasi Lokal & Peta Hosting Gratis (Rp 0)
- **Backend & AI:** Python, FastAPI, Uvicorn (port `7860`), Ultralytics YOLOv8 (`models/best.pt`), `opencv-python-headless`, Pillow, `httpx`, `pypdf`, APScheduler.
- **Frontend:** Jinja2 Templates, HTML5, Tailwind CSS (CDN), Leaflet + OpenStreetMap (peta gratis tanpa API Key), Chart.js (CDN), Vanilla JS.
- **Database & Storage:**
  - *Pengembangan Lokal (Fase 0-4):* SQLite terstruktur (`data/anomali_anggaran.db`, skema relasional siap migrasi ke PostgreSQL) + penyimpanan file lokal (`static/uploads/`). **Tanpa XAMPP.**
  - *Produksi 24/7 Gratis (Fase 5):* **Hugging Face Spaces** (Docker CPU Basic 16 GB RAM) + **Supabase Free Tier** (PostgreSQL & Object Storage via HTTPS port 443 agar data permanen) + **GitHub Actions** (Cron pemicu siklus 07:00, 12:00, 21:00 WIB sekaligus menjaga server tetap aktif).
- **Aturan Isolasi Pengembangan Lokal:** Seluruh paket Python WAJIB di dalam `.\venv\` lokal. Dilarang instalasi global, dilarang mengubah Windows PowerShell `ExecutionPolicy`, dan dilarang menyentuh file di luar folder proyek.

---

## 8. Cakupan MVP v1.0 vs Roadmap Ekspansi (Presentasi)
- **MVP v1.0 (Dibangun Sekarang):** Fokus pada **1 daerah nyata**, **1 jenis infrastruktur (pembangunan/pemeliharaan jalan)**, data proyek nyata dari portal publik resmi, deteksi visual YOLOv8s 4 kelas (`best.pt`), fitur "Kirim Bukti Proyek" tanpa login dengan verifikasi 3 lapis, 5 indikator + Anomaly Score (0-100), peta & timeline proyek, audit log terbuka, serta siklus 24 jam.
- **Fase 2 - Ekspansi Vertikal:** Penambahan pemantauan jembatan, drainase/gorong-gorong, sekolah, rumah sakit, gedung publik, fasilitas pejalan kaki, irigasi/sumber daya air, serta peningkatan model Computer Vision (segmentasi kerusakan RDD2022 & klasifikasi tahapan konstruksi).
- **Fase 3 - Integrasi Nasional Terskala:** Pemantauan lintas kabupaten/kota seluruh Indonesia, *multi-region benchmarking*, *Document Intelligence* (OCR/table extraction RAB & BoQ lanjutan), analitik lintas proyek, dan *data drift monitoring*.