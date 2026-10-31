#!/usr/bin/env python3
"""60_figuras.py: F6, tabelas e figuras da monografia a partir da grade

Implementa a leitura pedida em docs/protocolo-experimental.md §2 (ordem das
configurações entre cenários), §4.5 (bruta contra normalizada), §5 (desenho 2×2)
e §7 (efeito de cada atalho). Lê só as saídas do 50_grade.py; não escolhe nada.

Saídas em experimentos/resultados/60_figuras/:
  ranking.csv         configurações do núcleo em ordem de detecção, por cenário
  ordem_cenarios.csv  ρ de Spearman da ordem entre cenários e se a melhor é a mesma
  leitura_2x2.csv     detecção por família e detector em bots, HB, BH e embaralhado
  atalhos.csv         diferença de detecção de cada versão de robustez para o núcleo
  fig_familias.png, fig_normalizacao.png, fig_atalhos.png

Rodar: python experimentos/60_figuras.py [--sintetico]
--sintetico inventa métricas para as 578 configurações, só para testar este
script, e escreve em 60_figuras_sintetico/.
"""

import sys

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from scipy import stats

import comum

COR = "#2f6db5"
COR2 = "#b5652f"
NOMES_F = {"f1": "F1 página", "f2": "F2 pacote", "f3": "F3 estrutura", "f4": "F4 volume", "f5": "F5 CICFlowMeter"}
HIBRIDOS = ("HB-constante", "HB-poisson", "HB-gamma_lognormal", "BH", "embaralhado")
plt.rcParams.update({"figure.dpi": 150, "axes.spines.top": False, "axes.spines.right": False, "font.size": 9})


def rotulo_familias(f):
    if len(f) == 5:
        return "todas"
    if len(f) == 4:
        return "todas menos " + next(x for x in comum.FAMILIAS if x not in f).upper()
    return NOMES_F[f[0]]


def metricas_inventadas(cfg):
    rng = np.random.default_rng(0)
    vs = comum.VARIANTES + HIBRIDOS
    linhas = []
    for c in cfg:
        base = rng.uniform(0, 1)
        linhas += [dict(id=c["id"], seed=s, variante=v, deteccao=float(np.clip(base + rng.normal(0, .15), 0, 1)),
                        auc=.5 + base / 2, fpr=.05, limiar=0.0) for v in vs for s in range(3)]
    return pd.DataFrame(linhas)


def fig_familias(nuc, saida):
    """Detecção por família e variante, um painel por detector: oráculo, bruta."""
    dets = comum.DETECTORES + (comum.SUPERVISIONADO,)
    x = nuc[(nuc["eixo"] == "A1") & (nuc["segmentacao"] == "oraculo") & (nuc["tratamento"] == "bruta")
            & (nuc["detector"].isin(dets))]
    cols = [v for v in comum.VARIANTES + HIBRIDOS if v in set(x["variante"])]
    linhas = list(dict.fromkeys(x["rotulo"]))
    fig, axs = plt.subplots(1, len(dets), figsize=(2.3 * len(dets) + 1.5, .32 * len(linhas) + 1.6), sharey=True)
    for ax, d in zip(axs, dets):
        m = x[x["detector"] == d].pivot_table(index="rotulo", columns="variante", values="deteccao").reindex(index=linhas, columns=cols)
        im = ax.imshow(m.to_numpy(), cmap="Blues", vmin=0, vmax=1, aspect="auto")
        ax.set_title(d.upper())
        ax.set_xticks(range(len(cols)), [c.replace("gamma_lognormal", "GL") for c in cols], rotation=60, ha="right")
        ax.set_yticks(range(len(linhas)), linhas)
        ax.grid(False)
        ax.spines[:].set_visible(False)
        ax.tick_params(length=0)
    fig.colorbar(im, ax=axs, shrink=.8, label="detecção a 5% de FPR")
    fig.savefig(saida / "fig_familias.png", bbox_inches="tight")
    plt.close(fig)


def fig_normalizacao(nuc, saida):
    """Bruta contra normalizada, todas as famílias, oráculo: mede o atalho 6 (§4.5)."""
    x = nuc[(nuc["eixo"] == "A1") & (nuc["segmentacao"] == "oraculo") & (nuc["rotulo"] == "todas")
            & (nuc["variante"].isin(comum.VARIANTES))]
    g = x.pivot_table(index="detector", columns="tratamento", values="deteccao")
    fig, ax = plt.subplots(figsize=(6, 2.6))
    y = np.arange(len(g))
    ax.hlines(y, g["normalizada"], g["bruta"], color="#b8bcc2", linewidth=2)
    ax.scatter(g["bruta"], y, s=40, color=COR, label="bruta", zorder=3)
    ax.scatter(g["normalizada"], y, s=40, color=COR2, marker="s", label="normalizada", zorder=3)
    ax.set_yticks(y, [d.upper() for d in g.index])
    ax.set(xlim=(0, 1.02), xlabel="detecção média nas 3 variantes reais, a 5% de FPR")
    ax.legend(frameon=False, ncols=2, loc="upper center", bbox_to_anchor=(.5, 1.2))
    fig.savefig(saida / "fig_normalizacao.png", bbox_inches="tight")
    plt.close(fig)


