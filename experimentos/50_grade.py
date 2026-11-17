#!/usr/bin/env python3
"""50_grade.py: F5, grade de experimentos sobre as configurações do comum.py

Implementa docs/protocolo-experimental.md §2 a §5. Roda cada configuração de
comum.configuracoes() em 20 seeds e 5 folds e grava as métricas por variante.

Regras:
  - dado real só com comum.PRE_REGISTRO = True, no commit de pré-registro (§6);
    antes disso, só --sintetico, que testa o caminho inteiro em dado inventado
  - one-class treina só com humanos fora do fold; híbrido nunca treina, e entra
    só no fold em que receptor e doador estão no teste (§5)
  - RF com a variante de fora: treina com 2 variantes e mede a terceira, nas 3
    combinações; os híbridos saem do RF treinado com as 3 (§3)
  - A2: score por unidade, agregado na sessão pela `agreg` da configuração
  - controles B e C do TCP (§5): os HB gerados com eles só são avaliados, nas configurações
    com `controles` (variante "HB-...@fundo" e "HB-...@cortar"); ficam fora dos cenários
  - baseline_melhor: cada feature do núcleo vira um baseline; com 2 variantes, escolhe a
    de maior resumo no cenário do `criterio` e mede na terceira (coluna `feature`);
    os híbridos usam a escolhida com as 3 variantes, como no RF

Saídas em experimentos/resultados/50_grade/: metricas.csv.gz (uma linha por
configuração, seed e variante), por_prova.csv.gz (fração acima do limiar por
classe real e prova, nos one-class e baselines: mostra se o detector acusa a
prova, decisão "prova"), por_fold.csv.gz (detecção com o limiar da seed e AUC,
por fold: entrada do teste corrigido da decisão "diferença", §2), configuracoes.csv e resumo.csv (média das seeds e os
três cenários em três resultados: sem, com e só híbridos). --sintetico escreve
em 50_grade_sintetico/.

Rodar: python experimentos/50_grade.py [--sintetico | --carga]

--carga (antes do pré-registro, DC51): checagem de carga em dado real, sem detector.
  1. estrutura: cada configuração encontra as suas sessões, colunas e híbridos nas
     tabelas reais (carga.csv, uma linha por configuração, coluna `problema`); e quantos
     híbridos de cada variante caem no teste em cada seed (folds.csv)
  2. tempo: as mesmas tabelas com os valores das features trocados por ruído (o detector
     nunca vê um valor real), uma amostra de configurações por estrato com 1 seed;
     estima a duração da grade (tempo.csv). Métricas do ruído são descartadas.
  Saídas em experimentos/resultados/50_grade_carga/.
"""

import multiprocessing
import os
import sys
import time

import numpy as np
import pandas as pd

import comum

DIR_FEATURES = comum.DIR_RESULTADOS / "23_features"
VERSAO_HIBRIDOS = "conexao_sem_fundo"            # receptores sem o fundo (principal, DC49)
VERSAO_HIBRIDOS_COM_FUNDO = "conexao_distancia"  # receptores com o fundo (§7 atalho 9)
# controles B e C do TCP (§5, DC46), só HB e só avaliação, nas configurações com `controles`
# (decisão "atalhos", parte 3): variante e sessão ganham o sufixo "@<controle>"
VERSOES_CONTROLE = {"fundo": "fundo_sem_fundo", "cortar": "cortar_sem_fundo"}
D = {}  # tabelas compartilhadas com os processos filhos


def filtrar(t, c):
    m = (t["dado"] == c["dado"]) & (t["segmentacao"] == c["segmentacao"])
    m &= t["tau"].isna() if c["tau"] is None else t["tau"] == c["tau"]
    return t[m]


def colunas_a1(tab, c):
    if c["detector"] == "baseline":
        return [c["baseline"]]
    cols = comum.colunas_de(tab, c["familias"], bulk=c["bulk"])
    if c["trocar"]:
        a, b = c["trocar"]
        cols = [x.replace(a, b, 1) if x.startswith(a) else x for x in cols]
    return cols


