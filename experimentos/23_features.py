#!/usr/bin/env python3
"""23_features.py: F2, extração das famílias de features (por enquanto, só a F1)

Implementa docs/protocolo-experimental.md §4.6 (o que o 23 gera), com §1.1
(tentativa), §1.2 (corte do resumo), §4.3 (segmentação) e §7 (versões com
atalho). F2 a F5 entram depois das decisões que faltam (roadmap F2).

Combinações (§4.6): dado × segmentação × tratamento, menos a janela com oráculo = 76.
  dado          corte (principal), sem_corte (§1.2), janela (pcap da coleta inteiro, §7 atalho 2)
  segmentação   oraculo (paginas.csv do 20_paginas.py); gap com τ em TAUS, só pacotes
                com payload; gap_todos, a mesma lista de τ com todos os pacotes (§7 atalho 5)
  tratamento    bruta e normalizada (§4.5)

F1, timing de página, sobre a série de pausas de uma sessão, em ordem:
  série         pausa_carga com X = 3 s (comum.fim_da_carga), colunas f1_*
  sensibilidade pausa_carga com X = 2 e 5 s, colunas sens_x2_f1_* e sens_x5_f1_*
  atalho 9      pausa do último pacote com payload, colunas atalho9_f1_*
Os prefixos fora de f1_ ficam fora do filtro por família (§4.6) de propósito.

Página e pausa:
  oráculo  cada página do paginas.csv com fim conhecido (completa); a sequência
           é o 303 que a abre e os pacotes servidor→cliente com payload até o
           303 seguinte, igual ao comum.pausas
  gap      dentro de cada pedaço contínuo do intervalo (os buracos do corte do
           resumo e da outra tentativa da 012_B separam pedaços), um intervalo
           > τ entre pacotes servidor→cliente marca página nova; a página vai
           até o primeiro pacote da seguinte ou até o fim do pedaço. A última
           página de um pedaço que acaba na borda do pcap (004_A, 011_A_b1) sai,
           como a página incompleta no oráculo. Na janela o pedaço é o pcap inteiro.
  A carga e as pausas usam só pacotes com payload em toda segmentação (§4.6);
  na gap_todos só a fronteira usa os pacotes vazios.

Por construção a F1 é igual na bruta e na normalizada: a pausa já é definida
só com pacotes com payload. As duas linhas existem para o formato longo servir
a todas as famílias.

Features (§4.6), NaN quando indefinidas: média, mediana, mínimo, p10, p25, p75,
p90, máximo; CV (ddof = 1), IQR/mediana, burstiness; memória (Pearson entre
pausas seguidas); SampEn m = 1 e 2, r = 0,2 × σ (Richman & Moorman 2000);
média e desvio do log.

Checagens: a série do oráculo no corte é a do comum.pausas; a F1 com a pausa
bate com as features do 25_testes_pausa.py; SampEn contra uma implementação
direta; número de pausas e NaN por segmentação (medida, sem comparar classes).

Saída: experimentos/resultados/23_features/features.csv, uma linha por sessão e combinação.

Rodar: python experimentos/23_features.py
"""

import warnings

import numpy as np
import pandas as pd

import comum

DIR_SAIDA = comum.DIR_RESULTADOS / "23_features"
DIR_PAGINAS = comum.DIR_RESULTADOS / "20_paginas"

DADOS = ("corte", "sem_corte", "janela")
TAUS = (0.5, 1.0, 2.0, 3.0, 5.0, 10.0)
TRATAMENTOS = ("bruta", "normalizada")
SERIES_F1 = {  # prefixo da coluna: (medida, X)
    "f1_": ("pausa_carga", comum.X_CARGA),
    "sens_x2_f1_": ("pausa_carga", 2.0),
    "sens_x5_f1_": ("pausa_carga", 5.0),
    "atalho9_f1_": ("pausa", None),
}
NOMES_F1 = ("media", "mediana", "minimo", "p10", "p25", "p75", "p90", "maximo",
            "cv", "iqr_mediana", "burstiness", "memoria", "sampen_m1", "sampen_m2",
            "log_media", "log_desvio")


def segmentacoes(dado):
    out = [] if dado == "janela" else [("oraculo", np.nan)]
    return out + [("gap", t) for t in TAUS] + [("gap_todos", t) for t in TAUS]


# ---------------------------------------------------------------------------
# Páginas e pausas
# ---------------------------------------------------------------------------

def tempos_s2c(pcap):
    """Tempos dos pacotes servidor→cliente, em ordem, e se cada um tem payload."""
    ps = [(p.t, p.n_payload > 0) for p in comum.pacotes(pcap) if p.s2c]
    t = np.array([p[0] for p in ps])
    o = np.argsort(t, kind="stable")
    return t[o], np.array([p[1] for p in ps], dtype=bool)[o]


