# Catatan Revisi Tahap 1 & Dokumentasi Eksperimen Tahap 2

## 1. Revisi Aplikasi Tahap 1 (Berdasarkan Masukan Diskusi Kelas)

### Masukan Diskusi Kelas
Pada Tahap 1, halaman analisis (`Soal`) menampilkan daftar 8 soal BPIC17 (`11.7 A–E`, `11.15`, `11.18`, `11.22`) secara langsung sebagai panel/tab statis khusus dataset BPIC17. Masukan dosen mengarahkan agar aplikasi dikembangkan sebagai **tool process mining bersifat general-purpose**:
- Soal/latihan tidak lagi ditampilkan sebagai daftar tab statis khusus BPIC17.
- Hasil analisis **baru muncul secara dinamis ketika pengguna menerapkan filter** pada event log yang sedang dimuat (baik BPIC17, Sepsis Cases, maupun berkas XES lain yang valid).
- Seluruh fungsi Tahap 1 pada BPIC17 tetap dipertahankan dan dapat diuji ulang tanpa angka atau nama aktivitas yang ditanam langsung (*hard-coded*) pada fitur umum.

### Perubahan yang Dilakukan
1. **Halaman `Soal` direfaktor menjadi `Filter & Analisis` ([gui/page_filter.py](gui/page_filter.py) & [core/generic_filter.py](core/generic_filter.py)):**
   - Menyediakan *Filter Builder* umum berbasis PM4Py dengan 8 jenis filter: `Contains`, `Endpoint Akhir`, `Endpoint Awal`, `Pengulangan Aktivitas (≥ N×)`, `Pengulangan Resource Sama (≥ N×)`, `Eventually Follows (A → B)`, `Jumlah Keseluruhan Case`, dan `Rata-rata Cycle Time`.
   - Dropdown daftar aktivitas dan nilai `lifecycle:transition` diisi otomatis dari berkas XES yang sedang aktif (tidak *hard-coded*).
   - Panel **Hasil filter aktif** dimulai dalam keadaan kosong saat file XES dimuat; setiap filter yang diterapkan baru akan muncul sebagai item hasil lengkap dengan ringkasan, daftar case terpilih, bukti trace ber-highlight kuning, integrasi ke **Kasus** (*Case Explorer*), dan ekspor CSV.
   - Menu **`Preset BPIC17 ▾`** tetap disediakan sebagai opsi untuk memuat parameter Latihan Bab 11 (Tahap 1) ke dalam mesin filter yang sama agar seluruh fitur Tahap 1 tetap terjaga 100%.
2. **Penyeragaman Identitas General-Purpose:**
   - Judul aplikasi, menu **Tentang** (`v2.0.0`), pesan peringatan validasi di [core/loader.py](core/loader.py), halaman **Data** (menambahkan tampilan jumlah aktivitas), halaman **Kasus**, dan halaman **Ekspor** diperbarui agar mendukung event log XES apa pun secara konsisten.
3. **Penambahan Fitur Tahap 2 — `Discovery & Evaluasi` (`F08`–`F12`):**
   - [core/discovery.py](core/discovery.py): Process discovery (`pm4py.discover_petri_net_alpha`, `pm4py.discover_petri_net_inductive`), soundness (`pm4py.check_soundness` dengan parsing tuple Boolean yang aman serta isolasi timeout subproses), dan 4 dimensi kualitas (`fitness_token_based_replay`, `precision_token_based_replay`, `generalization_tbr`, `simplicity_petri_net`) dengan parameter default PM4Py serta penanganan `N/A` bila gagal/timeout.
   - [core/petri_layout.py](core/petri_layout.py) & [gui/petri_canvas.py](gui/petri_canvas.py): Visualisasi Petri net interaktif (place, transisi, transisi senyap `τ`, arc, initial/final marking, zoom, pan, fit-to-view) dan ekspor gambar **PNG** serta vektor **SVG**.

