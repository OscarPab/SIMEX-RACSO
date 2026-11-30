#!/usr/bin/env python3
"""
Análisis físico-estadístico y generación de figuras vectoriales (PDF + PNG)
para el artículo científico SIMEX-RACSO (RMF-E en español / EJP en inglés).

Uso:
  python scripts/analyze_physics.py --lang es --figdir paper/figures
  python scripts/analyze_physics.py --lang en --figdir paper_ejp/figures
"""
import argparse
import csv
import json
from pathlib import Path

import matplotlib as mpl
import matplotlib.pyplot as plt
import numpy as np
from scipy.optimize import curve_fit
from scipy.special import wofz
from scipy.stats import ks_2samp

M_MU = 0.1056583755  # GeV/c^2 (PDG 2024)

mpl.rcParams.update({
    "font.family": "serif",
    "font.size": 10,
    "axes.labelsize": 10.5,
    "axes.titlesize": 11,
    "legend.fontsize": 8.5,
    "xtick.labelsize": 9,
    "ytick.labelsize": 9,
    "figure.dpi": 150,
    "savefig.dpi": 300,
    "axes.grid": True,
    "grid.alpha": 0.3,
    "grid.linestyle": "--",
})

TEXTS = {
    "es": {
        "spec_exact": r"Recalculado exacto ($m_\mu = 0.1057$ GeV)",
        "spec_cms": "CMS Open Data (columna $M$)",
        "spec_ylabel": "Eventos por bin",
        "spec_title": r"Espectro de masa invariante dimuónica (CMS Open Data, $N=100{,}000$)",
        "res_ultra": r"Aprox. ultrarrelativista ($m_\mu = 0$)",
        "res_exact": r"Exacta ($m_\mu = 0.1057$ GeV)",
        "mass_xlabel": r"Masa invariante $m_{\mu\mu}$ [GeV/$c^2$]",
        "res_ylabel": r"$\langle |m_{\mathrm{calc}} - M_{\mathrm{CMS}}| \rangle$ [GeV]",
        "fit_z_label": r"Bosón $Z$",
        "fit_fit": "Ajuste",
        "fit_bg": "Fondo",
        "fit_ylabel": "Eventos / bin",
        "mc_title": r"Comparación de perfil del bosón $Z$: CMS Open Data vs. Toy MC (Voigt)",
        "mc_ylabel": r"Densidad de probabilidad [GeV$^{-1}$]",
        "sc_ideal": "Ideal ($S=p$)",
        "sc_xlabel": "Procesos MPI ($p$)",
        "sc_a_title": "(a) Strong Scaling (Amdahl)",
        "sc_b_ylabel": "Eficiencia paralela débil [%]",
        "sc_b_title": "(b) Weak Scaling (Gustafson)",
        "sc_c_comp": "Cómputo",
        "sc_c_comm": "Comunicación MPI",
        "sc_c_io": "I/O (rank 0)",
        "sc_c_ylabel": "Tiempo medio [ms]",
        "sc_c_title": "(c) Desglose temporal (colision_core)",
        "ev_beam": r"Haz de protones ($p+p$, eje $z$)",
        "ev_vtx": "Vértice",
        "ev_title": "Reconstrucción 3D en espacio de momentos (Evento CMS #{idx})",
    },
    "en": {
        "spec_exact": r"Exact recalculation ($m_\mu = 0.1057$ GeV)",
        "spec_cms": "CMS Open Data (column $M$)",
        "spec_ylabel": "Events per bin",
        "spec_title": r"Dimuon invariant mass spectrum (CMS Open Data, $N=100{,}000$)",
        "res_ultra": r"Ultrarelativistic approx. ($m_\mu = 0$)",
        "res_exact": r"Exact ($m_\mu = 0.1057$ GeV)",
        "mass_xlabel": r"Invariant mass $m_{\mu\mu}$ [GeV/$c^2$]",
        "res_ylabel": r"$\langle |m_{\mathrm{calc}} - M_{\mathrm{CMS}}| \rangle$ [GeV]",
        "fit_z_label": r"$Z$ boson",
        "fit_fit": "Fit",
        "fit_bg": "Background",
        "fit_ylabel": "Events / bin",
        "mc_title": r"$Z$-boson lineshape: CMS Open Data vs. Toy MC (Voigt)",
        "mc_ylabel": r"Probability density [GeV$^{-1}$]",
        "sc_ideal": "Ideal ($S=p$)",
        "sc_xlabel": "MPI processes ($p$)",
        "sc_a_title": "(a) Strong Scaling (Amdahl)",
        "sc_b_ylabel": "Weak parallel efficiency [%]",
        "sc_b_title": "(b) Weak Scaling (Gustafson)",
        "sc_c_comp": "Compute",
        "sc_c_comm": "MPI Comm.",
        "sc_c_io": "I/O (rank 0)",
        "sc_c_ylabel": "Mean time [ms]",
        "sc_c_title": "(c) Time breakdown (colision_core)",
        "ev_beam": r"Proton beam ($p+p$, $z$-axis)",
        "ev_vtx": "Vertex",
        "ev_title": "3D momentum-space reconstruction (CMS Event #{idx})",
    },
}


