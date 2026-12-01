# Anomali Anggaran (MVP v1.0)

Portal pengawasan publik independen untuk memantau proyek pengadaan infrastruktur jalan pemerintah berbasis data terbuka resmi **SiRUP LKPP** dan bukti foto lapangan partisipasi warga.

**Live Production (Railway):** [https://anomali-anggaran-production.up.railway.app](https://anomali-anggaran-production.up.railway.app)

---

## Ringkasan Inisiatif & Prinsip Etika

**Anomali Anggaran** dirancang dengan gaya koran digital interaktif (Umpan Proyek + Peta Sebaran Geografis) tanpa sistem login (*Zero-Admin Core*) sehingga seluruh warga, jurnalis, akademisi, dan pengawas kebijakan dapat langsung meneliti data pengadaan secara terbuka.

- **Deteksi Anomali, Bukan Menuduh:** Skor anomali (`0-100`) merupakan indikator awal ketidaksesuaian administratif maupun visual lapangan untuk membantu telaah manusia, bukan tuduhan atau vonis hukum.
- **Sumber Data Resmi 100%:** Seluruh daftar paket ditarik langsung dari portal publik resmi SiRUP LKPP / INAPROC Tahun Anggaran 2026 dengan jejak sumber (*provenance*) dan Kode RUP yang dapat diverifikasi ulang.
- **Cakupan Tahap Percontohan (MVP v1.0):** Memantau **80 paket proyek jalan aktif** pada 5 wilayah di Jawa Barat:
  - Kabupaten Kuningan (`D106`) - 25 paket
  - Kota Bandung (`D99`) - 15 paket
  - Kota Cirebon (`D112`) - 15 paket
  - Kabupaten Garut (`D105`) - 15 paket
  - Kabupaten Tasikmalaya (`D110`) - 10 paket

---

## Arsitektur Hybrid AI

Sistem menggabungkan dua pilar komputasi independen yang berjalan lokal di server tanpa ketergantungan API komersial berbayar:

1. **AI Vision Terlokalisasi (`ONNX Runtime` + Custom `YOLOv8`)**
   - Menggunakan model `models/best.onnx` hasil *fine-tuning* untuk mendeteksi 4 kelas kondisi lapangan: `jalan_berlubang`, `jalan_retak`, `alat_excavator`, dan `alat_roller`.
   - Ambang batas kepekaan deteksi (*confidence threshold*) dikunci tetap di server pada `0.25` untuk menjaga objektivitas hasil.
   - Setiap unggahan foto warga melewati **Verifikasi 3 Lapis**: hash kriptografi `SHA-256` anti-duplikasi global, pemisahan waktu metadata `EXIF` vs waktu server + jarak GPS, serta pembobotan kepercayaan otomatis (*trust weight*).

2. **Mesin Statistik Deterministik (5 Indikator A-E)**
   - Menghitung skor anomali secara matematis dan konsisten (bebas halusinasi LLM) berdasarkan 5 indikator:
     - **Indikator A (Maks. 25 poin):** Anomali Nilai Pagu terhadap Median Wilayah
     - **Indikator B (Maks. 20 poin):** Keterlambatan Jadwal Pemilihan & Kontrak
     - **Indikator C (Maks. 20 poin):** Kesenjangan Progres Fisik vs Keuangan
     - **Indikator D (Maks. 20 poin):** Bukti Fisik Lapangan & Verifikasi AI
     - **Indikator E (Maks. 15 poin):** Riwayat Perubahan Versi Anggaran SiRUP
   - **Skala Kategori Skor:**
     - `0 - 29` : Normal
     - `30 - 59` : Perlu Diperhatikan
     - `60 - 79` : Anomali
     - `80 - 100` : Prioritas Pemeriksaan

3. **Penjadwal Otomatis 24 Jam & Fail-Safe**
   - Dijalankan melalui `APScheduler` di dalam `lifespan` FastAPI untuk 3 siklus harian (`07:00 WIB DATA_SYNC`, `12:00 WIB EVIDENCE_CHECK`, dan `21:00 WIB DEEP_ANALYSIS`) dengan pencatatan ke **Audit Log Terbuka**.
   - Dilengkapi mekanisme *fail-safe*: apabila akses ke server SiRUP LKPP mengalami *timeout* atau pembatasan jaringan dari lingkungan cloud, seluruh data proyek eksisting di SQLite tetap dipertahankan utuh tanpa tertimpa.

---

## Teknologi yang Digunakan

- **Backend & Server:** Python 3.11, FastAPI, Uvicorn, APScheduler, HTTPX
- **AI Vision & Citra:** ONNX Runtime (CPU), NumPy, Pillow (kompresi gambar otomatis maks. 1280px)
- **Basis Data:** SQLite (`WAL Mode`) dengan indeks relasional & tabel `system_metadata`
- **Frontend:** Jinja2 SSR, Tailwind CSS, Leaflet.js + OpenStreetMap (Nominatim geocoding), Vanilla JavaScript

---

## Struktur Proyek

```text
anomali-anggaran-project/
├── app/
│   ├── routers/
│   │   ├── api.py                 # Endpoint REST API, unggah bukti, koreksi, audit log, pemicu siklus
│   │   └── pages.py               # Rute halaman SSR (/, /proyek/{kode_rup}, /audit-log, /status, /tentang)
│   ├── services/
│   │   ├── anomaly_engine.py      # Mesin perhitungan skor anomali deterministik (5 indikator)
│   │   ├── evidence_service.py    # Verifikasi 3 lapis bukti foto warga (SHA-256, EXIF, trust weight)
│   │   ├── rate_limiter.py        # Pembatasan laju permintaan in-memory dan sanitasi input
│   │   ├── scheduler_service.py   # Penjadwal siklus otomatis 24 jam (07:00, 12:00, 21:00 WIB)
│   │   └── sirup_connector.py     # Konektor data resmi SiRUP LKPP dan geocoding OSM
│   ├── config.py                  # Konfigurasi aplikasi, daftar wilayah pantauan, dan path model
│   ├── database.py                # Skema SQLite, koneksi WAL mode, audit log, dan metadata sistem
│   ├── detector.py                # Modul inferensi AI Vision YOLOv8 berbasis ONNX Runtime
│   └── main.py                    # Inisialisasi FastAPI, lifespan scheduler, security headers, /health
├── data/
│   └── anomali_anggaran.db        # Basis data SQLite berisi 80 paket pengadaan jalan TA 2026
├── models/
│   └── best.onnx                  # Model deteksi objek YOLOv8 format ONNX
├── static/
│   ├── css/app.css                # Gaya visual editorial portal berita publik
│   ├── js/app.js                  # Logika peta Leaflet, filter, unggah bukti, dan modal JSON
│   └── uploads/                   # Penyimpanan foto lapangan warga dan hasil anotasi AI
├── templates/
│   ├── base.html                  # Tata letak induk (header, footer, aksesibilitas)
│   ├── index.html                 # Beranda (KPI, peta sebaran, umpan proyek)
│   ├── project_detail.html        # Rincian kasus 5W+1H, riwayat versi, kirim bukti & koreksi
│   ├── audit_log.html             # Halaman Audit Log Publik Terbuka & status siklus
│   ├── status.html                # Halaman Status Kesehatan & Keandalan Sistem
│   └── tentang.html               # Halaman Tentang Proyek, Arsitektur, Peta Jalan & Tim
├── .dockerignore
├── .env.example
├── .gitignore
├── Dockerfile                     # Definisi image Docker produksi cloud
├── README.md
├── requirements-cloud.txt         # Dependensi ringan produksi cloud (ONNX Runtime CPU)
├── requirements.txt               # Dependensi pengembangan lokal
└── startsistem.bat                # Peluncur cepat server lokal di Windows
```

---

## Cara Menjalankan Secara Lokal

### 1. Persiapan Lingkungan Virtual

```bash
python -m venv venv
```

Aktifkan virtual environment:
- **Windows (PowerShell/CMD):** `.\venv\Scripts\activate`
- **Linux/macOS:** `source venv/bin/activate`

Pasang dependensi:

```bash
pip install -r requirements-cloud.txt
```

Salin konfigurasi environment contoh:

```bash
cp .env.example .env
```

### 2. Jalankan Server Aplikasi

```bash
uvicorn app.main:app --host 127.0.0.1 --port 7860
```

Buka peramban dan akses `http://127.0.0.1:7860/`. Di Windows, server lokal juga dapat dijalankan langsung melalui `startsistem.bat`.

### 3. Menjalankan via Docker (Produksi Cloud)

```bash
docker build -t anomali-anggaran .
docker run -p 7860:7860 -e PORT=7860 anomali-anggaran
```

---

## Endpoint Utama

| Rute | Metode | Deskripsi |
| :--- | :--- | :--- |
| `/` | `GET` | Halaman Beranda: KPI ringkas, peta sebaran spasial, dan umpan proyek |
| `/proyek/{kode_rup}` | `GET` | Rincian kasus 5W+1H, breakdown 5 indikator, unggah bukti foto, dan koreksi warga |
| `/audit-log` | `GET` | Audit Log Publik Terbuka dan ringkasan siklus otomatisasi 24 jam |
| `/status` | `GET` | Halaman ramah awam status kesehatan server, model AI, dan penjadwal |
| `/tentang` | `GET` | Latar belakang proyek, arsitektur Hybrid AI, peta jalan, dan tim pengembang |
| `/health` | `GET` | Status kesehatan JSON (`{"status":"ok","database":"connected","ai_model":"loaded"}`) |

---

## Tim Pengembang (Kelompok Ogah Mainstream)

### Muhamad Luthfi Ferdian
**Peran:** `Lead Developer & System Architect` - *Perancang Ide & Blueprint Proyek, Arsitek Sistem, Fine-Tuning Model AI Vision, & Quality Control Sistem*

- **Konsep & Perancangan:** Mencetuskan ide utama Anomali Anggaran, menyusun blueprint arsitektur, merancang keseluruhan fitur, serta menetapkan standar tampilan agar mudah dipahami masyarakat awam.
- **Dataset & Pelatihan AI (Google Colab):** Mengevaluasi sampel awal, mengkurasi dataset final dari Roboflow Universe, serta melatih ulang (fine-tuning) dan menguji model AI pendeteksi kerusakan jalan dan alat berat (YOLOv8) secara mandiri di Google Colab hingga menghasilkan model final (`best.pt`).
- **Pengelolaan Integrasi Data Resmi:** Merancang sistem penyimpanan data serta menghubungkan data proyek jalan dari portal resmi pemerintah (SiRUP LKPP) agar dapat dipantau secara otomatis dan ditampilkan di peta.
- **Pembangunan & Keamanan Sistem:** Mengelola pembangunan dan penyatuan seluruh fitur utama aplikasi, mulai dari peta pemantauan, analisis foto lapangan warga, pembaruan data otomatis siklus 24 jam, hingga penerapan standar keamanan web.
- **Pengujian, Quality Control & Deployment:** Menjalankan pengujian menyeluruh (end-to-end), memastikan kenyamanan tampilan di berbagai perangkat (komputer, tablet, dan ponsel), sterilisasi data pra-rilis, hingga deployment daring ke cloud.

### Muhamad Ardhan Prayata Alawi
**Peran:** `Tim Data` - *Pengumpulan Data Awal & Dukungan Dokumen*

- Membantu pencarian manual sampel foto kondisi jalan pada tahap inisiasi proyek, serta membantu pembuatan dan penataan desain pada slide presentasi proyek.

### Al-Nizar Ilham
**Peran:** `Tim Sampel` - *Pengumpulan Sampel Data Awal*

- Membantu menghimpun dan mencari referensi foto awal kerusakan permukaan jalan untuk bahan evaluasi kebutuhan data pada tahap inisiasi proyek.

### Dida Pratama Juandi
**Peran:** `Tim Data & Grafis` - *Pencarian Dataset Foto & Desain Logo Proyek*

- Berperan dalam pencarian dan pengumpulan sampel dataset foto kondisi jalan serta alat berat konstruksi pada tahap awal, sekaligus merancang dan menyempurnakan logo identitas proyek.

### Arya Pratama Wijaya
**Peran:** `Tim Slide` - *Dukungan Pembuatan Slide Presentasi*

- Membantu proses pembuatan dan penataan tampilan pada slide presentasi proyek.
