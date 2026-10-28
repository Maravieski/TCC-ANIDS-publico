#!/usr/bin/env python3
"""25_testes_pausa.py: F2, testes que decidiram a série da F1 (pausa) e o fim da carga

Implementa os testes registrados em docs/protocolo-experimental.md §4.6 ("Série
da F1", DC41, e "Pausa a partir do fim da carga", DC42). Nenhum detector: só
medida. Os bots entram como checagem de medida contra uma verdade conhecida (o
delay programado) e de coleta (o tráfego depois da carga), nunca em comparação
de distribuição com os humanos (§4.2, cuidados do passo 0).

Por página completa da versão com corte (§1.2), medidas sobre os pacotes
servidor→cliente com payload do pcap recortado pelo 21_fluxos.py:
  duracao      303 a 303 (t_fim - t_ini)
  pausa        último pacote com payload até t_fim (DC41; versão com atalho, §7 atalho 9)
  pausa_carga  fim da carga até t_fim; a carga acaba no primeiro intervalo > X
               (X = 3 s principal, 1, 2 e 5 s de sensibilidade; DC42)
  carga        duracao - pausa

Testes:
  1. Recuperação do delay programado nos bots (DC41): excesso de cada medida
     sobre o delay do bot_sessions.jsonl, 1080 páginas.
  2. Redundância pausa vs. duração (DC41): ρ de Spearman, entre sessões, de
     cada feature calculada com uma e com a outra, e diferença relativa mediana.
  3. Carga da página, por classe (DC41).
  4. Tráfego depois da carga por X (DC42): páginas que mudam, separadas em
     carga esticada (muda < 5 s) e tráfego de fundo (muda >= 5 s), e o tipo das
     respostas HTTP depois da carga (só diagnóstico: a regra usa só tempo).

Os números do DC41 contavam a página de 14 ms da participante111_B, corrigida
no DC42 (duplo clique, §4.3); nos humanos eles podem diferir na última casa.

Saídas em experimentos/resultados/25_testes_pausa/: paginas.csv (uma linha por
página) e redundancia.csv (uma linha por sessão e medida).

Rodar: python experimentos/25_testes_pausa.py
"""

import re
from collections import Counter

import numpy as np
import pandas as pd
from scipy.stats import spearmanr

import comum

DIR_SAIDA = comum.DIR_RESULTADOS / "25_testes_pausa"
X_CARGA = [1.0, 2.0, 3.0, 5.0]
X_PRINCIPAL = 3.0
LIMITE_FUNDO_S = 5.0  # mudança da pausa acima disso = tráfego de fundo, abaixo = carga esticada

RE_RESPOSTA = re.compile(rb"HTTP/1\.\d (\d+)")
RE_TIPO = re.compile(rb"Content-Type: ([\w/+-]+)")


def medir(cat, pag):
    """Uma linha por página completa da versão com corte, nas 150 sessões."""
    linhas = []
    for s, g in pag[pag["no_corte"] & pag["completa"]].groupby("sessao"):
        r = cat.loc[s]
        pacotes = sorted((p for p in comum.pacotes(comum.DIR_FLUXOS / "pcap" / "corte" / f"{s}.pcap")
                          if p.s2c and p.n_payload), key=lambda p: p.t)
        t_all = np.array([p.t for p in pacotes])
        delays = r["delays"] if r["tipo"] == "bot" else None
        g = g.sort_values("k")
        if delays is not None:
            assert len(g) == len(delays), f"{s}: {len(g)} páginas, {len(delays)} delays"
        for i, (_, p) in enumerate(g.iterrows()):
            dentro = (t_all >= p["t_ini"]) & (t_all < p["t_fim"])
            t = t_all[dentro]
            linha = dict(sessao=s, tipo=r["tipo"], variante=r["variante"], k=p["k"], pagina=p["pagina"],
                         delay=delays[i] if delays is not None else np.nan,
                         duracao=p["t_fim"] - p["t_ini"], pausa=p["t_fim"] - t[-1], carga=t[-1] - p["t_ini"])
            for x in X_CARGA:
                quebra = np.where(np.diff(t) > x)[0]
                fim_carga = t[quebra[0]] if len(quebra) else t[-1]
                linha[f"pausa_carga_{x:g}"] = p["t_fim"] - fim_carga
                if x == X_PRINCIPAL:
                    tipos = Counter()
                    for q in (q for q, d in zip(pacotes, dentro) if d and q.t > fim_carga):
                        if m := RE_RESPOSTA.match(q.payload):
                            ct = RE_TIPO.search(q.payload)
                            tipos[f"{m.group(1).decode()} {ct.group(1).decode() if ct else '?'}"] += 1
                    linha["tipos_depois_da_carga"] = " | ".join(f"{k} x{n}" for k, n in sorted(tipos.items()))
            linhas.append(linha)
    return pd.DataFrame(linhas)


