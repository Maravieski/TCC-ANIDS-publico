#!/usr/bin/env python3
"""43_referencia_shap.py: F4, quanto o "típico" dos humanos de treino muda entre as rodadas (decisão "shapref"), só com humanos

Implementa a medida que sustentou a decisão "shapref" (docs/protocolo-experimental.md
§8, DC50): o SHAP explica cada sessão contra os humanos de treino da rodada em que
ela ficou no teste, então interessa quanto esse grupo de referência muda de uma
rodada para outra. Nenhum bot nem detector entra.

Para cada seed do GroupKFold do estudo e cada feature (no espaço do log do
comum.preparar, antes da padronização): diferença entre a maior e a menor mediana
dos humanos de treino das 5 rodadas, em IQR dos 60 humanos. Para comparar, a
distância mediana de um humano à mediana, na mesma unidade, e o índice de Jaccard
entre os grupos de treino de duas rodadas.

Roda nas colunas do núcleo antes dos cortes da EDA (os números registrados no DC50,
antes da decisão "cortes") e depois deles. Versão corte + oráculo.
Saída em experimentos/resultados/43_referencia_shap/resumo.csv.

Rodar: python experimentos/43_referencia_shap.py
"""

import numpy as np
import pandas as pd

import comum

DIR_SAIDA = comum.DIR_RESULTADOS / "43_referencia_shap"


def log(X):
    """O log pelo tipo da feature do comum.preparar, sem imputar nem padronizar."""
    Y = X.astype(float).copy()
    for c in Y.columns:
        f = comum._escala(c)
        if f is not None:
            Y[c] = f(np.maximum(Y[c], 1e-9 if f is np.log else 0.0))
    return Y


def main():
    cat = comum.catalogo()
    hum = cat[cat["tipo"] == "humano"]
    df = pd.read_csv(comum.DIR_RESULTADOS / "23_features" / "features.csv.gz", low_memory=False)
    df = df[df["sessao"].isin(hum.index) & (df["dado"] == "corte") & (df["segmentacao"] == "oraculo")]
    assert set(df["tipo"]) == {"humano"}
    linhas = []
    for (trat, g), cortes in [(tg, c) for tg in df.groupby("tratamento") for c in (False, True)]:
        g = g.set_index("sessao").loc[hum.index]
        X = log(g[comum.colunas_de(g, comum.FAMILIAS, cortes=cortes)])
        iqr = (X.quantile(.75) - X.quantile(.25)).replace(0, np.nan)
        X, iqr = X.loc[:, iqr.notna()], iqr.dropna()
        amp, jac = [], []
        for seed in comum.SEEDS:
            fold = comum.folds(cat, seed).loc[hum.index]
            meds = pd.DataFrame([X[fold != k].median() for k in range(comum.K_FOLDS)])
            amp.append(((meds.max() - meds.min()) / iqr).to_numpy())
            tr = [set(hum.index[fold != k]) for k in range(comum.K_FOLDS)]
            jac += [len(tr[i] & tr[j]) / len(tr[i] | tr[j]) for i in range(5) for j in range(i + 1, 5)]
        a = np.concatenate(amp)
        a = a[~np.isnan(a)]
        linhas.append(dict(tratamento=trat, cortes=cortes, features=X.shape[1],
                           amplitude_mediana=np.median(a), amplitude_p90=np.quantile(a, .9), amplitude_max=a.max(),
                           humano_a_mediana=((X - X.median()).abs() / iqr).median().median(),
                           jaccard_min=min(jac), jaccard_max=max(jac)))
    r = pd.DataFrame(linhas)
    DIR_SAIDA.mkdir(parents=True, exist_ok=True)
    r.to_csv(DIR_SAIDA / "resumo.csv", index=False, float_format="%.4f")
    print(r.round(3).to_string(index=False))


if __name__ == "__main__":
    main()
