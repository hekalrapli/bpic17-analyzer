# Process Mining Analyzer — Proyek Tahap 1 & Tahap 2

Aplikasi desktop **general-purpose** berbasis **Python + PM4Py + PySide6** untuk analisis event log XES (`.xes` / `.xes.gz`), pemfilteran kasus dinamis, **Process Discovery (Alpha Miner & Inductive Miner)**, visualisasi Petri net interaktif, pemeriksaan **Soundness**, serta evaluasi **4 dimensi kualitas model** (*Fitness, Precision, Generalization, Simplicity*).

Seluruh perhitungan dan model dihasilkan secara dinamis dari file XES yang dipilih lewat GUI (**tidak ada angka jawaban, nama file, atau nama aktivitas yang di-hard-code pada fitur umum**).

---

## Fitur Utama

| Halaman | Fitur | Deskripsi |
|---|---|---|
| **Data** (`F01 / F08`) | Impor & validasi XES | Buka `.xes` / `.xes.gz` (BPIC17, Sepsis Cases, log sintetis, atau XES lain), tampilkan jumlah case, event, aktivitas, validasi atribut kunci, peringatan, serta pesan error jelas. |
| **Ringkasan** (`F02 / F08`) | Statistik event log | Total case/event/aktivitas, rentang waktu, mean & median cycle time, frekuensi aktivitas + lifecycle, serta tabel durasi per case (ubah satuan Hari/Jam, ketelitian, pencarian). |
| **Filter & Analisis** *(Revisi Tahap 1)* | Filter umum dinamis | Buat dan terapkan filter pada event log apa pun (`Contains`, `Endpoint Akhir/Awal`, `Pengulangan Aktivitas`, `Resource Sama`, `Eventually Follows A → B`, `Statistik Case/Cycle Time`). Hasil baru muncul setelah filter diterapkan, lengkap dengan daftar case & bukti trace kuning. Tersedia menu **`Preset BPIC17 ▾`** untuk kompatibilitas penuh Tahap 1 (`11.7 A–E`, `11.15`, `11.18`, `11.22`). |
| **Discovery & Evaluasi** (`F09–F12`) | Process Discovery & Evaluasi Model | Jalankan **Alpha Miner** (default) dan **Inductive Miner** (`noise_threshold`, baseline `0.00`) pada log utuh atau subset berbasis case. Tampilkan **Petri net interaktif** (place, transisi, transisi senyap `τ`, arc, initial/final marking, zoom/fit, ekspor **PNG & SVG**), pemeriksaan **Soundness** (`pm4py.check_soundness` dengan status `Sound / Not Sound / N/A` + diagnostik), serta **Fitness, Precision, Generalization, Simplicity** via PM4Py. |
| **Kasus** (`F07`) | Case Explorer | Telusuri seluruh case atau hasil filter aktif, cari Case ID, periksa urutan event beserta atribut tambahan XES (misalnya `OfferID`, `CRP`, `Age`, `Diagnose`). |
| **Ekspor** (`F07`) | Ekspor CSV | Ekspor ringkasan hasil filter, daftar case, event bukti, serta metrik hasil discovery & evaluasi model dalam format CSV bermetadata (termasuk versi Python & PM4Py). |

---

## Struktur Folder

```text
bpic17_analyzer/
├── main.py                       # Entry point aplikasi desktop PySide6
├── run.bat                       # Peluncur cepat Windows
├── requirements.txt              # Daftar dependency Python
├── README.md                     # Dokumentasi & petunjuk penggunaan
├── CATATAN_REVISI_TAHAP1.md      # Catatan revisi Tahap 1 & konfigurasi/hasil eksperimen Tahap 2
├── core/                         # Mesin analisis & process mining (terpisah dari GUI)
│   ├── models.py                 # EventLogData, OverviewStats, AnalysisResult, Discovery/EvaluationResult
│   ├── loader.py                 # F01/F08: Impor XES PM4Py, validasi, urutan event deterministik
│   ├── overview.py               # F02: Statistik dasar & frekuensi aktivitas
│   ├── analyzer_11_7.py          # Filter contains, endpoint, cycle time (Tahap 1)
│   ├── analyzer_11_15_18.py      # Filter repeated complete & same resource (Tahap 1)
│   ├── analyzer_11_22.py         # Filter eventually follows & catatan OfferID (Tahap 1)
│   ├── generic_filter.py         # Revisi Tahap 1: Filter builder general-purpose untuk XES apa pun
│   ├── discovery.py              # F09/F11/F12: Alpha & Inductive Miner, check_soundness, 4 metrik kualitas
│   ├── petri_layout.py           # F10: Tata letak Petri net berlapis (tanpa perlu binary Graphviz)
│   ├── engine.py                 # Orkestrator filter, preset Tahap 1, serta model discovery aktif
│   └── exporter.py               # Ekspor CSV hasil filter, bukti event, dan evaluasi model
├── gui/                          # Antarmuka PySide6
│   ├── style.py                  # Token warna & QSS
│   ├── icons.py                  # Ikon SVG navigasi
│   ├── workers.py                # QRunnable/QThreadPool worker (GUI tidak membeku)
│   ├── table_models.py           # Model tabel DataFrame performa tinggi
│   ├── petri_canvas.py           # F10: Kanvas Petri net interaktif (zoom, pan, fit, ekspor PNG/SVG)
│   ├── page_data.py              # Halaman Data (F01 / F08)
│   ├── page_overview.py          # Halaman Ringkasan (F02)
│   ├── page_filter.py            # Halaman Filter & Analisis (Revisi Tahap 1)
│   ├── page_discovery.py         # Halaman Discovery & Evaluasi (F09–F12)
│   ├── page_kasus.py             # Halaman Kasus — Case Explorer (F07)
│   ├── page_ekspor.py            # Halaman Ekspor CSV
│   ├── dialog_about.py           # Dialog Tentang (versi Python, PM4Py, Pandas, NetworkX, PySide6)
│   └── main_window.py            # Jendela utama 6 halaman, status bar & pintasan keyboard
└── tests/                        # Pengujian otomatis
    ├── synthetic_log.py          # Generator log sintetis 10 case edge cases
    ├── synthetic_edge_cases.xes  # File XES sintetis siap dibuka langsung di GUI
    ├── test_analyzers.py         # 12 unit test Tahap 1 (edge cases, reproduktibilitas, ekspor, error)
    └── test_stage2_discovery.py  # Unit test Tahap 2 (filter umum, Alpha/Inductive, soundness, N/A, Sepsis)
```