def com_controle(h, controle):
    """HB de um controle B ou C, com sufixo na variante e na sessão para não colidir com o A."""
    h = h[h["variante"].str.startswith("HB-")].copy()
    h["variante"] = h["variante"] + "@" + controle
    h["sessao"] = h["sessao"] + "@" + controle
    return h


def tabelas(c):
    """Matriz das sessões reais, dos híbridos e as colunas de uma configuração."""
    r, h, cols = _tabelas(c)
    if len(h) and not c.get("controles"):
        h = h[~h["variante"].str.contains("@", regex=False)]
    return r, h, cols


def _tabelas(c):
    if c["eixo"] == "A1":
        r = filtrar(D["a1"], c)
        r = r[r["tratamento"] == c["tratamento"]].set_index("sessao")
        h = D["hib"]
        # atalho 10: híbridos extraídos sem as colunas dele (§4.6), então ele roda só nos reais (DC51)
        if len(h) and c["dado"] in ("corte", "corte_com_fundo") and c["nome"] != "atalho10":
            h = filtrar(h, c)
            h = h[(h["tratamento"] == c["tratamento"]) & (h["serie"] == c["serie"])].set_index("sessao")
        else:
            h = h.iloc[0:0].set_index("sessao")
        return r, h, colunas_a1(r, c)
    cic = "sem_dup" if c["segmentacao"] == "flow" else "pagina"
    r = D["a2"]
    r = filtrar(r, c)
    r = r[r["cic"] == cic].set_index("sessao")
    h = filtrar(D["a2hib"], c) if len(D["a2hib"]) else D["a2hib"]
    h = h[(h["cic"] == cic) & (h["serie"] == c["serie"])].set_index("sessao") if len(h) else h.set_index("sessao")
    bulk = c["bulk"]
    return r, h, comum.colunas_a2(bulk)


def pontuar_sessao(pontuar, X_tr, y, X_te, agreg):
    """Score por linha de X_te; no A2, agregado por sessão."""
    s = pd.Series(pontuar(X_tr, y, X_te), index=X_te.index)
    if agreg is None:
        return s
    return s.groupby(level=0).mean() if agreg == "media" else s.groupby(level=0).max()


def uma_rodada(c, seed, r, h, cols, pontuar, treinar_com):
    """Scores fora da amostra: reais + híbridos do fold (treinar_com = variantes de bot no treino)."""
    cat = D["cat"]
    fold = comum.folds(cat, seed)
    linhas = []
    for k in range(comum.K_FOLDS):
        no_teste = set(fold.index[fold == k])
        sess_tr = cat.index[(fold != k) & ((cat["tipo"] == "humano") | cat["variante"].isin(treinar_com))]
        X_tr = r.loc[r.index.isin(sess_tr), cols]
        y = (cat.loc[X_tr.index, "tipo"] == "bot").astype(int)
        X_te = r.loc[r.index.isin(no_teste), cols]
        if len(h):
            hk = h[h["receptor"].isin(no_teste) & h["doador"].isin(no_teste)]
            X_te = pd.concat([X_te, hk[cols]])
        s = pontuar_sessao(pontuar, X_tr, y, X_te, c["agreg"])
        for sessao, v in s.items():
            if sessao in cat.index:
                linhas.append((sessao, cat.at[sessao, "tipo"], cat.at[sessao, "variante"], k, v))
            else:
                linhas.append((sessao, "hibrido", h.loc[[sessao], "variante"].iloc[0], k, v))
    return pd.DataFrame(linhas, columns=["sessao", "tipo", "variante", "fold", "score"])


