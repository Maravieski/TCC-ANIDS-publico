#!/usr/bin/env python3
"""62_leitura.py: F6, tabelas da leitura dos resultados para o autor (PDF em doses)

Lê só as saídas do 50_grade.py, do 60_figuras.py e do 61_shap.py e escreve as
tabelas (LaTeX, para o \\input dos PDFs em docs/leituras/, e CSV) de cada dose.
Nenhuma conta nova de escolha: as tabelas reorganizam o que os scripts anteriores
já calcularam, para leitura. Todo número citado no texto das leituras sai daqui ou
dos CSVs dos scripts anteriores.

Dose 1: a configuração final (decisão "final", §6), o empate no topo, a mesma regra
sem o oráculo (decisão "semoraculo", §6), a sensibilidade com o GL, o bot adversarial e os híbridos (decisão "pesogl", §2) e as referências
fora da disputa (RF e baselines).

Dose 2: o que faz funcionar (famílias, 2×2, versões, detectores, segmentação, A2) e o
bot de navegador (dose2_hb: o grupo das 23 e quem pega mais HB; dose2_hb_grupo23.csv: as
famílias de cada uma das 23 e quais já têm a F1, citado na 5.5, DC66).

Saídas em experimentos/resultados/62_leitura/ (dose1_*.tex e dose1_*.csv; dose1_baseline_melhor.csv
conta as colunas escolhidas pelo seletor do melhor atributo único, citado na 5.2).
fig_familias.png (com dose2_familias_figura.csv) é a figura das famílias da 5.3.1, que no DC64
substituiu a tabela das famílias e o mapa por variante do 60_figuras.py. fig_versoes.png (com
dose2_versoes_figura.csv) é o gráfico de halteres da 5.3.2, que no DC65 substituiu a tabela
bruta / normalizada na monografia; fig_segmentacao.png (com dose2_segmentacao_figura.csv),
o mesmo gráfico para oráculo contra silêncio na 5.3.4, e fig_a2.png (com dose2_a2_figura.csv),
as barras da sessão contra conexão na 5.3.5, também no DC65.
fig_atalhos.png (com dose3_atalhos_figura.csv) substituiu no DC66 a tabela dos atalhos da 5.6:
para cada versão com atalho e cada sensibilidade, quantos pares (a mesma configuração com e sem a
mudança) sobem ou descem, separando os que o teste t corrigido confirma. A tabela dose3_atalhos
segue gerada para consulta.

Rodar: python experimentos/62_leitura.py
"""

import re

import numpy as np
import pandas as pd

import comum

DIR_SAIDA = comum.DIR_RESULTADOS / "62_leitura"
DIR_60 = comum.DIR_RESULTADOS / "60_figuras"
NOMES_DET = {"if": "IF", "lof": "LOF", "ocsvm": "OCSVM", "gauss": "Gaussiano", "rf": "RF",
             "baseline": "um atributo", "baseline_melhor": "melhor atributo único"}
NOMES_V = {"constante": "constante", "poisson": "Poisson", "gamma_lognormal": "GL",
           "HB-constante": "HB-constante", "HB-poisson": "HB-Poisson", "HB-gamma_lognormal": "HB-GL",
           "BH": "BH", "embaralhado": "embaralhado"}
# rótulo das linhas de base no texto (5.2); as outras ficam pelo nome da coluna
NOMES_ATRIBUTO = {"f3_bytes_mediana": "mediana de bytes por página"}


def rotulo(c):
    if c["eixo"] == "A2":
        return f"A2 ({c['segmentacao']}, {c['agreg']})"
    if c["detector"] == "baseline":
        return c["baseline"]
    f = c["familias"]
    if len(f) == 5:
        return "todas"
    if len(f) == 4:
        return "todas menos " + next(x for x in comum.FAMILIAS if x not in f).upper()
    return f[0].upper()


def pct(x):
    return "" if pd.isna(x) else f"{100 * x:.0f}".replace(".", ",")


def dec(x, n=3):
    return "" if pd.isna(x) else f"{x:.{n}f}".replace(".", ",")


def maiuscula(celula):
    """Célula de texto começa com maiúscula na tabela da monografia (autor, DC61); o
    cabeçalho "id" fica como o texto se refere às configurações ("id 11"), e símbolo grego
    (τ = 1 s) também, porque é notação e não palavra. O CSV não muda."""
    c = str(celula)
    return c[0].upper() + c[1:] if re.match(r"[a-zà-ÿ]", c[:1]) and c != "id" else c


def tabela_tex(df, nome, alinhamento, cabecalho=None):
    """Tabular simples (booktabs) com o cabeçalho das colunas do DataFrame, ou com
    `cabecalho` (lista de células LaTeX) quando o rótulo da monografia é mais longo."""
    linhas = [r"\begin{tabular}{" + alinhamento + "}", r"\toprule",
              " & ".join(maiuscula(c) for c in (cabecalho or df.columns)) + r" \\", r"\midrule"]
    # % solto nas células comentava o resto da linha no LaTeX (a linha id 178 sumia da
    # Tabela 9 da monografia, DC67): escapa o que ainda não está escapado
    linhas += [" & ".join(re.sub(r"(?<!\\)%", r"\%", maiuscula(v).replace("_", r"\_")) for v in r) + r" \\"
               for r in df.itertuples(index=False)]
    linhas += [r"\bottomrule", r"\end{tabular}"]
    (DIR_SAIDA / f"{nome}.tex").write_text("\n".join(linhas) + "\n")
    df.to_csv(DIR_SAIDA / f"{nome}.csv", index=False)


ROTULOS_FAM = {"F1": "F1 página", "F2": "F2 pacote", "F3": "F3 estrutura", "F4": "F4 volume",
               "F5": "F5 CICFlowMeter"}
COLUNAS_FIG = [("realista", "Coleta (realista)"), ("HB-constante", "HB-constante"),
               ("HB-poisson", "HB-Poisson"), ("HB-gamma_lognormal", "HB-GL"), ("BH", "BH"),
               ("embaralhado", "Embaralhado")]


