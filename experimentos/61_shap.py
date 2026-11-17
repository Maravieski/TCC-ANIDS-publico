#!/usr/bin/env python3
"""61_shap.py: F6, leitura por feature (SHAP) das melhores configurações da grade e do RF

Implementa docs/protocolo-experimental.md §8 (decisões "shapvenc", "shapref" e
"shapatalho", DC50; uso declarado no pré-registro 0372ee4). A leitura é descritiva e
exploratória: não escolhe nada, só mostra quanto cada coluna empurrou cada score.

1. Escolha (decisão "shapvenc"): no núcleo, sem baselines nem formas reserva do
   Gaussiano, a configuração mais bem colocada de cada um dos 4 one-class em cada
   cenário (pior caso, igualmente comuns, realista) e resultado (sem, com e só
   híbridos), pela detecção média das 20 seeds; empate pela AUC no mesmo resumo de
   cenário. Mais o RF na configuração da melhor de todas (entre as dos 4 one-class)
   em cada cenário e resultado. Empate que sobra depois da AUC: todas as empatadas são
   lidas (EMPATE = "todas", a opção mais ampla; a decisão de qual citar fica com o
   autor e vira filtro na leitura). Saída: escolha.csv.
2. Valores: para cada configuração lida, as mesmas 20 seeds e 5 rodadas da grade; o
   modelo de cada rodada é refeito igual ao 50_grade.py (o script confere que o score
   bate com o comum.pontuador e que a detecção bate com a metricas.csv da grade) e
   explica as sessões de teste da rodada contra os humanos de treino da rodada, depois
   do comum.preparar (decisão "shapref"). Bots reais sempre; híbridos (sem os controles
   B e C) só nas configurações lidas em algum resultado com híbridos. Humanos de teste
   também, para a demonstração. Saída: valores/id<N>.csv.gz (fora do git, ver abaixo).
3. Leitura (decisão "shapatalho"): por configuração e conjunto de sessões do resultado
   (sem = bots reais, com = bots reais e híbridos, só = híbridos), a parte de cada
   coluna e de cada família no |SHAP| médio, rodada a rodada (a escala do score muda
   entre rodadas, então cada rodada é normalizada para somar 1) e com peso igual por
   variante (os 1470 BH não afogam os 30 bots de cada variante real); e a fração das 100
   leituras (5 rodadas × 20 seeds) em que a coluna e a família do topo se repetem.
   Saídas: ordem.csv (coluna), familias.csv, repeticao.csv.

Explainer por detector (convenção de sinal do §6: SHAP positivo empurra para bot):
  gauss  exato: a distância de Mahalanobis é quadrática, e o valor de Shapley do jogo
         com as features ausentes tiradas do grupo de referência tem fórmula fechada
         (conferida contra o KernelExplainer em --conferir)
  lof, ocsvm  KernelExplainer (aproximado; nsamples automático, sem regularização L1,
         semente fixa por seed e rodada)
  if     TreeExplainer intervencional sobre a profundidade média, que vira o score do
         sklearn por uma função monótona (score = 2^(-profundidade/c)); o sinal é
         trocado para positivo = bot. Ordena as colunas na escala da profundidade.
  rf     TreeExplainer intervencional na probabilidade de bot. Bots reais: o modelo da
         variante de fora que pontuou o bot na grade; humanos e híbridos: o modelo
         treinado com as 3 variantes, como na grade.
  A2     score por unidade; na média, o SHAP da sessão é a média dos SHAP das unidades
         (linear); no máximo, o SHAP da unidade de maior score.

Os valores por sessão (valores/) ficam fora do git pelo tamanho; refazer com este
script. Os resumos (escolha, ordem, familias, repeticao, conferencia) ficam no git.

Rodar: python experimentos/61_shap.py [--escolha] [--conferir] [--ids 11,18] [--procs 4]
  --escolha   só a etapa 1 (rápida)
  --conferir  confere o Gaussiano exato contra o KernelExplainer numa rodada e sai
  --ids       limita a etapa 2 a essas configurações (a 3 lê o que existir)
  --procs     processos em paralelo (padrão 4; cada um recebe só os dados da sua configuração)
  --seeds N   só para testar o caminho: N seeds, saída em 61_shap_teste/

Custo: a id 276 (A2 por página, LOF, máximo) explica contra ~650 unidades de humanos de
treino e leva cerca de 1h40 de processador por seed. Fica sem leitura (autor, DC53,
protocolo §8): pega 6% com AUC 0,51 onde foi escolhida. Para rodá-la mesmo assim: --ids 276.
"""

