#!/usr/bin/env python3
"""analyze.py - mengolah data mentah (data/mentah/*/) menjadi CSV per-uji dan ringkasan.
Tidak ada angka bawaan: semua nilai berasal dari berkas mentah hasil run_scenario.sh."""
import csv, glob, os, re, statistics as st

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
RAW = os.path.join(ROOT, "data", "mentah")
OUT_CSV = os.path.join(ROOT, "data", "hasil_pengujian.csv")
OUT_DIR = os.path.join(ROOT, "hasil-pengujian")
os.makedirs(OUT_DIR, exist_ok=True)

LAG_AMBANG_MS = 1000  # ambang operasional "melambat": probe terlama > 1 detik (ditetapkan kelompok)


def read_meta(p):
    d = {}
    for line in open(p, encoding="utf-8"):
        if "=" in line:
            k, v = line.strip().split("=", 1)
            d[k] = v
    return d


def parse_vmstat(p):
    names, rows = None, []
    for line in open(p, encoding="utf-8", errors="ignore"):
        parts = line.split()
        if not parts:
            continue
        if "swpd" in parts:
            names = parts
            continue
        if names and parts[0].isdigit() and len(parts) >= len(names) - 1:
            try:
                rows.append({n: float(v) for n, v in zip(names, parts)})
            except ValueError:
                pass
    rows = rows[1:]  # baris pertama = rata-rata sejak boot, dibuang
    if not rows:
        return {}
    cpu = [r.get("us", 0) + r.get("sy", 0) for r in rows]
    return {
        "swap_puncak_mb": max(r["swpd"] for r in rows) / 1024,
        "cpu_rata": st.mean(cpu),
        "iowait_rata": st.mean(r.get("wa", 0) for r in rows),
        "si_rata_kb_s": st.mean(r.get("si", 0) for r in rows),
        "so_rata_kb_s": st.mean(r.get("so", 0) for r in rows),
    }


def parse_probe(p):
    ms = []
    for line in open(p, encoding="utf-8", errors="ignore"):
        a = line.split()
        if len(a) == 2:
            try:
                ms.append((float(a[1]) - float(a[0])) * 1000)
            except ValueError:
                pass
    if not ms:
        return {}
    return {"probe_rata_ms": st.mean(ms), "probe_maks_ms": max(ms), "probe_n": len(ms)}


def parse_stress(p):
    txt = open(p, encoding="utf-8", errors="ignore").read()
    m = re.search(r"metrc:.*?\svm\s+(\d+)\s+([\d.]+)\s+([\d.]+)\s+([\d.]+)\s+([\d.]+)", txt)
    return {"bogo_ops_s": float(m.group(5))} if m else {}


def stabilitas(row):
    if row["oom_kill"] > 0:
        return "Tidak stabil (OOM kill)"
    if row["exit_code"] != 0:
        return "Gagal (exit code %d)" % row["exit_code"]
    if row.get("probe_maks_ms", 0) > LAG_AMBANG_MS:
        return "Stabil, melambat (probe maks > %d ms)" % LAG_AMBANG_MS
    return "Stabil"


rows = []
for d in sorted(glob.glob(os.path.join(RAW, "S*_u*"))):
    mp = os.path.join(d, "meta.txt")
    if not os.path.exists(mp):
        continue
    m = read_meta(mp)
    r = {
        "waktu_mulai": m["start"], "skenario": m["scenario"], "konfigurasi": m["config"],
        "ulangan": int(m["rep"]), "beban_mb": int(m["load_mb"]), "timeout_s": int(m["timeout_s"]),
        "memtotal_mb": int(m["memtotal_mb"]), "swaptotal_mb": int(m["swaptotal_mb"]),
        "memavail_awal_mb": int(m["memavail_start_mb"]), "exit_code": int(m["exit_code"]),
        "swapin_halaman": int(m["pswpin1"]) - int(m["pswpin0"]),
        "swapout_halaman": int(m["pswpout1"]) - int(m["pswpout0"]),
        "major_fault": int(m["pgmajfault1"]) - int(m["pgmajfault0"]),
        "oom_kill": int(m["oom1"]) - int(m["oom0"]),
    }
    for fn, f in (("vmstat.log", parse_vmstat), ("probe.log", parse_probe), ("stress.log", parse_stress)):
        fp = os.path.join(d, fn)
        if os.path.exists(fp):
            r.update(f(fp))
    r["stabilitas"] = stabilitas(r)
    rows.append(r)