def pedacos(paginas):
    """Pedaços contínuos do intervalo: (início, fim, termina na borda do pcap)."""
    out = []
    for p in paginas.itertuples():
        if out and out[-1][1] == p.t_ini:
            out[-1] = (out[-1][0], p.t_fim, not p.completa)
        else:
            out.append((p.t_ini, p.t_fim, not p.completa))
    return out


def paginas_gap(t, com_payload, peds, tau, todos):
    """(início, fim) das páginas achadas pelo limiar de gap τ."""
    ts = t if todos else t[com_payload]
    out = []
    for a, b, borda in peds:
        x = ts[(ts >= a) & (ts < b)]
        if not len(x):
            continue
        inicios = np.r_[x[0], x[1:][np.diff(x) > tau]]
        fins = np.r_[inicios[1:], b]
        n = len(inicios) - 1 if borda else len(inicios)
        out += list(zip(inicios[:n], fins[:n]))
    return out


def pausas(paginas, tp):
    """Pausas de cada página, uma coluna por série da F1.

    tp: tempos dos pacotes servidor→cliente com payload. A sequência de uma página
    é o início dela e os pacotes com payload até o fim (no oráculo o início já é
    o 303, que tem payload).
    """
    linhas = []
    for ini, fim in paginas:
        x = tp[(tp >= ini) & (tp < fim)]
        if not len(x) or x[0] > ini:
            x = np.r_[ini, x]
        linhas.append({pre: fim - (x[-1] if med == "pausa" else comum.fim_da_carga(x, xc))
                       for pre, (med, xc) in SERIES_F1.items()})
    return pd.DataFrame(linhas, columns=list(SERIES_F1))


# ---------------------------------------------------------------------------
# F1
# ---------------------------------------------------------------------------

def sampen(w, m):
    """Entropia amostral (Richman & Moorman 2000): N - m trechos nos dois
    comprimentos, sem casar um trecho consigo mesmo, distância de Chebyshev ≤ r,
    r = 0,2 × σ (ddof = 1). NaN sem casamento."""
    n = len(w)
    if n - m < 2:
        return np.nan
    r = 0.2 * np.std(w, ddof=1)
    cont = []
    for mm in (m, m + 1):
        tr = np.array([w[i:i + mm] for i in range(n - m)])
        d = np.abs(tr[:, None, :] - tr[None, :, :]).max(axis=2)
        cont.append(np.triu(d <= r, k=1).sum())
    b, a = cont
    return -np.log(a / b) if a > 0 and b > 0 else np.nan


def f1(w):
    w = np.asarray(w, dtype=float)
    n = len(w)
    out = dict.fromkeys(NOMES_F1, np.nan)
    if n == 0:
        return out
    assert (w > 0).all()
    q = np.quantile(w, [.1, .25, .5, .75, .9])
    out.update(media=w.mean(), mediana=q[2], minimo=w.min(), p10=q[0], p25=q[1],
               p75=q[3], p90=q[4], maximo=w.max(), iqr_mediana=(q[3] - q[1]) / q[2],
               log_media=np.log(w).mean(), sampen_m1=sampen(w, 1), sampen_m2=sampen(w, 2))
    if n >= 2:
        sd = w.std(ddof=1)
        out.update(cv=sd / w.mean(), burstiness=(sd - w.mean()) / (sd + w.mean()),
                   log_desvio=np.log(w).std(ddof=1))
    if n >= 3:
        with warnings.catch_warnings(), np.errstate(invalid="ignore", divide="ignore"):
            warnings.simplefilter("ignore", RuntimeWarning)
            out["memoria"] = np.corrcoef(w[:-1], w[1:])[0, 1]
    return out


# ---------------------------------------------------------------------------
# Extração
# ---------------------------------------------------------------------------

def extrair_sessao(r, pag_s):
    """Linhas da sessão (uma por combinação) e as pausas do oráculo no corte (checagem)."""
    linhas, oraculo_corte = [], None
    for dado in DADOS:
        if dado == "janela":
            t, cp = tempos_s2c(r["pcap"])
            pags_o, peds = None, [(t[0], np.nextafter(t[-1], np.inf), False)]
        else:
            t, cp = tempos_s2c(comum.DIR_FLUXOS / "pcap" / dado / f"{r['sessao']}.pcap")
            pags_o = (pag_s if dado == "sem_corte" else pag_s[pag_s["no_corte"]]).sort_values("k")
            peds = pedacos(pags_o)
        tp = t[cp]
        for seg, tau in segmentacoes(dado):
            if seg == "oraculo":
                pg = [(p.t_ini, p.t_fim) for p in pags_o.itertuples() if p.completa]
            else:
                pg = paginas_gap(t, cp, peds, tau, seg == "gap_todos")
            pz = pausas(pg, tp)
            if dado == "corte" and seg == "oraculo":
                oraculo_corte = pz
            feats = {"meta_n_pausas": len(pz)}
            for pre in SERIES_F1:
                feats.update({pre + k: v for k, v in f1(pz[pre].to_numpy()).items()})
            for trat in TRATAMENTOS:
                linhas.append(dict(sessao=r["sessao"], tipo=r["tipo"], variante=r["variante"],
                                   prova=r["prova"], dado=dado, segmentacao=seg, tau=tau,
                                   tratamento=trat, **feats))
    return linhas, oraculo_corte


