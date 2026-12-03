#!/usr/bin/env python3
"""65_figuras_monografia.py: F6, figuras da monografia que não são de comparação (linha do tempo, pausas, notas, ROC nos HB)

Três figuras pedidas na revisão da monografia (autor, DC59), para o texto não depender só de
tabelas. Nenhuma conta nova de escolha: as figuras desenham o que os scripts anteriores já
mediram ou, nas notas, refazem uma rodada da grade com o mesmo código.

  fig_rajadas.png         bytes acumulados em cada página (páginas 2 a 4) de uma sessão humana e de
                          uma de bot, no mesmo eixo, com um ponto por pacote do servidor para o
                          cliente com conteúdo (pcap recortado do 21_fluxos.py e fronteiras do
                          20_paginas.py); substituiu no DC66 a fig_linha_do_tempo.png, uma linha
                          do tempo por sessão com escalas próprias, em que não se via o dobro
  fig_pausas.png          pausa de cada página completa (pausa_carga, a série da F1), humanos
                          e as três variantes de bot (25_testes_pausa/paginas.csv)
  fig_pausas_humanas.png  pausa das 745 páginas humanas completas em escala linear e em escala log,
                          com a lognormal ajustada (média e desvio do log, que são o ajuste de máxima
                          verossimilhança); só humanos, como a exploração da Seção 3.5 (pedida pelo
                          autor no DC61; mesmo dado do fig_pausas.png)
  hurst.csv               índice de Hurst (DFA) de cada sessão humana e a mediana do da própria
                          sessão embaralhada 200 vezes, na série bruta de intervalos entre pacotes do
                          servidor (P3/P5 da Seção 3.5, DC61; a figura foi testada e descartada pelo
                          autor, só os números entram no texto). Refaz a conta do
                          22_eda_bruta.ipynb (mesmas funções do 23_features.py, mesmo mínimo de 32 do
                          R2, mesma semente e mesma ordem de sorteios) nas duas versões do corte, porque
                          a exploração foi feita antes da retirada do tráfego de fundo
                          (corte_com_fundo, reproduz os números do notebook); o texto usa o
                          corte sem fundo, o dado principal (autor, DC61), e o resumo traz as duas
  fig_notas.png           notas fora da amostra da configuração id 11 (primeira do grupo das
                          23: LOF, F3, versão bruta, oráculo) na seed 0, com o limiar; sessões da
                          coleta e os três HB. As notas vêm do grade.uma_rodada, e o script confere
                          a detecção contra a metricas.csv da grade.
  fig_roc_hb.png          curva ROC, humanos contra cada tipo de HB, da configuração id 53 (Gaussiano,
                          todas as famílias menos a F5, a do grupo das 23 com a maior AUC média nos HB,
                          0,89 no HB-GL) na seed 0, com a linha do limiar de 5%: mostra que a AUC alta
                          vem da parte à direita do limiar (pergunta do autor na revisão da 5.4, DC66).
                          Mesmo caminho da fig_notas (grade.uma_rodada, detecção conferida contra a
                          metricas.csv); pontos da curva em roc_hb.csv
  fig_shap.png            leitura por atributo da 5.8 (61_shap/familias.csv e repeticao.csv): por
                          configuração lida, a parte do peso de cada família e, hachurada dentro da
                          família, a coluna do topo; pedida pelo autor no DC66 para a seção não ficar
                          só em porcentagens. Pontos desenhados em shap_figura.csv
  fig_f3_resumo.png       as três colunas da F3 que o capítulo 5 cita (mediana e percentil 10 de
                          pacotes por página, mediana de bytes por página), versão bruta, oráculo;
                          mesmo dado do 64_eda_bots.py, cuja figura com as 29 colunas foi para o
                          apêndice por ser ilegível no corpo do texto (autor, DC62)

Saídas em experimentos/resultados/65_figuras_monografia/: as três figuras e os CSVs com os
pontos desenhados (linha_do_tempo.csv e linha_do_tempo_paginas.csv, pausas.csv, notas.csv, roc_hb.csv, hurst.csv; a fig_pausas_humanas usa o pausas.csv) e resumo.csv com os números que
o texto cita.

Rodar: python experimentos/65_figuras_monografia.py
"""