def por_prova(c, seed, oof):
    """Fração acima do limiar por classe e prova, com o mesmo limiar do FPR."""
    t = comum.limiar_fpr(oof.loc[oof["tipo"] == "humano", "score"].to_numpy())
    x = oof[oof["tipo"] != "hibrido"]
    g = (x["score"] > t).groupby([x["tipo"], x["sessao"].map(D["cat"]["prova"])]).mean()
    return [dict(id=c["id"], seed=seed, tipo=a, prova=b, acima=v) for (a, b), v in g.items()]


def rodar_config(c):
    r, h, cols = tabelas(c)
    assert set(cols) <= set(r.columns), c
    linhas, provas, por_fold = [], [], []
    for seed in D["seeds"]:
        def guardar(m, so=None, **extra):
            for v in m["deteccao"]:
                if so is None or v in so:
                    linhas.append(dict(id=c["id"], seed=seed, variante=v, deteccao=m["deteccao"][v], auc=m["auc"][v],
                                       fpr=m["fpr_realizado"], limiar=m["limiar"], **extra))
                    # por fold, para o teste corrigido (decisão "diferença", §2)
                    por_fold.extend(dict(id=c["id"], seed=seed, fold=k, variante=v, deteccao=d,
                                         auc=m["auc_fold"][v].get(k)) for k, d in m["deteccao_fold"][v].items())
        if c["detector"] == "baseline_melhor":
            mets = {col: comum.metricas(uma_rodada(c, seed, r, h, [col], comum.pontuar_baseline, ()))
                    for col in cols}
            def melhor(vistas):
                """Maior resumo no cenário do critério; empate pela AUC média nas vistas, depois pela ordem."""
                def chave(col):
                    m = mets[col]
                    return (comum.resumo_cenarios({v: m["deteccao"][v] for v in vistas})[c["criterio"]],
                            np.mean([m["auc"][v] for v in vistas]))
                return max(cols, key=chave)
            for vistas, fora in comum.variantes_de_fora():
                f = melhor(vistas)
                guardar(mets[f], so=(fora,), feature=f)
            if len(h):  # híbridos: a feature escolhida com as 3 variantes reais, como no RF
                f = melhor(comum.VARIANTES)
                guardar(mets[f], so=tuple(set(h["variante"])), feature=f)
        elif c["detector"] == "baseline":
            oof = uma_rodada(c, seed, r, h, cols, comum.pontuar_baseline, ())
            guardar(comum.metricas(oof))
            provas += por_prova(c, seed, oof)
        elif c["detector"] == comum.SUPERVISIONADO:
            p = comum.pontuador(c["detector"], seed)
            for vistas, fora in comum.variantes_de_fora():
                guardar(comum.metricas(uma_rodada(c, seed, r, h.iloc[0:0], cols, p, vistas)), so=(fora,))
            guardar(comum.metricas(uma_rodada(c, seed, r, h, cols, p, comum.VARIANTES)),
                    so=tuple(set(h["variante"])) if len(h) else ())
        else:
            oof = uma_rodada(c, seed, r, h, cols, comum.pontuador(c["detector"], seed), ())
            guardar(comum.metricas(oof))
            provas += por_prova(c, seed, oof)
    return linhas, provas, por_fold


def resumir(met, cfg):
    """Média por variante nas seeds e os três cenários nos três resultados do §5."""
    medias = met.groupby(["id", "variante"])[["deteccao", "auc"]].mean().reset_index()
    linhas = []
    for i, g in medias.groupby("id"):
        det = dict(zip(g["variante"], g["deteccao"]))
        det = {v: x for v, x in det.items() if "@" not in v}  # controles B e C: só na tabela por variante
        reais = {v: x for v, x in det.items() if v in comum.VARIANTES}
        hib = {v: x for v, x in det.items() if v not in comum.VARIANTES}
        for nome, d in (("sem_hibridos", reais), ("com_hibridos", det), ("so_hibridos", hib)):
            if d and (nome == "sem_hibridos" or comum.PESOS_HIBRIDOS is not None):
                linhas.append(dict(id=i, resultado=nome, **comum.resumo_cenarios(d)))
    return pd.DataFrame(linhas)