def voigt_profile(x, amp, center, sigma, gamma):
    z = ((x - center) + 1j * gamma) / (sigma * np.sqrt(2.0))
    return amp * np.real(wofz(z)) / (sigma * np.sqrt(2.0 * np.pi))


def voigt_plus_exp(x, amp, center, sigma, gamma, b0, b1):
    return voigt_profile(x, amp, center, sigma, gamma) + b0 * np.exp(-b1 * (x - center))


def gauss_plus_lin(x, amp, center, sigma, c0, c1):
    return amp * np.exp(-0.5 * ((x - center) / sigma) ** 2) + c0 + c1 * (x - center)


def amdahl(p, f):
    return 1.0 / ((1.0 - f) + f / p)


def load_cms_data(csv_path: Path):
    arr = np.loadtxt(csv_path, delimiter=",", skiprows=1, usecols=(7, 8, 9, 16, 17, 18, 20))
    pt1, eta1, phi1, pt2, eta2, phi2, m_cms = arr.T

    px1, py1, pz1 = pt1 * np.cos(phi1), pt1 * np.sin(phi1), pt1 * np.sinh(eta1)
    px2, py2, pz2 = pt2 * np.cos(phi2), pt2 * np.sin(phi2), pt2 * np.sinh(eta2)
    e1 = np.sqrt(px1**2 + py1**2 + pz1**2 + M_MU**2)
    e2 = np.sqrt(px2**2 + py2**2 + pz2**2 + M_MU**2)

    m2_ex = (e1 + e2) ** 2 - ((px1 + px2) ** 2 + (py1 + py2) ** 2 + (pz1 + pz2) ** 2)
    m_exact = np.sqrt(np.maximum(m2_ex, 0.0))

    m2_ul = 2.0 * pt1 * pt2 * (np.cosh(eta1 - eta2) - np.cos(phi1 - phi2))
    m_ultra = np.sqrt(np.maximum(m2_ul, 0.0))

    return {
        "pt1": pt1, "eta1": eta1, "phi1": phi1,
        "pt2": pt2, "eta2": eta2, "phi2": phi2,
        "m_cms": m_cms, "m_exact": m_exact, "m_ultra": m_ultra,
    }


def save_fig(fig, outdir: Path, stem: str):
    outdir.mkdir(parents=True, exist_ok=True)
    fig.savefig(outdir / f"{stem}.pdf", bbox_inches="tight", pad_inches=0.22)
    fig.savefig(outdir / f"{stem}.png", bbox_inches="tight", pad_inches=0.22, dpi=300)
    plt.close(fig)