import importlib.util
from math import erf, sqrt

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

import comum

_spec23 = importlib.util.spec_from_file_location("f23", comum.RAIZ / "experimentos" / "23_features.py")
f23 = importlib.util.module_from_spec(_spec23)
_spec23.loader.exec_module(f23)

_spec = importlib.util.spec_from_file_location("grade", comum.RAIZ / "experimentos" / "50_grade.py")
grade = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(grade)

DIR_SAIDA = comum.DIR_RESULTADOS / "65_figuras_monografia"
# as mesmas cores do 64_eda_bots.py (Figura das medidas da F3 no capítulo 5)
CORES = {"humano": "#6b7076", "constante": "#2a78d6", "poisson": "#eb6834", "gamma_lognormal": "#1baf7a"}
NOMES = {"humano": "humanos", "constante": "bot constante", "poisson": "bot Poisson", "gamma_lognormal": "bot GL"}
SESSAO_HUMANA = "participante014_A"   # prova A; páginas 2 a 5 entre 21 e 52 s, sem a página longa
SESSAO_BOT = "bot_poisson_07_A"       # mesma prova; Poisson (maior peso no realista), esperas de 6 a 41 s
N_PAGINAS = 4
CONFIG_NOTAS, SEED_NOTAS = 11, 0
CONFIG_ROC = 53   # a do grupo das 23 com maior AUC média nos HB (62_leitura/dose2_hb: "0,48 a 0,89")
HB = ("HB-constante", "HB-poisson", "HB-gamma_lognormal")

plt.rcParams.update({"figure.dpi": 150, "axes.spines.top": False, "axes.spines.right": False, "font.size": 9,
                     "axes.edgecolor": "#9aa0a6", "xtick.color": "#4a4f55", "ytick.color": "#4a4f55"})


def linha_do_tempo():
    """Bytes acumulados em cada página, das páginas 2 a N_PAGINAS de uma sessão humana e de uma de bot,
    no mesmo eixo (DC66: a versão anterior, uma linha do tempo por sessão com escalas próprias, não
    deixava ver que a página do bot tem o dobro; a primeira página fica de fora porque é diferente
    nas duas). Cada ponto é um pacote do servidor para o cliente com conteúdo."""
    pag = pd.read_csv(comum.DIR_RESULTADOS / "20_paginas" / "paginas.csv")
    linhas, por_pagina = [], []
    nomes = {"humano": "sessão humana", "poisson": "sessão de bot (Poisson)"}
    fim = 1.1  # segundos mostrados depois do início de cada página; as rajadas acabam antes
    fig, ax = plt.subplots(figsize=(6.3, 3.0))
    for sessao, tipo in ((SESSAO_HUMANA, "humano"), (SESSAO_BOT, "poisson")):
        g = pag[(pag["sessao"] == sessao) & pag["no_corte"]].sort_values("k").head(N_PAGINAS)
        t0, t1 = g["t_ini"].min(), g["t_fim"].max()
        pk = [p for p in comum.pacotes(comum.DIR_FLUXOS / "pcap" / "corte" / f"{sessao}.pcap")
              if p.s2c and p.n_payload and t0 <= p.t < t1]
        t = np.array([p.t - t0 for p in pk])
        b = np.array([p.n_payload for p in pk])
        linhas += [dict(sessao=sessao, t=x, bytes=y) for x, y in zip(t, b)]
        for j, (_, p) in enumerate(g.iterrows()):
            dentro = (t >= p["t_ini"] - t0) & (t < p["t_fim"] - t0)
            por_pagina.append(dict(sessao=sessao, pagina=int(p["k"]) + 1, duracao=round(p["t_fim"] - p["t_ini"], 1),
                                   pacotes=int(dentro.sum()), kB=round(b[dentro].sum() / 1000, 1),
                                   rajada_s=round(float(np.ptp(t[dentro])), 3)))
            if j == 0:
                continue
            assert t[dentro].max() - (p["t_ini"] - t0) < fim, (sessao, p["k"])
            x = np.r_[0, t[dentro] - (p["t_ini"] - t0), fim]
            y = np.r_[0, np.cumsum(b[dentro]) / 1000]
            y = np.r_[y, y[-1]]
            ax.step(x, y, where="post", color=CORES[tipo], linewidth=1.6, alpha=0.9,
                    label=nomes[tipo] if j == 1 else None)
            ax.scatter(x[1:-1], y[1:-1], s=9, color=CORES[tipo], zorder=3)
    ax.set_xlim(0, fim)
    ax.set_ylim(0, 45)
    ax.set_xlabel("segundos desde o início da página")
    ax.set_ylabel("kB recebidos na página (acumulado)")
    ax.grid(axis="y", color="#e6e8eb", linewidth=0.6)
    ax.xaxis.set_major_formatter(matplotlib.ticker.FuncFormatter(lambda v, _: f"{v:.1f}".replace(".", ",")))
    ax.legend(frameon=False, loc="upper right", bbox_to_anchor=(1, 0.8))
    fig.tight_layout()
    fig.savefig(DIR_SAIDA / "fig_rajadas.png", bbox_inches="tight", facecolor="white", dpi=300)
    plt.close(fig)
    pd.DataFrame(linhas).to_csv(DIR_SAIDA / "linha_do_tempo.csv", index=False)
    pd.DataFrame(por_pagina).to_csv(DIR_SAIDA / "linha_do_tempo_paginas.csv", index=False)
    return {"pacotes_" + s: int((pd.DataFrame(linhas)["sessao"] == s).sum()) for s in (SESSAO_HUMANA, SESSAO_BOT)}


