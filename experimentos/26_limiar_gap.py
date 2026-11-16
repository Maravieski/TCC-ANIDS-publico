#!/usr/bin/env python3
"""26_limiar_gap.py: F2, segmentação por silêncio (τ) contra o oráculo, para escolher τ e os pacotes que contam

Implementa as medidas que sustentam o §4.3 de docs/protocolo-experimental.md (DC40):
o τ principal de 1 s, a lista de sensibilidade e a regra de contar só pacotes com
payload (o atalho 5 do §7 é a versão contando todos). O oráculo (20_paginas.py) não
usa rótulo de bot nem resultado de detector; a escolha olha só os humanos, e os bots
ficam como descrição.

1. Intervalos entre pacotes servidor→cliente, dentro da página e na fronteira entre
   páginas (oráculo), por classe e por modo (só com payload / todos).
2. Varredura do τ: com cada τ, um silêncio > τ marca página nova; uma fronteira do
   oráculo conta como achada se uma marca cai até 1 s antes dela; marca sem
   fronteira perto é fronteira falsa. Recall e falsas por sessão (mediana, p90).
3. Esperas programadas dos bots (bot_sessions.jsonl), para ler o que se perde.

Roda sobre os pcaps recortados do 21_fluxos.py: corte_com_fundo (o dado que o DC40
viu, antes da retirada do fundo no DC49) e corte (principal desde o DC49).
Saídas em experimentos/resultados/26_limiar_gap/: intervalos.csv, varredura.csv.

Rodar: python experimentos/26_limiar_gap.py
"""

import numpy as np
import pandas as pd

import comum

DIR_SAIDA = comum.DIR_RESULTADOS / "26_limiar_gap"
TAUS = (0.5, 1, 2, 3, 5, 10, 20, 30, 60)
VERSOES = ("corte_com_fundo", "corte")
MODOS = ("payload", "todos")
QUANTIS = (0, .01, .05, .5, .95, .99, 1)


def tempos(pcap, modo):
    return np.sort([p.t for p in comum.pacotes(pcap) if p.s2c and (p.n_payload > 0 or modo == "todos")])


def main():
    cat = comum.catalogo()
    pag = pd.read_csv(comum.DIR_RESULTADOS / "20_paginas" / "paginas.csv")
    d = np.concatenate([np.array(x) for x in cat.loc[cat["tipo"] == "bot", "delays"]])
    print("esperas programadas dos bots: mín %.2f p1 %.2f p5 %.2f mediana %.1f; < 5 s: %d de %d"
          % (d.min(), *np.percentile(d, [1, 5, 50]), (d < 5).sum(), len(d)))
    for v in comum.VARIANTES:
        x = np.concatenate([np.array(y) for y in cat.loc[cat["variante"] == v, "delays"]])
        print(f"   {v}: mín {x.min():.2f}, < 1 s {np.mean(x < 1):.1%}, < 3 s {np.mean(x < 3):.1%}")
    iv, var = [], []
    for versao in VERSOES:
        for s in cat.index:
            g = pag[(pag["sessao"] == s) & pag["no_corte"]].sort_values("t_ini")
            ini, fim = g["t_ini"].to_numpy(), g["t_fim"].to_numpy()
            contig = fim[:-1] == ini[1:]          # buracos (012_B, 066_A) não são fronteira
            ev = ini[1:][contig]
            pcap = comum.DIR_FLUXOS / "pcap" / versao / f"{s}.pcap"
            for modo in MODOS:
                t = tempos(pcap, modo)
                k = np.searchsorted(ini, t, side="right") - 1
                for a, b, ka, kb in zip(t[:-1], t[1:], k[:-1], k[1:]):
                    tipo = "dentro" if ka == kb else "fronteira" if kb == ka + 1 and fim[ka] == ini[kb] else None
                    if tipo:
                        iv.append((versao, s, cat.at[s, "tipo"], modo, tipo, b - a))
                gaps, fim_gap = np.diff(t), t[1:]
                for tau in TAUS:
                    cand = fim_gap[gaps > tau]
                    achadas = sum(((cand <= e + 1e-9) & (cand >= e - 1.0)).any() for e in ev)
                    falsas = sum(not ((c <= ev + 1e-9) & (c >= ev - 1.0)).any() for c in cand)
                    var.append(dict(versao=versao, sessao=s, classe=cat.at[s, "tipo"], modo=modo, tau=tau,
                                    fronteiras=len(ev), achadas=int(achadas), falsas=int(falsas)))
    iv = pd.DataFrame(iv, columns=["versao", "sessao", "classe", "modo", "tipo", "intervalo"])
    var = pd.DataFrame(var)
    DIR_SAIDA.mkdir(parents=True, exist_ok=True)
    resumo_iv = iv.groupby(["versao", "classe", "modo", "tipo"])["intervalo"].quantile(list(QUANTIS)).unstack()
    resumo_iv.to_csv(DIR_SAIDA / "intervalos.csv", float_format="%.4f")
    var.to_csv(DIR_SAIDA / "varredura.csv", index=False)
    for versao in VERSOES:
        print(f"\n===== {versao}")
        print("intervalos (s), quantis 0 / 1 / 5 / 50 / 95 / 99 / 100%:")
        print(resumo_iv.loc[versao].round(3).to_string())
        for modo in MODOS:
            print(f"\nmodo {modo}: recall (achadas / reais) e falsas por sessão (mediana / p90)")
            for c in ("humano", "bot"):
                x = var[(var["versao"] == versao) & (var["modo"] == modo) & (var["classe"] == c)]
                print(f"  {c:6s} " + " | ".join(
                    f"τ={tau:g}: {g['achadas'].sum() / g['fronteiras'].sum():5.1%} {g['falsas'].median():.0f}/{g['falsas'].quantile(.9):.0f}"
                    for tau, g in x.groupby("tau")))


if __name__ == "__main__":
    main()