def features(w):
    """Versão preliminar da F1 usada no DC41 (a mesma do 30_alinhamento_bh.py)."""
    m, sd = w.mean(), w.std(ddof=1)
    return dict(mediana=np.median(w), cv=sd / m, p90=np.quantile(w, .9), maximo=w.max(),
                burstiness=(sd - m) / (sd + m), memoria=np.corrcoef(w[:-1], w[1:])[0, 1])


def q(v, ps):
    return " / ".join(f"{np.quantile(v, p):.3f}" for p in ps)


def main():
    cat = comum.catalogo()
    pag = pd.read_csv(comum.DIR_RESULTADOS / "20_paginas" / "paginas.csv")
    d = medir(cat, pag)
    hum, bot = d[d["tipo"] == "humano"], d[d["tipo"] == "bot"]

    print(f"1. recuperação do delay programado nos bots ({len(bot)} páginas): "
          f"excesso sobre o delay, mín / p50 / p95 / p99 (s); erro relativo mediano; máximo")
    for c in ["pausa", "duracao"] + [f"pausa_carga_{x:g}" for x in X_CARGA]:
        e = bot[c] - bot["delay"]
        print(f"  {c:14s} {q(e, [0, .5, .95, .99])}; {np.median(e / bot['delay']):.2%}; máx {e.max():.3f}")
    print("  (o máximo de ~48 s é o bot_poisson_08_C, página 10: o POST saiu atrasado do lado do bot, §4.3)")

    red = []
    for s, g in d.groupby("sessao"):
        for c in ["pausa", "duracao"]:
            red.append(dict(sessao=s, tipo=g["tipo"].iat[0], variante=g["variante"].iat[0], medida=c,
                            **features(g.sort_values("k")[c].to_numpy())))
    red = pd.DataFrame(red)
    print("\n2. redundância pausa vs. duração: ρ de Spearman entre sessões (diferença relativa mediana)")
    nomes = ["mediana", "cv", "p90", "maximo", "burstiness", "memoria"]
    grupos = [("humanos", red["tipo"] == "humano"), ("bots", red["tipo"] == "bot")] + \
             [(f"  {v}", red["variante"] == v) for v in comum.VARIANTES]
    for nome, m in grupos:
        a = red[m & (red["medida"] == "pausa")].set_index("sessao")[nomes]
        b = red[m & (red["medida"] == "duracao")].set_index("sessao")[nomes]
        print(f"  {nome:18s} " + "  ".join(
            f"{f} {spearmanr(a[f], b[f])[0]:.3f} ({np.median(abs(a[f] - b[f]) / abs(b[f])):.1%})" for f in nomes))

    print("\n3. carga da página (duração - pausa), p10 / p50 / p90 (s)")
    for nome, g in [("humanos", hum), ("bots", bot)]:
        print(f"  {nome:8s} {q(g['carga'], [.1, .5, .9])}")

    print(f"\n4. tráfego depois da carga: páginas que mudam (carga esticada < {LIMITE_FUNDO_S:g} s / "
          f"tráfego de fundo >= {LIMITE_FUNDO_S:g} s)")
    for x in X_CARGA:
        partes = []
        for nome, g in [("humanos", hum), ("bots", bot)]:
            m = g[f"pausa_carga_{x:g}"] - g["pausa"]
            partes.append(f"{nome} {(m > 0).sum()} ({((m > 0) & (m < LIMITE_FUNDO_S)).sum()} / "
                          f"{(m >= LIMITE_FUNDO_S).sum()})")
        print(f"  X = {x:g} s: " + "; ".join(partes))
    for nome, g in [("humanos", hum), ("bots", bot)]:
        tipos = Counter()
        for t in g["tipos_depois_da_carga"]:
            for parte in filter(None, t.split(" | ")):
                k, n = parte.rsplit(" x", 1)
                tipos[k] += int(n)
        fundo = g[(g[f"pausa_carga_{X_PRINCIPAL:g}"] - g["pausa"]) > 0]
        print(f"  respostas depois da carga com X = {X_PRINCIPAL:g} s, {nome}: {dict(tipos) or 'nenhuma'}"
              f" ({len(fundo)} páginas em {fundo['sessao'].nunique()} sessões)")

    DIR_SAIDA.mkdir(parents=True, exist_ok=True)
    d.to_csv(DIR_SAIDA / "paginas.csv", index=False, float_format="%.6f")
    red.to_csv(DIR_SAIDA / "redundancia.csv", index=False, float_format="%.6f")
    print(f"\nsaídas em {DIR_SAIDA.relative_to(comum.RAIZ)}/")


if __name__ == "__main__":
    main()