def pausas():
    p = pd.read_csv(comum.DIR_RESULTADOS / "25_testes_pausa" / "paginas.csv")
    p["grupo"] = np.where(p["tipo"] == "humano", "humano", p["variante"])
    bordas = np.logspace(np.log10(0.5), np.log10(p["pausa_carga"].max() * 1.05), 50)
    fig, ax = plt.subplots(figsize=(6.3, 2.8))
    res = {}
    for gr in ("humano", "constante", "poisson", "gamma_lognormal"):
        x = p.loc[p["grupo"] == gr, "pausa_carga"]
        res |= {f"pausas_n_{gr}": len(x), f"pausas_mediana_{gr}": round(float(x.median()), 1)}
        if gr == "humano":
            ax.hist(x, bins=bordas, color=CORES[gr], alpha=0.55, label=f"{NOMES[gr]} ({len(x)} páginas)")
            res |= {"pausas_p90_humano": round(float(x.quantile(.9)), 1), "pausas_max_humano": round(float(x.max()), 1)}
        else:
            ax.hist(x, bins=bordas, histtype="step", color=CORES[gr], linewidth=1.6,
                    label=f"{NOMES[gr]} ({len(x)} páginas)")
    ax.set_xscale("log")
    ax.set_xticks([1, 3, 10, 30, 100, 300, 1000], ["1", "3", "10", "30", "100", "300", "1000"])
    ax.set(xlabel="pausa da página (s, escala log)", ylabel="páginas")
    ax.grid(axis="y", color="#e6e8eb", linewidth=0.6)
    ax.legend(frameon=False, fontsize=7.5)
    fig.tight_layout()
    fig.savefig(DIR_SAIDA / "fig_pausas.png", bbox_inches="tight", facecolor="white")
    plt.close(fig)
    p[["sessao", "grupo", "k", "pausa_carga"]].to_csv(DIR_SAIDA / "pausas.csv", index=False)
    return res


