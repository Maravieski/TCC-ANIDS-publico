#!/usr/bin/env python3
"""28_exploracao_sem_fundo.py: F2, P4 e P7 da exploração refeitas com e sem o tráfego de fundo, só com humanos

A exploração do passo 0 (22_eda_bruta.ipynb, DC44) rodou antes da retirada do tráfego de
fundo (DC49), e a Seção 3.4 da monografia diz que o fundo sai antes de qualquer medida. Este
script refaz a P4 e a P7 nas duas versões do corte, para saber se o que a Seção 3.5 afirma
continua valendo sem o fundo (pedido do autor no DC61). Mesmo código das células do notebook;
nenhum bot, nenhuma escolha.

  P4  série bruta de intervalos entre pacotes servidor→cliente (oráculo, páginas do corte):
      total de intervalos, frações abaixo de 10 ms e acima de 1 s, fração do tempo nos
      silêncios acima de 1 s por sessão (p10, mediana, p90) e as correlações de Spearman da
      frac_gt_3 e do CV com o número de intervalos.
  P7  12 humanos bidirecionais contra 48 unidirecionais, Mann-Whitney por coluna de F1 a F5
      (oráculo, bruta) com Benjamini-Hochberg sobre tudo; colunas com q < 5% por família.

Saídas em experimentos/resultados/28_exploracao_sem_fundo/: p4.csv (uma linha por versão),
p7.csv (colunas testadas, por versão).

Rodar: python experimentos/28_exploracao_sem_fundo.py
"""

import importlib.util
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats

import comum

DIR_SAIDA = comum.DIR_RESULTADOS / "28_exploracao_sem_fundo"
VERSOES = ("corte_com_fundo", "corte")
TAU = 1.0

_spec = importlib.util.spec_from_file_location("f23", Path(__file__).with_name("23_features.py"))
f23 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(f23)


def p4(versao, hum, pag):
    linhas, todas = [], []
    for s in hum:
        t, _, _ = f23.pacotes_s2c(comum.DIR_FLUXOS / "pcap" / versao / f"{s}.pcap")
        x = f23.intervalos(t, f23.pedacos(pag[(pag["sessao"] == s) & pag["no_corte"]].sort_values("k")))
        off = x > TAU
        linhas.append(dict(n=len(x), frac_gt3=np.mean(x > 3), cv=x.std(ddof=1) / x.mean(),
                           tempo_off=x[off].sum() / x.sum()))
        todas.append(x)
    oo, tudo = pd.DataFrame(linhas), np.concatenate(todas)
    rho = lambda a, b: stats.spearmanr(a, b).statistic
    return dict(versao=versao, intervalos=len(tudo), abaixo_10ms=np.mean(tudo < .01),
                de_10ms_a_1s=np.mean((tudo >= .01) & (tudo <= 1)), acima_1s=np.mean(tudo > 1),
                tempo_silencio_p10=oo["tempo_off"].quantile(.1), tempo_silencio_mediana=oo["tempo_off"].median(),
                tempo_silencio_p90=oo["tempo_off"].quantile(.9),
                rho_frac_gt3_n=rho(oo["frac_gt3"], oo["n"]), rho_cv_n=rho(oo["cv"], oo["n"]))


def p7(versao, hum, fx):
    bi = pd.Series({s: any(not p.s2c for p in comum.pacotes(comum.DIR_FLUXOS / "pcap" / versao / f"{s}.pcap"))
                    for s in hum})
    f = fx[(fx["sessao"].isin(hum)) & (fx["dado"] == versao) & (fx["segmentacao"] == "oraculo")
           & (fx["tratamento"] == "bruta")].set_index("sessao")
    cols = [c for c in f.columns if c[:3] in ("f1_", "f2_", "f3_", "f4_", "f5_")]
    linhas = []
    for c in cols:
        a, b = f.loc[bi[bi].index, c].dropna(), f.loc[bi[~bi].index, c].dropna()
        if a.nunique() + b.nunique() <= 2:
            continue
        r = stats.mannwhitneyu(a, b, alternative="two-sided")
        linhas.append(dict(versao=versao, coluna=c, familia=c[:2].upper(), p=r.pvalue,
                           auc=r.statistic / (len(a) * len(b)), mediana_bi=a.median(), mediana_uni=b.median()))
    t = pd.DataFrame(linhas).sort_values("p").reset_index(drop=True)
    t["q"] = (t["p"] * len(t) / (t.index + 1))[::-1].cummin()[::-1].clip(upper=1)
    return t, int(bi.sum()), int((~bi).sum())


def main():
    DIR_SAIDA.mkdir(parents=True, exist_ok=True)
    cat = comum.catalogo()
    hum = list(cat[cat["tipo"] == "humano"].index)
    pag = pd.read_csv(comum.DIR_RESULTADOS / "20_paginas" / "paginas.csv")
    fx = pd.read_csv(comum.DIR_RESULTADOS / "23_features" / "features.csv.gz", low_memory=False)
    r4, r7 = [], []
    for versao in VERSOES:
        r = p4(versao, hum, pag)
        r4.append(r)
        print(f"== {versao}\nP4: {r['intervalos']} intervalos; abaixo de 10 ms {r['abaixo_10ms']:.1%}, "
              f"10 ms a 1 s {r['de_10ms_a_1s']:.1%}, acima de 1 s {r['acima_1s']:.1%}; tempo nos silêncios "
              f"p10/mediana/p90 {r['tempo_silencio_p10']:.1%} / {r['tempo_silencio_mediana']:.1%} / "
              f"{r['tempo_silencio_p90']:.1%}; ρ(frac_gt_3, n) {r['rho_frac_gt3_n']:.2f}, ρ(CV, n) {r['rho_cv_n']:.2f}")
        t, nbi, nuni = p7(versao, hum, fx)
        r7.append(t)
        sig = t[t["q"] < .05]
        print(f"P7: {nbi} bidirecionais, {nuni} unidirecionais; {len(t)} colunas testadas; q < 5% por família: "
              f"{sig.groupby('familia').size().to_dict()}; colunas: {list(sig['coluna'])}")
    pd.DataFrame(r4).to_csv(DIR_SAIDA / "p4.csv", index=False)
    pd.concat(r7).to_csv(DIR_SAIDA / "p7.csv", index=False)


if __name__ == "__main__":
    main()