def tabelas_sinteticas(cat):
    """Dado inventado com as colunas reais: bots diferem só na F3, para testar o caminho.

    Esperado: F3 e A2 acusam bots e BH e não acusam HB nem embaralhado; F1 sozinha não acusa ninguém."""
    rng = np.random.default_rng(0)
    cab = pd.read_csv(DIR_FEATURES / "features.csv.gz", nrows=0).columns.tolist()
    pares = pd.read_csv(comum.DIR_RESULTADOS / "31_hibridos" / "pares.csv")
    def linhas(nomes, f3_bot):
        n = len(nomes)
        d = {c: np.exp(rng.normal(size=n)) for c in cab if c.startswith(("f1_", "f2_", "f3_", "f4_", "f5_"))}
        for c in d:
            if c.startswith("f3_"):
                d[c] = d[c] * np.exp(6 * f3_bot)
        return pd.DataFrame({"sessao": nomes, "dado": "corte", "segmentacao": "oraculo", "tau": np.nan,
                             "tratamento": "bruta", **d})
    a1 = linhas(list(cat.index), (cat["tipo"] == "bot").to_numpy())
    hib = linhas([f"{t}__{a}__{b}" for t, a, b in zip(pares["tipo"], pares["receptor"], pares["doador"])],
                 (pares["tipo"] == "BH").to_numpy())
    hib = hib.assign(serie="pausa_carga", tipo="hibrido", variante=pares["tipo"].to_numpy(),
                     receptor=pares["receptor"].to_numpy(), doador=pares["doador"].to_numpy())

    def unidades(base):
        u = base[["sessao"]].loc[base.index.repeat(5)].reset_index(drop=True)
        return u.assign(**{c: np.exp(rng.normal(size=len(u))) for c in comum.COLUNAS_S2C_A2},
                        dado="corte", segmentacao="flow", tau=np.nan, cic="sem_dup")
    a2 = unidades(a1)
    a2["pkts"] = a2["pkts"] * np.exp(6 * a2["sessao"].map(cat["tipo"] == "bot").to_numpy())
    a2h = unidades(hib).merge(hib[["sessao", "serie", "variante", "receptor", "doador"]], on="sessao")
    a2h["pkts"] = a2h["pkts"] * np.exp(6 * (a2h["variante"] == "BH").to_numpy())
    # controles B e C: cópias dos HB (devem dar a mesma detecção que o A)
    hib = pd.concat([hib] + [com_controle(hib, k) for k in VERSOES_CONTROLE], ignore_index=True)
    a2h = pd.concat([a2h] + [com_controle(a2h, k) for k in VERSOES_CONTROLE], ignore_index=True)
    return a1, hib, a2, a2h


def carregar_reais():
    D["a1"] = pd.read_csv(DIR_FEATURES / "features.csv.gz", low_memory=False)
    D["a2"] = pd.read_csv(DIR_FEATURES / "a2.csv.gz", low_memory=False)
    ler = lambda nome, v, dado: pd.read_csv(DIR_FEATURES / f"{nome}_{v}.csv.gz", low_memory=False).assign(dado=dado)
    D["hib"] = pd.concat([ler("hibridos", VERSAO_HIBRIDOS, "corte"),
                          ler("hibridos", VERSAO_HIBRIDOS_COM_FUNDO, "corte_com_fundo")]
                         + [com_controle(ler("hibridos", v, "corte"), k) for k, v in VERSOES_CONTROLE.items()],
                         ignore_index=True)
    D["a2hib"] = pd.concat([ler("a2_hibridos", VERSAO_HIBRIDOS, "corte"),
                            ler("a2_hibridos", VERSAO_HIBRIDOS_COM_FUNDO, "corte_com_fundo")]
                           + [com_controle(ler("a2_hibridos", v, "corte"), k) for k, v in VERSOES_CONTROLE.items()],
                           ignore_index=True)
    for k in ("a1", "a2", "hib", "a2hib"):
        D[k] = D[k].copy()  # desfragmenta depois do assign/concat (só memória, não muda valor)