import multiprocessing
import os
import sys
import time
import warnings

import numpy as np
import pandas as pd
from sklearn.covariance import LedoitWolf
from sklearn.ensemble import IsolationForest, RandomForestClassifier
from sklearn.neighbors import LocalOutlierFactor
from sklearn.svm import OneClassSVM

import comum

import importlib.util
_spec = importlib.util.spec_from_file_location("grade", comum.RAIZ / "experimentos" / "50_grade.py")
grade = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(grade)

DIR_SAIDA = comum.DIR_RESULTADOS / "61_shap"
DIR_VALORES = DIR_SAIDA / "valores"
RESULTADOS = ("sem_hibridos", "com_hibridos", "so_hibridos")
EMPATE = "todas"
# processos em paralelo: com 15 GB de RAM, 8 processos com as tabelas inteiras travaram a máquina (DC52)
PROCESSOS = 4
META = ["id", "seed", "fold", "sessao", "tipo", "variante", "modelo", "score", "base"]


# ---------------------------------------------------------------------------
# 1. Escolha das configurações lidas (decisão "shapvenc")
# ---------------------------------------------------------------------------

def resumos(met, ids):
    """Detecção e AUC (média das seeds) resumidas por cenário, nos três resultados."""
    m = met[met["id"].isin(ids) & ~met["variante"].str.contains("@", regex=False)]
    m = m.groupby(["id", "variante"])[["deteccao", "auc"]].mean().reset_index()
    filtro = {"sem_hibridos": lambda v: v in comum.VARIANTES, "com_hibridos": lambda v: True,
              "so_hibridos": lambda v: v not in comum.VARIANTES}
    linhas = []
    for i, g in m.groupby("id"):
        for res, f in filtro.items():
            det = {v: x for v, x in zip(g["variante"], g["deteccao"]) if f(v)}
            auc = {v: x for v, x in zip(g["variante"], g["auc"]) if f(v)}
            if not det:
                continue
            rd, ra = comum.resumo_cenarios(det), comum.resumo_cenarios(auc)
            linhas += [dict(id=i, resultado=res, cenario=k, deteccao=rd[k], auc=ra[k]) for k in comum.CENARIOS]
    return pd.DataFrame(linhas)


def mesma_config_rf(c, i):
    """id do RF com as mesmas colunas, segmentação, tratamento e agregação da configuração i."""
    texto = lambda v: "-" if v is None or (isinstance(v, float) and np.isnan(v)) else str(v)
    m = (c["nome"] == "nucleo") & (c["detector"] == comum.SUPERVISIONADO)
    for k in ("eixo", "dado", "segmentacao", "tratamento", "familias", "agreg"):
        m &= c[k].map(texto) == texto(c.at[i, k])
    assert m.sum() == 1, i
    return int(c.index[m][0])


def escolher(met, c):
    """Uma linha por (resultado, cenário, detector, configuração lida)."""
    cand = c.index[(c["nome"] == "nucleo") & c["detector"].isin(comum.DETECTORES)]
    r = resumos(met, cand).merge(c[["detector"]], left_on="id", right_index=True)
    linhas = []
    for (res, cen), g in r.groupby(["resultado", "cenario"]):
        topo_geral = []
        for d in comum.DETECTORES:
            x = g[g["detector"] == d]
            melhor = x[x["deteccao"] == x["deteccao"].max()]
            melhor = melhor[melhor["auc"] == melhor["auc"].max()]
            topo_geral += [melhor]
            linhas += [dict(resultado=res, cenario=cen, detector=d, id=int(i), deteccao=dt, auc=a,
                            empatadas=len(melhor), papel="one-class")
                       for i, dt, a in zip(melhor["id"], melhor["deteccao"], melhor["auc"])]
        t = pd.concat(topo_geral)
        t = t[t["deteccao"] == t["deteccao"].max()]
        t = t[t["auc"] == t["auc"].max()]
        rfs = sorted({mesma_config_rf(c, int(i)) for i in t["id"]})
        linhas += [dict(resultado=res, cenario=cen, detector=comum.SUPERVISIONADO, id=i, deteccao=np.nan,
                        auc=np.nan, empatadas=len(rfs), papel="rf na melhor de todas") for i in rfs]
    e = pd.DataFrame(linhas)
    e["copia_de"] = e["id"].map(copias(sorted(set(e["id"]))))
    return e.merge(c[["eixo", "segmentacao", "tratamento", "familias", "agreg", "rotulo"]],
                   left_on="id", right_index=True)


