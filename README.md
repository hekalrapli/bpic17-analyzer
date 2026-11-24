# BPIC17 Event Log Analyzer — Proyek Tahap 1

Aplikasi desktop Python + PM4Py + PySide6 untuk menganalisis event log **BPI Challenge 2017 (.xes / .xes.gz)** dan menjawab **Latihan Bab 11 FBPM** (`Exercise 11.7 A–E`, `11.15`, `11.18`, dan `11.22`) secara dinamis lengkap dengan bukti case (*case evidence*) serta ekspor CSV.

Seluruh perhitungan dilakukan langsung dari file XES yang dipilih pengguna (**tidak ada angka jawaban *hard-coded***). Process discovery (Alpha/Heuristics/Inductive Miner, Petri net) sengaja tidak disertakan sesuai batas cakupan Tahap 1.

---

## Fitur Utama (F01–F07)

| Kode | Fitur | Halaman |
|---|---|---|
| **F01** | Impor file `.xes` / `.xes.gz` via PM4Py (dialog & drag-and-drop), validasi atribut wajib & pendukung, pesan error jelas | Data |
| **F02** | Ringkasan log: total case/event, frekuensi aktivitas + lifecycle, rentang waktu, mean & median cycle time, tabel durasi per case + pilihan satuan & ketelitian + pencarian | Ringkasan |
| **F03** | Exercise **11.7 A–E**: total case, mean cycle time, successful (`O_Accepted`), unsuccessful (`O_Refused`), canceled (event terakhir = `O_Cancelled`) | Soal |
| **F04** | Exercise **11.15**: pengulangan `W_Assess potential fraud` berstatus `complete` minimal 2× (lengkap dengan angka pembanding non-complete & bukti event) | Soal |
| **F05** | Exercise **11.18**: lanjutan 11.15 oleh `org:resource` identik & teridentifikasi (resource kosong ditangani eksplisit, tidak dianggap sama) | Soal |
| **F06** | Exercise **11.22**: urutan `O_Cancelled` → `O_Accepted` (*eventually follows*, tidak harus bersebelahan), jumlah, persentase + denominator, pasangan event bukti, serta catatan terpisah level `OfferID` | Soal |
| **F07** | Case Explorer lintas sumber dengan pencarian Case ID & highlight event pemicu, tombol reset/jalankan ulang tanpa membuka ulang file, ekspor CSV bermetadata | Kasus & Ekspor |

---

## Struktur Folder

```text
bpic17_analyzer/
├── main.py                     # Entry point aplikasi desktop PySide6
├── run.bat                     # Peluncur cepat Windows
├── requirements.txt            # Daftar dependency Python
├── README.md                   # Dokumentasi & petunjuk penggunaan
├── core/                       # Mesin analisis (terpisah dari GUI, dapat diuji unit)
│   ├── models.py               # Struktur data EventLogData, OverviewStats, AnalysisResult
│   ├── loader.py               # F01: Impor XES PM4Py, validasi, urutan event deterministik
│   ├── overview.py             # F02: Statistik dasar & frekuensi aktivitas
│   ├── analyzer_11_7.py        # F03: Exercise 11.7 A–E (filter PM4Py level case & endpoint)
│   ├── analyzer_11_15_18.py    # F04 & F05: Exercise 11.15 & 11.18 (complete-only & same resource)
│   ├── analyzer_11_22.py       # F06: Exercise 11.22 (eventually follows + catatan OfferID terpisah)
│   ├── engine.py               # Orkestrator analisis, caching, re-run, dan mode eksplorasi
│   └── exporter.py             # F07: Ekspor CSV ringkasan, daftar case, dan event bukti
├── gui/                        # Antarmuka PySide6 (konsep "Lembar Jawaban", design.md v2)
│   ├── style.py                # Token warna & QSS
│   ├── workers.py              # QRunnable/QThreadPool worker agar GUI tidak membeku
│   ├── table_models.py         # Model tabel DataFrame performa tinggi + pencarian + highlight
│   ├── page_data.py            # Halaman Data (F01)
│   ├── page_overview.py        # Halaman Ringkasan (F02)
│   ├── page_soal.py            # Halaman Soal — Lembar Jawaban & bukti trace (F03–F06)
│   ├── page_kasus.py           # Halaman Kasus — Case Explorer (F07)
│   ├── page_ekspor.py          # Halaman Ekspor CSV (F07)
│   ├── dialog_about.py         # Dialog Tentang (versi Python, PM4Py, pandas, PySide6)
│   └── main_window.py          # Jendela utama, navigasi atas, status bar & pintasan keyboard
└── tests/                      # Pengujian unit & log sintetis edge cases
    ├── synthetic_log.py        # Generator log sintetis 10 case (seluruh 8 skenario PDF + resource kosong)
    ├── synthetic_edge_cases.xes# File XES sintetis siap dibuka langsung di GUI saat demo
    └── test_analyzers.py       # 12 unit test pytest (edge cases, reproduktibilitas, ekspor, error)
```

