#!/usr/bin/env python3
"""63_camadas.py: F6, análise exploratória em camadas (estrutura + timing) contra o bot de navegador

Implementa docs/protocolo-experimental.md §9 (autor, no chat, 17/nov, DC53). EXPLORATÓRIA:
desenhada depois de ver que a estrutura (F3) não pega o HB e o timing (F1) pega; não troca
a configuração final (§6) e nenhum número daqui vira resultado do sistema.

Pergunta: se um sistema rodasse, em cada sessão, um detector de estrutura e um de timing e
desse alarme quando qualquer um dos dois acusasse, quanto ele pegaria?

- Estrutura: cada uma das configurações do grupo das 23 (detecção e AUC 1,0 no realista, §6).
- Timing (regra 1, opção A): para cada uma, a configuração do núcleo com o mesmo detector, a
  mesma segmentação e a mesma versão, só com a F1. Nada é escolhido; o resultado é a faixa
  nos 23 pares.
- Alarme falso (regra 2): "5% no total" é a forma que conta (escolha do autor, comparável com
  a final): os dois limiares recebem a mesma exigência (m humanos acima em cada um) e m é o
  maior valor em que a união dos dois acusa no máximo floor(5% de 60) = 3 humanos, por seed.
  "5% em cada" (m = 3 nos dois) sai só como referência, com o alarme falso que ele custa.
- Notas fora da amostra refeitas com o grade.uma_rodada (mesmas seeds, folds e pontuador da
  grade); o script confere que a detecção de cada configuração sozinha bate com a
  metricas.csv da grade.
- Bots reais e híbridos do controle A (HB, BH, embaralhado), como no núcleo.

Saídas em experimentos/resultados/63_camadas/: por_seed.csv.gz, resumo.csv, conferencia.csv.

Rodar: python experimentos/63_camadas.py [--procs 3] [--seeds N]
  --seeds N  só para testar o caminho (N seeds, saída em 63_camadas_teste/)
"""

import importlib.util
import multiprocessing
import os
import sys
import time
from math import floor

import numpy as np
import pandas as pd

import comum

_spec = importlib.util.spec_from_file_location("grade", comum.RAIZ / "experimentos" / "50_grade.py")
grade = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(grade)

DIR_SAIDA = comum.DIR_RESULTADOS / "63_camadas"
PROCESSOS = 3  # o notebook tem 15 GB; cada processo carrega só a tabela A1 e os híbridos principais
HB = ("HB-constante", "HB-poisson", "HB-gamma_lognormal")


def carregar(cat):
    """Só o que as configurações A1 do corte precisam (sem A2 nem controles B e C)."""
    grade.D["cat"] = cat
    grade.D["a1"] = pd.read_csv(grade.DIR_FEATURES / "features.csv.gz", low_memory=False)
    grade.D["hib"] = pd.read_csv(grade.DIR_FEATURES / f"hibridos_{grade.VERSAO_HIBRIDOS}.csv.gz",
                                 low_memory=False).assign(dado="corte")
    grade.D["a2"] = grade.D["a2hib"] = pd.DataFrame()


def pares(cfg):
    """(id estrutura, id timing) pela construção: mesmo detector, segmentação, versão e dado, só F1."""
    final = pd.read_csv(comum.DIR_RESULTADOS / "60_figuras" / "final.csv")
    grupo = final.loc[(final["realista"] == 1) & (final["auc_realista"] == 1), "id"].tolist()
    chave = ("eixo", "detector", "segmentacao", "tratamento", "dado", "tau", "serie", "agreg", "bulk")
    out = []
    for i in grupo:
        e = cfg[i]
        t = [c["id"] for c in cfg.values() if c["nome"] == "nucleo" and tuple(c["familias"]) == ("f1",)
             and all(c[k] == e[k] for k in chave)]
        assert len(t) == 1, (i, t)
        out.append((i, t[0]))
    return out


def iniciar(cat):
    carregar(cat)


def notas(tarefa):
    """Notas fora da amostra de uma configuração em todas as seeds."""
    c, seeds = tarefa
    r, h, cols = grade.tabelas(c)
    out = []
    for s in seeds:
        oof = grade.uma_rodada(c, s, r, h, cols, comum.pontuador(c["detector"], s), ())
        out.append(oof.assign(id=c["id"], seed=s))
    return pd.concat(out, ignore_index=True)


def limiar_m(scores_humanos, m):
    """Limiar com no máximo m humanos acima (empate fica abaixo, como no comum.limiar_fpr)."""
    s = np.sort(np.asarray(scores_humanos, dtype=float))[::-1]
    return float(s[m])


