#!/usr/bin/env python3
"""62_leitura.py: F6, tabelas da leitura dos resultados para o autor (PDF em doses)

Lê só as saídas do 50_grade.py, do 60_figuras.py e do 61_shap.py e escreve as
tabelas (LaTeX, para o \\input dos PDFs em docs/leituras/, e CSV) de cada dose.
Nenhuma conta nova de escolha: as tabelas reorganizam o que os scripts anteriores
já calcularam, para leitura. Todo número citado no texto das leituras sai daqui ou
dos CSVs dos scripts anteriores.

Dose 1: a configuração final (decisão "final", §6), o empate no topo, a sensibilidade
com o GL, o bot adversarial e os híbridos (decisão "pesogl", §2) e as referências
fora da disputa (RF e baselines).

Saídas em experimentos/resultados/62_leitura/ (dose1_*.tex e dose1_*.csv).

Rodar: python experimentos/62_leitura.py
"""

import numpy as np
import pandas as pd

import comum

DIR_SAIDA = comum.DIR_RESULTADOS / "62_leitura"
DIR_60 = comum.DIR_RESULTADOS / "60_figuras"
NOMES_DET = {"if": "IF", "lof": "LOF", "ocsvm": "OCSVM", "gauss": "Gaussiano", "rf": "RF",
             "baseline": "uma feature", "baseline_melhor": "melhor feature única"}
NOMES_V = {"constante": "constante", "poisson": "Poisson", "gamma_lognormal": "GL",
           "HB-constante": "HB-const.", "HB-poisson": "HB-Poisson", "HB-gamma_lognormal": "HB-GL",
           "BH": "BH", "embaralhado": "embaralh."}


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


