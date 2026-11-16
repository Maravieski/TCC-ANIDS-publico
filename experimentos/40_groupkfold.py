#!/usr/bin/env python3
"""40_groupkfold.py: F4, sustentação do GroupKFold e diagnóstico de escala entre folds, só com humanos

Implementa docs/protocolo-experimental.md §3 (teste de sustentação e ressalva de
escala). Nenhum bot nem híbrido é lido: a tabela de features é filtrada nos humanos
antes de qualquer detector, então nada aqui mostra detecção.

Teste (agrupado contra K-fold comum): mesmo detector, mesmas features, a única
diferença é o agrupamento. O limiar de cada fold é tirado dos scores dos próprios
humanos de treino (comum.limiar_fpr) e o FPR é a fração de humanos de teste acima
dele. O limiar do §3 (60 scores fora da amostra juntos) daria FPR de 5% por
construção nos dois lados, e não mediria vazamento. Se o K-fold comum der FPR
menor, a mesma pessoa no treino e no teste deixa o detector otimista.

Diagnóstico de escala: nos scores fora da amostra de cada seed, por detector,
compara os 5 folds: Kruskal-Wallis, distância entre as medianas dos folds em IQR
dos 60 scores e quantos folds entram nos 3 humanos do topo (os que definem o
limiar). Referência: a mesma distância sorteando de novo os participantes nos
folds, com os scores fixos (N_SORTEIOS vezes), que é a diferença esperada só
por quem caiu em cada fold; o que passa disso vem da escala dos modelos. Mede,
não corrige.

Pipeline e detectores com as opções recomendadas na ficha (comum.py); roda nas
versões corte + oráculo, bruta e normalizada, com todas as famílias.

Saídas em experimentos/resultados/40_groupkfold/: fpr.csv e escala.csv.

Rodar: python experimentos/40_groupkfold.py
"""

import numpy as np
import pandas as pd
from scipy import stats

import comum

DIR_SAIDA = comum.DIR_RESULTADOS / "40_groupkfold"
DETECTORES = comum.DETECTORES
N_SORTEIOS = 200


def rodar(cat, hum, X, det, seed, agrupado):
    """Scores fora da amostra e FPR por fold, com o limiar dos humanos de treino."""
    fold = comum.folds(cat, seed, agrupado=agrupado).loc[hum.index]
    pontuar = comum.pontuador(det, seed)
    oof, linhas = pd.Series(np.nan, index=hum.index), []
    for k in range(comum.K_FOLDS):
        te = fold == k
        tr = X[~te]
        s_te = pontuar(tr, None, X[te])
        limiar = comum.limiar_fpr(pontuar(tr, None, tr))
        oof[te] = s_te
        linhas.append(dict(fold=k, n=int(te.sum()), acima=int((s_te > limiar).sum())))
    return oof, fold, linhas


def distancia_medianas(oof, fold):
    m = oof.groupby(fold.to_numpy()).median()
    return (m.max() - m.min()) / (oof.quantile(.75) - oof.quantile(.25))


def referencia(oof, fold, grupos, seed):
    """Distância esperada só pela composição dos folds: participantes sorteados de novo, mesmos tamanhos."""
    rng = np.random.default_rng(seed)
    fold_g = fold.groupby(grupos.to_numpy()).first()
    return np.median([distancia_medianas(oof, grupos.map(dict(zip(fold_g.index, rng.permutation(fold_g.to_numpy())))))
                      for _ in range(N_SORTEIOS)])


def main():
    cat = comum.catalogo()
    hum = cat[cat["tipo"] == "humano"]
    df = pd.read_csv(comum.DIR_RESULTADOS / "23_features" / "features.csv.gz", low_memory=False)
    df = df[df["sessao"].isin(hum.index) & (df["dado"] == "corte") & (df["segmentacao"] == "oraculo")]
    assert set(df["tipo"]) == {"humano"}
    fpr, escala = [], []
    for trat, g in df.groupby("tratamento"):
        g = g.set_index("sessao").loc[hum.index]
        X = g[comum.colunas_de(g, comum.FAMILIAS, cortes=False)]
        for det in DETECTORES:
            for seed in comum.SEEDS:
                for agrupado in (True, False):
                    oof, fold, linhas = rodar(cat, hum, X, det, seed, agrupado)
                    fpr.append(dict(tratamento=trat, detector=det, seed=seed, agrupado=agrupado,
                                    fpr=sum(x["acima"] for x in linhas) / sum(x["n"] for x in linhas)))
                    if agrupado:
                        pf = [oof[fold == k].to_numpy() for k in range(comum.K_FOLDS)]
                        topo = oof.sort_values(ascending=False).index[:3]
                        escala.append(dict(tratamento=trat, detector=det, seed=seed,
                                           p_kruskal=stats.kruskal(*pf).pvalue,
                                           medianas_iqr=distancia_medianas(oof, fold),
                                           referencia_iqr=referencia(oof, fold, hum["grupo"], seed),
                                           folds_no_topo=fold[topo].nunique()))
    fpr = pd.DataFrame(fpr)
    escala = pd.DataFrame(escala)
    DIR_SAIDA.mkdir(parents=True, exist_ok=True)
    fpr.to_csv(DIR_SAIDA / "fpr.csv", index=False, float_format="%.6f")
    escala.to_csv(DIR_SAIDA / "escala.csv", index=False, float_format="%.6f")

    print("FPR com o limiar dos humanos de treino (média ± desvio entre 20 seeds)")
    for (trat, det), g in fpr.groupby(["tratamento", "detector"], sort=False):
        a = g[g["agrupado"]]["fpr"].to_numpy()
        c = g[~g["agrupado"]]["fpr"].to_numpy()
        print(f"  {trat:11s} {det:6s} agrupado {a.mean():.3f} ± {a.std(ddof=1):.3f}, comum {c.mean():.3f} ± "
              f"{c.std(ddof=1):.3f}, comum menor em {(c < a).sum()} de 20 seeds (Wilcoxon p "
              f"{stats.wilcoxon(a, c, zero_method='zsplit').pvalue:.3g})")
    print("escala entre folds (mediana das seeds): seeds com Kruskal p < 0,05, distância das medianas em IQR, "
          "a mesma por composição dos folds, folds no topo")
    for (trat, det), g in escala.groupby(["tratamento", "detector"], sort=False):
        print(f"  {trat:11s} {det:6s} {(g['p_kruskal'] < .05).sum():2d} de 20, {g['medianas_iqr'].median():.2f} IQR, "
              f"referência {g['referencia_iqr'].median():.2f} IQR, {g['folds_no_topo'].median():.0f} folds")
    print(f"saídas em {DIR_SAIDA.relative_to(comum.RAIZ)}/")


if __name__ == "__main__":
    main()