def plot_spectrum_and_residuals(cms: dict, figdir: Path, t: dict) -> dict:
    m_cms = cms["m_cms"]
    m_ex = cms["m_exact"]
    m_ul = cms["m_ultra"]

    mask = (m_cms >= 0.3) & (m_cms <= 120.0) & (m_ex > 0)
    m_cms_v, m_ex_v, m_ul_v = m_cms[mask], m_ex[mask], m_ul[mask]

    diff_ex = m_ex_v - m_cms_v
    diff_ul = m_ul_v - m_cms_v
    ks_ex = ks_2samp(m_ex_v, m_cms_v)
    ks_ul = ks_2samp(m_ul_v, m_cms_v)

    bins = np.logspace(np.log10(1.8), np.log10(120.0), 220)
    h_cms, edges = np.histogram(m_cms_v, bins=bins)
    h_ex, _ = np.histogram(m_ex_v, bins=bins)
    centers = np.sqrt(edges[:-1] * edges[1:])

    fig, (ax1, ax2) = plt.subplots(
        2, 1, figsize=(7.5, 5.8), sharex=True,
        gridspec_kw={"height_ratios": [2.2, 1.0], "hspace": 0.08}
    )

    ax1.step(centers, h_ex, where="mid", color="#b71c1c", lw=1.3, label=t["spec_exact"])
    ax1.step(centers, h_cms, where="mid", color="#111111", ls=":", lw=1.2, label=t["spec_cms"])
    ax1.set_xscale("log")
    ax1.set_yscale("log")
    ax1.set_ylim(1, max(h_cms) * 4.5)
    ax1.set_ylabel(t["spec_ylabel"])
    ax1.set_title(t["spec_title"])

    annotations = [
        (3.10, r"$J/\psi$", 1.7),
        (3.69, r"$\psi(2S)$", 2.2),
        (9.46, r"$\Upsilon(1S\text{--}3S)$", 2.0),
        (91.19, r"$Z$", 2.4),
    ]
    for mass, label, mult in annotations:
        idx = np.argmin(np.abs(centers - mass))
        yval = max(h_cms[idx], 1)
        ax1.annotate(
            label, xy=(mass, yval), xytext=(mass, yval * mult + 15),
            ha="center", fontsize=8.5, fontweight="bold",
            arrowprops=dict(arrowstyle="->", color="#444444", lw=0.7),
        )
    ax1.legend(loc="lower left", frameon=True)

    res_bins = np.logspace(np.log10(2.0), np.log10(120.0), 34)
    rb_c = np.sqrt(res_bins[:-1] * res_bins[1:])
    mean_ex_b, mean_ul_b = [], []
    for lo, hi in zip(res_bins[:-1], res_bins[1:]):
        sel = (m_cms_v >= lo) & (m_cms_v < hi)
        if np.sum(sel) > 5:
            mean_ex_b.append(np.mean(np.abs(diff_ex[sel])))
            mean_ul_b.append(np.mean(np.abs(diff_ul[sel])))
        else:
            mean_ex_b.append(np.nan)
            mean_ul_b.append(np.nan)

    ax2.plot(rb_c, mean_ul_b, "o-", ms=3.5, lw=1.2, color="#1565c0", label=t["res_ultra"])
    ax2.plot(rb_c, mean_ex_b, "s-", ms=3.5, lw=1.2, color="#b71c1c", label=t["res_exact"])
    ax2.set_yscale("log")
    ax2.set_xlabel(t["mass_xlabel"])
    ax2.set_ylabel(t["res_ylabel"])
    ax2.legend(loc="lower left", frameon=True)

    save_fig(fig, figdir, "fig_cms_spectrum_residuals")

    return {
        "n_valid": int(len(m_cms_v)),
        "exact_mean_diff_gev": float(np.mean(diff_ex)),
        "exact_std_diff_gev": float(np.std(diff_ex)),
        "exact_mae_gev": float(np.mean(np.abs(diff_ex))),
        "ultra_mean_diff_gev": float(np.mean(diff_ul)),
        "ultra_std_diff_gev": float(np.std(diff_ul)),
        "ultra_mae_gev": float(np.mean(np.abs(diff_ul))),
        "ks_exact_stat": float(ks_ex.statistic),
        "ks_exact_pval": float(ks_ex.pvalue),
        "ks_ultra_stat": float(ks_ul.statistic),
        "ks_ultra_pval": float(ks_ul.pvalue),
    }