def combinar(oe, ot):
    """Uma seed de um par: detecção por variante nas formas de alarme. oe e ot com as mesmas sessões."""
    x = oe[["sessao", "tipo", "variante", "score"]].merge(
        ot[["sessao", "score"]], on="sessao", suffixes=("_e", "_t"), validate="one_to_one")
    assert len(x) == len(oe) == len(ot)
    hum = x["tipo"] == "humano"
    n_max = floor(comum.FPR_ALVO * hum.sum())

    def alarme(m_e, m_t):
        te, tt = limiar_m(x.loc[hum, "score_e"], m_e), limiar_m(x.loc[hum, "score_t"], m_t)
        return (x["score_e"] > te) | (x["score_t"] > tt), x["score_e"] > te, x["score_t"] > tt

    linhas = []

    def guardar(forma, m, a):
        fpr = float(a[hum].mean())
        for v, g in a[~hum].groupby(x.loc[~hum, "variante"]):
            linhas.append(dict(forma=forma, m=m, fpr=fpr, variante=v, deteccao=float(g.mean())))

    uniao, so_e, so_t = alarme(n_max, n_max)
    guardar("estrutura_sozinha", n_max, so_e)
    guardar("timing_sozinho", n_max, so_t)
    guardar("camadas_5_cada", n_max, uniao)
    for m in range(n_max, -1, -1):  # mesma exigência nos dois, a maior que cabe nos 5% do total
        uniao, so_e, so_t = alarme(m, m)
        if uniao[hum].sum() <= n_max:
            break
    guardar("camadas_5_total", m, uniao)
    guardar("camadas_5_total_parte_estrutura", m, so_e)
    guardar("camadas_5_total_parte_timing", m, so_t)
    return linhas


def main():
    global DIR_SAIDA
    seeds = comum.SEEDS
    if "--seeds" in sys.argv:
        seeds = comum.SEEDS[:int(sys.argv[sys.argv.index("--seeds") + 1])]
        DIR_SAIDA = comum.DIR_RESULTADOS / "63_camadas_teste"
    procs = int(sys.argv[sys.argv.index("--procs") + 1]) if "--procs" in sys.argv else PROCESSOS
    DIR_SAIDA.mkdir(parents=True, exist_ok=True)
    cat = comum.catalogo()
    cfg = {c["id"]: c for c in comum.configuracoes()}
    ps = pares(cfg)
    ids = sorted({i for p in ps for i in p})
    print(f"{len(ps)} pares, {len(ids)} configurações ({len({t for _, t in ps})} de timing)", flush=True)

    os.environ.setdefault("OMP_NUM_THREADS", "1")
    t0 = time.perf_counter()
    with multiprocessing.get_context("spawn").Pool(procs, initializer=iniciar, initargs=(cat,)) as pool:
        oof = pd.concat(pool.map(notas, [(cfg[i], seeds) for i in ids]), ignore_index=True)
    print(f"notas: {(time.perf_counter() - t0) / 60:.1f} min", flush=True)

    # conferência: cada configuração sozinha contra a grade
    met = pd.read_csv(comum.DIR_RESULTADOS / "50_grade" / "metricas.csv.gz", low_memory=False,
                      usecols=["id", "seed", "variante", "deteccao"])
    conf = []
    for (i, s), g in oof.groupby(["id", "seed"]):
        for v, d in comum.metricas(g)["deteccao"].items():
            conf.append(dict(id=i, seed=s, variante=v, deteccao=d))
    conf = pd.DataFrame(conf).merge(met, on=["id", "seed", "variante"], suffixes=("", "_grade"))
    conf["dif"] = (conf["deteccao"] - conf["deteccao_grade"]).abs()
    cg = conf.groupby("id")["dif"].max().rename("max_dif_deteccao").reset_index()
    cg.to_csv(DIR_SAIDA / "conferencia.csv", index=False, float_format="%.3g")
    print(f"conferência contra a grade: maior diferença {cg['max_dif_deteccao'].max():.2g}", flush=True)

    lin = []
    for e, t in ps:
        for s in seeds:
            oe = oof[(oof["id"] == e) & (oof["seed"] == s)]
            ot = oof[(oof["id"] == t) & (oof["seed"] == s)]
            lin += [dict(id_estrutura=e, id_timing=t, seed=s, **x) for x in combinar(oe, ot)]
    ps_df = pd.DataFrame(lin)
    ps_df.to_csv(DIR_SAIDA / "por_seed.csv.gz", index=False, float_format="%.5f")

    # resumo: média nas seeds; realista com os pesos do §2 nas variantes reais
    m = ps_df.groupby(["id_estrutura", "id_timing", "forma", "variante"])["deteccao"].mean().unstack()
    real = sum(m[v] * w for v, w in comum.PESOS_CENARIOS["realista"].items())
    extra = ps_df.groupby(["id_estrutura", "id_timing", "forma"]).agg(fpr=("fpr", "mean"), m_medio=("m", "mean"))
    res = pd.DataFrame({"realista": real, "HB_media": m[list(HB)].mean(axis=1),
                        **{v: m[v] for v in HB + ("BH", "embaralhado", "gamma_lognormal")}}).join(extra).reset_index()
    res.to_csv(DIR_SAIDA / "resumo.csv", index=False, float_format="%.4f")
    fx = res.groupby("forma")[["realista", "HB_media", "fpr"]].agg(["min", "max"])
    print(fx.round(3).to_string())


if __name__ == "__main__":
    main()