# ---------------------------------------------------------------------------
# --carga: checagem antes do pré-registro, sem detector em valor real (DC51)
# ---------------------------------------------------------------------------

PREFIXOS_FEATURE = ("f1", "f2", "f3", "f4", "f5", "atalho9", "atalho10", "sens")
HIB_BASE = ("BH", "HB-constante", "HB-gamma_lognormal", "HB-poisson", "embaralhado")


def esperado_hibridos(c):
    """Variantes híbridas que a configuração deve ter (§5): só no dado com corte."""
    if c["eixo"] == "A1" and (c["dado"] not in ("corte", "corte_com_fundo") or c["nome"] == "atalho10"):
        return set()
    v = set(HIB_BASE)
    if c.get("controles"):
        v |= {f"{x}@{k}" for x in HIB_BASE if x.startswith("HB-") for k in VERSOES_CONTROLE}
    return v


def checar_config(c, ref):
    """Uma linha da carga.csv: o que a configuração encontra nas tabelas reais."""
    cat = D["cat"]
    r, h, cols = tabelas(c)
    prob = []
    sess = set(r.index)
    if sess != set(cat.index):
        prob.append(f"sessões: {len(sess)} de {len(cat)}")
    if c["eixo"] == "A1" and not r.index.is_unique:
        prob.append("sessão repetida")
    if not cols:
        prob.append("sem colunas")
    falta = [x for x in cols if x not in r.columns]
    if falta:
        prob.append(f"colunas faltando: {falta[:5]}")
    ok = [x for x in cols if x in r.columns]
    so_nan = [x for x in ok if r[x].isna().all()]
    if so_nan:
        prob.append(f"colunas só NaN: {so_nan[:5]}")
    X = r[ok]
    linhas_nan = int(X.isna().all(axis=1).groupby(level=0).all().sum()) if ok else 0
    if linhas_nan:
        prob.append(f"{linhas_nan} sessões sem nenhum valor")
    esp = esperado_hibridos(c)
    var = set(h["variante"]) if len(h) else set()
    if var != esp:
        prob.append(f"híbridos: faltam {sorted(esp - var)}, sobram {sorted(var - esp)}")
    n_var = h.reset_index().groupby("variante")["sessao"].nunique().to_dict() if len(h) else {}
    dif = {v: (n, ref.get(v)) for v, n in n_var.items() if n != ref.get(v)}
    if dif:
        prob.append(f"híbridos por variante diferem da referência: {dif}")
    h_so_nan, h_falta = [], []
    if len(h):
        h_falta = [x for x in cols if x not in h.columns]
        h_so_nan = [x for x in cols if x in h.columns and h[x].isna().all()]
        if h_falta:
            prob.append(f"colunas faltando nos híbridos: {h_falta[:5]}")
        if h_so_nan:
            prob.append(f"colunas só NaN nos híbridos: {h_so_nan[:5]}")
        fora = set(h["receptor"]) - set(cat.index) | set(h["doador"]) - set(cat.index)
        if fora:
            prob.append(f"receptor/doador fora do catálogo: {sorted(fora)[:3]}")
    return dict(id=c["id"], nome=c["nome"], eixo=c["eixo"], detector=c["detector"], dado=c["dado"],
                segmentacao=c["segmentacao"], tau=c["tau"], tratamento=c["tratamento"],
                familias="+".join(c["familias"]), agreg=c["agreg"], n_linhas=len(r), n_sessoes=len(sess),
                n_colunas=len(cols), frac_nan=float(X.isna().to_numpy().mean()) if ok else np.nan,
                n_hibridos=sum(n_var.values()), variantes_hib=len(var), problema="; ".join(prob))