def fit_resonances(cms: dict, figdir: Path, t: dict) -> dict:
    m = cms["m_exact"]
    specs = [
        ("J/psi", r"$J/\psi$", 2.85, 3.35, 3.0969, 0.04, 50, "gauss"),
        ("Upsilon", r"$\Upsilon(1S)$", 9.0, 9.85, 9.4603, 0.12, 42, "gauss"),
        ("Z", t["fit_z_label"], 80.0, 102.0, 91.1876, 1.6, 44, "voigt"),
    ]

    fig, axes = plt.subplots(1, 3, figsize=(11.2, 3.6))
    results = {}

    for ax, (key, label, lo, hi, m_pdg, sig0, nbins, model) in zip(axes, specs):
        sub = m[(m >= lo) & (m <= hi)]
        counts, edges = np.histogram(sub, bins=nbins, range=(lo, hi))
        x = 0.5 * (edges[:-1] + edges[1:])
        y = counts.astype(float)
        yerr = np.sqrt(np.maximum(y, 1.0))

        if model == "gauss":
            p0 = [max(y) - min(y), m_pdg, sig0, min(y), 0.0]
            bounds = ([0, lo, 0.005, 0, -np.inf], [np.inf, hi, 1.0, np.inf, np.inf])
            popt, pcov = curve_fit(gauss_plus_lin, x, y, p0=p0, sigma=yerr, absolute_sigma=True, bounds=bounds, maxfev=10000)
            perr = np.sqrt(np.diag(pcov))
            yfit = gauss_plus_lin(x, *popt)
            xfine = np.linspace(lo, hi, 400)
            yfine = gauss_plus_lin(xfine, *popt)
            ybg = popt[3] + popt[4] * (xfine - popt[1])
            m_fit, m_err = float(popt[1]), float(perr[1])
            sig_fit, sig_err = float(popt[2]), float(perr[2])
            gamma_fit = 0.0
            ndof = len(x) - len(popt)
        else:
            p0 = [max(y) * 5.0, m_pdg, sig0, 1.25, max(min(y), 1.0), 0.02]
            bounds = ([0, lo, 0.2, 0.5, 0, -1.0], [np.inf, hi, 6.0, 4.0, np.inf, 1.0])
            popt, pcov = curve_fit(voigt_plus_exp, x, y, p0=p0, sigma=yerr, absolute_sigma=True, bounds=bounds, maxfev=20000)
            perr = np.sqrt(np.diag(pcov))
            yfit = voigt_plus_exp(x, *popt)
            xfine = np.linspace(lo, hi, 400)
            yfine = voigt_plus_exp(xfine, *popt)
            ybg = popt[4] * np.exp(-popt[5] * (xfine - popt[1]))
            m_fit, m_err = float(popt[1]), float(perr[1])
            sig_fit, sig_err = float(popt[2]), float(perr[2])
            gamma_fit = float(2.0 * popt[3])
            ndof = len(x) - len(popt)

        chi2 = float(np.sum(((y - yfit) / yerr) ** 2))
        chi2_ndof = chi2 / max(ndof, 1)
        rel_diff_pct = 100.0 * (m_fit - m_pdg) / m_pdg

        ax.errorbar(x, y, yerr=yerr, fmt="o", ms=3, color="#222222", lw=0.9, label="CMS Open Data")
        ax.plot(xfine, yfine, color="#b71c1c", lw=1.8, label=f"{t['fit_fit']} ({'Voigt' if model=='voigt' else 'Gauss'} + bg)")
        ax.plot(xfine, ybg, "--", color="#666666", lw=1.1, label=t["fit_bg"])
        ax.axvline(m_pdg, color="#1565c0", ls=":", lw=1.2, label=f"PDG: {m_pdg:.4f} GeV")

        prec = 4 if key == "J/psi" else (3 if key == "Upsilon" else 2)
        ax.set_title(f"{label} ($m = {m_fit:.{prec}f} \\pm {m_err:.{prec}f}$ GeV)")
        ax.set_xlabel(r"$m_{\mu\mu}$ [GeV/$c^2$]")
        if key == "J/psi":
            ax.set_ylabel(t["fit_ylabel"])
        ax.legend(fontsize=7.3, loc="upper right")
        ax.text(
            0.03, 0.94, f"$\\chi^2/\\mathrm{{ndof}} = {chi2_ndof:.2f}$\n$\\sigma = {sig_fit:.3f}$ GeV",
            transform=ax.transAxes, va="top", fontsize=7.8,
            bbox=dict(boxstyle="round", facecolor="white", alpha=0.85, edgecolor="#cccccc"),
        )

        results[key] = {
            "n_window": int(len(sub)),
            "m_pdg_gev": m_pdg,
            "m_fit_gev": m_fit,
            "m_err_gev": m_err,
            "sigma_fit_gev": sig_fit,
            "sigma_err_gev": sig_err,
            "gamma_fwhm_gev": gamma_fit,
            "chi2": chi2,
            "ndof": int(ndof),
            "chi2_ndof": chi2_ndof,
            "rel_diff_pdg_pct": rel_diff_pct,
        }

    fig.tight_layout()
    save_fig(fig, figdir, "fig_resonance_fits")
    return results