def copias(ids):
    """Configurações com o mesmo detector e a mesma matriz (colunas, valores e híbridos) de
    uma de id menor: a F1 não muda com a normalização e a F4 não muda com a segmentação.
    O modelo é o mesmo, então a cópia não é lida de novo (vale a leitura da original)."""
    cfg = comum.configuracoes()
    vistos, out = {}, {}
    for i in ids:
        r, h, cols = grade.tabelas(cfg[i])
        chave = (cfg[i]["detector"], cfg[i]["agreg"], tuple(cols))
        X = r[cols].sort_index()
        H = h[cols].sort_index() if len(h) else None
        for j, (Xj, Hj) in vistos.get(chave, []):
            if X.equals(Xj) and ((H is None and Hj is None) or (H is not None and Hj is not None and H.equals(Hj))):
                out[i] = j
                break
        else:
            vistos.setdefault(chave, []).append((i, (X, H)))
    return out


# ---------------------------------------------------------------------------
# 2. Valores de SHAP por sessão
# ---------------------------------------------------------------------------

def shap_gauss(lw, ref, b):
    """Shapley exato da Mahalanobis f(x) = (x-μ)ᵀP(x-μ), feature ausente = valor do
    grupo de referência (mesmo jogo do KernelExplainer). Com u = x-μ, w = z-μ (z na
    referência), m = E[w] e C = E[wwᵀ]:
      φ_i = P_ii (u_i² - C_ii) + Σ_{k≠i} P_ik (u_i m_k - C_ik + u_i u_k - m_i u_k)."""
    P, mu = lw.precision_, lw.location_
    u = b - mu
    w = ref - mu
    m = w.mean(axis=0)
    C = w.T @ w / len(w)
    Pd = np.diag(P)
    Po = P - np.diag(Pd)
    phi = Pd * (u ** 2 - np.diag(C))
    phi += u * (Po @ m) - np.diag(Po @ C)[None, :] + u * (u @ Po) - m * (u @ Po)
    base = float(np.mean(lw.mahalanobis(ref)))
    return phi, base


def explicar_oneclass(det, seed, k, a, b):
    """(scores, shap, base) das linhas b com o detector treinado em a (já preparados)."""
    import shap
    if det == "gauss":
        assert comum.GAUSS_PRINCIPAL == "lw"
        lw = LedoitWolf().fit(a)
        phi, base = shap_gauss(lw, a, b)
        return lw.mahalanobis(b), phi, base
    if det == "if":
        mod = IsolationForest(random_state=seed).fit(a)
        ex = shap.TreeExplainer(mod, data=a, feature_perturbation="interventional")
        return -mod.score_samples(b), -ex.shap_values(b), -float(np.ravel(ex.expected_value)[0])
    if det == "lof":
        mod = LocalOutlierFactor(novelty=True, n_neighbors=min(20, len(a) - 1)).fit(a)
    elif det == "ocsvm":
        mod = OneClassSVM().fit(a)
    else:
        raise ValueError(det)
    f = lambda X: -mod.score_samples(X)
    ex = shap.KernelExplainer(f, a)
    np.random.seed(seed * 100 + k)
    phi = ex.shap_values(b, silent=True, l1_reg=False)
    return f(b), np.asarray(phi), float(ex.expected_value)


def explicar_rf(seed, a, y, b):
    import shap
    mod = RandomForestClassifier(random_state=seed).fit(a, y)
    ex = shap.TreeExplainer(mod, data=a[y == 0], feature_perturbation="interventional",
                            model_output="probability")
    phi = np.asarray(ex.shap_values(b))
    if phi.ndim == 3:  # (linhas, colunas, classes)
        phi = phi[:, :, 1]
    return mod.predict_proba(b)[:, 1], phi, float(np.ravel(ex.expected_value)[-1])


