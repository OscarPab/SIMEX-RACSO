#!/usr/bin/env python3
"""
Suite reproducible (headless / CLI) de benchmarks MPI para SIMEX-RACSO.
Ejecuta pruebas de:
  1. Strong scaling (carga fija) para mc_core, sim_core, colision_core y anim_core.
  2. Weak scaling (carga proporcional a p) para mc_core y sim_core.
Guarda datos crudos y estadísticas (media, std, mediana, IQR, speedup, eficiencia)
en results/benchmarks/.
"""
import argparse
import csv
import os
import platform
import re
import subprocess
import sys
from pathlib import Path

import numpy as np


def to_wsl_path(win_path: str) -> str:
    p = os.path.abspath(win_path).replace("\\", "/")
    m = re.match(r"^([A-Za-z]):/(.*)$", p)
    if m:
        return f"/mnt/{m.group(1).lower()}/{m.group(2)}"
    return p


def run_mpi_cmd(workdir: str, mpi_args: str, use_wsl: bool, timeout: int = 180) -> str:
    if use_wsl:
        wsl_dir = to_wsl_path(workdir)
        cmd = ["wsl", "bash", "-c", f"cd '{wsl_dir}' && {mpi_args}"]
    else:
        cmd = ["bash", "-c", f"cd '{workdir}' && {mpi_args}"]
    res = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    if res.returncode != 0:
        raise RuntimeError(f"Error ejecutando '{mpi_args}':\n{res.stderr}\n{res.stdout}")
    return res.stdout


def parse_csv_metrics(output: str) -> list[str]:
    for line in output.splitlines():
        if line.startswith("CSV_METRICS,"):
            return line.strip().split(",")[1:]
    raise ValueError(f"No se encontró línea CSV_METRICS en salida:\n{output}")


def summarize_group(rows: list[dict], time_key: str) -> list[dict]:
    by_p = {}
    for r in rows:
        by_p.setdefault(int(r["p"]), []).append(r)

    summary = []
    p_sorted = sorted(by_p.keys())
    t1_mean = float(np.mean([float(x[time_key]) for x in by_p[p_sorted[0]]]))
    t1_std = float(np.std([float(x[time_key]) for x in by_p[p_sorted[0]]], ddof=1)) if len(by_p[p_sorted[0]]) > 1 else 0.0

    for p in p_sorted:
        grp = by_p[p]
        vals = np.array([float(x[time_key]) for x in grp], dtype=float)
        mean_t = float(np.mean(vals))
        std_t = float(np.std(vals, ddof=1)) if len(vals) > 1 else 0.0
        med_t = float(np.median(vals))
        iqr_t = float(np.percentile(vals, 75) - np.percentile(vals, 25))
        speedup = t1_mean / mean_t if mean_t > 0 else 0.0
        # Propagacion de incertidumbre de S = T1 / Tp
        sp_err = speedup * np.sqrt((t1_std / t1_mean) ** 2 + (std_t / mean_t) ** 2) if (t1_mean > 0 and mean_t > 0) else 0.0
        eff = (speedup / p) * 100.0
        eff_err = (sp_err / p) * 100.0

        rec = {
            "p": p,
            "reps": len(vals),
            "t_mean_s": mean_t,
            "t_std_s": std_t,
            "t_median_s": med_t,
            "t_iqr_s": iqr_t,
            "speedup": speedup,
            "speedup_err": sp_err,
            "efficiency_pct": eff,
            "efficiency_err_pct": eff_err,
        }
        for extra in ("t_io", "t_comm", "t_comp", "t_e2e"):
            if extra in grp[0]:
                rec[f"{extra}_mean_s"] = float(np.mean([float(x[extra]) for x in grp]))
                rec[f"{extra}_std_s"] = float(np.std([float(x[extra]) for x in grp], ddof=1)) if len(grp) > 1 else 0.0
        summary.append(rec)
    return summary


def write_csv(path: Path, rows: list[dict]) -> None:
    if not rows:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)