def pausas_humanas():
    p = pd.read_csv(comum.DIR_RESULTADOS / "25_testes_pausa" / "paginas.csv")
    x = p.loc[p["tipo"] == "humano", "pausa_carga"].to_numpy()
    mu, sigma = np.log(x).mean(), np.log(x).std()
    fig, (esq, dir_) = plt.subplots(1, 2, figsize=(6.3, 2.6))
    esq.hist(x, bins=np.linspace(0, x.max() * 1.02, 45), color=CORES["humano"], alpha=0.55)
    esq.set(xlabel="pausa da página (s)", ylabel="páginas", title="escala linear")
    bordas = np.logspace(np.log10(x.min() * 0.95), np.log10(x.max() * 1.05), 35)
    dir_.hist(x, bins=bordas, color=CORES["humano"], alpha=0.55, label="745 páginas humanas")
    # densidade da lognormal convertida em páginas por classe: n * P(classe)
    cdf = lambda v: 0.5 * (1 + np.vectorize(erf)((np.log(v) - mu) / (sigma * sqrt(2))))
    centros = np.sqrt(bordas[:-1] * bordas[1:])
    dir_.plot(centros, len(x) * (cdf(bordas[1:]) - cdf(bordas[:-1])), color="#2a78d6", linewidth=1.6,
              label="lognormal ajustada")
    dir_.set_xscale("log")
    dir_.set_xticks([1, 3, 10, 30, 100, 300, 1000], ["1", "3", "10", "30", "100", "300", "1000"])
    dir_.set(xlabel="pausa da página (s, escala log)", title="escala log")
    dir_.legend(frameon=False, fontsize=7)
    for ax in (esq, dir_):
        ax.grid(axis="y", color="#e6e8eb", linewidth=0.6)
        ax.title.set_fontsize(9)
    fig.tight_layout()
    fig.savefig(DIR_SAIDA / "fig_pausas_humanas.png", bbox_inches="tight", facecolor="white")
    plt.close(fig)
    return {"pausas_humanas_n": len(x), "pausas_humanas_mediana": round(float(np.median(x)), 1),
            "pausas_humanas_p90": round(float(np.quantile(x, .9)), 1), "pausas_humanas_max": round(float(x.max()), 1),
            "pausas_humanas_log_media": round(float(mu), 3), "pausas_humanas_log_desvio": round(float(sigma), 3)}


def hurst():
    """Hurst real contra embaralhado, como no 22_eda_bruta.ipynb (célula da P3/P5); só números, sem figura."""
    n_min, f23.HURST_N_MIN = f23.HURST_N_MIN, 32  # a exploração rodou antes da decisão de 96 (DC49)
    cat = comum.catalogo()
    hum = cat[cat["tipo"] == "humano"].index
    pag = pd.read_csv(comum.DIR_RESULTADOS / "20_paginas" / "paginas.csv")
    linhas, res = [], {}
    for versao in ("corte_com_fundo", "corte"):
        rng = np.random.default_rng(0)
        for s in hum:
            t, nb, _ = f23.pacotes_s2c(comum.DIR_FLUXOS / "pcap" / versao / f"{s}.pcap")
            peds = f23.pedacos(pag[(pag["sessao"] == s) & pag["no_corte"]].sort_values("k"))
            for trat, tt in (("bruta", t), ("normalizada", t[nb > 0])):
                x = f23.intervalos(tt, peds)
                emb = [rng.permutation(x) for _ in range(200)]  # sorteia as duas para manter a sequência do notebook
                if trat == "bruta":
                    d_e = np.array([f23.hurst_dfa(v) for v in emb])
                    linhas.append(dict(versao=versao, sessao=s, n=len(x), dfa=f23.hurst_dfa(x),
                                       dfa_emb=np.nanmedian(d_e), dfa_e975=np.nanquantile(d_e, .975)))
    f23.HURST_N_MIN = n_min
    h = pd.DataFrame(linhas)
    h["acima_p975"] = h["dfa"] > h["dfa_e975"]
    h.to_csv(DIR_SAIDA / "hurst.csv", index=False)
    for versao, g in h.groupby("versao"):
        res |= {f"hurst_{versao}_n": len(g), f"hurst_{versao}_acima_05": int((g["dfa"] > .5).sum()),
                f"hurst_{versao}_mediana": round(float(g["dfa"].median()), 2),
                f"hurst_{versao}_mediana_emb": round(float(g["dfa_emb"].median()), 2),
                f"hurst_{versao}_acima_p975": int(g["acima_p975"].sum()),
                f"hurst_{versao}_emb_min": round(float(g["dfa_emb"].min()), 2),
                f"hurst_{versao}_emb_max": round(float(g["dfa_emb"].max()), 2)}
    return res