def figura_familias(conjuntos, dets, id_de, real, det, separa):
    """Figura única da 5.3.1 (revisão do autor, DC64): troca a tabela das famílias e o mapa
    por variante do 60_figuras.py. Por detector, cada combinação de famílias (oráculo, bruta)
    com a detecção nos bots da coleta resumida no cenário realista (o número da
    dose2_familias, com o * do teste contra "todas") e nos híbridos. O GL sozinho fica fora
    (autor, DC64): pesa zero no realista e é tratado na 5.4."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    linhas = conjuntos[:5] + [None] + conjuntos[5:]          # espaço entre sozinhas e "todas"
    lin = []
    for d in dets:
        ref = id_de("todas", d)
        for fam in conjuntos:
            i = id_de(fam, d)
            vals = {"realista": real[i], **{v: det.at[i, v] for v, _ in COLUNAS_FIG[1:]}}
            lin.append({"detector": NOMES_DET[d], "familias": fam, "id": i,
                        "separa_de_todas": fam != "todas" and bool(separa.get((ref, i)) or separa.get((i, ref))),
                        **{k: round(100 * v, 1) for k, v in vals.items()}})
    df = pd.DataFrame(lin)
    df.to_csv(DIR_SAIDA / "dose2_familias_figura.csv", index=False)

    plt.rcParams.update({"font.size": 8, "axes.spines.top": False, "axes.spines.right": False,
                         "axes.spines.left": False, "axes.spines.bottom": False})
    cmap = matplotlib.colormaps["Blues"].copy()
    cmap.set_bad("white")
    fig, axs = plt.subplots(2, 3, figsize=(6.6, 7.6), sharey=True)
    # só a cor, sem o número em cada célula e sem o * do teste (autor, DC64); o teste fica no
    # texto e na coluna separa_de_todas do CSV
    legenda = None
    for k, ax in enumerate(axs.flat):
        if k >= len(dets):
            ax.axis("off")
            legenda = ax
            continue
        g = df[df["detector"] == NOMES_DET[dets[k]]].set_index("familias")
        m = np.array([[np.nan] * len(COLUNAS_FIG) if f is None else
                      [g.at[f, c] / 100 for c, _ in COLUNAS_FIG] for f in linhas])
        im = ax.imshow(np.ma.masked_invalid(m), cmap=cmap, vmin=0, vmax=1, aspect="auto")
        ax.axvline(0.5, color="white", lw=3)                    # coleta | híbridos
        ax.set_title(NOMES_DET[dets[k]], fontsize=9, pad=50)
        ax.set_xticks(range(len(COLUNAS_FIG)), [r for _, r in COLUNAS_FIG], fontsize=6.5, rotation=45,
                      ha="left", rotation_mode="anchor")
        ax.xaxis.tick_top()
        ax.tick_params(length=0)
        ax.set_yticks(range(len(linhas)), ["" if f is None else ROTULOS_FAM.get(f, f) for f in linhas])
    cax = legenda.inset_axes([0.06, 0.62, 0.85, 0.06])
    cb = fig.colorbar(im, cax=cax, orientation="horizontal", ticks=[0, .25, .5, .75, 1])
    cb.ax.set_xticklabels(["0%", "25%", "50%", "75%", "100%"], fontsize=7)
    cb.outline.set_visible(False)
    cb.ax.set_title("Detecção a 5% de alarme falso", fontsize=7.5, pad=4)
    legenda.text(0.06, 0.45, "Coleta: bots da coleta no\ncenário realista.",
                 transform=legenda.transAxes, va="top", fontsize=7.5, color="#202124")
    fig.tight_layout(h_pad=0.2, w_pad=0.6)
    fig.savefig(DIR_SAIDA / "fig_familias.png", bbox_inches="tight", facecolor="white", dpi=300)
    plt.close(fig)


def figura_halteres(pares, dets, real, rotulos, nome, csv):
    """Gráfico de halteres (revisão do autor, DC65): troca as tabelas "a / b" da 5.3, porque o
    que importa é a mudança entre duas condições. Por detector e combinação de famílias (A1),
    a detecção nos bots da coleta no cenário realista nas duas condições; um ponto só quando
    coincidem. pares[(fam, d)] = (id da condição A, id da condição B), na ordem das linhas;
    rotulos = (nome de A, nome de B). Usado na fig_versoes (bruta contra normalizada, 5.3.2)
    e na fig_segmentacao (oráculo contra silêncio, 5.3.4)."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    fams = list(dict.fromkeys(f for f, _ in pares))
    ka, kb = rotulos
    df = pd.DataFrame([{"detector": NOMES_DET[d], "familias": f, f"id_{ka}": a, f"id_{kb}": b,
                        ka: round(100 * real[a], 1), kb: round(100 * real[b], 1)}
                       for (f, d), (a, b) in pares.items()])
    df.to_csv(DIR_SAIDA / csv, index=False)

    # espaço entre as famílias sozinhas e as combinações com "todas", como na fig_familias
    linhas = fams[:5] + ([None] + fams[5:] if len(fams) > 6 else fams[5:])
    linhas = linhas[::-1]                                        # F1 no alto
    plt.rcParams.update({"font.size": 8})
    fig, axs = plt.subplots(1, len(dets), figsize=(6.6, 0.9 + 0.25 * len(linhas)), sharey=True)
    azul, laranja = "#08306b", "#e6550d"
    for ax, d in zip(axs, dets):
        g = df[df["detector"] == NOMES_DET[d]].set_index("familias")
        for y, f in enumerate(linhas):
            if f is None:
                continue
            a, b = g.at[f, ka], g.at[f, kb]
            ax.plot([a, b], [y, y], color="#bdbdbd", lw=2, zorder=1)
            ax.scatter(a, y, s=22, color=azul, zorder=3, label=ka)
            ax.scatter(b, y, s=22, facecolor="white", edgecolor=laranja, lw=1.3, zorder=2, label=kb)
        ax.set_title(NOMES_DET[d], fontsize=9)
        ax.set_facecolor("#f3f4f6")                              # fundo cinza: onde cada painel começa e acaba (DC65)
        ax.set_xlim(-8, 108)
        ax.set_xticks([0, 50, 100], ["0", "50", "100"], fontsize=7)
        ax.grid(axis="x", color="white", lw=1)
        ax.set_axisbelow(True)
        for s in ax.spines.values():
            s.set_visible(False)
        ax.tick_params(length=0)
    axs[0].set_yticks(range(len(linhas)), ["" if f is None else ROTULOS_FAM.get(f, f) for f in linhas])
    fig.supxlabel("Detecção nos bots da coleta, cenário realista (%)", fontsize=7.5, y=0.02)
    h, l = axs[0].get_legend_handles_labels()
    fig.legend(h[:2], l[:2], loc="upper center", ncol=2, frameon=False, bbox_to_anchor=(0.55, 1.08))
    fig.tight_layout(rect=(0, 0.03, 1, 1), w_pad=1.2)
    fig.savefig(DIR_SAIDA / nome, bbox_inches="tight", facecolor="white", dpi=300)
    plt.close(fig)