def fig_atalhos(at, saida):
    g = at.groupby("nome")["dif"].agg(["median", lambda v: v.quantile(.25), lambda v: v.quantile(.75)])
    g.columns = ["med", "p25", "p75"]
    g = g.sort_values("med")
    fig, ax = plt.subplots(figsize=(6, .28 * len(g) + 1))
    y = np.arange(len(g))
    ax.hlines(y, g["p25"], g["p75"], color="#b8bcc2", linewidth=2)
    ax.scatter(g["med"], y, s=30, color=COR, zorder=3)
    ax.axvline(0, color="#6b7076", linewidth=1)
    ax.set_yticks(y, g.index)
    ax.set_xlabel("detecção da versão menos a do núcleo (mediana e quartis entre configurações)")
    fig.savefig(saida / "fig_atalhos.png", bbox_inches="tight")
    plt.close(fig)


def main():
    sintetico = "--sintetico" in sys.argv
    cfg = comum.configuracoes()
    entrada = comum.DIR_RESULTADOS / "50_grade"
    saida = comum.DIR_RESULTADOS / ("60_figuras_sintetico" if sintetico else "60_figuras")
    met = metricas_inventadas(cfg) if sintetico else pd.read_csv(entrada / "metricas.csv.gz")
    saida.mkdir(parents=True, exist_ok=True)
    c = pd.DataFrame(cfg)
    c["rotulo"] = [rotulo_familias(f) if d != "baseline" and e == "A1" else (b if d == "baseline" else "A2")
                   for f, d, e, b in zip(c["familias"], c["detector"], c["eixo"], c.get("baseline", [None] * len(c)))]
    media = met.groupby(["id", "variante"], as_index=False)[["deteccao", "auc"]].mean().merge(c, on="id")
    nuc = media[media["nome"] == "nucleo"]

    # cenários, só variantes reais (com híbridos, quando os pesos estiverem fixados)
    reais = nuc[nuc["variante"].isin(comum.VARIANTES)]
    res = pd.DataFrame([dict(id=i, **comum.resumo_cenarios(dict(zip(g["variante"], g["deteccao"]))))
                        for i, g in reais.groupby("id")]).merge(c, on="id")
    colunas = ["id", "eixo", "detector", "rotulo", "segmentacao", "tratamento", "agreg", "pior_caso",
               "igualmente_comuns", "realista"]
    pd.concat([res.sort_values(k, ascending=False).head(20)[colunas].assign(cenario=k) for k in comum.CENARIOS]) \
        .to_csv(saida / "ranking.csv", index=False, float_format="%.3f")
    pares = []
    for i, a in enumerate(comum.CENARIOS):
        for b in comum.CENARIOS[i + 1:]:
            pares.append(dict(a=a, b=b, rho=stats.spearmanr(res[a], res[b]).statistic,
                              mesma_melhor=res.loc[res[a].idxmax(), "id"] == res.loc[res[b].idxmax(), "id"]))
    pd.DataFrame(pares).to_csv(saida / "ordem_cenarios.csv", index=False, float_format="%.3f")

    # desenho 2×2: quem acusa o quê (§5)
    x = nuc[(nuc["eixo"] == "A1") & (nuc["segmentacao"] == "oraculo") & (nuc["tratamento"] == "bruta")].copy()
    x["grupo"] = x["variante"].where(~x["variante"].str.startswith("HB"), "HB")
    x["grupo"] = x["grupo"].where(~x["variante"].isin(comum.VARIANTES), "bots reais")
    x.pivot_table(index=["rotulo", "detector"], columns="grupo", values="deteccao").round(3).to_csv(saida / "leitura_2x2.csv")

    # cada versão de robustez contra a mesma configuração no núcleo
    chave = ["eixo", "tratamento", "detector", "familias"]
    r = media[(media["nome"] != "nucleo") & media["variante"].isin(comum.VARIANTES)]
    n = nuc[(nuc["segmentacao"] == "oraculo") & nuc["variante"].isin(comum.VARIANTES)]
    at = r.merge(n[chave + ["variante", "deteccao"]], on=chave + ["variante"], suffixes=("", "_nucleo"))
    at["dif"] = at["deteccao"] - at["deteccao_nucleo"]
    at[["nome", "tratamento", "detector", "rotulo", "variante", "deteccao", "deteccao_nucleo", "dif"]] \
        .to_csv(saida / "atalhos.csv", index=False, float_format="%.3f")

    fig_familias(nuc, saida)
    fig_normalizacao(nuc, saida)
    fig_atalhos(at, saida)
    print(f"tabelas e figuras em {saida.relative_to(comum.RAIZ)}/")


if __name__ == "__main__":
    main()