def folds_hibridos(cat):
    """Quantos híbridos de cada variante caem no teste (receptor e doador no mesmo fold), por seed."""
    h = D["hib"]
    h = h[(h["dado"] == "corte") & (h["segmentacao"] == "oraculo") & (h["tratamento"] == "bruta")]
    h = h[["sessao", "variante", "receptor", "doador"]].drop_duplicates("sessao")
    linhas = []
    for seed in comum.SEEDS:
        f = comum.folds(cat, seed)
        mesmo = h["receptor"].map(f) == h["doador"].map(f)
        for v, n in h[mesmo].groupby("variante").size().items():
            linhas.append(dict(seed=seed, variante=v, no_teste=n, total=(h["variante"] == v).sum()))
    return pd.DataFrame(linhas)


def trocar_por_ruido():
    """Valores das features viram ruído lognormal; metadados (sessão, variante, receptor) ficam."""
    rng = np.random.default_rng(0)
    for k in ("a1", "hib"):
        for col in [x for x in D[k].columns if x.split("_")[0] in PREFIXOS_FEATURE]:
            D[k][col] = np.exp(rng.normal(size=len(D[k])))
    for k in ("a2", "a2hib"):
        for col in comum.COLUNAS_S2C_A2:
            D[k][col] = np.exp(rng.normal(size=len(D[k])))


def cronometrar(c):
    t0 = time.perf_counter()
    rodar_config(c)
    return c["id"], time.perf_counter() - t0


def estrato(c):
    tem_hib = bool(esperado_hibridos(c))
    return (c["eixo"], c["detector"], c["segmentacao"] == "flow", tem_hib, bool(c.get("controles")))


def carga(cat):
    cfg = comum.configuracoes()
    saida = comum.DIR_RESULTADOS / "50_grade_carga"
    saida.mkdir(parents=True, exist_ok=True)
    carregar_reais()
    h0 = D["hib"]
    h0 = h0[(h0["dado"] == "corte") & (h0["segmentacao"] == "oraculo") & (h0["tratamento"] == "bruta")]
    ref = h0.groupby("variante")["sessao"].nunique().to_dict()
    print("referência de híbridos por variante (corte, oráculo, bruta):", ref, flush=True)

    t0 = time.perf_counter()
    tab = pd.DataFrame([checar_config(c, ref) for c in cfg])
    tab.to_csv(saida / "carga.csv", index=False, float_format="%.4f")
    ruins = tab[tab["problema"] != ""]
    print(f"\n1. estrutura: {len(cfg)} configurações em {time.perf_counter() - t0:.0f} s; "
          f"{len(ruins)} com problema", flush=True)
    if len(ruins):
        print(ruins.groupby("problema")["id"].agg(["count", "min"]).to_string(), flush=True)
    fh = folds_hibridos(cat)
    fh.to_csv(saida / "folds.csv", index=False)
    print("\nhíbridos no teste por seed (mín e máx entre as 20 seeds):\n"
          + fh.groupby("variante")["no_teste"].agg(["min", "max"]).to_string(), flush=True)

    trocar_por_ruido()
    D["seeds"] = comum.SEEDS[:1]
    rng = np.random.default_rng(0)
    grupos = pd.Series([estrato(c) for c in cfg])
    amostra = []
    for _, idx in grupos.groupby(grupos).groups.items():
        amostra += list(rng.choice(list(idx), size=min(2, len(idx)), replace=False))
    print(f"\n2. tempo: {len(amostra)} configurações de {grupos.nunique()} estratos, 1 seed, ruído", flush=True)
    os.environ.setdefault("OMP_NUM_THREADS", "1")
    n_cpu = os.cpu_count() or 2
    t0 = time.perf_counter()
    with multiprocessing.Pool(n_cpu) as pool:
        tempos = dict(pool.imap_unordered(cronometrar, [cfg[i] for i in amostra]))
    parede = time.perf_counter() - t0
    t = pd.DataFrame({"id": list(tempos), "s_por_seed": list(tempos.values())})
    t["estrato"] = t["id"].map(lambda i: str(estrato(cfg[i])))
    media = t.groupby("estrato")["s_por_seed"].mean()
    est = pd.Series([media[str(estrato(c))] * len(comum.SEEDS) for c in cfg])
    t.to_csv(saida / "tempo.csv", index=False, float_format="%.3f")
    print(t.groupby("estrato")["s_por_seed"].mean().sort_values(ascending=False).round(2).to_string())
    print(f"\namostra: {parede:.0f} s de parede com {n_cpu} processos")
    print(f"grade estimada: {est.sum() / 3600:.1f} h de CPU; com {n_cpu} processos, ~{est.sum() / n_cpu / 3600:.1f} h "
          f"(configuração mais longa ~{est.max() / 60:.0f} min)")
    nucleo = est[[c["nome"] == "nucleo" for c in cfg]].sum()
    print(f"só o núcleo: ~{nucleo / n_cpu / 3600:.1f} h com {n_cpu} processos")