def tabela_tex(df, nome, alinhamento):
    """Tabular simples (booktabs) com o cabeçalho das colunas do DataFrame."""
    linhas = [r"\begin{tabular}{" + alinhamento + "}", r"\toprule",
              " & ".join(df.columns) + r" \\", r"\midrule"]
    linhas += [" & ".join(str(v).replace("_", r"\_") for v in r) + r" \\" for r in df.itertuples(index=False)]
    linhas += [r"\bottomrule", r"\end{tabular}"]
    (DIR_SAIDA / f"{nome}.tex").write_text("\n".join(linhas) + "\n")
    df.to_csv(DIR_SAIDA / f"{nome}.csv", index=False)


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
                        "Empatadas com a 1ª": int(f["empatada"].sum()),
                        "Detecção e AUC 1,0": int(((f["realista"] == 1) & (f["auc_realista"] == 1)).sum())}))
    t = pd.DataFrame(lin)
    t.loc[len(t)] = ["Total"] + [int(t[k].sum()) for k in t.columns[1:]]
    tabela_tex(t, "dose1_candidatas", "lrrrr")

    # 2. o empate exato no topo: detecção 1,0 e AUC 1,0 no realista
    # (sim = a configuração com esse detector tem detecção 1,0 e AUC 1,0; ids no CSV)
    topo = final[(final["realista"] == 1) & (final["auc_realista"] == 1)].copy()
    topo["conjunto"] = topo["id"].map(c["rotulo"])
    lin, lin_ids = [], []
    for (conj, trat), g in topo.groupby(["conjunto", "tratamento"], sort=False):
        ids = dict(zip(g["detector"], g["id"]))
        base = {"Features": conj, "Versão": trat, "Colunas": int(g["n_colunas"].iloc[0])}
        lin.append({**base, **{NOMES_DET[d]: ("sim" if d in ids else "não") for d in ("lof", "ocsvm", "gauss")}})
        lin_ids.append({**base, **{NOMES_DET[d]: ids.get(d, "") for d in ("lof", "ocsvm", "gauss")}})
    ordem = pd.DataFrame(lin_ids).sort_values(["Colunas", "Versão"]).index
    tabela_tex(pd.DataFrame(lin).loc[ordem].reset_index(drop=True), "dose1_empate_topo", "llrccc")
    pd.DataFrame(lin_ids).loc[ordem].to_csv(DIR_SAIDA / "dose1_empate_topo_ids.csv", index=False)

    # 3. as duas finais, com o realista de antes (GL a 0,1)
    lin = []
    for papel, col in (("AUC (empate)", "final_auc"), ("mais simples", "final_simples")):
        i = int(final.loc[final[col], "id"].iloc[0])
        j = int(sens.loc[sens[col], "id"].iloc[0])
        lin.append({"Final": papel, "id": i, "Detector": NOMES_DET[c.at[i, "detector"]],
                    "Features": c.at[i, "rotulo"], "Colunas": int(final.loc[final["id"] == i, "n_colunas"].iloc[0]),
                    **{NOMES_V[v]: pct(det.at[i, v]) for v in comum.VARIANTES},
                    "Realista": pct(real[i]), "AUC realista": dec(final.loc[final["id"] == i, "auc_realista"].iloc[0]),
                    "Muda com GL?": "não" if j == i else f"sim (id {j})"})
    tabela_tex(pd.DataFrame(lin), "dose1_finais", "lrllrrrrrrr")

    # 4. bot adversarial e híbridos: finais, a melhor de cada detector e as referências
    adv = pd.read_csv(DIR_60 / "adversarial.csv")
    papeis = {"final_auc": "final AUC (1ª de 23)", "final_simples": "final (mais simples)",
              "melhor_if": "melhor IF", "melhor_rf": "melhor RF"}
    lin = []
    vs = ["gamma_lognormal", "HB-constante", "HB-poisson", "HB-gamma_lognormal", "BH", "embaralhado"]
    for _, x in adv[adv["papel"].isin(papeis)].iterrows():
        i = int(x["id"])
        lin.append({"Quem": papeis[x["papel"]], "id": i, "Detector": NOMES_DET[c.at[i, "detector"]],
                    "Features": c.at[i, "rotulo"], **{NOMES_V[v]: pct(det.at[i, v]) for v in vs}})
    # a feature única que pega todos os bots reais (lista curta do baseline, oráculo, bruta)
    b = c[(c["nome"] == "nucleo") & (c["detector"] == "baseline") & (c["segmentacao"] == "oraculo")
          & (c["tratamento"] == "bruta")]
    for i in b["id"]:
        if real[i] == 1:
            lin.append({"Quem": "uma feature", "id": int(i), "Detector": "distância", "Features": c.at[i, "rotulo"],
                        **{NOMES_V[v]: pct(det.at[i, v]) for v in vs}})
    tabela_tex(pd.DataFrame(lin), "dose1_adversarial", "lrllrrrrrr")

    # 5. fora da disputa: quantas configurações do núcleo pegam 100% no realista, por tipo
    nuc = c[c["nome"] == "nucleo"]
    lin = []
    for d in ("rf", "baseline", "baseline_melhor"):
        ids = nuc.index[nuc["detector"] == d]
        lin.append({"Tipo": NOMES_DET[d], "Configurações": len(ids), "100\\% no realista": int((real[ids] == 1).sum()),
                    "Melhor no realista": pct(real[ids].max())})
    tabela_tex(pd.DataFrame(lin), "dose1_fora", "lrrr")

    # 6. ordem entre cenários
    o = pd.read_csv(DIR_60 / "ordem_cenarios.csv")
    nome_c = {"pior_caso": "pior caso", "igualmente_comuns": "igualmente comuns", "realista": "realista"}
    o = pd.DataFrame({"Cenário A": o["a"].map(nome_c), "Cenário B": o["b"].map(nome_c),
                      "$\\rho$ de Spearman": o["rho"].map(dec), "Mesma melhor": o["mesma_melhor"].map({True: "sim", False: "não"})})
    tabela_tex(o, "dose1_cenarios", "llrl")
    print(f"tabelas da dose 1 em {DIR_SAIDA.relative_to(comum.RAIZ)}/")


if __name__ == "__main__":
    main()