def checar_sampen():
    """SampEn contra uma implementação direta em laço, em séries aleatórias."""
    def direta(w, m):
        n, r = len(w), 0.2 * np.std(w, ddof=1)
        b = a = 0
        for i in range(n - m):
            for j in range(i + 1, n - m):
                if max(abs(w[i + k] - w[j + k]) for k in range(m)) <= r:
                    b += 1
                    if abs(w[i + m] - w[j + m]) <= r:
                        a += 1
        return -np.log(a / b) if a and b else np.nan
    rng = np.random.default_rng(0)
    for _ in range(200):
        w = rng.lognormal(3, 0.8, rng.integers(3, 30))
        for m in (1, 2):
            x, y = sampen(w, m), direta(w, m)
            assert (np.isnan(x) and np.isnan(y)) or abs(x - y) < 1e-12, (w, m, x, y)
    print("SampEn: igual à implementação direta em 200 séries aleatórias (m = 1 e 2)")


def main():
    checar_sampen()
    cat = comum.catalogo()
    pag = pd.read_csv(DIR_PAGINAS / "paginas.csv")
    linhas, dif_max = [], 0.0
    for s in cat.index:
        r = cat.loc[s]
        ls, pz = extrair_sessao(r, pag[pag["sessao"] == s])
        linhas += ls
        ref = comum.pausas(s, pag)
        assert len(ref) == len(pz), s
        dif_max = max(dif_max, np.abs(ref["pausa_carga"].to_numpy() - pz["f1_"].to_numpy()).max(),
                      np.abs(ref["pausa"].to_numpy() - pz["atalho9_f1_"].to_numpy()).max())
    df = pd.DataFrame(linhas)
    print(f"oráculo no corte contra comum.pausas: diferença máxima {dif_max:.2e} s (pausa_carga e pausa)")

    combos = df.groupby(["dado", "segmentacao", "tau", "tratamento"], dropna=False).ngroups
    assert combos == 76 and len(df) == 76 * len(cat), (combos, len(df))
    cols = [c for c in df.columns if c.startswith(tuple(SERIES_F1))]
    a = df[df["tratamento"] == "bruta"][cols].to_numpy()
    b = df[df["tratamento"] == "normalizada"][cols].to_numpy()
    assert np.array_equal(a, b, equal_nan=True)
    print(f"{len(df)} linhas = 76 combinações × {len(cat)} sessões; {len(cols)} colunas de F1; "
          f"F1 igual na bruta e na normalizada")

    # mesma F1 preliminar do 25 (com a pausa, oráculo, corte)
    red = pd.read_csv(comum.DIR_RESULTADOS / "25_testes_pausa" / "redundancia.csv")
    red = red[red["medida"] == "pausa"].set_index("sessao")
    o = df[(df["dado"] == "corte") & (df["segmentacao"] == "oraculo") & (df["tratamento"] == "bruta")]
    o = o.set_index("sessao").loc[red.index]
    dif = max(np.nanmax(np.abs(o[f"atalho9_f1_{k}"] - red[k])) for k in
              ("mediana", "cv", "p90", "maximo", "burstiness", "memoria"))
    print(f"atalho9_f1 contra o 25_testes_pausa.py (mediana, cv, p90, máximo, burstiness, memória): "
          f"diferença máxima {dif:.2e}")

    print("\nnúmero de pausas por sessão (p10 / mediana / p90) e NaN da SampEn m = 1 / m = 2, versão corte, bruta")
    v = df[(df["dado"] == "corte") & (df["tratamento"] == "bruta")]
    for (seg, tau), g in v.groupby(["segmentacao", "tau"], dropna=False, sort=False):
        nome = seg if seg == "oraculo" else f"{seg} τ={tau:g}"
        partes = []
        for tipo, gt in g.groupby("tipo", sort=False):
            n = gt["meta_n_pausas"]
            partes.append(f"{tipo} {np.quantile(n, .1):.0f}/{n.median():.0f}/{np.quantile(n, .9):.0f}, "
                          f"NaN {gt['f1_sampen_m1'].isna().mean():.0%}/{gt['f1_sampen_m2'].isna().mean():.0%}")
        print(f"  {nome:16s} " + "; ".join(partes))
    print("\nNaN por coluna da F1 (versão corte, oráculo):")
    nan = o[[c for c in df.columns if c.startswith("f1_")]].isna().sum()
    print("  " + (", ".join(f"{k} {n}" for k, n in nan[nan > 0].items()) or "nenhum"))

    DIR_SAIDA.mkdir(parents=True, exist_ok=True)
    df.to_csv(DIR_SAIDA / "features.csv", index=False, float_format="%.6g")
    print(f"\nsaída em {(DIR_SAIDA / 'features.csv').relative_to(comum.RAIZ)}")


if __name__ == "__main__":
    main()
