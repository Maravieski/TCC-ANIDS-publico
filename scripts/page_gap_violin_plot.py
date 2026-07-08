#!/usr/bin/env python3
"""Versão violino do page_gap_cv, na estética do 06_human_vs_bot.png.

Mesma computação do scripts/page_gap_baseline.py (importa as funções de lá);
só muda a forma do gráfico. Salva em data/eda/plots/page_gap_cv_violin.png.
"""
import csv, json, sys
from pathlib import Path

ROOT = Path("/home/maravieski/Documents/Poli/TCC")
sys.path.insert(0, str(ROOT / "scripts"))
from page_gap_baseline import s2c_iats, gap_feats, THRESH, SESS, MAN, BOTS

import math
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import seaborn as sns

# ---- computa (idêntico ao page_gap_baseline.main) ----
human_cv = []
for r in csv.DictReader(MAN.open()):
    if r["status"] != "ok":
        continue
    pcap = SESS / r["out"]
    if not pcap.exists():
        print(f"AUSENTE {r['out']}", file=sys.stderr)
        continue
    gaps = [d for d in s2c_iats(pcap) if d > THRESH]
    f = gap_feats(gaps)
    if f and not math.isnan(f["cv"]):
        human_cv.append(f["cv"])

bot_cv = {}
rows = [json.loads(l) for l in BOTS.read_text().splitlines() if l.strip()]
for var in ("constante", "poisson", "gamma_lognormal"):
    vals = []
    for rr in rows:
        if rr["variante"] != var:
            continue
        gaps = [d for d in rr["delays"] if d > THRESH]
        f = gap_feats(gaps)
        if f and not math.isnan(f["cv"]):
            vals.append(f["cv"])
    bot_cv[var] = vals

import statistics as st
print(f"N humano={len(human_cv)} med={st.median(human_cv):.3f}")
for v, xs in bot_cv.items():
    print(f"{v}: N={len(xs)} med={st.median(xs):.3f} max={max(xs):.3f}")

# ---- plot na estética do 06_human_vs_bot.png ----
sns.set_style("whitegrid")
COLORS = {"humano": "#4C72B0", "constante": "#C44E52",
          "poisson": "#DD8452", "gl": "#8172B3"}
labels = [f"Humano\n(N={len(human_cv)})", "Bot constante\n(CV≈0)",
          "Bot Poisson\n(CV≈1)", "Bot γ/LogNorm\n(CV>1)"]
series = [human_cv, bot_cv["constante"], bot_cv["poisson"], bot_cv["gamma_lognormal"]]
cols = [COLORS["humano"], COLORS["constante"], COLORS["poisson"], COLORS["gl"]]

fig, ax = plt.subplots(figsize=(7.6, 4.45), dpi=130)
for i, (xs, c) in enumerate(zip(series, cols)):
    if st.pstdev(xs) > 1e-9:  # violino normal
        parts = ax.violinplot([xs], positions=[i], widths=0.75, showextrema=False)
        for pc in parts["bodies"]:
            pc.set_facecolor(c); pc.set_alpha(0.62); pc.set_edgecolor("none")
    else:  # grupo degenerado (constante: todos CV=0) -> barra fina
        ax.hlines(xs[0], i - 0.18, i + 0.18, color=c, alpha=0.85, lw=5)
    ax.hlines(st.median(xs), i - 0.11, i + 0.11, color="white", lw=3, zorder=5)

med_h = st.median(human_cv)
ax.axhline(med_h, ls="--", color="#4C72B0", lw=1.6, alpha=0.85,
           label=f"med humano={med_h:.2f}")
ax.axhline(1.0, ls="--", color="gray", lw=1.0, alpha=0.8, label="CV=1 (Poisson teórico)")
ax.set_xticks(range(4)); ax.set_xticklabels(labels, fontsize=10)
ax.set_ylabel("gap_CV (IAT entre páginas)", fontsize=10)
ax.set_title("CV do gap entre páginas", fontsize=13, fontweight="bold")
ax.legend(fontsize=9, loc="upper right")
ax.set_ylim(-0.25, 4.8)
fig.tight_layout()
out = ROOT / "data/eda/plots/page_gap_cv_violin.png"
fig.savefig(out)
print(f"[ok] {out}")