def main():
    sintetico = "--sintetico" in sys.argv
    cat = comum.catalogo()
    D["cat"] = cat
    if "--carga" in sys.argv:
        return carga(cat)
    if not sintetico and not comum.PRE_REGISTRO:
        sys.exit("dado real só depois do commit de pré-registro (comum.PRE_REGISTRO, protocolo §6)")
    if sintetico:
        D["a1"], D["hib"], D["a2"], D["a2hib"] = tabelas_sinteticas(cat)
        D["seeds"] = comum.SEEDS[:3]
        cfg = [c for c in comum.configuracoes() if c["nome"] == "nucleo" and c["tratamento"] == "bruta" and
               (c["segmentacao"] == "flow" or (c["segmentacao"] == "oraculo" and c["familias"] in (("f1",), ("f3",))
                                               and c["detector"] != "baseline")
                or (c["segmentacao"] == "oraculo" and c["detector"] == "baseline_melhor"))]
        saida = comum.DIR_RESULTADOS / "50_grade_sintetico"
    else:
        carregar_reais()
        D["seeds"] = comum.SEEDS
        cfg = comum.configuracoes()
        saida = comum.DIR_RESULTADOS / "50_grade"
    os.environ.setdefault("OMP_NUM_THREADS", "1")
    with multiprocessing.Pool(os.cpu_count() or 2) as pool:
        partes, provas, folds_l = [], [], []
        for i, (ls, ps, fs) in enumerate(pool.imap_unordered(rodar_config, cfg), 1):
            partes += ls
            provas += ps
            folds_l += fs
            if i % 20 == 0 or i == len(cfg):
                print(f"{i} de {len(cfg)} configurações", flush=True)
    met = pd.DataFrame(partes)
    saida.mkdir(parents=True, exist_ok=True)
    met.to_csv(saida / "metricas.csv.gz", index=False, float_format="%.6f")
    pd.DataFrame(provas).to_csv(saida / "por_prova.csv.gz", index=False, float_format="%.4f")
    pd.DataFrame(folds_l).to_csv(saida / "por_fold.csv.gz", index=False, float_format="%.6f")
    pd.DataFrame(cfg).to_csv(saida / "configuracoes.csv", index=False)
    resumir(met, cfg).to_csv(saida / "resumo.csv", index=False, float_format="%.6f")
    print(f"{len(met)} linhas em {saida.relative_to(comum.RAIZ)}/")
    if sintetico:
        x = met.merge(pd.DataFrame(cfg)[["id", "eixo", "detector", "familias", "agreg"]].fillna("-"), on="id")
        x["familias"] = x["familias"].astype(str)
        print(x.pivot_table(index=["eixo", "familias", "agreg", "detector"], columns="variante",
                            values="deteccao").round(2).to_string())


if __name__ == "__main__":
    main()