def plot_mc_vs_cms(cms: dict, sim_csv: Path, figdir: Path, t: dict):
    if not sim_csv.exists():
        return None
    sim = np.loadtxt(sim_csv, delimiter=",", skiprows=1)
    m_sim = sim[:, 7]
    m_cms_z = cms["m_exact"][(cms["m_exact"] >= 75.0) & (cms["m_exact"] <= 108.0)]
    m_sim_z = m_sim[(m_sim >= 75.0) & (m_sim <= 108.0)]

    bins = np.linspace(75.0, 108.0, 66)
    fig, ax = plt.subplots(figsize=(6.8, 4.0))
    ax.hist(m_cms_z, bins=bins, density=True, histtype="step", lw=1.7, color="#111111", label=f"CMS Open Data ($N={len(m_cms_z):,}$)")
    ax.hist(m_sim_z, bins=bins, density=True, alpha=0.35, color="#b71c1c", edgecolor="#b71c1c", lw=1.1, label=f"SIMEX-RACSO Toy MC Voigt ($N={len(m_sim_z):,}$)")
    ax.axvline(91.1876, color="#1565c0", ls="--", lw=1.2, label=r"$m_Z^{\mathrm{PDG}} = 91.1876$ GeV")
    ax.set_xlabel(t["mass_xlabel"])
    ax.set_ylabel(t["mc_ylabel"])
    ax.set_title(t["mc_title"])
    ax.legend(frameon=True)
    save_fig(fig, figdir, "fig_mc_voigt_vs_cms")
    return {"n_cms_z": int(len(m_cms_z)), "n_sim_z": int(len(m_sim_z))}


