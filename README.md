# LAPAN-A3 telemetry explorer

Proyek mandiri untuk unggahan dan pemeriksaan awal telemetri LAPAN-A3. Proyek
ini tidak membaca atau mengubah folder data A3 secara otomatis, dan tidak
terhubung ke proyek LAPAN-A2.

## Status parser

- `build_all_passes.py`: memindai log pass terstruktur A3 bernama
  `YYYYMMDD_HHMMSSlog_<stasiun>.txt`, `...ltt_...txt`, dan `...event_...txt`.
  CSV berisi baris PCU, ACS (wheel HCP dipisah), VAS/STS, dan LTT yang dapat
  diparse dari field/tabel berlabel. Berkas TXT berisi frame Tele/Byte mentah,
  PCDHS, dan workbook tidak didekode tanpa format paket/ICD. Folder `Data Flash`
  dan `Scheduler_LAPAN-A3` dikecualikan sepenuhnya karena berisi mission plan,
  bukan telemetri yang diterima satelit. Baris dengan waktu log, waktu pass,
  atau waktu sistem PCU setelah tanggal hari ini juga dikecualikan; tanggal
  sumber tidak diubah. File salinan dengan isi byte-identik dilewati.
- Hasil lokal ditulis ke `parsed_output/all_passes_telemetry.csv` dan diabaikan
  Git. Dashboard otomatis membaca hasil lokal tersebut; unggahan CSV dapat
  menggantikannya. Repository/deploy publik tidak membawa CSV hasil parser.
- CSV: mengikuti alur dashboard LAPAN-A2 dengan tampilan analisis per pass,
  laporan harian, analisis mingguan, ikhtisar telemetry, dan kualitas data.
  Kolom wajib all-passes adalah `timestamp_log`, `telemetry_type`, dan
  `pass_id`. Jika `pcu_system_time` tersedia, waktu itu dipakai untuk baris PCU;
  timestamp log menjadi fallback dan digunakan untuk jenis telemetry lain.
  Filter stasiun/pass/jenis/tanggal serta tabel, grafik, ringkasan, dan ekspor
  hanya menggunakan data yang diunggah.
- TXT: mengekstrak timestamp, kategori event, dan label paket untuk timeline.
  Baris asli yang mungkin berisi lokasi, command, atau payload disembunyikan
  sampai pengunggah memilih untuk menampilkannya.
- PCDHS: mencatat ukuran dan SHA-256; format biner belum didekode.
- XLSX: menampilkan nama sheet, ukuran, dan header; isi sel tidak ditampilkan.
- Field attitude VAS/STS yang berlabel (quaternion dan RA/DE/AZ) serta field LTT
  yang berlabel dimasukkan apa adanya. Transformasi/interpretasi orbit-attitude,
  diagnosis kesehatan, dan alarm batas engineering tetap menunggu ICD,
  kerangka koordinat, serta batas parameter yang disetujui.

Aplikasi tidak menulis unggahan ke file maupun menyimpannya secara persisten.
Penyedia hosting dapat memiliki kebijakan operasionalnya sendiri. Ringkasan
event yang diunduh hanya memuat metadata event, bukan baris log mentah.

## Menjalankan lokal

```powershell
py -3 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python build_all_passes.py
streamlit run app.py
```

Jika folder sumber tidak berada di sebelah folder proyek, berikan path secara
eksplisit:

```powershell
python build_all_passes.py --input-dir "C:\path\ke\A3"
```

Jalankan pengujian dari folder proyek dengan
`python -m unittest discover -s tests -t .`.

## Deploy ke Streamlit Community Cloud

Repository aplikasi: <https://github.com/nrbaiti/LAPAN-A3-LOG>. Untuk
deploy:

1. Masuk ke [Streamlit Community Cloud](https://share.streamlit.io/) dengan
   akun GitHub yang memiliki akses ke repository.
2. Pilih **Create app** lalu **Yup, I have an app**.
3. Pilih repository `nrbaiti/LAPAN-A3-LOG`, branch `main`, dan file
   `app.py`.
4. Pilih versi Python yang didukung oleh Community Cloud, lalu deploy.

`requirements.txt` berada di root repository sehingga dependensi terpasang
otomatis. Repository ini sengaja tidak berisi CSV, log, maupun data mission
plan. Karena itu, dashboard cloud tidak akan memiliki CSV lokal hasil parser;
unggah hanya CSV telemetry yang telah disetujui untuk diproses di cloud.
Aplikasi publik dapat diakses orang lain, dan file unggahan dikirim ke server
cloud untuk diproses meskipun aplikasi tidak menyimpannya. Jangan unggah data
pemerintah yang dibatasi tanpa persetujuan keamanan/pengelola data. Bila
pemrosesan cloud tidak diizinkan, jalankan lokal atau deploy pada server
internal yang disetujui.
