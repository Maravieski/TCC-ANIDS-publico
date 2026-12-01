#!/usr/bin/env python3
"""60_figuras.py: F6, tabelas e figuras da monografia a partir da grade

Implementa a leitura pedida em docs/protocolo-experimental.md §2 (ordem das
configurações entre cenários; decisões "diferença" e "pesogl"), §4.5 (bruta contra
normalizada), §5 (desenho 2×2), §6 (decisão "final") e §7 (efeito de cada atalho).
Lê só as saídas do 50_grade.py e o n_colunas da checagem de carga (50_grade_carga/).

Saídas em experimentos/resultados/60_figuras/:
  ranking.csv          configurações do núcleo em ordem de detecção, por cenário
  ordem_cenarios.csv   ρ de Spearman da ordem entre cenários e se a melhor é a mesma
  final.csv            candidatas à configuração final em ordem, com empate e as duas finais
  final_comparacoes.csv  teste corrigido da primeira contra cada candidata (BH)
  final_sensibilidade_gl.csv  a mesma escolha com o realista de antes (GL a 0,1)
  final_sem_oraculo.csv  a mesma regra só com as candidatas que não usam o oráculo (leitura
                       pós-resultado, decisão "semoraculo", §6), e final_sem_oraculo_comparacoes.csv
  adversarial.csv      detecção por variante (GL, HB e os demais) das finais e da melhor de cada detector
  diferencas.csv       teste corrigido com BH por tabela de leitura e cenário
  leitura_2x2.csv      detecção por família e detector em bots, HB, BH e embaralhado
  atalhos.csv          diferença de detecção de cada versão de robustez para o núcleo
  fig_familias.png, fig_normalizacao.png, fig_atalhos.png

Rodar: python experimentos/60_figuras.py [--sintetico]
--sintetico inventa métricas por fold para as 750 configurações, só para testar
este script, e escreve em 60_figuras_sintetico/.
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


def folds_inventados(cfg):
    """Métricas por fold inventadas (3 seeds × 5 folds), só para testar o script."""
    rng = np.random.default_rng(0)
    vs = comum.VARIANTES + HIBRIDOS
    linhas = []
    for c in cfg:
        base = rng.uniform(0, 1)
        linhas += [dict(id=c["id"], seed=s, fold=k, variante=v,
                        deteccao=float(np.clip(base + rng.normal(0, .15), 0, 1)),
                        auc=float(np.clip(.5 + base / 2 + rng.normal(0, .05), 0, 1)))
                   for v in vs for s in range(3) for k in range(comum.K_FOLDS)]
    return pd.DataFrame(linhas)


# ---------------------------------------------------------------------------
# Teste corrigido e configuração final (§2 decisão "diferença", §6 decisão "final")
# ---------------------------------------------------------------------------

def resumo_por_fold(pf, cenario, pesos=None, valor="deteccao"):
    """Resumo de cenário por (id, seed, fold), só nas variantes reais.

    pior_caso é o mínimo das 3 variantes no fold; os outros usam os pesos do
    cenário (ou `pesos`, para a sensibilidade), renormalizados como no resumo_cenarios."""
    x = pf[pf["variante"].isin(comum.VARIANTES)].pivot_table(
        index=["id", "seed", "fold"], columns="variante", values=valor)
    if cenario == "pior_caso":
        return x[list(comum.VARIANTES)].min(axis=1, skipna=False)
    pesos = pesos or comum.PESOS_CENARIOS[cenario]
    total = sum(pesos.values())
    return sum(x[v] * w / total for v, w in pesos.items() if w)


def comparar(serie, pares, tabela, cenario):
    """Teste corrigido em cada par (a, b, contexto) sobre as diferenças pareadas por
    seed e fold; Benjamini-Hochberg sobre a tabela inteira (uma família por tabela)."""
    u = serie.unstack(["seed", "fold"])
    linhas = []
    for a, b, ctx in pares:
        if a not in u.index or b not in u.index:
            continue
        d = (u.loc[a] - u.loc[b]).dropna().to_numpy()
        if len(d) < 2:
            continue
        m, t, p = comum.teste_corrigido(d)
        linhas.append(dict(tabela=tabela, cenario=cenario, a=a, b=b, **ctx, dif=m, t=t, p=p, n=len(d)))
    df = pd.DataFrame(linhas)
    if len(df):
        df["difere"] = comum.benjamini_hochberg(df["p"].to_numpy())
    return df


def escolher_final(media, pf, c, n_col, pesos, sem_oraculo=False):
    """Decisão "final" (§6): realista, só variantes reais, núcleo com os 4 one-class.

    `sem_oraculo` tira das candidatas as que segmentam pelo oráculo, que só existe com
    a coleta em HTTP (leitura pós-resultado, decisão "semoraculo", §6); ficam o silêncio
    e as conexões do A2.

    A primeira é a de maior detecção média no realista (empate pela AUC no realista).
    Empatadas com ela = as que o teste corrigido com BH não separa. Entre as empatadas,
    duas finais: a de maior AUC no realista e a mais simples (menos colunas, empate
    pela AUC). A AUC no realista usa os mesmos pesos das variantes."""
    m_cand = (c["nome"] == "nucleo") & c["detector"].isin(comum.DETECTORES)
    if sem_oraculo:
        m_cand &= c["segmentacao"] != "oraculo"
    cand = c.loc[m_cand, "id"]
    m = media[media["id"].isin(cand) & media["variante"].isin(comum.VARIANTES)]
    total = sum(pesos.values())
    r = pd.DataFrame([dict(id=i, realista=sum(pesos[v] / total * d for v, d in zip(g["variante"], g["deteccao"])),
                           auc_realista=sum(pesos[v] / total * a for v, a in zip(g["variante"], g["auc"])))
                      for i, g in m.groupby("id")])
    r["n_colunas"] = r["id"].map(n_col)
    r = r.sort_values(["realista", "auc_realista"], ascending=False).reset_index(drop=True)
    topo = int(r.loc[0, "id"])
    serie = resumo_por_fold(pf[pf["id"].isin(cand)], "realista", pesos)
    comp = comparar(serie, [(topo, int(o), {}) for o in r["id"][1:]], "final", "realista")
    separadas = set(comp.loc[comp["difere"], "b"]) if len(comp) else set()
    r["empatada"] = ~r["id"].isin(separadas)
    e = r[r["empatada"]]
    f_auc = int(e.sort_values("auc_realista", ascending=False)["id"].iloc[0])
    f_simples = int(e.sort_values(["n_colunas", "auc_realista"], ascending=[True, False])["id"].iloc[0])
    r["final_auc"] = r["id"] == f_auc
    r["final_simples"] = r["id"] == f_simples
    return r.merge(c[["id", "eixo", "detector", "rotulo", "segmentacao", "tratamento", "agreg"]], on="id"), comp


def pares_por(c, chave, varia, ref=None):
    """Pares de configurações iguais em `chave` que diferem em `varia`: cada uma
    contra a de valor `ref`, ou todos os pares quando ref é None."""
    pares = []
    for k, g in c.groupby(chave, dropna=False):
        ctx = dict(zip(chave, k if isinstance(k, tuple) else (k,)))
        ids = dict(zip(g[varia], g["id"]))
        if ref is not None:
            pares += [(ids[ref], i, {**ctx, varia: f"{ref} × {v}"}) for v, i in ids.items() if v != ref and ref in ids]
        else:
            vs = list(ids)
            pares += [(ids[a], ids[b], {**ctx, varia: f"{a} × {b}"}) for j, a in enumerate(vs) for b in vs[j + 1:]]
    return pares


def tabelas_de_leitura(c):
    """As seis tabelas de leitura com teste (decisão "diferença"); a sétima é a da final."""
    dets = comum.DETECTORES + (comum.SUPERVISIONADO,)
    nuc = c[(c["nome"] == "nucleo") & c["detector"].isin(dets)]
    a1 = nuc[nuc["eixo"] == "A1"]
    t = {
        "familias": pares_por(a1, ["segmentacao", "tratamento", "detector"], "fam", "todas"),
        "bruta_normalizada": pares_por(a1, ["segmentacao", "fam", "detector"], "tratamento", "bruta"),
        "detectores": pares_por(nuc, ["eixo", "segmentacao", "tratamento", "fam", "agreg"], "detector"),
        "segmentacao": pares_por(nuc, ["eixo", "tratamento", "fam", "detector", "agreg"], "segmentacao", "oraculo"),
    }
    # A1 (todas) contra A2, mesmo detector e versão: A2 normalizada na mesma segmentação;
    # A2 bruta (flows, sem segmentação) contra A1 bruta nas duas segmentações
    a2 = nuc[nuc["eixo"] == "A2"]
    todas = a1[a1["fam"] == "todas"]
    pares = []
    for _, x in a2.iterrows():
        alvo = todas[(todas["detector"] == x["detector"]) & (todas["tratamento"] == x["tratamento"])]
        if x["segmentacao"] != "flow":
            alvo = alvo[alvo["segmentacao"] == x["segmentacao"]]
        pares += [(int(y["id"]), int(x["id"]), dict(detector=x["detector"], tratamento=x["tratamento"],
                                                     segmentacao=f"{y['segmentacao']} × {x['segmentacao']}",
                                                     agreg=x["agreg"])) for _, y in alvo.iterrows()]
    t["a1_a2"] = pares
    # cada versão de robustez contra o núcleo que só difere nela (um eixo por vez, §7)
    rob = c[~c["nome"].isin(["nucleo"]) & ~c["nome"].str.startswith("gauss_")]
    pares = []
    for _, x in rob.iterrows():
        seg = "gap" if str(x["segmentacao"]).startswith("gap") else "oraculo"
        n = nuc[(nuc["eixo"] == x["eixo"]) & (nuc["tratamento"] == x["tratamento"]) & (nuc["detector"] == x["detector"])
                & (nuc["fam"] == x["fam"]) & (nuc["segmentacao"] == seg)]
        pares += [(int(n["id"].iloc[0]), int(x["id"]), dict(versao=x["nome"], detector=x["detector"],
                                                             tratamento=x["tratamento"], fam=x["fam"]))] if len(n) else []
    t["atalhos"] = pares
    return t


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
    if sintetico:
        pf = folds_inventados(cfg)
        met = pf.groupby(["id", "seed", "variante"], as_index=False)[["deteccao", "auc"]].mean()
    else:
        met = pd.read_csv(entrada / "metricas.csv.gz")
        pf = pd.read_csv(entrada / "por_fold.csv.gz")
    n_col = pd.read_csv(comum.DIR_RESULTADOS / "50_grade_carga" / "carga.csv").set_index("id")["n_colunas"]
    saida.mkdir(parents=True, exist_ok=True)
    c = pd.DataFrame(cfg)
    c["rotulo"] = [rotulo_familias(f) if d != "baseline" and e == "A1" else (b if d == "baseline" else "A2")
                   for f, d, e, b in zip(c["familias"], c["detector"], c["eixo"], c.get("baseline", [None] * len(c)))]
    c["fam"] = [rotulo_familias(f) if f else "-" for f in c["familias"]]
    c["agreg"] = c["agreg"].fillna("-")
    media = met.groupby(["id", "variante"], as_index=False)[["deteccao", "auc"]].mean().merge(c, on="id")
    nuc = media[media["nome"] == "nucleo"]

    # configuração final (§6) e sensibilidade com o realista de antes (decisão "pesogl")
    final, comp = escolher_final(media, pf, c, n_col, comum.PESOS_CENARIOS["realista"])
    final.to_csv(saida / "final.csv", index=False, float_format="%.4f")
    comp.to_csv(saida / "final_comparacoes.csv", index=False, float_format="%.4g")
    sens, _ = escolher_final(media, pf, c, n_col, comum.PESOS_REALISTA_COM_GL)
    sens.to_csv(saida / "final_sensibilidade_gl.csv", index=False, float_format="%.4f")
    so, so_comp = escolher_final(media, pf, c, n_col, comum.PESOS_CENARIOS["realista"], sem_oraculo=True)
    so.to_csv(saida / "final_sem_oraculo.csv", index=False, float_format="%.4f")
    so_comp.to_csv(saida / "final_sem_oraculo_comparacoes.csv", index=False, float_format="%.4g")
    print(f"sem oráculo: final_auc {int(so.loc[so['final_auc'], 'id'].iloc[0])}, final_simples "
          f"{int(so.loc[so['final_simples'], 'id'].iloc[0])} ({int(so['empatada'].sum())} empatadas de {len(so)})")
    ids_final = {"final_auc": int(final.loc[final["final_auc"], "id"].iloc[0]),
                 "final_simples": int(final.loc[final["final_simples"], "id"].iloc[0])}
    ids_sens = {k: int(sens.loc[sens[k], "id"].iloc[0]) for k in ids_final}
    print(f"final: {ids_final} ({int(final['empatada'].sum())} empatadas de {len(final)}); "
          f"com o realista de antes: {ids_sens} ({'igual' if ids_sens == ids_final else 'MUDA'})")

    # bot adversarial (GL, HB-GL) e HB: finais e a melhor de cada detector no realista (§2, §6)
    papeis = [(i, p) for p, i in ids_final.items()]
    reais_nuc = nuc[nuc["variante"].isin(comum.VARIANTES)]
    pr = comum.PESOS_CENARIOS["realista"]
    rl = reais_nuc.assign(r=reais_nuc["variante"].map(pr) * reais_nuc["deteccao"]).groupby("id")["r"].sum()
    for d in comum.DETECTORES + (comum.SUPERVISIONADO,):
        ids = c.loc[(c["nome"] == "nucleo") & (c["detector"] == d), "id"]
        papeis.append((int(rl.reindex(ids).idxmax()), f"melhor_{d}"))
    adv = []
    for i, p in papeis:
        g = media[media["id"] == i]
        adv.append(dict(papel=p, id=i, **{f"det_{v}": x for v, x in zip(g["variante"], g["deteccao"])},
                        **{f"auc_{v}": x for v, x in zip(g["variante"], g["auc"])}))
    pd.DataFrame(adv).merge(c[["id", "eixo", "detector", "rotulo", "segmentacao", "tratamento", "agreg"]], on="id") \
        .to_csv(saida / "adversarial.csv", index=False, float_format="%.3f")

    # tabelas de leitura com teste corrigido e BH, uma família por tabela e cenário (decisão "diferença")
    series = {k: resumo_por_fold(pf, k) for k in comum.CENARIOS}
    dif = pd.concat([comparar(series[k], pares, nome, k)
                     for nome, pares in tabelas_de_leitura(c).items() for k in comum.CENARIOS], ignore_index=True)
    dif.to_csv(saida / "diferencas.csv", index=False, float_format="%.4g")
    print(dif.groupby(["tabela", "cenario"])["difere"].agg(["sum", "size"]).to_string())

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
    # (as versões em gap comparam com o núcleo em gap, τ = 1 s: só um eixo muda)
    chave = ["eixo", "tratamento", "detector", "familias", "segmentacao"]
    r = media[(media["nome"] != "nucleo") & media["variante"].isin(comum.VARIANTES)].copy()
    r["segmentacao"] = np.where(r["segmentacao"].astype(str).str.startswith("gap"), "gap", "oraculo")
    n = nuc[nuc["variante"].isin(comum.VARIANTES)]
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