---

## Instalasi & Menjalankan

Membutuhkan **Python 3.12** (disarankan) atau **Python 3.11+**. Tidak memerlukan instalasi Graphviz eksternal untuk visualisasi maupun ekspor PNG/SVG Petri net.

```powershell
# 1. Clone dan masuk ke folder proyek (branch tahap-2)
git clone -b tahap-2 https://github.com/hekalrapli/bpic17-analyzer.git
cd bpic17-analyzer

# 2. Buat virtual environment
py -3.12 -m venv .venv

# 3. Pasang dependency
.\.venv\Scripts\pip.exe install -r requirements.txt

# 4. Jalankan aplikasi desktop
.\.venv\Scripts\python.exe main.py
```

Atau cukup klik ganda `run.bat` setelah `.venv` selesai dibuat.

---

## Petunjuk Penggunaan Singkat

1. **Data:** Pilih file `.xes` / `.xes.gz` (misalnya `Sepsis Cases - Event Log.xes.gz` atau `BPI Challenge 2017.xes`) atau klik **Muat log sintetis uji**.
2. **Ringkasan:** Periksa total case, event, aktivitas, rentang waktu, rata-rata/median cycle time, frekuensi aktivitas, dan durasi per case.
3. **Filter & Analisis:** Pilih jenis filter dan aktivitas dari log aktif lalu klik **Terapkan filter** — hasil muncul dinamis di panel kiri lengkap dengan bukti trace kuning. Untuk memverifikasi Latihan Bab 11 BPIC17 (Tahap 1), gunakan menu **`Preset BPIC17 ▾`**.
4. **Discovery & Evaluasi (Tahap 2 — Exercise 11.10):**
   - Pilih **Alpha Miner (default)** atau **Inductive Miner** (`noise_threshold = 0.00`).
   - Klik **`1. Jalankan Discovery`** untuk membangun dan menampilkan Petri net + initial/final marking (gunakan zoom, pan, *Pas layar*, atau ekspor **PNG / SVG**).
   - Klik **`2. Evaluasi Soundness & Metrik`** untuk menjalankan `pm4py.check_soundness` serta 4 dimensi kualitas (`Fitness`, `Precision`, `Generalization`, `Simplicity`).
5. **Kasus & Ekspor:** Telusuri trace lengkap beserta atribut tambahan XES di **Kasus**, dan simpan hasil filter maupun metrik evaluasi ke CSV di **Ekspor**.

**Pintasan keyboard:** `Ctrl+O` buka file · `Ctrl+E` halaman Ekspor · `Ctrl+1..6` pindah halaman.

---

## Pengujian Otomatis

```powershell
.\.venv\Scripts\pytest.exe -v
```

---

## Sumber Dataset

- **Sepsis Cases — Event Log (Tahap 2 / Exercise 11.10):** 4TU.ResearchData (`https://data.4tu.nl/articles/dataset/Sepsis_Cases_-_Event_Log/12707639`)
- **BPI Challenge 2017 (Tahap 1):** 4TU.ResearchData (`doi:10.4121/uuid:5f3067df-f10b-45da-b98b-86ae4c7a310b`)

*(Dataset eksternal tidak disertakan dalam repositori karena ukuran berkas; lihat [CATATAN_REVISI_TAHAP1.md](CATATAN_REVISI_TAHAP1.md) untuk rincian revisi Tahap 1 dan hasil eksperimen Tahap 2.)*