def rodada(config, seed):
    """Notas fora da amostra de uma rodada da grade, com a detecção conferida contra a metricas.csv."""
    c = {c["id"]: c for c in comum.configuracoes()}[config]
    if "cat" not in grade.D:
        grade.D["cat"] = comum.catalogo().set_index("sessao", drop=False)
        grade.D["a1"] = pd.read_csv(grade.DIR_FEATURES / "features.csv.gz", low_memory=False)
        grade.D["hib"] = pd.read_csv(grade.DIR_FEATURES / f"hibridos_{grade.VERSAO_HIBRIDOS}.csv.gz",
                                     low_memory=False).assign(dado="corte")
        grade.D["a2"] = grade.D["a2hib"] = pd.DataFrame()
    r, h, cols = grade.tabelas(c)
    oof = grade.uma_rodada(c, seed, r, h, cols, comum.pontuador(c["detector"], seed), ())
    m = comum.metricas(oof)
    ref = pd.read_csv(comum.DIR_RESULTADOS / "50_grade" / "metricas.csv.gz", low_memory=False)
    ref = ref[(ref["id"] == config) & (ref["seed"] == seed)].set_index("variante")["deteccao"]
    for v, d in m["deteccao"].items():
        if v in ref.index:
            assert abs(d - ref[v]) < 1e-6, (v, d, ref[v])
    return oof, m


def notas():
    oof, m = rodada(CONFIG_NOTAS, SEED_NOTAS)
    t = m["limiar"]
    oof["grupo"] = np.where(oof["tipo"] == "humano", "humano", oof["variante"])
    ordem = ["humano", "constante", "poisson", "gamma_lognormal", *HB]
    rot = {**NOMES, "HB-constante": "HB constante", "HB-poisson": "HB Poisson", "HB-gamma_lognormal": "HB GL"}
    rng = np.random.default_rng(0)
    fig, ax = plt.subplots(figsize=(6.3, 3.2))
    res = {"notas_limiar": round(t, 3), "notas_fpr_realizado": round(m["fpr_realizado"], 4)}
    for i, gr in enumerate(ordem):
        x = oof.loc[oof["grupo"] == gr, "score"].to_numpy()
        base = gr.removeprefix("HB-") if gr.startswith("HB-") else gr
        cheio = not gr.startswith("HB-")
        ax.scatter(i + rng.uniform(-0.28, 0.28, len(x)), x, s=12, linewidths=0.9,
                   facecolors=CORES[base] if cheio else "white", edgecolors=CORES[base], alpha=0.85)
        acima = int((x > t).sum())
        ax.text(i, 1.01, f"{acima} de {len(x)}", transform=ax.get_xaxis_transform(), ha="center", va="bottom",
                fontsize=7.5, color="#4a4f55")
        res[f"notas_acima_{gr}"], res[f"notas_n_{gr}"] = acima, len(x)
    # de quem são as sessões acima do limiar: humanos pelo participante; HB pelo humano que deu a estrutura
    part = lambda s: s.str.extract(r"(participante\d+)")[0]
    res["notas_participantes_humanos_acima"] = " ".join(sorted(set(part(oof.loc[(oof["grupo"] == "humano") & (oof["score"] > t), "sessao"]))))
    hb_acima = oof.loc[oof["grupo"].isin(HB) & (oof["score"] > t), "sessao"]
    res["notas_participantes_dos_hb_acima"] = " ".join(sorted(set(part(hb_acima))))
    ax.axhline(t, color="#202124", linewidth=1)
    ax.text(len(ordem) - 0.5, t, " limiar", va="center", ha="left", fontsize=7.5, color="#202124")
    ax.set_yscale("log")
    ax.set_xticks(range(len(ordem)), [rot[g] for g in ordem], rotation=20, ha="right")
    ax.set_xlim(-0.6, len(ordem) + 0.2)
    ax.set_ylabel("nota do LOF (escala log)")
    ax.grid(axis="y", color="#e6e8eb", linewidth=0.6)
    fig.tight_layout()
    fig.savefig(DIR_SAIDA / "fig_notas.png", bbox_inches="tight", facecolor="white")
    plt.close(fig)
    oof.to_csv(DIR_SAIDA / "notas.csv", index=False)
    return res