def agregar(c, X_te, s, phi, base):
    """A2: da unidade para a sessão pela `agreg` da configuração (média ou máximo)."""
    idx = X_te.index
    if c["agreg"] is None:
        return list(idx), s, phi
    df = pd.DataFrame(phi, index=idx)
    sc = pd.Series(s, index=idx)
    if c["agreg"] == "media":
        g = df.groupby(level=0)
        return list(g.mean().index), sc.groupby(level=0).mean().to_numpy(), g.mean().to_numpy()
    pos = pd.Series(np.arange(len(idx)), index=idx).groupby(level=0).apply(lambda p: p.iloc[np.argmax(s[p.to_numpy()])])
    return list(pos.index), s[pos.to_numpy()], phi[pos.to_numpy()]


def so_maximo(c, X_te, ref):
    """A2 no máximo: só a unidade de maior score de cada sessão precisa ser explicada."""
    if c["agreg"] != "maximo":
        return X_te, ref
    pos = pd.Series(ref, index=X_te.index).reset_index(drop=True).groupby(X_te.index.to_numpy()).idxmax()
    pos = np.sort(pos.to_numpy())
    return X_te.iloc[pos], ref[pos]


CAT = None  # catálogo nos processos filhos (initializer)


def iniciar(cat):
    global CAT
    CAT = cat
    warnings.filterwarnings("ignore")


def dados(c, com_hib):
    """Só as linhas e colunas que a configuração usa (o processo filho não carrega as
    tabelas inteiras: com elas, 8 processos passavam da memória da máquina, DC52)."""
    r, h, cols = grade.tabelas(c)
    if len(h):
        h = h[~h["variante"].str.contains("@", regex=False)]
    if not com_hib:
        h = h.iloc[0:0]
    return r[cols].copy(), h[cols + ["variante", "receptor", "doador"]].copy() if len(h) else h.iloc[0:0, 0:0], cols


def rodar(tarefa):
    """Uma configuração e uma seed: SHAP das 5 rodadas e a conferência contra a grade."""
    c, seed, r, h, cols = tarefa
    cat = CAT
    fold = comum.folds(cat, seed)
    det = c["detector"]
    linhas, confere = [], []

    def guardar(k, modelo, nomes, s, phi, base):
        for n, sc, p in zip(nomes, s, phi):
            tipo, var = ((cat.at[n, "tipo"], cat.at[n, "variante"]) if n in cat.index
                         else ("hibrido", h.loc[[n], "variante"].iloc[0]))
            linhas.append([c["id"], seed, k, n, tipo, var, modelo, sc, base, *p])

    for k in range(comum.K_FOLDS):
        no_teste = set(fold.index[fold == k])
        hk = h[h["receptor"].isin(no_teste) & h["doador"].isin(no_teste)] if len(h) else h
        te_reais = r[r.index.isin(no_teste)][cols]
        if det == comum.SUPERVISIONADO:
            for vistas, fora in comum.variantes_de_fora() + [(comum.VARIANTES, "todas")]:
                sess_tr = cat.index[(fold != k) & ((cat["tipo"] == "humano") | cat["variante"].isin(vistas))]
                X_tr = r.loc[r.index.isin(sess_tr), cols]
                y = (cat.loc[X_tr.index, "tipo"] == "bot").astype(int)
                if fora == "todas":  # humanos e híbridos
                    X_te = pd.concat([te_reais[te_reais.index.map(cat["tipo"]) == "humano"]]
                                     + ([hk[cols]] if len(hk) else []))  # RF sem híbridos (DC52)
                else:                # bots reais da variante de fora
                    X_te = te_reais[te_reais.index.map(cat["variante"]) == fora]
                ref = comum.pontuador(det, seed)(X_tr, y, X_te)
                X_te, ref = so_maximo(c, X_te, ref)
                a, b = comum.preparar(X_tr, X_te)
                s, phi, base = explicar_rf(seed, a, y.to_numpy(), b)
                assert np.allclose(s, ref), (c["id"], seed, k)
                nomes, s, phi = agregar(c, X_te, s, phi, base)
                guardar(k, fora, nomes, s, phi, base)
            continue
        sess_tr = cat.index[(fold != k) & (cat["tipo"] == "humano")]
        X_tr = r.loc[r.index.isin(sess_tr), cols]
        X_te = pd.concat([te_reais, hk[cols]]) if len(hk) else te_reais
        ref = comum.pontuador(det, seed)(X_tr, None, X_te)
        X_te, ref = so_maximo(c, X_te, ref)
        a, b = comum.preparar(X_tr, X_te)
        s, phi, base = explicar_oneclass(det, seed, k, a, b)
        assert np.allclose(s, ref), (c["id"], seed, k)
        nomes, s, phi = agregar(c, X_te, s, phi, base)
        guardar(k, "one-class", nomes, s, phi, base)
    df = pd.DataFrame(linhas, columns=META + cols)
    return df, conferir_valores(det, df, cols)


