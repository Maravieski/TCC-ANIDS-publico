#!/usr/bin/env python3
"""EDA do baseline humano — Relatório 2.

Entrada:  eda/feature_matrix_sessao.csv  (60 sessões × 18 features)
Saída:    eda/plots/*.png  +  eda/eda_summary.txt

Seções
------
  1. Sumário estatístico (console + arquivo)
  2. Distribuições (histograma + KDE) por feature
  3. Estabilidade entre provas A/B/C (boxplots + Kruskal-Wallis)
  4. Sensibilidade à duração da sessão (scatterplots + Pearson)
  5. Correlação / redundância (heatmap Spearman)
  6. UNI vs BI — sanity check de direcionalidade (Mann-Whitney U)
"""

import sys
from pathlib import Path

import numpy as np
import pandas as pd
import matplotlib.pyplot as plt
import seaborn as sns
from scipy import stats

ROOT   = Path(__file__).resolve().parent.parent
MATRIX = ROOT / "eda" / "feature_matrix_sessao.csv"
OUTDIR = ROOT / "eda" / "plots"
SUMOUT = ROOT / "eda" / "eda_summary.txt"

# Features de timing (robustas ao dado unidirecional)
TIMING = ["iat_cv", "burstiness", "hurst_iat",
          "frac_gt1s", "frac_gt3s", "frac_gt5s", "max_gap"]
# Todas as numéricas para a seção de distribuições
ALL_NUM = TIMING + ["rate_pps", "duration_s", "n_pkts_s2c", "n_flows", "bytes_s2c"]

LABELS = {
    "iat_cv":      "IAT CV (σ/μ)",
    "burstiness":  "Burstiness",
    "hurst_iat":   "Hurst H (R/S)",
    "frac_gt1s":   "Fração gaps >1 s",
    "frac_gt3s":   "Fração gaps >3 s",
    "frac_gt5s":   "Fração gaps >5 s",
    "max_gap":     "Gap máximo (s)",
    "rate_pps":    "Taxa (pkts/s)",
    "duration_s":  "Duração (s)",
    "n_pkts_s2c":  "Pacotes s→c",
    "n_flows":     "Flows (CICFlowMeter)",
    "bytes_s2c":   "Bytes s→c",
}

sns.set_theme(style="whitegrid", palette="muted", font_scale=1.1)
C_MAIN   = "#4878d0"
C_ACCENT = "#ee854a"
C_MED    = "#6acc65"


# ── utilidades ──────────────────────────────────────────────────────────────

def lbl(feat):
    return LABELS.get(feat, feat)


def save(fig, name):
    fig.savefig(OUTDIR / name, dpi=150, bbox_inches="tight")
    plt.close(fig)
    print(f"  → {OUTDIR / name}")


# ── seções ──────────────────────────────────────────────────────────────────

def sec1_summary(df, out):
    lines = []
    n, p = len(df), df["participante"].nunique()
    lines += [
        "=" * 62,
        f"EDA BASELINE HUMANO  —  N={n} sessões / {p} participantes",
        "=" * 62,
    ]

    desc = df[ALL_NUM].describe().T[["mean", "std", "min", "50%", "max"]]
    desc.columns = ["média", "std", "mín", "mediana", "máx"]
    lines += ["\n--- Estatísticas descritivas ---", desc.round(4).to_string()]

    for feat, thr, name in [
        ("iat_cv",     1.0, "CV > 1"),
        ("burstiness", 0.0, "B > 0"),
        ("hurst_iat",  0.5, "H > 0.5"),
    ]:
        col = df[feat].dropna()
        ok  = (col > thr).sum()
        lines.append(f"\n{name}:  {ok}/{len(col)} sessões"
                     f"  (med={col.median():.3f}, min={col.min():.3f}, max={col.max():.3f})")

    return lines