---

## Instalasi & Menjalankan di Komputer Lain

Membutuhkan **Python 3.12** (disarankan) atau **Python 3.11+**.

```powershell
# 1. Masuk ke folder proyek
cd bpic17_analyzer

# 2. Buat virtual environment
py -3.12 -m venv .venv

# 3. Aktifkan virtual environment (Windows PowerShell)
.\.venv\Scripts\Activate.ps1

# 4. Pasang dependency
pip install -r requirements.txt

# 5. Jalankan aplikasi desktop
python main.py
```

Atau cukup klik ganda `run.bat` setelah `.venv` selesai dibuat.

---

## Petunjuk Penggunaan Singkat

1. **Data**: Klik **Pilih file…** (atau seret file `.xes` / `.xes.gz`) untuk membuka dataset BPI Challenge 2017, atau klik **Muat log sintetis uji** untuk demonstrasi edge cases.
2. **Ringkasan**: Periksa total case, total event, rentang waktu, rata-rata & median cycle time, frekuensi aktivitas, dan durasi per case (dapat dicari & diubah satuannya antara Hari/Jam).
3. **Soal**: Klik **Jalankan semua** (atau jalankan per soal). Klik baris soal di sebelah kiri untuk membaca jawaban, aturan filter, denominator, daftar case terpilih, dan trace event dengan **baris pemicu berwarna kuning pucat**.
4. **Kasus**: Telusuri case mana pun (atau saring berdasarkan hasil soal tertentu), cari Case ID, dan periksa urutan event beserta atribut tambahannya.
5. **Ekspor**: Pilih jenis CSV (ringkasan jawaban, daftar case per soal, dan/atau event bukti) lalu klik **Ekspor CSV**.

**Pintasan keyboard:** `Ctrl+O` buka file · `Ctrl+R` jalankan semua · `Ctrl+E` halaman Ekspor · `Ctrl+1..5` pindah halaman.

---

## Pengujian Unit (Edge Cases)

Menjalankan seluruh pengujian otomatis dengan `pytest`:

```powershell
.\.venv\Scripts\pytest.exe -v
```

Membuat ulang file log sintetis `tests/synthetic_edge_cases.xes`:

```powershell
.\.venv\Scripts\python.exe -m tests.synthetic_log
```

---

## Catatan Teknis & Definisi Operasional

- **Urutan event dalam trace**: Diurutkan stabil berdasarkan `time:timestamp` (UTC); apabila terdapat timestamp identik dalam satu case, urutan mempertahankan posisi asli event pada file XES (`mergesort`).
- **Cycle time**: Dihitung dari trace utuh (timestamp event terakhir − timestamp event pertama) tanpa menghapus event sebelum menghitung durasi.
- **Identifikasi complete (11.15 & 11.18)**: Hanya menghitung event dengan `lifecycle:transition = complete` (case-insensitive). Nama aktivitas diselesaikan secara presisi (termasuk penyesuaian kapitalisasi `W_Assess potential fraud` pada BPIC17).
- **Resource kosong (11.18)**: Nilai `NaN`, kosong, atau blank disaring secara eksplisit dan tidak pernah dianggap sebagai resource yang sama.
- **Level case vs OfferID (11.22)**: Jawaban utama dilaporkan pada level case (`i < j`). Rincian level `OfferID` disajikan sebagai catatan tambahan terpisah.
- **Sumber dataset**: BPI Challenge 2017, 4TU.ResearchData (`doi:10.4121/uuid:5f3067df-f10b-45da-b98b-86ae4c7a310b`). Dataset tidak dilampirkan di repositori karena ukurannya besar (~552 MB `.xes` / ~28 MB `.xes.gz`).