def conferir_valores(det, df, cols):
    """Conferência de cada seed feita só com os valores gravados: aditividade e detecção.
    No processo filho roda com a precisão cheia; para as configurações que terminaram antes
    da queda do DC52 (sem conferência gravada) roda sobre o arquivo, com 5 algarismos."""
    confere = []
    for (i, seed), d in df.groupby(["id", "seed"]):
        # aditividade relativa: |base + soma dos SHAP - score| / maior |score| (no IF, na
        # escala da profundidade: não confere)
        if det != "if":
            erro = (d["base"] + d[cols].sum(axis=1) - d["score"]).abs().max() / d["score"].abs().max()
            confere.append(dict(id=int(i), seed=int(seed), conferencia="aditividade", valor=float(erro)))
        # detecção da seed com o limiar dos humanos de teste, contra a metricas.csv da grade
        if det != comum.SUPERVISIONADO:
            reais = d[d["tipo"] != "hibrido"]
            t = comum.limiar_fpr(reais.loc[reais["tipo"] == "humano", "score"].to_numpy())
            for v, g in d[d["tipo"] != "humano"].groupby("variante"):
                confere.append(dict(id=int(i), seed=int(seed), conferencia=f"deteccao_{v}",
                                    valor=float(np.mean(g["score"].to_numpy() > t))))
    return confere


def tarefas(esc, ids_pedidos):
    """(configuração, seed, com híbridos), as mais caras primeiro. A configuração vem do
    comum.configuracoes() como está (None não pode virar NaN: o 50_grade filtra por ele)."""
    cfg = comum.configuracoes()
    esc = esc[esc["copia_de"].isna()]
    com_hib = set(esc.loc[esc["resultado"] != "sem_hibridos", "id"])
    ids = sorted(set(esc["id"]) if ids_pedidos is None else ids_pedidos)
    custo = {"gauss": 0, "rf": 1, "if": 1, "lof": 3, "ocsvm": 3}
    ids.sort(key=lambda i: -(custo[cfg[i]["detector"]] * (10 if i in com_hib else 1)))
    d = {i: dados(cfg[i], i in com_hib) for i in ids}
    return [(cfg[i], s, *d[i]) for i in ids for s in comum.SEEDS], ids


def resumir_conferencia(esc, met):
    """Uma linha por configuração lida (sem as cópias) que já tem valores gravados. A
    conferência vem do processo filho (conf_id*.csv) ou, se faltar, é refeita do arquivo."""
    cfg = comum.configuracoes()
    linhas = []
    for i in sorted(esc.loc[esc["copia_de"].isna(), "id"].unique()):
        arq, carq = DIR_VALORES / f"id{i}.csv.gz", DIR_VALORES / f"conf_id{i}.csv"
        if carq.exists():
            conf, fonte = pd.read_csv(carq), "processo"
        elif arq.exists():
            v = pd.read_csv(arq)
            conf, fonte = pd.DataFrame(conferir_valores(cfg[i]["detector"], v, [x for x in v.columns if x not in META])), "arquivo"
        else:
            continue
        cg = conferir_contra_grade(conf, met)
        ad = conf.loc[conf["conferencia"] == "aditividade", "valor"]
        linhas.append(dict(id=i, detector=cfg[i]["detector"], fonte=fonte,
                           max_dif_deteccao=cg["max_dif_deteccao"].max() if len(cg) else np.nan,
                           max_erro_aditivo_rel=ad.max() if len(ad) else np.nan))
    return pd.DataFrame(linhas)