def sec2_distributions(df):
    ncols, nrows = 4, 3
    fig, axes = plt.subplots(nrows, ncols, figsize=(16, 12))
    axes = axes.flatten()
    for i, feat in enumerate(ALL_NUM):
        ax  = axes[i]
        col = df[feat].dropna()
        ax.hist(col, bins=20, color=C_MAIN, edgecolor="white", alpha=0.8, density=True)
        try:
            kde = stats.gaussian_kde(col)
            xr  = np.linspace(col.min(), col.max(), 300)
            ax.plot(xr, kde(xr), color=C_ACCENT, lw=2)
        except Exception:
            pass
        ax.axvline(col.median(), color=C_MED, lw=1.8, ls="--",
                   label=f"med={col.median():.2f}")
        ax.set_xlabel(lbl(feat))
        ax.set_ylabel("Densidade")
        ax.legend(fontsize=9)
        ax.set_title(lbl(feat), fontsize=10)
    for ax in axes[len(ALL_NUM):]:
        ax.set_visible(False)
    fig.suptitle("Distribuições — Baseline Humano", fontsize=14, fontweight="bold")
    fig.tight_layout(rect=[0, 0, 1, 0.97])
    save(fig, "01_distributions.png")


def sec3_stability(df, notes):
    provas = sorted(df["prova"].dropna().unique())
    fig, axes = plt.subplots(2, 4, figsize=(18, 9))
    axes = axes.flatten()
    for i, feat in enumerate(TIMING):
        ax     = axes[i]
        groups = [df.loc[df["prova"] == p, feat].dropna().values for p in provas]
        bp = ax.boxplot(groups, tick_labels=provas, patch_artist=True,
                        medianprops=dict(color=C_ACCENT, lw=2))
        colors = [C_MAIN, C_MED, "#d65f5f"]
        for patch, c in zip(bp["boxes"], colors):
            patch.set_facecolor(c)
            patch.set_alpha(0.6)
        try:
            stat, pval = stats.kruskal(*[g for g in groups if len(g) >= 3])
            ax.set_title(f"{lbl(feat)}\nKW p={pval:.3f}", fontsize=9)
            if pval < 0.05:
                notes.append(f"\n  ATENÇÃO: {feat} difere entre provas (KW p={pval:.4f})")
        except Exception:
            ax.set_title(lbl(feat), fontsize=9)
        ax.set_xlabel("Prova")
    for ax in axes[len(TIMING):]:
        ax.set_visible(False)
    fig.suptitle("Estabilidade entre provas A/B/C — features de timing",
                 fontsize=13, fontweight="bold")
    fig.tight_layout(rect=[0, 0, 1, 0.96])
    save(fig, "02_stability_prova.png")

    notes += ["\n--- Mediana por prova ---",
              df.groupby("prova")[TIMING].median().round(3).to_string()]


def sec4_duration(df, notes):
    fig, axes = plt.subplots(2, 4, figsize=(18, 9))
    axes = axes.flatten()
    for i, feat in enumerate(TIMING):
        ax   = axes[i]
        x, y = df["duration_s"], df[feat]
        mask = x.notna() & y.notna()
        ax.scatter(x[mask], y[mask], alpha=0.7, color=C_MAIN,
                   edgecolor="white", s=55)
        try:
            r, p = stats.pearsonr(x[mask], y[mask])
            z    = np.polyfit(x[mask], y[mask], 1)
            xr   = np.linspace(x[mask].min(), x[mask].max(), 100)
            ax.plot(xr, np.poly1d(z)(xr), color=C_ACCENT, lw=1.5, ls="--")
            ax.set_title(f"{lbl(feat)}\nr={r:.2f}  p={p:.3f}", fontsize=9)
            if abs(r) > 0.4:
                notes.append(f"\n  {feat} sensível à duração: r={r:.3f} p={p:.4f}")
        except Exception:
            ax.set_title(lbl(feat), fontsize=9)
        ax.set_xlabel("Duração (s)")
        ax.set_ylabel(lbl(feat))
    for ax in axes[len(TIMING):]:
        ax.set_visible(False)
    fig.suptitle("Sensibilidade à duração da sessão",
                 fontsize=13, fontweight="bold")
    fig.tight_layout(rect=[0, 0, 1, 0.96])
    save(fig, "03_duration_sensitivity.png")


