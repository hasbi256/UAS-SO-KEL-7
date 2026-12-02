# Proyek UAS Sistem Operasi - Kelompok 7
Evaluasi pengaruh konfigurasi swap terhadap kinerja dan stabilitas Linux (WSL2) dengan RAM terbatas.

## Struktur
- `scripts/run_scenario.sh` : menjalankan satu skenario (S1-S5) beberapa kali, menyimpan data mentah.
- `scripts/analyze.py`      : mengolah data mentah menjadi CSV dan ringkasan (rata-rata, SD).
- `data/mentah/`            : data mentah per uji (vmstat.log, probe.log, stress.log, meta.txt, dmesg_oom.txt).
- `data/hasil_pengujian.csv`: hasil per uji (dibuat otomatis).
- `hasil-pengujian/`        : ringkasan.csv, ringkasan.md, grafik (jika matplotlib ada).
- `logs/`                   : catatan lingkungan dan konfigurasi swap.
- `screenshots/`            : bukti tangkapan layar asli (isi manual).
- `dokumentasi/`            : catatan progres dan kendala (isi manual).

## Lingkungan
Windows host, WSL2 (batas dikontrol di `C:\Users\<nama>\.wslconfig`), Ubuntu di WSL2.
Dependensi: `sudo apt install -y stress-ng htop sysstat` (python3 sudah tersedia).

## Skenario
| ID | Konfigurasi | .wslconfig |
|---|---|---|
| S1 | Tanpa swap | memory=4GB, processors=4, swap=0 |
| S2 | Swap bawaan WSL | memory=4GB, processors=4 (tanpa baris swap) |
| S3 | Swap file 1 GB | swap=0 + file manual |
| S4 | Swap file 2 GB | swap=0 + file manual |
| S5 | Swap file 4 GB | swap=0 + file manual |

## Menjalankan
    cd ~/proyek-sistem-operasi/scripts
    ./run_scenario.sh S1        # lalu S3, S4, S5 (konfigurasi swap=0)
    # ubah .wslconfig (hapus swap=0), wsl --shutdown, buka Ubuntu, lalu:
    ./run_scenario.sh S2
    python3 analyze.py

## Metrik
- Swap puncak (MB): nilai maksimum kolom `swpd` vmstat selama uji.
- Swap-out/swap-in, major fault: selisih `pswpout`, `pswpin`, `pgmajfault` di /proc/vmstat.
- Bogo ops/s: keluaran stress-ng (--metrics-brief).
- CPU, I/O wait: rata-rata vmstat.
- Probe (ms): waktu menjalankan perintah sepele (/bin/true) tiap 1 detik selama beban; operasionalisasi "lag".
- Stabilitas: "Tidak stabil" bila oom_kill naik; "Gagal" bila exit code tidak nol; "Stabil, melambat" bila probe maksimum > 1000 ms (ambang ditetapkan kelompok); selain itu "Stabil".

## Catatan metodologi
Hasil berlaku untuk WSL2 pada satu mesin dan tidak setara dengan Linux host atau VirtualBox. Angka dari jurnal hanya pembanding dengan sitasi, bukan hasil proyek ini.
