#!/usr/bin/env python3
"""42_gaussiano.py: F4, forma da covariância do Gaussiano (componentes da C e regra da principal), só com humanos

Implementa a decisão "gauss" de docs/protocolo-experimental.md §4.4 (DC49). Nenhum bot
nem híbrido é lido: a tabela de features é filtrada nos humanos antes de qualquer
detector, como no 40_groupkfold.py e no 41_pipeline.py.

--componentes: quantos componentes principais a variante C guarda com 90% e 95% da
variância, nos humanos de treino de cada fold (GroupKFold do estudo, 20 seeds), já
depois do comum.preparar. É o número que o autor usa para fixar GAUSS_PCA_FRACAO.

Sem opção (teste): exige GAUSS_PCA_FRACAO fixada. Mede o FPR em humano novo de cada
forma (A lw, B diag, C pca, D pinv) com o desenho do 41_pipeline.py: limiar de 5%
tirado fora da amostra nos humanos de treino (GroupKFold interno) e FPR = fração dos
humanos de teste acima dele. Regra fixada antes de rodar (DC49): configurações do
núcleo com cada família sozinha e com todas, oráculo, bruta e normalizada, 20 seeds;
principal = a forma com a mediana do FPR mais perto de 5%; se a distância dela aos 5%
for menos de 1 ponto percentual melhor que a da A, fica a A.

--encolhimento: intensidade do encolhimento do Ledoit-Wolf (shrinkage_) nos humanos de
treino, por família sozinha e com todas (GroupKFold de 5 sem embaralhar, como no DC49).
Roda na tabela atual com os cortes e na anterior ao DC49 (REV_FEATURES_DC49, lida do
git, sem os cortes), que é a que o protocolo cita.

Colunas: as do núcleo da grade (comum.colunas_de), versão corte + oráculo.
Saídas em experimentos/resultados/42_gaussiano/: componentes.csv, fpr.csv e encolhimento.csv.

Rodar: python experimentos/42_gaussiano.py --componentes
       python experimentos/42_gaussiano.py --encolhimento
       python experimentos/42_gaussiano.py
"""

import sys
from concurrent.futures import ProcessPoolExecutor
from itertools import product

import numpy as np
import pandas as pd

import comum

DIR_SAIDA = comum.DIR_RESULTADOS / "42_gaussiano"
FRACOES = (0.90, 0.95)
DESEMPATE = 0.01   # 1 ponto percentual a favor da A


REV_FEATURES_DC49 = "0cb370e~1"  # tabela de features antes da retirada do fundo e do Hurst 96


def humanos(rev=None):
    """Tabelas dos humanos por tratamento (corte, oráculo) e os grupos por participante.

    `rev` lê a tabela de features de um commit antigo, pelo git."""
    cat = comum.catalogo()
    hum = cat[cat["tipo"] == "humano"]
    if rev is None:
        df = pd.read_csv(comum.DIR_RESULTADOS / "23_features" / "features.csv.gz", low_memory=False)
    else:
        import io, subprocess
        raw = subprocess.run(["git", "show", f"{rev}:experimentos/resultados/23_features/features.csv.gz"],
                             capture_output=True, check=True, cwd=comum.RAIZ).stdout
        df = pd.read_csv(io.BytesIO(raw), compression="gzip", low_memory=False)
    df = df[df["sessao"].isin(hum.index) & (df["dado"] == "corte") & (df["segmentacao"] == "oraculo")]
    assert set(df["tipo"]) == {"humano"}
    tabelas = {t: g.set_index("sessao").loc[hum.index] for t, g in df.groupby("tratamento")}
    return cat, hum, tabelas


def configs(g):
    """Núcleo: cada família sozinha e todas, com as colunas da grade."""
    fams = [(f,) for f in comum.FAMILIAS] + [comum.FAMILIAS]
    return [("todas" if len(f) > 1 else f[0], comum.colunas_de(g, f)) for f in fams]


def medir_componentes(cat, hum, tabelas):
    linhas = []
    for (trat, g), seed in product(tabelas.items(), comum.SEEDS):
        fold = comum.folds(cat, seed).loc[hum.index]
        for nome, cols in configs(g):
            for k in range(comum.K_FOLDS):
                tr = g.loc[fold != k, cols]
                a, _ = comum.preparar(tr, tr)
                linhas.append(dict(tratamento=trat, config=nome, seed=seed, fold=k, n_treino=len(tr),
                                   colunas=len(cols), posto=int(np.linalg.matrix_rank(a)),
                                   **{f"comp_{int(f * 100)}": int(comum.componentes_pca(a, f)) for f in FRACOES}))
    return pd.DataFrame(linhas)


