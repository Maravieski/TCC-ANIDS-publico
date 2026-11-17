#!/usr/bin/env python3
"""64_eda_bots.py: F6, EDA descritiva humano vs. bot (figuras e tabela para a monografia)

Implementa docs/protocolo-experimental.md §4.6 ("EDA sem rótulo", parte descritiva humano
vs. bot): adiada no DC44 para não contaminar decisões da ficha e feita depois da grade
(autor, DC53). Só descritiva: não escolhe feature nem muda nada no sistema.

Dado do núcleo: corte, segmentação pelo oráculo, colunas de comum.colunas_de (com os
cortes da EDA), nas versões bruta e normalizada. Grupos: os 60 humanos e as 3 variantes
reais de bot (30 sessões cada). Híbridos fora: são composições de sessões reais.

Saídas em experimentos/resultados/64_eda_bots/:
  resumo.csv   por versão e coluna: n válido, mediana e IQR de cada grupo, e a AUC
               univariada humano vs. bot (max(AUC, 1 − AUC): quanto a coluna sozinha
               ordena humanos e bots, sem limiar; descritiva, não é o baseline da grade)
  fig_<família>_<versão>.png  uma figura por família: cada coluna num painel, cada
               sessão um ponto, mediana do grupo em traço

Rodar: python experimentos/64_eda_bots.py
"""

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from sklearn.metrics import roc_auc_score

import comum

DIR_SAIDA = comum.DIR_RESULTADOS / "64_eda_bots"
GRUPOS = ("humano",) + comum.VARIANTES
ROTULOS = {"humano": "humano", "constante": "bot\nconst.", "poisson": "bot\nPoisson", "gamma_lognormal": "bot\nGL"}
# humano em cinza neutro (grupo de referência); bots nas 3 primeiras cores categóricas da
# paleta de referência do dataviz, validadas (CVD ΔE 9,2; contraste do aqua < 3:1, coberto
# pelos rótulos no eixo e pela tabela resumo.csv)
CORES = {"humano": "#6b7076", "constante": "#2a78d6", "poisson": "#eb6834", "gamma_lognormal": "#1baf7a"}
NOMES_FAM = {"f1": "F1, timing entre páginas", "f2": "F2, timing de pacote", "f3": "F3, estrutura da página",
             "f4": "F4, volume e duração", "f5": "F5, CICFlowMeter"}
POR_LINHA = 6


def grupo(t):
    return np.where(t["tipo"] == "humano", "humano", t["variante"])


def resumo(t, cols, versao):
    g = grupo(t)
    y = (t["tipo"] == "bot").astype(int).to_numpy()
    lin = []
    for c in cols:
        x = t[c].to_numpy(dtype=float)
        ok = ~np.isnan(x)
        d = dict(versao=versao, coluna=c, familia=c.split("_")[0])
        for k in GRUPOS:
            v = x[(g == k) & ok]
            d[f"n_{k}"] = len(v)
            d[f"mediana_{k}"] = np.median(v) if len(v) else np.nan
            d[f"iqr_{k}"] = np.subtract(*np.percentile(v, [75, 25])) if len(v) else np.nan
        a = roc_auc_score(y[ok], x[ok]) if len(set(y[ok])) == 2 else np.nan
        d["auc_univariada"] = max(a, 1 - a)
        lin.append(d)
    return lin


def figura(t, cols, fam, versao):
    g = grupo(t)
    n = len(cols)
    linhas = int(np.ceil(n / POR_LINHA))
    fig, axs = plt.subplots(linhas, POR_LINHA, figsize=(2.1 * POR_LINHA, 2.3 * linhas), squeeze=False)
    rng = np.random.default_rng(0)  # tremor horizontal dos pontos, só visual
    for ax, c in zip(axs.flat, cols):
        x = t[c].to_numpy(dtype=float)
        positivo = np.nanmin(x) > 0 and np.nanmax(x) / np.nanmin(x) > 30
        for i, k in enumerate(GRUPOS):
            v = x[(g == k) & ~np.isnan(x)]
            ax.scatter(i + rng.uniform(-0.18, 0.18, len(v)), v, s=9, color=CORES[k], alpha=0.55,
                       linewidths=0, zorder=2)
            if len(v):
                ax.hlines(np.median(v), i - 0.3, i + 0.3, color="#1f2328", linewidth=2, zorder=3)
        if positivo:
            ax.set_yscale("log")
        ax.set_title(c, fontsize=7.5, color="#1f2328")
        ax.set_xticks(range(len(GRUPOS)), [ROTULOS[k] for k in GRUPOS], fontsize=6.5, color="#4b5057")
        ax.tick_params(axis="y", which="both", labelsize=6.5, colors="#4b5057")
        ax.grid(axis="y", color="#e6e8eb", linewidth=0.6, zorder=0)
        for s in ("top", "right"):
            ax.spines[s].set_visible(False)
        for s in ("left", "bottom"):
            ax.spines[s].set_color("#c9ccd1")
    for ax in list(axs.flat)[n:]:
        ax.set_visible(False)
    fig.suptitle(f"{NOMES_FAM[fam]} ({versao}): cada ponto é uma sessão; traço = mediana; "
                 "eixo em log quando a coluna é positiva e varia mais de 30 vezes", fontsize=9, color="#1f2328")
    fig.tight_layout(rect=(0, 0, 1, 0.97))
    fig.savefig(DIR_SAIDA / f"fig_{fam}_{versao}.png", dpi=150, facecolor="white")
    plt.close(fig)


def main():
    DIR_SAIDA.mkdir(parents=True, exist_ok=True)
    tab = pd.read_csv(comum.DIR_RESULTADOS / "23_features" / "features.csv.gz", low_memory=False)
    tab = tab[(tab["dado"] == "corte") & (tab["segmentacao"] == "oraculo") & tab["tau"].isna()]
    lin = []
    for versao in ("bruta", "normalizada"):
        t = tab[tab["tratamento"] == versao].reset_index(drop=True)
        assert len(t) == 150 and (t["tipo"] == "humano").sum() == 60, (versao, len(t))
        cols = comum.colunas_de(t, comum.FAMILIAS)
        lin += resumo(t, cols, versao)
        for fam in comum.FAMILIAS:
            figura(t, [c for c in cols if c.split("_")[0] == fam], fam, versao)
        print(f"{versao}: {len(cols)} colunas", flush=True)
    r = pd.DataFrame(lin)
    r.to_csv(DIR_SAIDA / "resumo.csv", index=False, float_format="%.5g")
    top = r.sort_values("auc_univariada", ascending=False).groupby(["versao", "familia"]).head(1)
    print(top[["versao", "familia", "coluna", "auc_univariada"]].to_string(index=False))


if __name__ == "__main__":
    main()