def conferir_contra_grade(conf, met):
    """Diferença entre a detecção refeita aqui e a da metricas.csv, por configuração."""
    d = conf[conf["conferencia"].str.startswith("deteccao_")].copy()
    if not len(d):
        return d
    d["variante"] = d["conferencia"].str.removeprefix("deteccao_")
    x = d.merge(met[["id", "seed", "variante", "deteccao"]], on=["id", "seed", "variante"], how="left")
    x["dif"] = (x["valor"] - x["deteccao"]).abs()
    return x.groupby("id")["dif"].max().rename("max_dif_deteccao").reset_index()


# ---------------------------------------------------------------------------
# 3. Leitura: ordem das colunas e das famílias, e repetição entre rodadas
# ---------------------------------------------------------------------------

def familia(col):
    p = col.split("_")[0]
    return p if p in comum.FAMILIAS else "a2"


def partes_por_rodada(v, cols):
    """Parte de cada coluna no |SHAP| médio de cada rodada (seed, fold), com peso igual por variante."""
    ab = v[cols].abs()
    ab[["seed", "fold", "variante"]] = v[["seed", "fold", "variante"]]
    por_var = ab.groupby(["seed", "fold", "variante"])[cols].mean()
    rod = por_var.groupby(level=["seed", "fold"]).mean()
    return rod.div(rod.sum(axis=1), axis=0)


def ler(esc, c):
    ordem, fams, rep = [], [], []
    for i in sorted(set(esc.loc[esc["copia_de"].isna(), "id"])):
        arq = DIR_VALORES / f"id{i}.csv.gz"
        if not arq.exists():
            continue
        v = pd.read_csv(arq)
        cols = [x for x in v.columns if x not in META]
        for res in RESULTADOS:
            mesma = (esc["id"] == i) | (esc["copia_de"] == i)
            if not (mesma & (esc["resultado"] == res)).any():
                continue
            if res == "sem_hibridos":
                x = v[v["tipo"] == "bot"]
            elif res == "com_hibridos":
                x = v[v["tipo"] != "humano"]
            else:
                x = v[v["tipo"] == "hibrido"]
            if not len(x):
                continue
            p = partes_por_rodada(x, cols)
            pf = p.T.groupby(familia).sum().T
            media, media_f = p.mean(), pf.mean()
            topo, topo_f = media.idxmax(), media_f.idxmax()
            ordem += [dict(id=i, resultado=res, coluna=k, familia=familia(k), parte=val, posicao=j + 1)
                      for j, (k, val) in enumerate(media.sort_values(ascending=False).items())]
            fams += [dict(id=i, resultado=res, familia=k, parte=val) for k, val in media_f.sort_values(ascending=False).items()]
            rep.append(dict(id=i, resultado=res, detector=c.at[i, "detector"], rotulo=c.at[i, "rotulo"],
                            tratamento=c.at[i, "tratamento"], n_colunas=len(cols), leituras=len(p),
                            coluna_topo=topo, parte_topo=media[topo], repete_coluna=float((p.idxmax(axis=1) == topo).mean()),
                            familia_topo=topo_f, parte_familia_topo=media_f[topo_f],
                            repete_familia=float((pf.idxmax(axis=1) == topo_f).mean()),
                            sessoes=x["sessao"].nunique()))
    return pd.DataFrame(ordem), pd.DataFrame(fams), pd.DataFrame(rep)


# ---------------------------------------------------------------------------

def conferir_gauss():
    """O Gaussiano exato contra o KernelExplainer numa rodada (seed 0, rodada 0, id 13)."""
    import shap
    cat = grade.D["cat"]
    c = comum.configuracoes()[13]
    r, _, cols = grade.tabelas(c)
    fold = comum.folds(cat, 0)
    tr = cat.index[(fold != 0) & (cat["tipo"] == "humano")]
    te = cat.index[fold == 0]
    a, b = comum.preparar(r.loc[tr, cols], r.loc[te, cols])
    lw = LedoitWolf().fit(a)
    phi, base = shap_gauss(lw, a, b[:10])
    np.random.seed(0)
    ex = shap.KernelExplainer(lambda X: lw.mahalanobis(X), a)
    k = np.asarray(ex.shap_values(b[:10], silent=True, l1_reg=False))
    txt = (f"gauss exato x Kernel (id 13, seed 0, rodada 0, 29 colunas, 10 sessões): maior diferença "
           f"{np.abs(phi - k).max():.2e}, escala {np.abs(phi).max():.2e}; base {base:.4f} x {ex.expected_value:.4f}; "
           f"aditividade {np.abs(phi.sum(1) + base - lw.mahalanobis(b[:10])).max():.2e}\n")
    DIR_SAIDA.mkdir(parents=True, exist_ok=True)
    (DIR_SAIDA / "conferir_gauss.txt").write_text(txt)
    print(txt, end="")


