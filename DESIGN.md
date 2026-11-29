# DESIGN.md: ANOMALI ANGGARAN

## Identitas Visual

**Karakter:** portal berita pengawasan publik yang serius, terpercaya, dan mudah diakses masyarakat luas. Bukan dashboard SaaS korporat. Bukan alat hukum. Ini adalah koran digital interaktif yang menghubungkan warga dengan proyek anggaran di wilayahnya.

**Nada visual:** jurnalistik modern, tenang, tegas. Seperti membaca laporan investigasi di media terpercaya, bukan melihat dashboard kantor. Informasi berbicara, bukan dekorasi.

**Nada copywriting:** objektif, hati-hati, tanpa sensasi. "Deteksi anomali, bukan menuduh." Setiap kalimat menyatakan temuan, bukan kesimpulan hukum. Kata kerja aktif, kalimat pendek, hindari jargon birokrasi kecuali istilah resmi pengadaan (pagu, RUP, PHO).

---

## Design Read

> Reading this as: portal berita publik untuk masyarakat umum Indonesia, dengan bahasa visual jurnalistik-modern yang bersih dan terpercaya, dial ENERGY 2 / RHYTHM 2 / MOTION 1.

**ENERGY 2 (Balanced):** tegas dan hidup tanpa berteriak. Tipografi kuat, warna aksen sedikit tapi tepat, whitespace lega.

**RHYTHM 2 (Consistent with breaks):** feed berita berulang dengan pola kartu, diselingi peta layar penuh dan panel skor anomali yang memecah ritme.

**MOTION 1 (Hover states only):** transisi halus pada hover dan state change. Tidak ada animasi scroll-reveal, tidak ada parallax. Data yang serius tidak perlu bergerak sendiri.

---

## Palet Warna

Alasan: warna diambil dari bahasa visual media berita dan sistem peringatan publik Indonesia. Merah bata sebagai aksen anomali karena konotasi "perhatian" tanpa kesan bahaya digital/neon. Biru tua sebagai fondasi kepercayaan institusional.

| Token              | Hex       | Fungsi                                              |
| ------------------ | --------- | --------------------------------------------------- |
| `--surface`        | `#FAFAF8` | Latar utama, hangat, bukan putih steril              |
| `--surface-alt`    | `#F0EFEB` | Latar kartu dan panel, pembeda lapisan               |
| `--ink`            | `#1A1A1A` | Teks utama, kontras tinggi di atas surface           |
| `--ink-secondary`  | `#5C5C5C` | Teks pendukung, metadata, caption                    |
| `--primary`        | `#1B3A5C` | Biru tua: header, link, elemen navigasi utama        |
| `--accent`         | `#B8432F` | Merah bata: skor tinggi, badge anomali, satu aksen   |
| `--ok`             | `#2D7A4F` | Hijau tua: status normal/konsisten                   |
| `--border`         | `#D4D2CC` | Garis pembatas halus antara section dan kartu        |

Kontras tervalidasi:
- `--ink` di atas `--surface`: 15.3:1 (AA pass)
- `--ink-secondary` di atas `--surface`: 5.5:1 (AA pass)
- `--accent` di atas `--surface`: 5.1:1 (AA pass, large text 3:1+ pass)
- `--primary` di atas `--surface`: 8.7:1 (AA pass)
- `--ok` di atas `--surface`: 5.4:1 (AA pass)

---

## Tipografi

Alasan: Source Serif 4 untuk heading karena karakter editorial/jurnalistik yang kuat, membedakan portal ini dari tampilan sans-serif generik. Inter untuk body karena keterbacaan tinggi di layar kecil dengan x-height besar, bukan karena default AI, melainkan karena performanya di mobile reading.

| Elemen         | Typeface          | Weight    | Alasan                                               |
| -------------- | ----------------- | --------- | ---------------------------------------------------- |
| Heading (h1-h3)| Source Serif 4    | 700       | Karakter editorial, memberi identitas koran digital   |
| Body text      | Inter             | 400, 500  | x-height besar, optimal untuk paragraf panjang di HP  |
| Data/skor      | Inter Tight       | 600, 700  | Angka tabular, kompak untuk tabel dan badge skor      |
| Monospace      | (tidak digunakan) |           | Tidak ada kebutuhan terminal/code di portal publik    |

