#!/usr/bin/env bash
# run_scenario.sh - menjalankan SATU skenario uji swap (S1..S5) beberapa kali.
# Pemakaian : ./run_scenario.sh <S1|S2|S3|S4|S5> [ULANGAN=3] [TIMEOUT_DETIK=60] [LOAD_MB=otomatis]
# Contoh    : ./run_scenario.sh S3
# Pilot     : PILOT=1 ./run_scenario.sh S3 1 20   (hasil ke data/pilot, tidak masuk analisis)
export LC_ALL=C
set -u

if [ $# -lt 1 ]; then
  echo "Pemakaian: $0 <S1|S2|S3|S4|S5> [ULANGAN=3] [TIMEOUT_DETIK=60] [LOAD_MB=otomatis]"
  exit 1
fi

SC="$1"; REPS="${2:-3}"; TMO="${3:-60}"
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
RAW="$ROOT/data/mentah"
[ -n "${PILOT:-}" ] && RAW="$ROOT/data/pilot"
LOGS="$ROOT/logs"
mkdir -p "$RAW" "$LOGS"
SWAPFILE=/myswapfile

case "$SC" in
  S1) CFG="Tanpa swap (0 GB)";  SIZE=0  ;;
  S2) CFG="Swap bawaan WSL";    SIZE=-1 ;;
  S3) CFG="Swap file 1 GB";     SIZE=1  ;;
  S4) CFG="Swap file 2 GB";     SIZE=2  ;;
  S5) CFG="Swap file 4 GB";     SIZE=4  ;;
  *)  echo "Skenario tidak dikenal: $SC"; exit 1 ;;
esac

memtotal_mb() { awk '/^MemTotal/{print int($2/1024)}' /proc/meminfo; }
memavail_mb() { awk '/^MemAvailable/{print int($2/1024)}' /proc/meminfo; }
swaptotal_mb() { awk '/^SwapTotal/{print int($2/1024)}' /proc/meminfo; }
vmk() { awk -v k="$1" '$1==k{print $2}' /proc/vmstat; }

MEMTOTAL=$(memtotal_mb)
LOAD="${4:-$(( MEMTOTAL * 90 / 100 ))}"

# ---- pemeriksaan kondisi awal (keamanan) ----
SW0=$(swaptotal_mb)
if [ "$SIZE" -ge 0 ] && [ "$SW0" -ne 0 ]; then
  echo "BERHENTI: swap sudah aktif ($SW0 MB). Untuk S1/S3/S4/S5 .wslconfig harus berisi swap=0,"
  echo "lalu jalankan 'wsl --shutdown' di PowerShell dan buka Ubuntu lagi."
  exit 1
fi
if [ "$SIZE" -eq -1 ] && [ "$SW0" -eq 0 ]; then
  echo "BERHENTI: S2 butuh swap bawaan WSL. Hapus baris swap=0 dari .wslconfig, wsl --shutdown, buka Ubuntu lagi."
  exit 1
fi

echo "== Skenario $SC ($CFG) | ulangan=$REPS | timeout=${TMO}s | beban=${LOAD}M | MemTotal=${MEMTOTAL}M"
sudo -v || exit 1

# ---- catat lingkungan (bukti) ----
{
  echo "### $(date)  skenario=$SC"
  grep PRETTY_NAME /etc/os-release; uname -r; echo "nproc=$(nproc)"
  stress-ng --version 2>&1 | head -1
  cat /proc/sys/vm/swappiness
  free -h; swapon --show
  cat /mnt/c/Users/*/.wslconfig 2>/dev/null
} >> "$LOGS/lingkungan.txt" 2>&1

VMPID=""; PRPID=""
cleanup() {
  [ -n "$VMPID" ] && kill "$VMPID" 2>/dev/null
  [ -n "$PRPID" ] && kill "$PRPID" 2>/dev/null
  if [ "$SIZE" -gt 0 ]; then sudo swapoff "$SWAPFILE" 2>/dev/null; sudo rm -f "$SWAPFILE"; fi
}
trap cleanup EXIT

# ---- konfigurasi swap file (S3-S5) ----
if [ "$SIZE" -gt 0 ]; then
  {
    sudo fallocate -l "${SIZE}G" "$SWAPFILE" || exit 1
    sudo chmod 600 "$SWAPFILE"
    sudo mkswap "$SWAPFILE"
    sudo swapon "$SWAPFILE"
    swapon --show
    free -h
  } 2>&1 | tee "$LOGS/setup_${SC}.txt"
  [ "$(swaptotal_mb)" -gt 0 ] || { echo "Swap gagal aktif, berhenti."; exit 1; }
fi

for i in $(seq 1 "$REPS"); do
  sudo -v
  echo "---- $SC ulangan $i/$REPS ----"
  # kondisi awal seragam: kosongkan swap & cache
  if [ "$SIZE" -gt 0 ]; then sudo swapoff "$SWAPFILE" && sudo swapon "$SWAPFILE"; fi
  sync; echo 3 | sudo tee /proc/sys/vm/drop_caches >/dev/null
  sleep 5
  D="$RAW/${SC}_u${i}"; rm -rf "$D"; mkdir -p "$D"

  MA=$(memavail_mb); ST=$(swaptotal_mb)
  IN0=$(vmk pswpin); OUT0=$(vmk pswpout); MJ0=$(vmk pgmajfault); OOM0=$(vmk oom_kill)

  vmstat -n 1 > "$D/vmstat.log" & VMPID=$!
  ( while true; do s=$EPOCHREALTIME; /bin/true; e=$EPOCHREALTIME; echo "$s $e"; sleep 1; done ) > "$D/probe.log" & PRPID=$!

  START=$(date '+%F %T')
  stress-ng --vm 1 --vm-bytes "${LOAD}M" --oomable --timeout "${TMO}s" --metrics-brief > "$D/stress.log" 2>&1
  EC=$?
  sleep 2
  kill "$VMPID" "$PRPID" 2>/dev/null; wait "$VMPID" "$PRPID" 2>/dev/null; VMPID=""; PRPID=""

  IN1=$(vmk pswpin); OUT1=$(vmk pswpout); MJ1=$(vmk pgmajfault); OOM1=$(vmk oom_kill)
  sudo dmesg 2>/dev/null | grep -iE 'out of memory|oom-kill|killed process' | tail -n 5 > "$D/dmesg_oom.txt"
  cat > "$D/meta.txt" <<META
scenario=$SC
config=$CFG
rep=$i
start=$START
load_mb=$LOAD
timeout_s=$TMO
memtotal_mb=$MEMTOTAL
swaptotal_mb=$ST
memavail_start_mb=$MA
exit_code=$EC
pswpin0=$IN0
pswpin1=$IN1
pswpout0=$OUT0
pswpout1=$OUT1
pgmajfault0=$MJ0
pgmajfault1=$MJ1
oom0=$OOM0
oom1=$OOM1
META
  echo "   selesai: exit_code=$EC  pswpout=$((OUT1-OUT0))  oom_kill=$((OOM1-OOM0))"
  free -h | sed -n '1,3p'
  echo "   jeda 15 detik..."; sleep 15
done

if [ -z "${PILOT:-}" ]; then python3 "$ROOT/scripts/analyze.py"; fi
echo "== Selesai skenario $SC. Swap saat ini:"; swapon --show; free -h | sed -n '1,3p'
