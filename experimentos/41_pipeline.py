#!/usr/bin/env python3
"""41_pipeline.py: F4, teste do pipeline (log, escala e valores ausentes), só com humanos

Implementa o teste pedido pelo autor na decisão "pipeline" da ficha (DC45: "A, mas
validar a escolha por meio de testes"). Nenhum bot nem híbrido é lido: a tabela de
features é filtrada nos humanos antes de qualquer detector, como no 40_groupkfold.py.

Pipelines comparados (a opção A é a do comum.preparar):
  A         log pelo tipo da feature, mediana dos humanos de treino no NaN, padronização
  A_sem_log o mesmo sem o log (isola o efeito do log)
  B         sem log, mediana no NaN, padronização robusta (mediana e IQR)
  C         a A sem as colunas que têm algum NaN nos 60 humanos (nada imputado)

Teste 1, log: em cada coluna em que a A aplica log, |assimetria| dos 60 humanos em
escala linear e em log. Estende a P1 (a pausa é lognormal) às outras colunas.
Teste 2, FPR em humano novo: com o GroupKFold do estudo, o limiar de 5% sai dos
scores fora da amostra dos humanos de treino (GroupKFold interno, por participante)
e o FPR é a fração de humanos de teste acima dele. É o que acontece em operação: o
limiar fixado com humanos conhecidos, aplicado a um aluno novo. O pipeline cujo FPR
fica mais perto dos 5% prometidos transfere melhor para gente nova.
Teste 3, NaN: quantas colunas a C tira por família.

Regras fixadas antes de rodar (DC45):
  - log: fica em uma família se reduzir a |assimetria| em mais da metade das colunas
    de escala positiva dela, nas duas versões (bruta e normalizada);
  - pipeline: a A fica, a não ser que uma alternativa tenha |FPR − 5%| médio menor que
    o da A em pelo menos 3 dos 4 detectores, nas duas versões, com todas as famílias,
    com Wilcoxon p < 0,05 entre as 20 seeds. Se isso acontecer, a decisão volta ao autor.
  - famílias sozinhas: só descritivo.

Versão corte + oráculo, sem as colunas do atalho 11, como no 40.
Saídas em experimentos/resultados/41_pipeline/: assimetria.csv, fpr.csv, nan.csv.

Rodar: python experimentos/41_pipeline.py
"""

from concurrent.futures import ProcessPoolExecutor
from itertools import product

import numpy as np
import pandas as pd
from scipy import stats
from sklearn.model_selection import GroupKFold

import comum

DIR_SAIDA = comum.DIR_RESULTADOS / "41_pipeline"
PIPELINES = ("A", "A_sem_log", "B", "C")
CONFIGS = ("todas",) + comum.FAMILIAS


def _log(X):
    Y = X.astype(float).copy()
    for c in Y.columns:
        f = comum._escala(c)
        if f is not None:
            Y[c] = f(np.maximum(Y[c], 1e-9 if f is np.log else 0.0))
    return Y


def prep_sem_log(X_tr, X_te):
    a, b = X_tr.astype(float), X_te.astype(float)
    med = a.median()
    a, b = a.fillna(med).fillna(0.0), b.fillna(med).fillna(0.0)
    mu, dp = a.mean(), a.std(ddof=0).replace(0.0, 1.0)
    return ((a - mu) / dp).to_numpy(), ((b - mu) / dp).to_numpy()


def prep_robusta(X_tr, X_te):
    a, b = X_tr.astype(float), X_te.astype(float)
    med = a.median()
    a, b = a.fillna(med).fillna(0.0), b.fillna(med).fillna(0.0)
    centro = a.median()
    iqr = (a.quantile(.75) - a.quantile(.25)).replace(0.0, np.nan)
    iqr = iqr.fillna(a.std(ddof=0).replace(0.0, 1.0))
    return ((a - centro) / iqr).to_numpy(), ((b - centro) / iqr).to_numpy()


PREP = {"A": comum.preparar, "A_sem_log": prep_sem_log, "B": prep_robusta, "C": comum.preparar}


def fpr_humano_novo(X, grupos, det, pipe, seed):
    """FPR nos humanos de teste com o limiar tirado fora da amostra nos humanos de treino."""
    pontuar = comum.pontuador(det, seed, PREP[pipe])
    externo = GroupKFold(n_splits=comum.K_FOLDS, shuffle=True, random_state=seed)
    acima = n = 0
    for tr, te in externo.split(X, groups=grupos):
        Xtr, gtr = X.iloc[tr], grupos.iloc[tr]
        oof = np.empty(len(tr))
        interno = GroupKFold(n_splits=comum.K_FOLDS, shuffle=True, random_state=seed + 1000)
        for itr, ite in interno.split(Xtr, groups=gtr):
            oof[ite] = pontuar(Xtr.iloc[itr], None, Xtr.iloc[ite])
        limiar = comum.limiar_fpr(oof)
        s_te = pontuar(Xtr, None, X.iloc[te])
        acima += int((s_te > limiar).sum())
        n += len(te)
    return acima / n