def roc_hb():
    """Curva ROC (humanos contra cada HB) de uma das 23, com o limiar de 5%: a AUC alta nos HB vem
    da parte da curva à direita do limiar, que a regra de decisão não usa."""
    from sklearn.metrics import roc_auc_score, roc_curve
    oof, m = rodada(CONFIG_ROC, SEED_NOTAS)
    hum = oof.loc[oof["tipo"] == "humano", "score"].to_numpy()
    fig, ax = plt.subplots(figsize=(4.4, 3.7))
    ax.plot([0, 1], [0, 1], color="#9aa0a6", linewidth=1, linestyle=(0, (3, 3)), zorder=1)
    ax.text(0.64, 0.58, "sorteio", rotation=40, fontsize=7.5, color="#6b7076", ha="center", va="center")
    ax.axvline(0.05, color="#202124", linewidth=1, zorder=2)
    ax.text(0.05, 1.03, "limiar: 5% dos humanos", fontsize=7.5, color="#202124", va="bottom", ha="left",
            transform=ax.get_xaxis_transform(), clip_on=False)
    res, pontos = {"roc_config": CONFIG_ROC, "roc_seed": SEED_NOTAS, "roc_fpr_realizado": round(m["fpr_realizado"], 4)}, []
    rot = {"HB-constante": "HB constante", "HB-poisson": "HB Poisson", "HB-gamma_lognormal": "HB GL"}
    for v in HB:
        b = oof.loc[oof["variante"] == v, "score"].to_numpy()
        y, s = np.r_[np.zeros(len(hum)), np.ones(len(b))], np.r_[hum, b]
        fpr, tpr, _ = roc_curve(y, s, drop_intermediate=False)
        auc = roc_auc_score(y, s)
        cor = CORES[v.removeprefix("HB-")]
        ax.plot(fpr, tpr, color=cor, linewidth=1.8, zorder=3,
                label=f"{rot[v]} (AUC {auc:.2f})".replace(".", ","))
        pontos.append(pd.DataFrame({"variante": v, "fpr": fpr, "tpr": tpr}))
        res[f"roc_auc_{v}"] = round(auc, 3)
        res[f"roc_deteccao_limiar_{v}"] = round(m["deteccao"][v], 3)
        for f in (0.10, 0.20, 0.30):
            res[f"roc_tpr_fpr{int(f * 100)}_{v}"] = round(float(tpr[fpr <= f + 1e-9].max()), 3)
        for q in (0.50, 0.80, 0.95):
            res[f"roc_hb_acima_p{int(q * 100)}_humano_{v}"] = round(float((b > np.quantile(hum, q)).mean()), 3)
    ax.set_xlim(0, 1)
    ax.set_ylim(0, 1.01)
    ax.set_aspect("equal")
    ticks = [0, 0.2, 0.4, 0.6, 0.8, 1]
    ax.set_xticks(ticks, [f"{int(t * 100)}" for t in ticks])
    ax.set_yticks(ticks, [f"{int(t * 100)}" for t in ticks])
    ax.set_xlabel("Humanos acusados (%)")
    ax.set_ylabel("HB detectados (%)")
    ax.grid(color="#e6e8eb", linewidth=0.6, zorder=0)
    ax.legend(loc="lower right", frameon=False, fontsize=7.5)
    fig.tight_layout()
    fig.savefig(DIR_SAIDA / "fig_roc_hb.png", bbox_inches="tight", facecolor="white", dpi=300)
    plt.close(fig)
    pd.concat(pontos).to_csv(DIR_SAIDA / "roc_hb.csv", index=False)
    return res