def read_summary(path: Path) -> list[dict]:
    with open(path, "r", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def plot_scaling(bench_dir: Path, figdir: Path, t: dict) -> dict:
    mc_s = read_summary(bench_dir / "mc_strong_summary.csv")
    sim_s = read_summary(bench_dir / "sim_strong_summary.csv")
    col_s = read_summary(bench_dir / "colision_strong_summary.csv")
    col_e = read_summary(bench_dir / "colision_e2e_summary.csv")
    mc_w = read_summary(bench_dir / "mc_weak_summary.csv")
    sim_w = read_summary(bench_dir / "sim_weak_summary.csv")

    p_vals = np.array([int(r["p"]) for r in mc_s], dtype=float)
    sp_mc = np.array([float(r["speedup"]) for r in mc_s])
    er_mc = np.array([float(r["speedup_err"]) for r in mc_s])
    sp_sim = np.array([float(r["speedup"]) for r in sim_s])
    er_sim = np.array([float(r["speedup_err"]) for r in sim_s])
    sp_col = np.array([float(r["speedup"]) for r in col_s])
    er_col = np.array([float(r["speedup_err"]) for r in col_s])
    sp_col_e2e = np.array([float(r["speedup"]) for r in col_e])
    er_col_e2e = np.array([float(r["speedup_err"]) for r in col_e])

    f_mc, _ = curve_fit(amdahl, p_vals, sp_mc, p0=[0.9], bounds=(0.0, 1.0))
    f_sim, _ = curve_fit(amdahl, p_vals, sp_sim, p0=[0.85], bounds=(0.0, 1.0))
    f_col, _ = curve_fit(amdahl, p_vals, sp_col, p0=[0.8], bounds=(0.0, 1.0))
    f_e2e, _ = curve_fit(amdahl, p_vals, sp_col_e2e, p0=[0.5], bounds=(0.0, 1.0))

    fig, axes = plt.subplots(1, 3, figsize=(12.0, 3.8))

    ax = axes[0]
    ax.plot(p_vals, p_vals, "k--", lw=1.0, alpha=0.6, label=t["sc_ideal"])
    ax.errorbar(p_vals, sp_mc, yerr=er_mc, fmt="o-", color="#b71c1c", capsize=3, label=f"mc_core ($f={f_mc[0]:.2f}$)")
    ax.errorbar(p_vals, sp_sim, yerr=er_sim, fmt="s-", color="#1565c0", capsize=3, label=f"sim_core ($f={f_sim[0]:.2f}$)")
    ax.errorbar(p_vals, sp_col, yerr=er_col, fmt="^-", color="#2e7d32", capsize=3, label=f"colision_core par ($f={f_col[0]:.2f}$)")
    ax.errorbar(p_vals, sp_col_e2e, yerr=er_col_e2e, fmt="d:", color="#e65100", capsize=3, label=f"colision_core E2E ($f={f_e2e[0]:.2f}$)")
    ax.set_xticks(p_vals)
    ax.set_xlabel(t["sc_xlabel"])
    ax.set_ylabel("Speedup $S(p)$")
    ax.set_title(t["sc_a_title"])
    ax.legend(fontsize=7.3, loc="upper left")

    ax = axes[1]
    t1_mc_w = float(mc_w[0]["t_mean_s"])
    eff_mc_w = [100.0 * t1_mc_w / float(r["t_mean_s"]) for r in mc_w]
    t1_sim_w = float(sim_w[0]["t_mean_s"])
    eff_sim_w = [100.0 * t1_sim_w / float(r["t_mean_s"]) for r in sim_w]
    ax.axhline(100.0, color="k", ls="--", lw=1.0, alpha=0.6, label="Ideal (100%)")
    ax.plot(p_vals, eff_mc_w, "o-", color="#b71c1c", label="mc_core (weak)")
    ax.plot(p_vals, eff_sim_w, "s-", color="#1565c0", label="sim_core (weak)")
    ax.set_xticks(p_vals)
    y_top = max(125.0, max(eff_mc_w + eff_sim_w) * 1.12)
    ax.set_ylim(0, y_top)
    ax.set_xlabel(t["sc_xlabel"])
    ax.set_ylabel(t["sc_b_ylabel"])
    ax.set_title(t["sc_b_title"])
    ax.legend(fontsize=8)

    ax = axes[2]
    t_io = np.array([float(r["t_io_mean_s"]) * 1000.0 for r in col_e])
    t_comm = np.array([float(r["t_comm_mean_s"]) * 1000.0 for r in col_e])
    t_comp = np.array([float(r["t_comp_mean_s"]) * 1000.0 for r in col_e])
    x = np.arange(len(p_vals))
    ax.bar(x, t_comp, width=0.55, color="#2e7d32", label=t["sc_c_comp"])
    ax.bar(x, t_comm, width=0.55, bottom=t_comp, color="#1565c0", label=t["sc_c_comm"])
    ax.bar(x, t_io, width=0.55, bottom=t_comp + t_comm, color="#e65100", label=t["sc_c_io"])
    ax.set_xticks(x)
    ax.set_xticklabels([str(int(p)) for p in p_vals])
    ax.set_xlabel(t["sc_xlabel"])
    ax.set_ylabel(t["sc_c_ylabel"])
    ax.set_title(t["sc_c_title"])
    ax.legend(fontsize=7.8)

    fig.tight_layout()
    save_fig(fig, figdir, "fig_mpi_scaling")

    return {
        "amdahl_f": {
            "mc_core": float(f_mc[0]),
            "sim_core": float(f_sim[0]),
            "colision_core_par": float(f_col[0]),
            "colision_core_e2e": float(f_e2e[0]),
        },
        "weak_eff_p4_pct": {
            "mc_core": float(eff_mc_w[-1]),
            "sim_core": float(eff_sim_w[-1]),
        },
    }


def plot_3d_z_event(cms: dict, figdir: Path, t: dict):
    mask = (np.abs(cms["m_exact"] - 91.19) < 0.5) & (cms["pt1"] > 30) & (cms["pt2"] > 30)
    idx = int(np.where(mask)[0][0]) if np.any(mask) else 0

    pt1, eta1, phi1 = cms["pt1"][idx], cms["eta1"][idx], cms["phi1"][idx]
    pt2, eta2, phi2 = cms["pt2"][idx], cms["eta2"][idx], cms["phi2"][idx]
    m_val = cms["m_exact"][idx]

    p1 = np.array([pt1 * np.cos(phi1), pt1 * np.sin(phi1), pt1 * np.sinh(eta1)])
    p2 = np.array([pt2 * np.cos(phi2), pt2 * np.sin(phi2), pt2 * np.sinh(eta2)])
    lim = max(np.max(np.abs(p1)), np.max(np.abs(p2))) * 1.15

    fig = plt.figure(figsize=(6.6, 5.4))
    ax = fig.add_subplot(111, projection="3d")
    fig.subplots_adjust(left=0.04, right=0.88, bottom=0.06, top=0.92)

    ax.plot([0, 0], [0, 0], [-lim, 0], color="#455a64", ls="--", lw=1.6, label=t["ev_beam"])
    ax.plot([0, 0], [0, 0], [lim, 0], color="#455a64", ls="--", lw=1.6)
    ax.scatter([0], [0], [0], color="#ffca28", s=160, edgecolors="#8d6e00", linewidths=1.5,
               label=f"{t['ev_vtx']} $Z \\to \\mu^+\\mu^-$ ($m={m_val:.2f}$ GeV)")

    ax.quiver(0, 0, 0, p1[0], p1[1], p1[2], color="#c62828", lw=2.2, arrow_length_ratio=0.12,
              label=rf"$\mu_1$ ($p_T={pt1:.1f}$ GeV, $\eta={eta1:.2f}$)")
    ax.quiver(0, 0, 0, p2[0], p2[1], p2[2], color="#1565c0", lw=2.2, arrow_length_ratio=0.12,
              label=rf"$\mu_2$ ($p_T={pt2:.1f}$ GeV, $\eta={eta2:.2f}$)")

    ax.set_xlim(-lim, lim)
    ax.set_ylim(-lim, lim)
    ax.set_zlim(-lim, lim)
    ax.set_xlabel(r"$p_x$ [GeV/$c$]")
    ax.set_ylabel(r"$p_y$ [GeV/$c$]")
    ax.set_zlabel(r"$p_z$ [GeV/$c$]")
    ax.set_title(t["ev_title"].format(idx=idx))
    ax.legend(loc="upper left", fontsize=7.8)
    save_fig(fig, figdir, "fig_3d_event")
    return {"event_idx": idx, "m_gev": float(m_val), "pt1": float(pt1), "pt2": float(pt2)}


def main() -> int:
    parser = argparse.ArgumentParser(description="Análisis físico y figuras para SIMEX-RACSO.")
    parser.add_argument("--lang", choices=["es", "en"], default="es", help="Idioma de las figuras")
    parser.add_argument("--figdir", default="paper/figures", help="Directorio de salida de figuras")
    args = parser.parse_args()

    cms_path = Path("datos_cern.csv")
    bench_dir = Path("results/benchmarks")
    figdir = Path(args.figdir)
    res_out = Path("results/physics_summary.json")

    if not cms_path.exists():
        raise FileNotFoundError("Falta datos_cern.csv. Ejecuta primero scripts/download_cms_data.py")

    t = TEXTS[args.lang]
    cms = load_cms_data(cms_path)
    summary = {}
    summary["kinematic_validation"] = plot_spectrum_and_residuals(cms, figdir, t)
    summary["resonance_fits"] = fit_resonances(cms, figdir, t)
    summary["mc_comparison"] = plot_mc_vs_cms(cms, Path("simulacion_eventos.csv"), figdir, t)
    if (bench_dir / "mc_strong_summary.csv").exists():
        summary["mpi_scaling"] = plot_scaling(bench_dir, figdir, t)
    summary["event_3d"] = plot_3d_z_event(cms, figdir, t)

    res_out.parent.mkdir(parents=True, exist_ok=True)
    with open(res_out, "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2, ensure_ascii=False)

    print(f"[OK] Análisis ({args.lang}) completado. Figuras en {figdir}/")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