def main() -> int:
    parser = argparse.ArgumentParser(description="Benchmarks reproducibles MPI para SIMEX-RACSO.")
    parser.add_argument("--procs", nargs="+", type=int, default=[1, 2, 3, 4], help="Lista de procesos MPI")
    parser.add_argument("--reps", type=int, default=10, help="Repeticiones por configuración")
    parser.add_argument("--mc-n", type=int, default=50_000_000, help="Muestras base para mc_core")
    parser.add_argument("--sim-n", type=int, default=100_000, help="Eventos base para sim_core")
    parser.add_argument("--col-reps", type=int, default=50, help="Repeticiones internas para colision_core (compute benchmark)")
    parser.add_argument("--outdir", default="results/benchmarks", help="Directorio de salida")
    args = parser.parse_args()

    workdir = str(Path.cwd())
    use_wsl = platform.system().lower().startswith("win")
    outdir = Path(args.outdir)
    outdir.mkdir(parents=True, exist_ok=True)

    print(f"[+] Ejecutando benchmarks en {workdir} (WSL={use_wsl}, procs={args.procs}, reps={args.reps})")

    # Calentamiento de cache binario cern_cache.dat antes de medir colision_core
    if os.path.exists("datos_cern.csv"):
        print("[+] Preparando cache binario cern_cache.dat...")
        run_mpi_cmd(workdir, "mpirun -np 1 ./colision_core 0 120 1", use_wsl)

    # 1. Strong scaling: mc_core
    mc_strong = []
    for p in args.procs:
        print(f"  -> mc_core (strong, p={p}, N={args.mc_n:,})...")
        for rep in range(1, args.reps + 1):
            out = run_mpi_cmd(workdir, f"mpirun -np {p} ./mc_core {args.mc_n}", use_wsl)
            m = parse_csv_metrics(out)
            mc_strong.append({
                "kernel": m[0], "p": int(m[1]), "rep": rep, "n_total": int(m[2]),
                "t_comp": float(m[3]), "t_comm": float(m[4]), "t_total": float(m[5]),
                "estimate": float(m[6]), "sigma_est": float(m[7]), "abs_err": float(m[8]),
            })
    write_csv(outdir / "mc_strong_raw.csv", mc_strong)
    write_csv(outdir / "mc_strong_summary.csv", summarize_group(mc_strong, "t_total"))

    # 2. Weak scaling: mc_core (N_total = p * (mc_n // 2))
    mc_weak_base = args.mc_n // 2
    mc_weak = []
    for p in args.procs:
        n_p = mc_weak_base * p
        print(f"  -> mc_core (weak, p={p}, N={n_p:,})...")
        for rep in range(1, args.reps + 1):
            out = run_mpi_cmd(workdir, f"mpirun -np {p} ./mc_core {n_p}", use_wsl)
            m = parse_csv_metrics(out)
            mc_weak.append({
                "kernel": m[0], "p": int(m[1]), "rep": rep, "n_total": int(m[2]),
                "t_comp": float(m[3]), "t_comm": float(m[4]), "t_total": float(m[5]),
                "estimate": float(m[6]), "sigma_est": float(m[7]), "abs_err": float(m[8]),
            })
    write_csv(outdir / "mc_weak_raw.csv", mc_weak)
    write_csv(outdir / "mc_weak_summary.csv", summarize_group(mc_weak, "t_total"))

    # 3. Strong scaling: sim_core (Voigtian Z boson)
    sim_strong = []
    for p in args.procs:
        print(f"  -> sim_core (strong, p={p}, N={args.sim_n:,}, Voigt Z)...")
        for rep in range(1, args.reps + 1):
            out = run_mpi_cmd(
                workdir,
                f"mpirun -np {p} ./sim_core {args.sim_n} 91.1876 10.0 100.0 -2.4 2.4 1.5 voigt 2.4952",
                use_wsl,
            )
            m = parse_csv_metrics(out)
            sim_strong.append({
                "kernel": m[0], "p": int(m[1]), "rep": rep, "n_events": int(m[2]),
                "attempts": int(m[3]), "acc_eff_pct": float(m[4]),
                "t_io": float(m[5]), "t_comm": float(m[6]), "t_comp": float(m[7]),
                "t_par": float(m[8]), "t_e2e": float(m[9]),
            })
    write_csv(outdir / "sim_strong_raw.csv", sim_strong)
    write_csv(outdir / "sim_strong_summary.csv", summarize_group(sim_strong, "t_par"))

    # 4. Weak scaling: sim_core
    sim_weak_base = args.sim_n // 2
    sim_weak = []
    for p in args.procs:
        n_p = sim_weak_base * p
        print(f"  -> sim_core (weak, p={p}, N={n_p:,})...")
        for rep in range(1, args.reps + 1):
            out = run_mpi_cmd(
                workdir,
                f"mpirun -np {p} ./sim_core {n_p} 91.1876 10.0 100.0 -2.4 2.4 1.5 voigt 2.4952",
                use_wsl,
            )
            m = parse_csv_metrics(out)
            sim_weak.append({
                "kernel": m[0], "p": int(m[1]), "rep": rep, "n_events": int(m[2]),
                "attempts": int(m[3]), "acc_eff_pct": float(m[4]),
                "t_io": float(m[5]), "t_comm": float(m[6]), "t_comp": float(m[7]),
                "t_par": float(m[8]), "t_e2e": float(m[9]),
            })
    write_csv(outdir / "sim_weak_raw.csv", sim_weak)
    write_csv(outdir / "sim_weak_summary.csv", summarize_group(sim_weak, "t_par"))

    # 5. Strong scaling: colision_core (real 1-pass I/O + compute, y compute-stress)
    if os.path.exists("datos_cern.csv"):
        col_strong = []
        for p in args.procs:
            print(f"  -> colision_core (strong, p={p}, REPS={args.col_reps})...")
            for rep in range(1, args.reps + 1):
                out = run_mpi_cmd(workdir, f"mpirun -np {p} ./colision_core 0 120 {args.col_reps}", use_wsl)
                m = parse_csv_metrics(out)
                col_strong.append({
                    "kernel": m[0], "p": int(m[1]), "rep": rep, "n_events": int(m[2]),
                    "inner_reps": int(m[3]), "t_io": float(m[4]), "t_comm": float(m[5]),
                    "t_comp": float(m[6]), "t_par": float(m[7]), "t_e2e": float(m[8]),
                    "mu_exact": float(m[9]), "sig_exact": float(m[10]),
                    "mu_ultra": float(m[11]), "sig_ultra": float(m[12]),
                })
        write_csv(outdir / "colision_strong_raw.csv", col_strong)
        write_csv(outdir / "colision_strong_summary.csv", summarize_group(col_strong, "t_par"))
        write_csv(outdir / "colision_e2e_summary.csv", summarize_group(col_strong, "t_e2e"))

        # 6. anim_core
        anim_strong = []
        for p in args.procs:
            print(f"  -> anim_core (strong, p={p})...")
            for rep in range(1, args.reps + 1):
                out = run_mpi_cmd(workdir, f"mpirun -np {p} ./anim_core", use_wsl)
                m = parse_csv_metrics(out)
                anim_strong.append({
                    "kernel": m[0], "p": int(m[1]), "rep": rep, "n_events": int(m[2]),
                    "t_io": float(m[3]), "t_comm": float(m[4]), "t_comp": float(m[5]),
                    "t_par": float(m[6]), "t_e2e": float(m[7]),
                })
        write_csv(outdir / "anim_strong_raw.csv", anim_strong)
        write_csv(outdir / "anim_strong_summary.csv", summarize_group(anim_strong, "t_e2e"))

    print(f"[OK] Todos los benchmarks finalizados y guardados en {outdir}/")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