def sec5_correlation(df, notes):
    cols   = TIMING + ["rate_pps", "n_pkts_s2c"]
    sub    = df[cols].dropna()
    corr   = sub.corr(method="spearman")
    rlbls  = {c: lbl(c) for c in corr.columns}
    crn    = corr.rename(index=rlbls, columns=rlbls)
    mask   = np.triu(np.ones_like(crn, dtype=bool))

    fig, ax = plt.subplots(figsize=(11, 9))
    sns.heatmap(crn, ax=ax, annot=True, fmt=".2f", cmap="RdBu_r",
                center=0, vmin=-1, vmax=1, mask=mask,
                linewidths=0.5, cbar_kws={"shrink": 0.8}, annot_kws={"size": 9})
    ax.set_title("Correlação de Spearman — features de timing",
                 fontsize=13, fontweight="bold")
    fig.tight_layout()
    save(fig, "04_correlation.png")

    notes.append("\n--- Correlação de Spearman (|r| > 0.70) ---")
    found = False
    for i in range(len(corr.columns)):
        for j in range(i + 1, len(corr.columns)):
            r = corr.iloc[i, j]
            if abs(r) > 0.70:
                notes.append(f"  {corr.columns[i]} x {corr.columns[j]}: r={r:.3f}")
                found = True
    if not found:
        notes.append("  Nenhum par acima de 0.70")


def sec6_uni_bi(df, notes):
    fig, axes = plt.subplots(2, 4, figsize=(18, 9))
    axes = axes.flatten()
    for i, feat in enumerate(TIMING):
        ax     = axes[i]
        groups = [df.loc[df["direcao"] == d, feat].dropna().values
                  for d in ["UNI", "BI"]]
        bp = ax.boxplot(groups, tick_labels=["UNI", "BI"], patch_artist=True,
                        medianprops=dict(color=C_ACCENT, lw=2))
        for patch, c in zip(bp["boxes"], [C_MAIN, C_MED]):
            patch.set_facecolor(c)
            patch.set_alpha(0.6)
        try:
            stat, pval = stats.mannwhitneyu(*groups, alternative="two-sided")
            ax.set_title(f"{lbl(feat)}\nMWU p={pval:.3f}", fontsize=9)
        except Exception:
            ax.set_title(lbl(feat), fontsize=9)
        ax.set_xlabel("Direcionalidade")
    for ax in axes[len(TIMING):]:
        ax.set_visible(False)
    fig.suptitle("UNI vs BI — sanity check de direcionalidade",
                 fontsize=13, fontweight="bold")
    fig.tight_layout(rect=[0, 0, 1, 0.96])
    save(fig, "05_uni_vs_bi.png")

    notes += ["\n--- Medianas UNI vs BI ---",
              df.groupby("direcao")[TIMING].median().round(3).to_string()]


# ── main ────────────────────────────────────────────────────────────────────

def main():
    if not MATRIX.exists():
        sys.exit(f"Arquivo não encontrado: {MATRIX}")
    OUTDIR.mkdir(parents=True, exist_ok=True)

    df = pd.read_csv(MATRIX)
    df = df.dropna(subset=["iat_cv"])
    print(f"Carregadas {len(df)} sessões de {MATRIX.name}\n")

    notes = sec1_summary(df, [])  # seção 1 retorna as linhas do sumário

    print("Gerando plots:")
    sec2_distributions(df)
    sec3_stability(df, notes)
    sec4_duration(df, notes)
    sec5_correlation(df, notes)
    sec6_uni_bi(df, notes)

    summary = "\n".join(notes)
    SUMOUT.write_text(summary)
    print(f"\nSumário salvo em {SUMOUT}")
    print("\n" + summary)


if __name__ == "__main__":
    main()