def figura_a2(barras, dets, real):
    """Figura da 5.3.5 (revisão do autor, DC65): troca a tabela do A2. Barras horizontais por
    detector, em dois grupos: a sessão inteira (A1, oráculo, bruta) com todas as famílias e só
    com a F5, e as três unidades do A2 (conexão, página pelo oráculo e pelo silêncio), com a
    nota da sessão pela média na barra e pelo máximo num traço na mesma linha (autor, DC65).
    A1 só com a F5 entra porque usa as mesmas colunas de fluxo do A2: separa o efeito das
    colunas do efeito da unidade de decisão (segundo parágrafo da 5.3.5).
    barras = [(rótulo, cor, {detector: id da barra}, {detector: id do traço} ou None);
    título de grupo com cor e ids None]."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.lines import Line2D
    from matplotlib.patches import Patch

    lin = []
    for r, _, ids, ids_max in barras:
        for marca, x in (("barra", ids), ("traço (máximo)", ids_max)):
            if x:
                lin += [{"detector": NOMES_DET[d], "forma": r, "marca": marca, "id": x[d],
                         "deteccao": round(100 * real[x[d]], 1)} for d in dets]
    pd.DataFrame(lin).to_csv(DIR_SAIDA / "dose2_a2_figura.csv", index=False)

    ys = list(range(len(barras)))[::-1]
    plt.rcParams.update({"font.size": 8})
    fig, axs = plt.subplots(1, len(dets), figsize=(6.6, 2.6), sharey=True)
    laranja = None
    for ax, d in zip(axs, dets):
        ax.set_facecolor("#f3f4f6")
        for y, (r, cor, ids, ids_max) in zip(ys, barras):
            if ids:
                ax.barh(y, 100 * real[ids[d]], height=0.7, color=cor, zorder=2)
            if ids_max:
                laranja = cor
                v = 100 * real[ids_max[d]]
                ax.plot([v, v], [y - 0.42, y + 0.42], color="black", lw=1.6, zorder=3, solid_capstyle="butt")
        ax.set_title(NOMES_DET[d], fontsize=9)
        ax.set_xlim(-2, 102)
        ax.set_xticks([0, 50, 100], ["0", "50", "100"], fontsize=7)
        ax.grid(axis="x", color="white", lw=1)
        ax.set_axisbelow(True)
        for sp in ax.spines.values():
            sp.set_visible(False)
        ax.tick_params(length=0)
    axs[0].set_yticks(ys, [b[0] for b in barras])
    for t, b in zip(axs[0].get_yticklabels(), barras):
        if not b[2]:
            t.set_fontweight("bold")
    # legenda com as quatro marcas (autor, DC65: sem as azuis não dava para saber o que era cada barra)
    # (o matplotlib preenche por coluna: a sessão inteira na 1ª, conexão ou página na 2ª)
    fig.legend([Patch(color=barras[1][1]), Patch(color=barras[2][1]),
                Patch(color=laranja), Line2D([], [], color="black", ls="none", marker="|", markersize=11, mew=1.6)],
               ["sessão inteira, todas as famílias", "sessão inteira, só colunas de fluxo (F5)",
                "por conexão ou página, nota da sessão pela média", "por conexão ou página, nota da sessão pelo máximo"],
               loc="upper center", ncol=2, frameon=False, bbox_to_anchor=(0.55, 1.16), fontsize=7,
               handlelength=1.6, columnspacing=1.8)
    fig.supxlabel("Detecção nos bots da coleta, cenário realista (%)", fontsize=7.5, y=0.02)
    fig.tight_layout(rect=(0, 0.03, 1, 1), w_pad=0.8)
    fig.savefig(DIR_SAIDA / "fig_a2.png", bbox_inches="tight", facecolor="white", dpi=300)
    plt.close(fig)


def main():
    DIR_SAIDA.mkdir(parents=True, exist_ok=True)
    c = pd.DataFrame(comum.configuracoes()).set_index("id", drop=False)
    c["rotulo"] = [rotulo(x) for _, x in c.iterrows()]
    met = pd.read_csv(comum.DIR_RESULTADOS / "50_grade" / "metricas.csv.gz", low_memory=False)
    media = met.groupby(["id", "variante"])[["deteccao", "auc"]].mean()
    det = media["deteccao"].unstack()
    auc = media["auc"].unstack()
    pr = comum.PESOS_CENARIOS["realista"]
    real = sum(det[v] * w for v, w in pr.items())
    final = pd.read_csv(DIR_60 / "final.csv")
    sens = pd.read_csv(DIR_60 / "final_sensibilidade_gl.csv")

    # 1. candidatas da final por detector
    lin = []
    for d in comum.DETECTORES:
        f = final[final["detector"] == d]
        lin.append(dict(Detector=NOMES_DET[d], Candidatas=len(f), **{"100\\% no realista": int((f["realista"] == 1).sum()),
                        "Sem diferença da 1ª no teste t": int(f["empatada"].sum()),
                        "Detecção e AUC 1,0": int(((f["realista"] == 1) & (f["auc_realista"] == 1)).sum())}))
    t = pd.DataFrame(lin)
    t.loc[len(t)] = ["Total"] + [int(t[k].sum()) for k in t.columns[1:]]
    tabela_tex(t, "dose1_candidatas", "lrrrr",
               cabecalho=["Detector", "Candidatas", r"\shortstack{100\%\\no realista}",
                          r"\shortstack{Sem diferença da 1ª\\no teste t}", r"\shortstack{Detecção\\e AUC 1,0}"])

    # 1b. as configurações do IF sem diferença da 1ª no teste t (texto da 5.1 e da 6.4):
    # detecção média no realista e quanto ela varia entre as 100 rodadas (seed × partição)
    pf = pd.read_csv(comum.DIR_RESULTADOS / "50_grade" / "por_fold.csv.gz")
    x = pf[pf["variante"].isin(pr)].pivot_table(index=["id", "seed", "fold"], columns="variante", values="deteccao")
    total = sum(pr.values())
    rodada = sum(x[v] * w / total for v, w in pr.items() if w)
    lin = []
    for _, f in final[(final["detector"] == "if") & final["empatada"]].iterrows():
        r = rodada.loc[int(f["id"])]
        lin.append({"id": int(f["id"]), "Famílias": c.at[int(f["id"]), "rotulo"], "Realista": pct(f["realista"]),
                    "Rodadas": len(r), "Rodadas com 100%": int((r >= 1 - 1e-9).sum()),
                    "Rodadas com 20% ou menos": int((r <= 0.2 + 1e-9).sum())})
    pd.DataFrame(lin).to_csv(DIR_SAIDA / "dose1_if_sem_diferenca.csv", index=False)

    # 2. o empate exato no topo: detecção 1,0 e AUC 1,0 no realista
    # (sim = a configuração com esse detector tem detecção 1,0 e AUC 1,0; ids no CSV)
    topo = final[(final["realista"] == 1) & (final["auc_realista"] == 1)].copy()
    topo["conjunto"] = topo["id"].map(c["rotulo"])
    lin, lin_ids = [], []
    for (conj, trat), g in topo.groupby(["conjunto", "tratamento"], sort=False):
        ids = dict(zip(g["detector"], g["id"]))
        base = {"Famílias": conj, "Versão": trat, "Colunas": int(g["n_colunas"].iloc[0])}
        lin.append({**base, **{NOMES_DET[d]: ("sim" if d in ids else "não") for d in ("lof", "ocsvm", "gauss")}})
        lin_ids.append({**base, **{NOMES_DET[d]: ids.get(d, "") for d in ("lof", "ocsvm", "gauss")}})
    ordem = pd.DataFrame(lin_ids).sort_values(["Colunas", "Versão"]).index
    tabela_tex(pd.DataFrame(lin).loc[ordem].reset_index(drop=True), "dose1_empate_topo", "llrccc")
    pd.DataFrame(lin_ids).loc[ordem].to_csv(DIR_SAIDA / "dose1_empate_topo_ids.csv", index=False)

    # 3. as duas finais, com o realista de antes (GL a 0,1)
    lin = []
    for papel, col in (("grupo das 23 (1ª da lista)", "final_auc"), ("final mais simples", "final_simples")):
        i = int(final.loc[final[col], "id"].iloc[0])
        j = int(sens.loc[sens[col], "id"].iloc[0])
        lin.append({"Final": papel, "id": i, "Detector": NOMES_DET[c.at[i, "detector"]],
                    "Famílias": c.at[i, "rotulo"], "Colunas": int(final.loc[final["id"] == i, "n_colunas"].iloc[0]),
                    **{NOMES_V[v]: pct(det.at[i, v]) for v in comum.VARIANTES},
                    "Realista": pct(real[i]), "AUC realista": dec(final.loc[final["id"] == i, "auc_realista"].iloc[0]),
                    "Muda com GL?": "não" if j == i else f"sim (id {j})"})
    tabela_tex(pd.DataFrame(lin), "dose1_finais", "lrllrrrrrrr")

    # 3b. a mesma regra sem o oráculo (leitura pós-resultado, decisão "semoraculo", §6):
    # as finais e as configurações empatadas com a mesma AUC da final de maior AUC
    so = pd.read_csv(DIR_60 / "final_sem_oraculo.csv")
    lin = []
    for papel, col in (("maior AUC, sem oráculo", "final_auc"), ("mais simples, sem oráculo", "final_simples")):
        i = int(so.loc[so[col], "id"].iloc[0])
        x = so.loc[so["id"] == i].iloc[0]
        mesma_auc = so[so["empatada"] & (so["auc_realista"] == x["auc_realista"])]["id"].tolist()
        lin.append({"Final": papel, "id": i, "Detector": NOMES_DET[c.at[i, "detector"]],
                    "Famílias": c.at[i, "rotulo"], "Versão": c.at[i, "tratamento"], "Colunas": int(x["n_colunas"]),
                    **{NOMES_V[v]: pct(det.at[i, v]) for v in comum.VARIANTES},
                    "Realista": pct(real[i]), "AUC realista": dec(x["auc_realista"]),
                    "Mesma AUC (ids)": " ".join(str(k) for k in mesma_auc)})
    pd.DataFrame(lin).to_csv(DIR_SAIDA / "dose1_finais_sem_oraculo.csv", index=False)
    print(f"sem oráculo: {int(so['empatada'].sum())} empatadas de {len(so)}, "
          f"{int((so['empatada'] & (so['realista'] == 1)).sum())} com 100% no realista")

    # 4. bot adversarial e híbridos: finais, a melhor de cada detector e as referências
    adv = pd.read_csv(DIR_60 / "adversarial.csv")
    papeis = {"final_auc": "grupo das 23 (1ª da lista)", "final_simples": "final mais simples",
              "melhor_if": "melhor IF", "melhor_rf": "melhor RF"}
    lin = []
    vs = ["gamma_lognormal", "HB-constante", "HB-poisson", "HB-gamma_lognormal", "BH", "embaralhado"]
    for _, x in adv[adv["papel"].isin(papeis)].iterrows():
        i = int(x["id"])
        lin.append({"Quem": papeis[x["papel"]], "id": i, "Detector": NOMES_DET[c.at[i, "detector"]],
                    "Famílias": c.at[i, "rotulo"], **{NOMES_V[v]: pct(det.at[i, v]) for v in vs}})
    # a feature única que pega todos os bots reais (lista curta do baseline, oráculo, bruta)
    b = c[(c["nome"] == "nucleo") & (c["detector"] == "baseline") & (c["segmentacao"] == "oraculo")
          & (c["tratamento"] == "bruta")]
    for i in b["id"]:
        if real[i] == 1:
            lin.append({"Quem": "um atributo", "id": int(i), "Detector": "distância",
                        "Famílias": NOMES_ATRIBUTO.get(c.at[i, "rotulo"], c.at[i, "rotulo"]),
                        **{NOMES_V[v]: pct(det.at[i, v]) for v in vs}})
    tabela_tex(pd.DataFrame(lin), "dose1_adversarial", "lrllrrrrrr")

    # 5. fora da disputa: quantas configurações do núcleo pegam 100% no realista, por tipo.
    # Rótulos por extenso e sem a coluna do melhor valor, que dava 100 em todas as linhas
    # (revisão do autor, DC64)
    nuc = c[c["nome"] == "nucleo"]
    tipos = {"rf": "Random Forest (treino com bots)",
             "baseline": "Atributo único, colunas fixadas antes",
             "baseline_melhor": "Atributo único, coluna escolhida pelo dado"}
    lin = []
    for d, nome in tipos.items():
        ids = nuc.index[nuc["detector"] == d]
        lin.append({"Tipo": nome, "Configurações": len(ids), "Detectam 100\\%": int((real[ids] == 1).sum())})
    tabela_tex(pd.DataFrame(lin), "dose1_fora", "lrr")

    # 5b. que coluna o seletor do melhor atributo único escolhe (texto da 5.2): uma escolha
    # por (configuração, seed), lida da coluna `feature` das métricas da grade
    ids = nuc.loc[nuc["detector"] == "baseline_melhor", "id"]
    esc = met.loc[met["id"].isin(ids), ["id", "seed", "feature"]].drop_duplicates()
    assert esc.groupby(["id", "seed"]).size().max() == 1   # a mesma coluna em todas as variantes
    cont = (esc.groupby("feature").agg(escolhas=("seed", "size"), configuracoes=("id", "nunique"))
            .reset_index().sort_values("escolhas", ascending=False))
    cont.insert(1, "familia", cont["feature"].str.split("_").str[0].str.upper())
    cont.to_csv(DIR_SAIDA / "dose1_baseline_melhor.csv", index=False)
    print(f"melhor atributo único: {len(esc)} escolhas em {len(ids)} configurações; famílias "
          f"{sorted(cont['familia'].unique())}")

    # 6. ordem entre cenários
    o = pd.read_csv(DIR_60 / "ordem_cenarios.csv")
    nome_c = {"pior_caso": "pior caso", "igualmente_comuns": "igualmente comuns", "realista": "realista"}
    o = pd.DataFrame({"Cenário A": o["a"].map(nome_c), "Cenário B": o["b"].map(nome_c),
                      "$\\rho$ de Spearman": o["rho"].map(dec), "Mesma melhor": o["mesma_melhor"].map({True: "sim", False: "não"})})
    tabela_tex(o, "dose1_cenarios", "llrl")
    print(f"tabelas da dose 1 em {DIR_SAIDA.relative_to(comum.RAIZ)}/")
    dose2(c, det, real)
    dose2_hb(c, det, auc, real)
    dose2_f5(c, det, auc, real)
    dose3(c, real)


# ---------------------------------------------------------------------------
# Dose 2: o que faz funcionar (famílias, 2×2, versões, detectores, segmentação, A2)
# ---------------------------------------------------------------------------

def dose2(c, det, real):
    """Tudo no realista, só variantes reais, núcleo. Asterisco: o teste corrigido com BH
    (60_figuras/diferencas.csv, cenário realista) separa a célula da referência da tabela."""
    dif = pd.read_csv(DIR_60 / "diferencas.csv")
    dif = dif[dif["cenario"] == "realista"]
    separa = {(int(a), int(b)): bool(x) for a, b, x in zip(dif["a"], dif["b"], dif["difere"])}
    nuc = c[c["nome"] == "nucleo"]
    dets = comum.DETECTORES + (comum.SUPERVISIONADO,)
    hb = det[["HB-constante", "HB-poisson", "HB-gamma_lognormal"]].mean(axis=1)

    def ids_a1(seg, trat, fam=None, d=None):
        m = (nuc["eixo"] == "A1") & (nuc["segmentacao"] == seg) & (nuc["tratamento"] == trat) & nuc["detector"].isin(dets)
        x = nuc[m]
        if fam is not None:
            x = x[x["rotulo"] == fam]
        if d is not None:
            x = x[x["detector"] == d]
        return x

    def marca(a, b, v):
        s = pct(v)
        return s + ("*" if separa.get((a, b)) or separa.get((b, a)) else "")

    conjuntos = ["F1", "F2", "F3", "F4", "F5", "todas"] + [f"todas menos F{k}" for k in range(1, 6)]

    # 1. famílias × detector (oráculo, bruta); * = separa de "todas" com o mesmo detector
    lin = []
    for fam in conjuntos:
        linha = {"Famílias": fam}
        for d in dets:
            i = int(ids_a1("oraculo", "bruta", fam, d)["id"].iloc[0])
            ref = int(ids_a1("oraculo", "bruta", "todas", d)["id"].iloc[0])
            linha[NOMES_DET[d]] = pct(real[i]) if fam == "todas" else marca(ref, i, real[i])
        lin.append(linha)
    tabela_tex(pd.DataFrame(lin), "dose2_familias", "lrrrrr")
    figura_familias(conjuntos, dets, lambda fam, d: int(ids_a1("oraculo", "bruta", fam, d)["id"].iloc[0]),
                    real, det, separa)

    # 2. quem pega o quê: para cada família sozinha e "todas", o one-class de maior
    # detecção no realista (oráculo, bruta), e o que ele faz nos híbridos
    lin = []
    for fam in ["F1", "F2", "F3", "F4", "F5", "todas"]:
        x = ids_a1("oraculo", "bruta", fam)
        x = x[x["detector"].isin(comum.DETECTORES)]
        i = int(real[x["id"]].idxmax())
        lin.append({"Famílias": fam, "Melhor de uma classe": NOMES_DET[c.at[i, "detector"]],
                    "Bots da coleta (realista)": pct(real[i]), "HB (média)": pct(hb[i]),
                    "BH": pct(det.at[i, "BH"]), "Embaralhado": pct(det.at[i, "embaralhado"])})
    tabela_tex(pd.DataFrame(lin), "dose2_quem_pega", "llrrrr")

    # 3. bruta contra normalizada (oráculo); sem o * do teste, como na figura das famílias
    # (autor, DC64): a contagem de pares com diferença está na dose2_testes
    # Na monografia, a tabela deu lugar à fig_versoes.png (halteres, DC65); a tabela segue
    # para as leituras em docs/leituras/
    lin, pares = [], {}
    for fam in ["F1", "F2", "F3", "F4", "F5", "todas"]:
        linha = {"Famílias": fam}
        for d in dets:
            a = int(ids_a1("oraculo", "bruta", fam, d)["id"].iloc[0])
            b = int(ids_a1("oraculo", "normalizada", fam, d)["id"].iloc[0])
            linha[NOMES_DET[d]] = f"{pct(real[a])} / {pct(real[b])}"
            pares[(fam, d)] = (a, b)
        lin.append(linha)
    tabela_tex(pd.DataFrame(lin), "dose2_versoes", "lccccc")
    figura_halteres(pares, dets, real, ("bruta", "normalizada"), "fig_versoes.png", "dose2_versoes_figura.csv")

    # 4. detectores: distribuição no realista nas 50 configurações de cada um
    lin = []
    for d in dets:
        ids = nuc.index[nuc["detector"] == d]
        i = int(real[ids].idxmax())
        lin.append({"Detector": NOMES_DET[d], "Configurações": len(ids), "Mediana": pct(real[ids].median()),
                    "Melhor": pct(real[ids].max()), "Com 100\\%": int((real[ids] == 1).sum()),
                    "HB na melhor": pct(hb[i])})
    tabela_tex(pd.DataFrame(lin), "dose2_detectores", "lrrrrr",
               cabecalho=["Detector", r"\shortstack{Configurações\\no núcleo}",
                          r"\shortstack{Detecção na\\configuração\\típica (\%)}",
                          r"\shortstack{Detecção\\na melhor\\(\%)}",
                          r"\shortstack{Configurações\\que detectam\\todos os bots}",
                          r"\shortstack{HB detectados\\pela melhor\\(\%)}"])
    contagem = dif.groupby("tabela")["difere"].agg(["sum", "size"]).reset_index()
    nome_t = {"familias": "famílias contra todas", "bruta_normalizada": "bruta contra normalizada",
              "detectores": "detectores entre si", "segmentacao": "oráculo contra silêncio",
              "a1_a2": "sessão (A1) contra conexão/página (A2)", "atalhos": "atalhos contra o núcleo"}
    contagem = pd.DataFrame({"Comparação": contagem["tabela"].map(nome_t),
                             "Pares": contagem["size"], "Confirmados pelo teste t": contagem["sum"]})
    tabela_tex(contagem, "dose2_testes", "lrr")

    # 5. oráculo contra silêncio (τ = 1 s), bruta, nas 11 combinações; * = o teste separa
    lin, pares = [], {}
    for fam in conjuntos:
        linha = {"Famílias": fam}
        for d in dets:
            a = int(ids_a1("oraculo", "bruta", fam, d)["id"].iloc[0])
            b = int(ids_a1("gap", "bruta", fam, d)["id"].iloc[0])
            linha[NOMES_DET[d]] = f"{pct(real[a])} / {marca(a, b, real[b])}"
            pares[(fam, d)] = (a, b)
        lin.append(linha)
    tabela_tex(pd.DataFrame(lin), "dose2_segmentacao", "lccccc")
    # na monografia, a tabela deu lugar à fig_segmentacao.png (halteres, DC65)
    figura_halteres(pares, dets, real, ("oráculo", "silêncio de 1 s"), "fig_segmentacao.png",
                    "dose2_segmentacao_figura.csv")

    # 6. A2 (nota por conexão ou página, agregada na sessão) contra A1 com todas as famílias
    nome_a2 = {("flow", "media"): "conexão, média", ("flow", "maximo"): "conexão, máximo",
               ("oraculo", "media"): "página (oráculo), média", ("oraculo", "maximo"): "página (oráculo), máximo",
               ("gap", "media"): "página (silêncio), média", ("gap", "maximo"): "página (silêncio), máximo"}
    a2 = nuc[(nuc["eixo"] == "A2") & nuc["detector"].isin(dets)]
    lin = [{"Unidade": "sessão (A1, todas, bruta)",
            **{NOMES_DET[d]: pct(real[int(ids_a1("oraculo", "bruta", "todas", d)["id"].iloc[0])]) for d in dets}}]
    for (seg, ag), nome in nome_a2.items():
        x = a2[(a2["segmentacao"] == seg) & (a2["agreg"] == ag)]
        lin.append({"Unidade": nome, **{NOMES_DET[d]: pct(real[int(x.loc[x["detector"] == d, "id"].iloc[0])]) for d in dets}})
    tabela_tex(pd.DataFrame(lin), "dose2_a2", "lrrrrr")
    # na monografia, a tabela deu lugar à fig_a2.png (barras, DC65)
    a1 = lambda fam: {d: int(ids_a1("oraculo", "bruta", fam, d)["id"].iloc[0]) for d in dets}
    ids_a2 = lambda seg, ag: {d: int(a2.loc[(a2["segmentacao"] == seg) & (a2["agreg"] == ag)
                                            & (a2["detector"] == d), "id"].iloc[0]) for d in dets}
    barras = [("Sessão inteira (A1)", None, None, None),
              ("todas as famílias", "#08306b", a1("todas"), None),
              ("só colunas de fluxo (F5)", "#9ecae1", a1("F5"), None),
              ("Por conexão ou página (A2)", None, None, None)]
    for seg, nome in (("flow", "conexão"), ("oraculo", "página (oráculo)"), ("gap", "página (silêncio)")):
        barras.append((nome, "#e6550d", ids_a2(seg, "media"), ids_a2(seg, "maximo")))
    figura_a2(barras, dets, real)
    print(f"tabelas da dose 2 em {DIR_SAIDA.relative_to(comum.RAIZ)}/")


def dose2_f5(c, det, auc, real):
    """F5 sozinha (A1, oráculo, núcleo): AUC nas três variantes da coleta e detecção no
    realista, por detector e versão. Mostra que a AUC perto de 0,9 dos detectores por
    distância convive com detecção perto de zero a 5% de alarme falso (monografia, 5.7).
    Acrescentado em 30/nov/2026; só lê a grade."""
    nuc = c[(c["nome"] == "nucleo") & (c["eixo"] == "A1") & (c["segmentacao"] == "oraculo") & (c["rotulo"] == "F5")]
    lin = []
    for d in comum.DETECTORES + (comum.SUPERVISIONADO,):
        for trat in ("bruta", "normalizada"):
            i = int(nuc[(nuc["detector"] == d) & (nuc["tratamento"] == trat)]["id"].iloc[0])
            a = auc.loc[i, list(comum.VARIANTES)]
            lin.append({"id": i, "detector": NOMES_DET[d], "versao": trat,
                        "auc_min": round(float(a.min()), 3), "auc_max": round(float(a.max()), 3),
                        "deteccao_realista": round(float(real[i]), 3)})
    pd.DataFrame(lin).to_csv(DIR_SAIDA / "dose2_f5.csv", index=False)


def dose2_hb(c, det, auc, real):
    """O bot de navegador (HB, controle A): o grupo das 23 (detecção e AUC 1,0 no
    realista, §6) e quem pega mais HB na grade. Números citados no chat do DC52 e
    versionados aqui no DC53. Faixas do grupo por variante (mínimo a máximo nas 23);
    "melhor" = maior média de detecção nos três HB."""
    hb = ["HB-constante", "HB-poisson", "HB-gamma_lognormal"]
    final = pd.read_csv(DIR_60 / "final.csv")
    g = final.loc[(final["realista"] == 1) & (final["auc_realista"] == 1), "id"].tolist()
    nuc = c[c["nome"] == "nucleo"]
    oc = nuc.index[nuc["detector"].isin(comum.DETECTORES)]
    media = det[hb].mean(axis=1)
    faixa = lambda s, f: f"{f(s.min())} a {f(s.max())}"
    lin = [{"Quem": f"grupo das {len(g)}", "id": "", "Detector": "LOF, OCSVM, Gaussiano", "Famílias": "F3",
            **{NOMES_V[v]: faixa(det.loc[g, v], pct) for v in hb},
            "AUC nos HB": faixa(auc.loc[g, hb].stack(), lambda x: dec(x, 2)),
            "Bots da coleta (realista)": pct(real[g].min())}]
    semf1 = [i for i in oc if "f1" not in c.at[i, "familias"]]
    rf = nuc.index[nuc["detector"] == comum.SUPERVISIONADO]
    # F1 e F3 no mesmo detector (DC53, protocolo §9: por que as camadas usam dois detectores)
    f1f3 = [i for i in oc if {"f1", "f3"} <= set(c.at[i, "familias"])]
    f1f3_100 = [i for i in f1f3 if real[i] == 1]
    print(f"F1 e F3 juntas: {len(f1f3)} configurações one-class do núcleo, {len(f1f3_100)} com 100% nos reais")
    for quem, ids in (("melhor de uma classe", oc), ("melhor de uma classe sem F1", semf1),
                      ("F1 e F3 juntas, melhor contra o HB", f1f3),
                      ("F1 e F3 juntas, com 100% nos bots da coleta", f1f3_100), ("RF que mais detecta HB", rf)):
        i = int(media[ids].idxmax())
        lin.append({"Quem": quem, "id": i, "Detector": NOMES_DET[c.at[i, "detector"]], "Famílias": c.at[i, "rotulo"],
                    **{NOMES_V[v]: pct(det.at[i, v]) for v in hb},
                    "AUC nos HB": faixa(auc.loc[i, hb], lambda x: dec(x, 2)),
                    "Bots da coleta (realista)": pct(real[i])})
    # colunas de texto em parágrafo e cabeçalho em linhas, para a tabela caber sem encolher (DC67)
    tabela_tex(pd.DataFrame(lin), "dose2_hb",
               r">{\raggedright\arraybackslash}p{2.6cm}r>{\raggedright\arraybackslash}p{1.9cm}"
               r">{\raggedright\arraybackslash}p{1.6cm}rrrrr",
               cabecalho=["Quem", "id", "Detector", "Famílias", r"\shortstack{HB-\\constante}",
                          r"\shortstack{HB-\\Poisson}", "HB-GL", r"\shortstack{AUC\\nos HB}",
                          r"\shortstack{Bots da\\coleta\\(realista)}"])
    # quais das 23 já têm a F1: no par da análise em camadas (63_camadas.py) o ritmo ganha um
    # detector próprio, e a 5.5 diz quantas das 23 já tinham o ritmo diluído na estrutura (DC66)
    g23 = pd.DataFrame({"id": g, "detector": [NOMES_DET[c.at[i, "detector"]] for i in g],
                        "familias": [c.at[i, "rotulo"] for i in g],
                        "com_f1": ["f1" in c.at[i, "familias"] for i in g]})
    g23.to_csv(DIR_SAIDA / "dose2_hb_grupo23.csv", index=False)
    print(f"grupo das 23: {int(g23['com_f1'].sum())} com a F1")
    print(f"tabela do HB em {DIR_SAIDA.relative_to(comum.RAIZ)}/dose2_hb.*")


# ---------------------------------------------------------------------------
# Dose 3: os atalhos (§7). Cada versão de robustez contra a mesma configuração no
# núcleo, um eixo por vez, no realista, com o teste corrigido do 60_figuras (tabela
# "atalhos" da diferencas.csv). Os atalhos 6 e 7 não têm versão aqui: o 6 é bruta
# contra normalizada (dose2_versoes) e o 7 são os híbridos (dose2_quem_pega, dose2_hb).
# ---------------------------------------------------------------------------

NOMES_ATALHO = {"atalho2": "2: tráfego de antes da prova", "atalho3": "3: página de confirmação",
                "atalho5": "5: pacotes vazios na segmentação", "atalho9": "9: pausa do último pacote",
                "fundo": "9: tráfego de fundo", "atalho10": "10: primeiro pacote contado duas vezes",
                "atalho11": "11: colunas de \\textit{bulk}", "x2": "X = 2 s", "x5": "X = 5 s",
                "tau0.5": "τ = 0,5 s", "tau2": "τ = 2 s", "tau3": "τ = 3 s", "tau5": "τ = 5 s", "tau10": "τ = 10 s"}


def dose3(c, real):
    dif = pd.read_csv(DIR_60 / "diferencas.csv")
    d = dif[(dif["tabela"] == "atalhos") & (dif["cenario"] == "realista")].copy()
    d["sobe"] = real.reindex(d["b"]).to_numpy() - real.reindex(d["a"]).to_numpy()  # versão menos núcleo
    lin, det = [], []
    for v, g in d.groupby("versao", sort=False):
        k = g["sobe"].idxmax()
        a, b = int(g.at[k, "a"]), int(g.at[k, "b"])
        sep = g[g["difere"]]
        # colunas fixas (DC53, pedido do autor): a mesma configuração em todas as linhas,
        # IF com todas as famílias, para as linhas serem comparáveis; a base muda só com
        # a segmentação do núcleo (oráculo ou silêncio, τ = 1 s), dita na coluna "Base"
        fixa = {}
        for trat in ("bruta", "normalizada"):
            x = g[(c.loc[g["b"], "detector"].to_numpy() == "if") & (c.loc[g["b"], "rotulo"].to_numpy() == "todas")
                  & (c.loc[g["b"], "tratamento"].to_numpy() == trat)]
            fixa[f"IF, todas, {trat}"] = (f"{pct(real[int(x['a'].iloc[0])])} → {pct(real[int(x['b'].iloc[0])])}"
                                          if len(x) else "")
        base = "silêncio" if str(c.at[a, "segmentacao"]).startswith("gap") else "oráculo"
        lin.append({"Versão": NOMES_ATALHO.get(v, v), "Base": base, "Pares": len(g),
                    "Sobe": int((g["sobe"] > 0.005).sum()), "Desce": int((g["sobe"] < -0.005).sum()),
                    "Confirmados pelo teste t (sobe/desce)": f"{int((sep['sobe'] > 0).sum())}/{int((sep['sobe'] < 0).sum())}",
                    **fixa})
        det += [{"versao": v, "id_nucleo": int(x.a), "id_versao": int(x.b), "detector": c.at[int(x.b), "detector"],
                 "features": c.at[int(x.b), "rotulo"], "tratamento": c.at[int(x.b), "tratamento"],
                 "realista_nucleo": real[int(x.a)], "realista_versao": real[int(x.b)], "sobe": x.sobe,
                 "p": x.p, "difere": x.difere} for x in g.itertuples()]
    tabela_tex(pd.DataFrame(lin), "dose3_atalhos", "llrrrrcc")
    figura_atalhos(d)
    pd.DataFrame(det).to_csv(DIR_SAIDA / "dose3_atalhos_pares.csv", index=False, float_format="%.4f")
    print(f"tabelas da dose 3 em {DIR_SAIDA.relative_to(comum.RAIZ)}/")


ROTULOS_ATALHO = {"atalho5": "pacotes vazios na segmentação (atalho 5)", "atalho2": "tráfego de antes da prova (atalho 2)",
                  "atalho3": "página de confirmação (atalho 3)", "fundo": "tráfego de fundo (atalho 9)",
                  "atalho9": "pausa do último pacote (atalho 9)",
                  "atalho10": "primeiro pacote contado duas vezes (atalho 10)",
                  "atalho11": r"colunas de $\mathit{bulk}$ (atalho 11)", "x2": "X = 2 s", "x5": "X = 5 s",
                  "tau0.5": "τ = 0,5 s", "tau2": "τ = 2 s", "tau3": "τ = 3 s", "tau5": "τ = 5 s", "tau10": "τ = 10 s"}


def figura_atalhos(d):
    """Barras divergentes (DC66, escolhida pelo autor entre três rascunhos): por versão, os pares que
    descem à esquerda e os que sobem à direita, em tom escuro os que o teste t corrigido confirma.
    Mesmo critério da tabela dose3_atalhos (mudança de mais de 0,5 ponto conta como subir ou descer)."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.patches import Patch
    grupos = (("Versões com atalho", ["atalho5", "atalho2", "atalho3", "fundo", "atalho9", "atalho10", "atalho11"]),
              ("Sensibilidades do limiar", ["x2", "x5", "tau0.5", "tau2", "tau3", "tau5", "tau10"]))
    linhas = [x for t, vs in grupos for x in [(t, None)] + [(ROTULOS_ATALHO[v], v) for v in vs]]
    assert set(d["versao"]) == {v for _, v in linhas if v}, set(d["versao"])
    sobe_c, sobe, desce_c, desce = "#e6550d", "#fdae6b", "#08306b", "#9ecae1"
    plt.rcParams.update({"font.size": 8, "axes.edgecolor": "#9aa0a6", "xtick.color": "#4a4f55", "ytick.color": "#4a4f55"})
    fig, ax = plt.subplots(figsize=(6.6, 4.2))
    lin = []
    for y, (_, v) in enumerate(linhas):
        if v is None:
            continue
        g = d[d["versao"] == v]
        up, dn = g["sobe"] > 0.005, g["sobe"] < -0.005
        n = {"sobe_confirmado": int((up & g["difere"]).sum()), "sobe_nao_confirmado": int((up & ~g["difere"]).sum()),
             "desce_confirmado": int((dn & g["difere"]).sum()), "desce_nao_confirmado": int((dn & ~g["difere"]).sum())}
        ax.barh(y, n["sobe_confirmado"], color=sobe_c, height=0.62)
        ax.barh(y, n["sobe_nao_confirmado"], left=n["sobe_confirmado"], color=sobe, height=0.62)
        ax.barh(y, -n["desce_confirmado"], color=desce_c, height=0.62)
        ax.barh(y, -n["desce_nao_confirmado"], left=-n["desce_confirmado"], color=desce, height=0.62)
        ax.text(33, y, str(len(g)), va="center", ha="center", fontsize=7, color="#6b7076")
        lin.append({"versao": v, "rotulo": ROTULOS_ATALHO[v], "pares": len(g), **n})
    ax.text(33, 0, "pares\ncomparados", va="center", ha="center", fontsize=7, color="#6b7076")
    ax.axvline(0, color="#202124", lw=0.8)
    ax.set_yticks(range(len(linhas)), [r for r, _ in linhas])
    for t, (_, v) in zip(ax.get_yticklabels(), linhas):
        if v is None:
            t.set_fontweight("bold")
            t.set_color("#202124")
    ax.tick_params(axis="y", length=0)
    ax.invert_yaxis()
    for s in ax.spines.values():
        s.set_visible(False)
    ax.set_xlim(-30, 36)
    ax.set_xticks([-30, -20, -10, 0, 10, 20, 30], ["30", "20", "10", "0", "10", "20", "30"])
    ax.grid(axis="x", color="#e6e8eb", lw=0.6)
    ax.set_axisbelow(True)
    ax.set_xlabel("Pares em que a detecção nos bots da coleta desce (esquerda) ou sobe (direita)")
    fig.legend([Patch(color=sobe_c), Patch(color=sobe), Patch(color=desce_c), Patch(color=desce)],
               ["sobe, teste t confirma", "sobe, teste t não confirma", "desce, teste t confirma", "desce, teste t não confirma"],
               loc="upper center", ncol=2, frameon=False, fontsize=7, bbox_to_anchor=(0.62, 1.02))
    fig.tight_layout(rect=(0, 0, 1, 0.94))
    fig.savefig(DIR_SAIDA / "fig_atalhos.png", bbox_inches="tight", facecolor="white", dpi=300)
    plt.close(fig)
    pd.DataFrame(lin).to_csv(DIR_SAIDA / "dose3_atalhos_figura.csv", index=False)


if __name__ == "__main__":
    main()