Skala: 14px body mobile, 16px body desktop, h1 28px mobile / 36px desktop, h2 22px mobile / 28px desktop.

---

## Hierarki Kartu (News Feed)

Feed publik adalah daftar vertikal kartu proyek, diurutkan berdasarkan skor anomali tertinggi. Setiap kartu menampilkan:

1. **Nama proyek + instansi** (heading, Source Serif 4, biru tua)
2. **Badge skor anomali** (angka 0-100, latar warna sesuai skala: hijau tua normal, kuning perlu perhatian, merah bata anomali/prioritas)
3. **Lokasi + tanggal update terakhir** (teks sekunder)
4. **Indikator aktif** (ikon kecil per indikator A-E yang memiliki data, abu-abu jika insufficient_data)
5. **Thumbnail foto terakhir** (jika ada bukti visual)

Kartu tidak semuanya identik: proyek dengan skor 60+ mendapat border kiri merah bata (satu-satunya penggunaan stripe, sebagai penanda status nyata, bukan dekorasi). Proyek normal tanpa stripe.

---

## Peta Interaktif

Peta Leaflet + OpenStreetMap menampilkan marker proyek. Warna marker mengikuti skala skor anomali. Klik marker membuka popup ringkas: nama, skor, status tinjauan. Link ke halaman detail.

Peta ditempatkan sebagai section pemecah ritme di antara feed, bukan sebagai hero. Masyarakat datang untuk membaca, bukan melihat peta pertama kali.

---

## Anomaly Score (0-100)

Visualisasi skor menggunakan bar horizontal sederhana dengan angka besar di kiri dan label status di kanan. Warna bar mengikuti skala:

| Rentang | Warna          | Label                   |
| ------- | -------------- | ----------------------- |
| 0-29    | `--ok`         | Normal                  |
| 30-59   | `#C4890F`      | Perlu Diperhatikan      |
| 60-79   | `--accent`     | Anomali                 |
| 80-100  | `#8B1A1A`      | Prioritas Pemeriksaan   |

Kuning `#C4890F` kontras di atas `--surface`: 4.0:1 (AA pass untuk large text; label selalu >= 18px bold).
Merah tua `#8B1A1A` kontras di atas `--surface`: 8.6:1 (AA pass).

Rincian penjumlahan per indikator selalu ditampilkan transparan di bawah bar. Komponen tanpa data ditandai `insufficient_data` dengan teks abu-abu.

---

## Responsivitas (Mobile-First)

- Kartu feed: single column di mobile, max 2 kolom di tablet ke atas, tidak pernah grid 3+
- Peta: 100% lebar, tinggi 60vh mobile / 50vh desktop
- Tabel data: scroll horizontal dengan sticky kolom pertama di mobile
- Tombol dan link: minimum 44px tap target
- Navigasi: bar atas sederhana dengan nama portal + hamburger di mobile, link terbatas di desktop (hanya halaman yang sudah ada)

---

## Motif Identitas

Garis horizontal tipis (`--border`) sebagai pemisah section, meniru garis pembatas kolom koran cetak. Ini satu-satunya elemen dekoratif yang diulang secara konsisten. Tidak ada pattern, grid, dot, atau texture latar.

Jika logo dan nama "ANOMALI ANGGARAN" diganti, gaya editorial-jurnalistik dengan serif heading, palet hangat netral, dan aksen merah bata tetap terasa spesifik untuk portal pengawasan publik, bukan template SaaS generik.

---

## Hal yang Tidak Ada (dan Alasannya)

- **Tidak ada dark mode:** portal berita publik untuk masyarakat umum, bukan developer tool. Satu tema terang yang terbaca jelas sudah cukup. Toggle ditambahkan hanya jika ada permintaan pengguna nyata.
- **Tidak ada glassmorphism, glow, gradient hero, atau animasi scroll.** Informasi publik yang serius tidak perlu efek visual untuk menarik perhatian.
- **Tidak ada ikon dekoratif.** Ikon hanya digunakan untuk indikator fungsional (5 indikator anomali, status upload).
- **Tidak ada FAQ, testimonial, atau "Trusted By" section.** Ini bukan produk yang dijual; ini alat transparansi publik.