F3_PAINEIS = (("f3_pacotes_mediana", "Pacotes por página (mediana)"),
              ("f3_pacotes_p10", "Pacotes por página (percentil 10)"),
              ("f3_bytes_mediana", "Bytes por página (mediana, mil)"))


def f3_resumo():
    """As três colunas da F3 que o texto do capítulo 5 cita, legíveis; as 29 ficam no apêndice (64_eda_bots.py)."""
    tab = pd.read_csv(comum.DIR_RESULTADOS / "23_features" / "features.csv.gz", low_memory=False)
    t = tab[(tab["dado"] == "corte") & (tab["segmentacao"] == "oraculo") & tab["tau"].isna()
            & (tab["tratamento"] == "bruta")].reset_index(drop=True)
    assert len(t) == 150 and (t["tipo"] == "humano").sum() == 60, len(t)
    g = np.where(t["tipo"] == "humano", "humano", t["variante"])
    grupos = ("humano", "constante", "poisson", "gamma_lognormal")
    rotulos = {"humano": "humanos", "constante": "bot\nconstante", "poisson": "bot\nPoisson", "gamma_lognormal": "bot\nGL"}
    fig, axs = plt.subplots(1, len(F3_PAINEIS), figsize=(7.8, 2.9))
    rng = np.random.default_rng(0)  # tremor horizontal dos pontos, só visual
    for ax, (col, titulo) in zip(axs, F3_PAINEIS):
        x = t[col].to_numpy(dtype=float) / (1000 if "bytes" in col else 1)
        for i, k in enumerate(grupos):
            v = x[(g == k) & ~np.isnan(x)]
            ax.scatter(i + rng.uniform(-0.18, 0.18, len(v)), v, s=11, color=CORES[k], alpha=0.6, linewidths=0, zorder=2)
            ax.hlines(np.median(v), i - 0.3, i + 0.3, color="#1f2328", linewidth=2, zorder=3)
        ax.set_title(titulo, fontsize=9)
        ax.set_xticks(range(len(grupos)), [rotulos[k] for k in grupos], fontsize=7)
        ax.yaxis.set_major_locator(matplotlib.ticker.MaxNLocator(integer=True))
        ax.grid(axis="y", color="#e6e8eb", linewidth=0.6, zorder=0)
    fig.tight_layout()
    fig.savefig(DIR_SAIDA / "fig_f3_resumo.png", bbox_inches="tight", facecolor="white", dpi=300)
    plt.close(fig)
    return {}


SHAP_COLUNAS = {"f3_bytes_p10": "bytes por página (percentil 10)", "f4_conexoes": "contagem de conexões",
                "f4_duracao": "duração da sessão", "f1_minimo": "mínimo da pausa",
                "f1_log_desvio": "desvio do logaritmo da pausa", "f3_pacotes_mediana": "pacotes por página (mediana)",
                "f5_iat_max_media": "intervalo máximo entre pacotes (F5)"}
SHAP_FAMILIAS = {"f1": "#1baf7a", "f2": "#c9a227", "f3": "#2a78d6", "f4": "#eb6834", "f5": "#8e6bbf"}
SHAP_LINHAS = (("Grupo das 23, todas as famílias, bots da coleta", None),
               ("LOF (id 26)", (26, "sem_hibridos")), ("OCSVM (id 27)", (27, "sem_hibridos")),
               ("Gaussiano (id 28)", (28, "sem_hibridos")),
               ("F4 sozinha", None),
               ("final mais simples (id 18), coleta e híbridos", (18, "com_hibridos")),
               ("final mais simples (id 18), só híbridos", (18, "so_hibridos")),
               ("OCSVM (id 17), coleta e híbridos", (17, "com_hibridos")), ("OCSVM (id 17), só híbridos", (17, "so_hibridos")),
               ("F1 sozinha, só híbridos (ritmo contra o HB)", None),
               ("IF (id 0)", (0, "so_hibridos")), ("LOF (id 1)", (1, "so_hibridos")), ("OCSVM (id 2)", (2, "so_hibridos")),
               ("RF (id 4)", (4, "so_hibridos")),
               ("RF e IF, bots da coleta", None),
               ("RF, todas as famílias (id 29)", (29, "sem_hibridos")), ("IF, todas menos F1 (id 30)", (30, "sem_hibridos")))


