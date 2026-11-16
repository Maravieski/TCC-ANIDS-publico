#!/usr/bin/env python3
"""27_hurst_minimo.py: F2, tamanho mínimo da série para o Hurst (decisão "hurstn") e quanto ele descreve a pessoa, só com humanos

Implementa as medidas que sustentam a decisão `HURST_N_MIN = 96` e o achado "o H quase
não descreve a pessoa" (docs/protocolo-experimental.md §4.2, P3/P5, DC49). Nenhum bot.
Usa o hurst_dfa e as séries de intervalos do 23_features.py (versão corte, oráculo),
nas duas versões da série: todos os pacotes servidor→cliente (bruta) e só os com
conteúdo (normalizada).

1. Quantos humanos ficam abaixo de cada mínimo candidato (sem índice).
2. Variação do H dentro da mesma sessão por tamanho N: desvio do H em 50 trechos
   contíguos sorteados de cada sessão com pelo menos 2N intervalos (mediana entre
   sessões), em 2 sorteios; comparado ao desvio do H entre pessoas (sessão inteira).
3. Concordância entre trechos vizinhos de tamanho N da mesma sessão (Pearson entre
   sessões, 20 sorteios) e entre as duas metades da sessão inteira, com a correção
   de Spearman-Brown para a sessão inteira. Acima de 0,5, o valor calculado erraria
   menos que imputar o típico.

Roda no corte_com_fundo (o dado que o DC49 viu, antes da retirada do fundo) e no corte.
Saídas em experimentos/resultados/27_hurst_minimo/: variacao.csv, concordancia.csv.

Rodar: python experimentos/27_hurst_minimo.py
"""

import importlib.util
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats

import comum

DIR_SAIDA = comum.DIR_RESULTADOS / "27_hurst_minimo"
VERSOES = ("corte_com_fundo", "corte")
NS = (32, 48, 64, 96, 128, 192, 256)

_spec = importlib.util.spec_from_file_location("f23", Path(__file__).with_name("23_features.py"))
f23 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(f23)
f23.HURST_N_MIN = 32  # o teste mede justamente abaixo do mínimo: volta ao valor de antes da decisão (R2)


def series(versao):
    pag = pd.read_csv(comum.DIR_RESULTADOS / "20_paginas" / "paginas.csv")
    hum = sorted(s for s in pag["sessao"].unique() if s.startswith("participante"))
    S = {"bruta": {}, "normalizada": {}}
    for s in hum:
        t, nb, _ = f23.pacotes_s2c(comum.DIR_FLUXOS / "pcap" / versao / f"{s}.pcap")
        peds = f23.pedacos(pag[(pag["sessao"] == s) & pag["no_corte"]].sort_values("k"))
        S["bruta"][s] = f23.intervalos(t, peds)
        S["normalizada"][s] = f23.intervalos(t[nb > 0], peds)
    return S


def main():
    var, conc = [], []
    for versao in VERSOES:
        for serie, d in series(versao).items():
            L = np.array([len(x) for x in d.values()])
            inteira = np.array([f23.hurst_dfa(x) for x in d.values()])
            entre = np.nanstd(inteira, ddof=1)
            print(f"== {versao}, {serie}: intervalos por sessão mín {L.min()} mediana {np.median(L):.0f} máx {L.max()}; "
                  f"desvio do H entre pessoas {entre:.2f}")
            for N in NS:
                fontes = [x for x in d.values() if len(x) >= 2 * N]
                dps = []
                for seed in (1, 2):
                    rng = np.random.default_rng(seed)
                    dp = [np.nanstd([f23.hurst_dfa(x[i:i + N]) for i in rng.integers(0, len(x) - N + 1, 50)], ddof=1)
                          for x in fontes]
                    dps.append(np.nanmedian(dp) if fontes else np.nan)
                var.append(dict(versao=versao, serie=serie, N=N, variacao_sorteio1=dps[0], variacao_sorteio2=dps[1],
                                sessoes_no_teste=len(fontes), humanos_sem_indice=int((L < N).sum()), desvio_entre=entre))
                print(f"   N={N}: variação {dps[0]:.2f} / {dps[1]:.2f} | sessões no teste {len(fontes)} | "
                      f"humanos sem índice {(L < N).sum()}")
            a, b = [], []
            for x in d.values():
                h = len(x) // 2
                a.append(f23.hurst_dfa(x[:h]))
                b.append(f23.hurst_dfa(x[h:2 * h]))
            a, b = np.array(a), np.array(b)
            ok = ~np.isnan(a) & ~np.isnan(b)
            r = stats.pearsonr(a[ok], b[ok]).statistic
            conc.append(dict(versao=versao, serie=serie, N="metades", concordancia=r, p10=np.nan, p90=np.nan,
                             spearman_brown=2 * r / (1 + r), sessoes=int(ok.sum())))
            print(f"   metades da sessão: {r:.2f}; Spearman-Brown {2 * r / (1 + r):.2f}")
            for N in NS[1:]:
                fontes = [x for x in d.values() if len(x) >= 2 * N]
                if len(fontes) < 8:
                    continue
                rr = []
                for seed in range(20):
                    rng = np.random.default_rng(seed)
                    p, q = [], []
                    for x in fontes:
                        i = rng.integers(0, len(x) - 2 * N + 1)
                        p.append(f23.hurst_dfa(x[i:i + N]))
                        q.append(f23.hurst_dfa(x[i + N:i + 2 * N]))
                    p, q = np.array(p), np.array(q)
                    ok = ~np.isnan(p) & ~np.isnan(q)
                    rr.append(stats.pearsonr(p[ok], q[ok]).statistic)
                rr = np.array(rr)
                conc.append(dict(versao=versao, serie=serie, N=N, concordancia=np.median(rr), p10=np.quantile(rr, .1),
                                 p90=np.quantile(rr, .9), spearman_brown=np.nan, sessoes=len(fontes)))
                print(f"   N={N}: concordância mediana {np.median(rr):.2f} ({np.quantile(rr, .1):.2f} a "
                      f"{np.quantile(rr, .9):.2f}) | {len(fontes)} sessões")
    DIR_SAIDA.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(var).to_csv(DIR_SAIDA / "variacao.csv", index=False, float_format="%.4f")
    pd.DataFrame(conc).to_csv(DIR_SAIDA / "concordancia.csv", index=False, float_format="%.4f")


if __name__ == "__main__":
    main()