def _tarefa(args):
    trat, cfg, det, pipe, seed, X, grupos = args
    return dict(tratamento=trat, config=cfg, detector=det, pipeline=pipe, seed=seed,
                n_colunas=X.shape[1], fpr=fpr_humano_novo(X, grupos, det, pipe, seed))


def main():
    cat = comum.catalogo()
    hum = cat[cat["tipo"] == "humano"]
    df = pd.read_csv(comum.DIR_RESULTADOS / "23_features" / "features.csv.gz", low_memory=False)
    df = df[df["sessao"].isin(hum.index) & (df["dado"] == "corte") & (df["segmentacao"] == "oraculo")]
    assert set(df["tipo"]) == {"humano"}

    assim, nan, tarefas = [], [], []
    for trat, g in df.groupby("tratamento"):
        g = g.set_index("sessao").loc[hum.index]
        todas = comum.colunas_de(g, comum.FAMILIAS, cortes=False)
        for c in todas:
            f = comum._escala(c)
            x = g[c].astype(float).dropna()
            if f is None or x.nunique() < 3:
                continue
            assim.append(dict(tratamento=trat, familia=c.split("_")[0], coluna=c,
                              linear=abs(stats.skew(x)),
                              log=abs(stats.skew(f(np.maximum(x, 1e-9 if f is np.log else 0.0))))))
        com_nan = [c for c in todas if g[c].isna().any()]
        for fam in comum.FAMILIAS:
            cs = [c for c in todas if c.split("_")[0] == fam]
            nan.append(dict(tratamento=trat, familia=fam, colunas=len(cs),
                            com_nan=sum(c in com_nan for c in cs),
                            nomes=" ".join(c for c in cs if c in com_nan)))
        for cfg in CONFIGS:
            cols = todas if cfg == "todas" else [c for c in todas if c.split("_")[0] == cfg]
            for det, pipe, seed in product(comum.DETECTORES, PIPELINES, comum.SEEDS):
                cs = [c for c in cols if c not in com_nan] if pipe == "C" else cols
                if cs:
                    tarefas.append((trat, cfg, det, pipe, seed, g[cs], hum["grupo"]))

    with ProcessPoolExecutor() as ex:
        fpr = pd.DataFrame(list(ex.map(_tarefa, tarefas, chunksize=8)))
    assim, nan = pd.DataFrame(assim), pd.DataFrame(nan)
    DIR_SAIDA.mkdir(parents=True, exist_ok=True)
    assim.to_csv(DIR_SAIDA / "assimetria.csv", index=False, float_format="%.6f")
    fpr.to_csv(DIR_SAIDA / "fpr.csv", index=False, float_format="%.6f")
    nan.to_csv(DIR_SAIDA / "nan.csv", index=False)

    print("Teste 1, log: colunas em que o log reduz a |assimetria| (mediana linear -> log)")
    for (trat, fam), g in assim.groupby(["tratamento", "familia"]):
        print(f"  {trat:11s} {fam}: {(g['log'] < g['linear']).sum():2d} de {len(g):2d}, "
              f"{g['linear'].median():.2f} -> {g['log'].median():.2f}")
    print("Teste 3, NaN: colunas que a C tira")
    for _, r in nan.iterrows():
        print(f"  {r['tratamento']:11s} {r['familia']}: {r['com_nan']} de {r['colunas']}")
    print("Teste 2, FPR em humano novo (alvo 5%), média entre 20 seeds; p do Wilcoxon contra a A em |FPR − 5%|")
    for (trat, cfg), g in fpr.groupby(["tratamento", "config"], sort=False):
        print(f"  {trat} / {cfg}")
        for det in comum.DETECTORES:
            d = g[g["detector"] == det].pivot(index="seed", columns="pipeline", values="fpr")
            erro = (d - comum.FPR_ALVO).abs()
            partes = []
            for p in PIPELINES:
                if p not in d:
                    continue
                txt = f"{p} {d[p].mean():.3f}"
                if p != "A" and (erro[p] != erro["A"]).any():
                    txt += f" (p {stats.wilcoxon(erro[p], erro['A'], zero_method='zsplit').pvalue:.2g})"
                partes.append(txt)
            print(f"    {det:6s} " + ", ".join(partes))

    print("Regra do pipeline (todas as famílias): alternativas melhores que a A em quantos detectores")
    g = fpr[fpr["config"] == "todas"]
    for p in PIPELINES[1:]:
        ganha = {}
        for trat in g["tratamento"].unique():
            k = 0
            for det in comum.DETECTORES:
                d = g[(g["tratamento"] == trat) & (g["detector"] == det)].pivot(
                    index="seed", columns="pipeline", values="fpr")
                e = (d - comum.FPR_ALVO).abs()
                if e[p].mean() < e["A"].mean() and (e[p] != e["A"]).any() and \
                        stats.wilcoxon(e[p], e["A"], zero_method="zsplit").pvalue < .05:
                    k += 1
            ganha[trat] = k
        dispara = all(v >= 3 for v in ganha.values())
        print(f"  {p}: {ganha} -> {'VOLTA AO AUTOR' if dispara else 'A fica'}")
    print(f"saídas em {DIR_SAIDA.relative_to(comum.RAIZ)}/")


if __name__ == "__main__":
    main()