### Bukti Uji Ulang (Regression & Stage 2 Verification)
- Seluruh **12 unit test Tahap 1** (`tests/test_analyzers.py` — 8 skenario edge case, reproduktibilitas, ekspor CSV, validasi error) lulus **100% tanpa regresi**.
- Seluruh **5 test baru Tahap 2** (`tests/test_stage2_discovery.py` — filter general-purpose tanpa hard-code, parsing tuple `check_soundness`, discovery + evaluasi Alpha & Inductive Miner pada log sintetis, penanganan kegagalan `N/A`, serta pengujian end-to-end pada `Sepsis Cases - Event Log.xes.gz`) lulus **100%**.

---

## 2. Konfigurasi & Hasil Eksperimen Tahap 2 (Exercise 11.10 — Sepsis Cases)

- **Dataset:** `Sepsis Cases - Event Log.xes.gz` (4TU.ResearchData, `1.050` case · `15.214` event · `16` aktivitas unik · `lifecycle:transition = complete` · tidak memiliki `org:resource`, tersedia `org:group`).
- **Urutan Event:** Deterministik berdasarkan `time:timestamp` (UTC) dengan tie-break posisi asli di XES (`mergesort`).
- **Lingkungan:** Python `3.12.4` · PM4Py `2.7.23.13` · Pandas `3.1.1` · PySide6 `6.12.0` · NetworkX `3.7`.
- **Cakupan Data:** Seluruh Sepsis Log (`1.050` case, `15.214` event) digunakan secara identik untuk kedua algoritma.

| Dimensi / Metrik | Alpha Miner (`default`) | Inductive Miner (`noise_threshold = 0.0`) | Fungsi PM4Py |
|---|---:|---:|---|
| **Struktur Petri Net** | 6 place · 16 transisi (16 visible, 0 τ) · 34 arc | 39 place · 50 transisi (16 visible, 34 τ) · 116 arc | `discover_petri_net_alpha` / `discover_petri_net_inductive` |
| **Initial / Final Marking** | `{start: 1}` / `{end: 1}` | `{source: 1}` / `{sink: 1}` | — |
| **Waktu Discovery** | `± 0,07` detik | `± 1,0` detik | *(tidak termasuk impor & render)* |
| **Correctness · Soundness** | **Not Sound** *(bukan WF-net: transisi `Admission IC` tidak terhubung / isolated)* | **N/A** *(timeout WOFLAN > 30 dtk akibat ledakan ruang keadaan pada 9 cabang paralel / 34 transisi senyap)* | `pm4py.check_soundness(net, im, fm)` |
| **Fitness (`log_fitness`)** | **`0,2659`** *(0,0% fitting traces)* | **`1,0000`** *(100,0% fitting traces)* | `pm4py.fitness_token_based_replay` |
| **Precision** | **`0,4426`** | **`0,2576`** | `pm4py.precision_token_based_replay` |
| **Generalization** | **`0,9132`** | **`0,9025`** | `pm4py.generalization_tbr` |
| **Simplicity** | **`0,4783`** | **`0,6224`** | `pm4py.simplicity_petri_net` |

### Catatan Interpretasi Singkat
- **Alpha Miner** gagal menangani noise, loop pendek, dan variasi tinggi pada Sepsis Log: menghasilkan transisi `Admission IC` yang terputus (`Not Sound`), sehingga sebagian besar trace gagal di-replay (**Fitness rendah `0,2659`**). Namun karena jalur yang diizinkan sedikit, **Precision-nya (`0,4426`)** lebih tinggi dibandingkan Inductive Miner.
- **Inductive Miner (`noise_threshold = 0.0`)** menjamin **Fitness sempurna (`1,0000`)** karena harus mencakup seluruh 1.050 case tanpa membuang noise. Akibatnya model membentuk banyak struktur paralel (`+`) dan opsi skip (`τ`), sehingga **Precision menurun (`0,2576`)** (cenderung *underfitting*), dan pemeriksaan WOFLAN berbasis *coverability graph* mengalami *state-space explosion* sehingga ditampilkan jujur sebagai **N/A** beserta penyebabnya (tidak diganti angka 0).