if not rows:
    print("Belum ada data di", RAW)
    raise SystemExit(0)

order = {"S1": 1, "S2": 2, "S3": 3, "S4": 4, "S5": 5}
rows.sort(key=lambda r: (order.get(r["skenario"], 9), r["ulangan"]))
cols = ["waktu_mulai", "skenario", "konfigurasi", "ulangan", "beban_mb", "timeout_s", "memtotal_mb",
        "swaptotal_mb", "memavail_awal_mb", "swap_puncak_mb", "swapin_halaman", "swapout_halaman",
        "major_fault", "oom_kill", "exit_code", "bogo_ops_s", "cpu_rata", "iowait_rata",
        "probe_rata_ms", "probe_maks_ms", "stabilitas"]
with open(OUT_CSV, "w", newline="", encoding="utf-8") as f:
    w = csv.DictWriter(f, fieldnames=cols, extrasaction="ignore", lineterminator="\n")
    w.writeheader()
    for r in rows:
        w.writerow({k: (round(v, 2) if isinstance(v, float) else v) for k, v in r.items()})

metrics = [("swap_puncak_mb", "Swap puncak (MB)"), ("swapout_halaman", "Swap-out (halaman)"),
           ("major_fault", "Major fault"), ("bogo_ops_s", "Bogo ops/s"), ("cpu_rata", "CPU (%)"),
           ("iowait_rata", "I/O wait (%)"), ("probe_rata_ms", "Probe rata-rata (ms)"),
           ("probe_maks_ms", "Probe maks (ms)")]
summary = []
for sc in sorted({r["skenario"] for r in rows}, key=lambda s: order.get(s, 9)):
    g = [r for r in rows if r["skenario"] == sc]
    s = {"skenario": sc, "konfigurasi": g[0]["konfigurasi"], "n": len(g),
         "oom_kill_run": sum(1 for r in g if r["oom_kill"] > 0)}
    for k, _ in metrics:
        v = [r[k] for r in g if k in r]
        s[k + "_mean"] = round(st.mean(v), 2) if v else ""
        s[k + "_sd"] = round(st.stdev(v), 2) if len(v) > 1 else (0 if v else "")
    summary.append(s)
scols = ["skenario", "konfigurasi", "n", "oom_kill_run"] + [k + t for k, _ in metrics for t in ("_mean", "_sd")]
with open(os.path.join(OUT_DIR, "ringkasan.csv"), "w", newline="", encoding="utf-8") as f:
    w = csv.DictWriter(f, fieldnames=scols, lineterminator="\n")
    w.writeheader(); w.writerows(summary)

with open(os.path.join(OUT_DIR, "ringkasan.md"), "w", encoding="utf-8") as f:
    f.write("| Skenario | n | OOM (run) | " + " | ".join(l for _, l in metrics) + " |\n")
    f.write("|" + "---|" * (3 + len(metrics)) + "\n")
    for s in summary:
        cells = ["%s ± %s" % (s[k + "_mean"], s[k + "_sd"]) if s[k + "_mean"] != "" else "-" for k, _ in metrics]
        f.write("| %s (%s) | %d | %d | %s |\n" % (s["skenario"], s["konfigurasi"], s["n"], s["oom_kill_run"], " | ".join(cells)))

try:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    for k, label in (("swap_puncak_mb", "Swap puncak (MB)"), ("bogo_ops_s", "Bogo ops/s"), ("probe_maks_ms", "Probe maks (ms)")):
        xs = [s["skenario"] for s in summary if s[k + "_mean"] != ""]
        ys = [s[k + "_mean"] for s in summary if s[k + "_mean"] != ""]
        es = [s[k + "_sd"] for s in summary if s[k + "_mean"] != ""]
        if xs:
            plt.figure(figsize=(6, 3.5)); plt.bar(xs, ys, yerr=es, capsize=4)
            plt.ylabel(label); plt.title(label + " per skenario (rata-rata ± SD)"); plt.tight_layout()
            plt.savefig(os.path.join(OUT_DIR, "grafik_%s.png" % k), dpi=150); plt.close()
except ImportError:
    print("(matplotlib belum terpasang; grafik dilewati)")

print("CSV   :", OUT_CSV)
print("Ringkasan:", os.path.join(OUT_DIR, "ringkasan.md"))