def shap():
    """Leitura por atributo (5.8): parte do peso por família e a coluna do topo, hachurada dentro da sua família.
    As configurações são as que o texto da 5.8 cita, uma por bloco do texto."""
    from matplotlib.patches import Patch
    rep = pd.read_csv(comum.DIR_RESULTADOS / "61_shap" / "repeticao.csv").set_index(["id", "resultado"])
    fam = pd.read_csv(comum.DIR_RESULTADOS / "61_shap" / "familias.csv")
    lin = []
    with plt.rc_context({"font.size": 8, "axes.spines.left": False}):
        fig, ax = plt.subplots(figsize=(6.6, 5.2))
        for y, (rotulo, k) in enumerate(SHAP_LINHAS):
            if k is None:
                continue
            x = rep.loc[k]
            f = fam[(fam["id"] == k[0]) & (fam["resultado"] == k[1])].set_index("familia")["parte"]
            esq, ini = 0.0, {}
            for nome, cor in SHAP_FAMILIAS.items():
                if f.get(nome, 0) > 0:
                    ax.barh(y, f[nome] * 100, left=esq, color=cor, height=0.62, zorder=1, edgecolor="white", linewidth=0.6)
                    ini[nome] = esq
                    esq += f[nome] * 100
            col = x["coluna_topo"]
            ax.barh(y, x["parte_topo"] * 100, left=ini[col[:2]], height=0.62, color="none", hatch="////",
                    edgecolor="#202124", linewidth=0.8, zorder=2)
            ax.text(102, y, SHAP_COLUNAS[col], va="center", fontsize=6.8, color="#202124")
            lin.append({"rotulo": rotulo, "id": k[0], "resultado": k[1], "coluna_topo": col,
                        "parte_coluna_topo": x["parte_topo"], **{f"parte_{n}": round(float(f.get(n, 0)), 4) for n in SHAP_FAMILIAS}})
        ax.set_yticks(range(len(SHAP_LINHAS)), [r for r, _ in SHAP_LINHAS])
        for t, (_, k) in zip(ax.get_yticklabels(), SHAP_LINHAS):
            if k is None:
                t.set_fontweight("bold")
                t.set_color("#202124")
        ax.tick_params(axis="y", length=0)
        ax.invert_yaxis()
        ax.set_xlim(0, 150)
        ax.set_xticks([0, 25, 50, 75, 100])
        ax.grid(axis="x", color="#e6e8eb", linewidth=0.6)
        ax.set_axisbelow(True)
        ax.set_xlabel("Parte do peso na decisão (%)", x=0.33)
        fig.legend([Patch(color=c) for c in SHAP_FAMILIAS.values()] + [Patch(facecolor="#c4c8cc", hatch="////", edgecolor="#202124")],
                   ["F1", "F2", "F3", "F4", "F5", "coluna que mais pesa (nome à direita)"], loc="upper center", ncol=6,
                   frameon=False, fontsize=7, bbox_to_anchor=(0.55, 1.03))
        fig.tight_layout(rect=(0, 0, 1, 0.97))
        fig.savefig(DIR_SAIDA / "fig_shap.png", bbox_inches="tight", facecolor="white", dpi=300)
        plt.close(fig)
    pd.DataFrame(lin).to_csv(DIR_SAIDA / "shap_figura.csv", index=False)
    return {}


def main():
    DIR_SAIDA.mkdir(parents=True, exist_ok=True)
    res = {**linha_do_tempo(), **pausas(), **pausas_humanas(), **hurst(), **notas(), **roc_hb(), **f3_resumo(), **shap()}
    pd.Series(res, name="valor").rename_axis("medida").to_csv(DIR_SAIDA / "resumo.csv")
    for k, v in res.items():
        print(f"{k}: {v}")


if __name__ == "__main__":
    main()