def fpr_humano_novo(X, grupos, forma, seed):
    """Igual ao 41_pipeline.fpr_humano_novo, com o Gaussiano na forma pedida."""
    from sklearn.model_selection import GroupKFold
    pontuar = comum.pontuador(f"gauss_{forma}", seed)
    externo = GroupKFold(n_splits=comum.K_FOLDS, shuffle=True, random_state=seed)
    acima = n = 0
    for tr, te in externo.split(X, groups=grupos):
        Xtr, gtr = X.iloc[tr], grupos.iloc[tr]
        oof = np.empty(len(tr))
        interno = GroupKFold(n_splits=comum.K_FOLDS, shuffle=True, random_state=seed + 1000)
        for itr, ite in interno.split(Xtr, groups=gtr):
            oof[ite] = pontuar(Xtr.iloc[itr], None, Xtr.iloc[ite])
        limiar = comum.limiar_fpr(oof)
        acima += int((pontuar(Xtr, None, X.iloc[te]) > limiar).sum())
        n += len(te)
    return acima / n


def _tarefa(args):
    trat, cfg, forma, seed, X, grupos = args
    return dict(tratamento=trat, config=cfg, forma=forma, seed=seed, n_colunas=X.shape[1],
                fpr=fpr_humano_novo(X, grupos, forma, seed))


def teste(cat, hum, tabelas):
    if comum.GAUSS_PCA_FRACAO is None:
        sys.exit("GAUSS_PCA_FRACAO não fixada: o autor fixa a fração depois do --componentes (§4.4)")
    grupos = hum["grupo"]
    tarefas = [(trat, nome, forma, seed, g[cols], grupos)
               for trat, g in tabelas.items() for nome, cols in configs(g)
               for forma, seed in product(comum.GAUSS_FORMAS, comum.SEEDS)]
    with ProcessPoolExecutor(max_workers=4) as ex:
        fpr = pd.DataFrame(ex.map(_tarefa, tarefas, chunksize=8))
    med = fpr.groupby("forma")["fpr"].median()
    dist = (med - comum.FPR_ALVO).abs()
    melhor = dist.idxmin()
    principal = melhor if dist["lw"] - dist[melhor] >= DESEMPATE else "lw"
    return fpr, med, dist, principal


def medir_encolhimento():
    from sklearn.covariance import LedoitWolf
    from sklearn.model_selection import GroupKFold
    linhas = []
    for rev, cortes in ((REV_FEATURES_DC49, False), (None, True)):
        cat, hum, tabelas = humanos(rev)
        for trat, g in tabelas.items():
            for f in [(f,) for f in comum.FAMILIAS] + [comum.FAMILIAS]:
                cols = comum.colunas_de(g, f, cortes=cortes)
                enc = []
                for tr, te in GroupKFold(5).split(g, groups=hum["grupo"]):
                    a, _ = comum.preparar(g.iloc[tr][cols], g.iloc[te][cols])
                    enc.append(LedoitWolf().fit(a).shrinkage_)
                linhas.append(dict(tabela=rev or "atual", cortes=cortes, tratamento=trat,
                                   config="todas" if len(f) > 1 else f[0], colunas=len(cols),
                                   encolhimento_medio=np.mean(enc), minimo=min(enc), maximo=max(enc)))
    return pd.DataFrame(linhas)


def main():
    if "--encolhimento" in sys.argv:
        DIR_SAIDA.mkdir(parents=True, exist_ok=True)
        r = medir_encolhimento()
        r.to_csv(DIR_SAIDA / "encolhimento.csv", index=False, float_format="%.4f")
        print(r.round(3).to_string(index=False))
        return
    cat, hum, tabelas = humanos()
    DIR_SAIDA.mkdir(parents=True, exist_ok=True)
    if "--componentes" in sys.argv:
        comp = medir_componentes(cat, hum, tabelas)
        comp.to_csv(DIR_SAIDA / "componentes.csv", index=False)
        r = comp.groupby(["tratamento", "config"]).agg(
            n_treino=("n_treino", "median"), colunas=("colunas", "first"), posto=("posto", "median"),
            **{f"{c}_{q}": (c, fn) for c in ("comp_90", "comp_95") for q, fn in
               (("min", "min"), ("med", "median"), ("max", "max"))})
        print(r.to_string())
        return
    fpr, med, dist, principal = teste(cat, hum, tabelas)
    fpr.to_csv(DIR_SAIDA / "fpr.csv", index=False)
    print(fpr.pivot_table(index=["tratamento", "config"], columns="forma", values="fpr", aggfunc="median")
          .round(3).to_string())
    print(f"\nmediana do FPR por forma: {med.round(4).to_dict()}")
    print(f"distância aos 5%: {dist.round(4).to_dict()}")
    print(f"principal pela regra: {principal}")


if __name__ == "__main__":
    main()