def preparar_contexto():
    c = pd.DataFrame(comum.configuracoes()).set_index("id", drop=False)
    c["rotulo"] = [("A2" if e == "A2" else "+".join(f)) for e, f in zip(c["eixo"], c["familias"])]
    return c


def main():
    global DIR_SAIDA, DIR_VALORES
    cat = comum.catalogo()
    grade.D["cat"] = cat
    c = preparar_contexto()
    met = pd.read_csv(comum.DIR_RESULTADOS / "50_grade" / "metricas.csv.gz", low_memory=False)
    grade.carregar_reais()
    if "--conferir" in sys.argv:
        return conferir_gauss()
    DIR_SAIDA.mkdir(parents=True, exist_ok=True)
    esc = escolher(met, c)
    esc.to_csv(DIR_SAIDA / "escolha.csv", index=False, float_format="%.4f")
    print(f"escolha: {len(esc)} leituras, {esc['id'].nunique()} configurações distintas, "
          f"{esc.loc[esc['copia_de'].isna(), 'id'].nunique()} sem as cópias exatas", flush=True)
    if "--escolha" in sys.argv:
        return
    ids = None
    if "--ids" in sys.argv:
        ids = [int(x) for x in sys.argv[sys.argv.index("--ids") + 1].split(",")]
    if "--seeds" in sys.argv:  # só para testar o caminho: não grava nada em resultados/
        comum.SEEDS = comum.SEEDS[:int(sys.argv[sys.argv.index("--seeds") + 1])]
        DIR_SAIDA = comum.DIR_RESULTADOS / "61_shap_teste"
        DIR_VALORES = DIR_SAIDA / "valores"
        DIR_SAIDA.mkdir(parents=True, exist_ok=True)
    tar, ids = tarefas(esc, ids)
    for k in ("a1", "a2", "hib", "a2hib"):  # o pai só guarda o que as tarefas levam
        grade.D.pop(k, None)
    procs = int(sys.argv[sys.argv.index("--procs") + 1]) if "--procs" in sys.argv else PROCESSOS
    DIR_VALORES.mkdir(parents=True, exist_ok=True)
    os.environ.setdefault("OMP_NUM_THREADS", "1")
    t0 = time.perf_counter()
    partes, conf = {}, {}
    ctx = multiprocessing.get_context("spawn")  # filhos sem a memória do pai
    with ctx.Pool(procs, initializer=iniciar, initargs=(cat,)) as pool:
        for n, (df, cf) in enumerate(pool.imap_unordered(rodar, tar), 1):
            i = int(df["id"].iloc[0])
            partes.setdefault(i, []).append(df)
            conf.setdefault(i, []).extend(cf)
            if len(partes[i]) == len(comum.SEEDS):
                pd.concat(partes.pop(i)).sort_values(["seed", "fold", "modelo", "sessao"]) \
                    .to_csv(DIR_VALORES / f"id{i}.csv.gz", index=False, float_format="%.5g")
                pd.DataFrame(conf.pop(i)).to_csv(DIR_VALORES / f"conf_id{i}.csv", index=False)
                print(f"id {i} pronto ({n} de {len(tar)} tarefas, {(time.perf_counter() - t0) / 60:.0f} min)", flush=True)
    resumo = resumir_conferencia(esc, met)
    resumo.to_csv(DIR_SAIDA / "conferencia.csv", index=False, float_format="%.3g")
    print(resumo.to_string(index=False))
    ordem, fams, rep = ler(esc, c)
    ordem.to_csv(DIR_SAIDA / "ordem.csv", index=False, float_format="%.4f")
    fams.to_csv(DIR_SAIDA / "familias.csv", index=False, float_format="%.4f")
    rep.to_csv(DIR_SAIDA / "repeticao.csv", index=False, float_format="%.3f")
    print(rep.to_string(index=False))


if __name__ == "__main__":
    main()
