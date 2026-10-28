#!/usr/bin/env python3
"""30_alinhamento_bh.py: F3, teste que decidiu o alinhamento das esperas do BH

Implementa o teste registrado em docs/protocolo-experimental.md §5 ("BH e número
de páginas", DC40). Só humanos, nenhum detector: não esbarra no pré-registro.

O BH põe as esperas de um humano nas 12 páginas de um bot. Humanos com revisita
têm mais de 12 esperas. Compara duas regras pelo timing de página que o detector
veria (versão preliminar das features da F1):
  R  os 60 humanos reais, com revisitas, em ordem cronológica (referência)
  A  só os humanos com as páginas 0..11 limpas (regra escolhida; 49 desde o DC42)
  B  tempo total por questão: soma das visitas de cada página, 57 completos
e mostra, sessão a sessão, o que o B faz com quem revisita.

Espera de uma página = do último pacote servidor→cliente com payload da página
até o 303 que abre a seguinte (a mesma medida do HB, §5), na versão com corte
do resumo (§1.2), lida dos pcaps recortados pelo 21_fluxos.py.

Saídas em experimentos/resultados/30_alinhamento_bh/: features.csv (uma linha
por sessão e conjunto).

Rodar: python experimentos/30_alinhamento_bh.py
"""

import numpy as np
import pandas as pd
from scipy.stats import ks_2samp, mannwhitneyu

import comum

DIR_SAIDA = comum.DIR_RESULTADOS / "30_alinhamento_bh"
PAGINAS_LIMPAS = [str(i) for i in range(12)]


def esperas_humanas(cat, pag):
    """Sessão -> lista de (página, espera), em ordem, só páginas completas."""
    out = {}
    for s in cat.index[cat["tipo"] == "humano"]:
        pcap = comum.DIR_FLUXOS / "pcap" / "corte" / f"{s}.pcap"
        t = np.sort([p.t for p in comum.pacotes(pcap) if p.s2c and p.n_payload])
        lst = []
        g = pag[(pag["sessao"] == s) & pag["no_corte"] & pag["completa"]].sort_values("k")
        for _, p in g.iterrows():
            x = t[(t >= p["t_ini"]) & (t < p["t_fim"])]
            if len(x):
                lst.append((str(p["pagina"]), p["t_fim"] - x[-1]))
        out[s] = lst
    return out


def features(w):
    m, sd = w.mean(), w.std(ddof=1)
    return dict(mediana=np.median(w), cv=sd / m, p90=np.quantile(w, .9), maximo=w.max(),
                burstiness=(sd - m) / (sd + m), memoria=np.corrcoef(w[:-1], w[1:])[0, 1])


def main():
    cat = comum.catalogo()
    pag = pd.read_csv(comum.DIR_RESULTADOS / "20_paginas" / "paginas.csv")
    esp = esperas_humanas(cat, pag)

    R = {s: np.array([w for _, w in l]) for s, l in esp.items() if len(l) >= 3}
    A = {s: np.array([w for _, w in l]) for s, l in esp.items() if [p for p, _ in l] == PAGINAS_LIMPAS}
    B = {s: np.array([sum(w for p, w in l if p == q) for q in PAGINAS_LIMPAS])
         for s, l in esp.items() if {p for p, _ in l} >= set(PAGINAS_LIMPAS) and l[0][0] == "0"}
    nao_limpos = {s: w for s, w in R.items() if s not in A}
    F = {nome: pd.DataFrame({s: features(w) for s, w in d.items()}).T
         for nome, d in [("R", R), ("A", A), ("B", B), ("nao_limpos", nao_limpos)]}

    DIR_SAIDA.mkdir(parents=True, exist_ok=True)
    pd.concat({k: v for k, v in F.items()}, names=["conjunto", "sessao"]).to_csv(
        DIR_SAIDA / "features.csv", float_format="%.6f")

    print(f"sessões: R={len(R)} A={len(A)} B={len(B)} não limpos={len(nao_limpos)}")
    print("\nmediana de cada feature por conjunto")
    print(pd.DataFrame({k: v.median() for k, v in F.items()}).round(3).to_string())
    print("\ndistância KS ao conjunto R (p-valor)")
    for f in F["R"].columns:
        a, b = ks_2samp(F["A"][f], F["R"][f]), ks_2samp(F["B"][f], F["R"][f])
        print(f"  {f:10s} A: {a.statistic:.3f} ({a.pvalue:.2f})   B: {b.statistic:.3f} ({b.pvalue:.2f})")
    print("\nlimpos vs não limpos (Mann-Whitney): o viés da regra A")
    for f in F["R"].columns:
        p = mannwhitneyu(F["A"][f], F["nao_limpos"][f]).pvalue
        print(f"  {f:10s} limpos {F['A'][f].median():8.3f}  não limpos {F['nao_limpos'][f].median():8.3f}  p={p:.2f}")
    todas = np.concatenate(list(R.values()))
    somadas = np.concatenate([B[s] for s in B if s not in A])
    p99 = np.quantile(todas, .99)
    print(f"\nesperas somadas do B nas sessões que mudam: máximo {somadas.max():.0f} s, "
          f"acima do p99 real ({p99:.0f} s): {(somadas > p99).sum()} de {len(somadas)}")
    print("sessão a sessão, real → B:")
    for s in B:
        if s not in A:
            print(f"  {s}: " + ", ".join(f"{f} {F['R'].loc[s, f]:.2f}→{F['B'].loc[s, f]:.2f}"
                                         for f in ["cv", "burstiness", "memoria", "maximo"]))
    print(f"saídas em {DIR_SAIDA.relative_to(comum.RAIZ)}/")


if __name__ == "__main__":
    main()
