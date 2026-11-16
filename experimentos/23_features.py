#!/usr/bin/env python3
"""23_features.py: F2, extração das famílias de features F1 a F5 e da tabela por flow (A2)

Implementa docs/protocolo-experimental.md §4.6 (o que o 23 gera), com §1.1
(tentativa), §1.2 (corte do resumo), §4.3 (segmentação), §4.5 (bruta e
normalizada) e §7 (versões com atalho).

Combinações (§4.6): dado × segmentação × tratamento, menos a janela com oráculo = 102.
  dado          corte (principal), sem_corte (§1.2), janela (pcap da coleta inteiro, §7 atalho 2),
                os três sem o tráfego de fundo; corte_com_fundo (o corte com ele, §7 atalho 9, DC49)
  segmentação   oraculo (paginas.csv do 20_paginas.py); gap com τ em TAUS, só pacotes
                com payload; gap_todos, a mesma lista de τ com todos os pacotes (§7 atalho 5)
  tratamento    bruta (todos os pacotes servidor→cliente) e normalizada (só os com payload)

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

Famílias (prefixo da coluna = família, §4.6; NaN quando indefinida):
  F1 f1_*   timing de página, sobre a pausa_carga (X = 3 s); sensibilidade em
            sens_x2_f1_* e sens_x5_f1_*, atalho 9 (pausa do último pacote) em
            atalho9_f1_*. Igual na bruta e na normalizada, por construção.
  F2 f2_*   timing de pacote: intervalos entre pacotes servidor→cliente seguidos,
            dentro de cada pedaço (o intervalo que atravessa um buraco sai).
            Não depende da segmentação.
  F3 f3_*   estrutura de cada página (pacotes, bytes de payload, duração da
            carga, conexões), resumida por sessão, e o número de páginas.
            Depende da segmentação.
  F4 f4_*   totais da sessão: duração, pacotes, bytes, conexões e taxas. Não
            depende da segmentação.
  F5 f5_*   média e desvio, por sessão, das colunas servidor→cliente do
            CICFlowMeter (COLUNAS_S2C), lidas pela src_ip (§1), na versão sem a
            contagem dupla do primeiro pacote (CIC_SEM_DUP; a original em
            atalho10_f5_*, §7 atalho 10). Na normalizada, sobre as unidades por
            página do A2 (decisão "a2norm", opção A), calculadas por colunas_s2c,
            conferida contra o CICFlowMeter conexão a conexão.
  meta_*    não é feature (número de pausas, para entender os NaN).

Listas fechadas pelo autor na ficha de decisões (DC44, §4.6; o passo 0 só pode
acrescentar):
  F2: NOMES_F2 e F2_FRAC; Hurst por DFA e por R/S, em código próprio
  F3: NOMES_F3; conexões só na bruta, CONEXOES_NA_NORMALIZADA
  F4: totais e taxas
  F5 e A2: COLUNAS_S2C, só o lado servidor→cliente, sem a contagem dupla

Tabela do A2 (a2.csv.gz): coluna cic = "sem_dup" ou "original" para os flows do
CICFlowMeter (bruta) e "pagina" para as unidades por página da normalizada, uma
por página em cada segmentação.

Checagens: a série do oráculo no corte e no corte_com_fundo é a do
comum.pausas; sem o fundo, a pausa do atalho 9 coincide com a pausa_carga; a F1
com a pausa (corte_com_fundo) bate com as features do 25_testes_pausa.py; SampEn contra uma implementação
direta; Hurst em séries com resposta conhecida; SampEn, DFA e R/S contra o
nolds, quando ele está no ambiente (só para esta checagem, fora do
requirements.txt); colunas_s2c contra o CICFlowMeter, conexão a conexão, com e
sem a contagem dupla; número de pausas e NaN por segmentação (medida, sem
comparar classes).

Híbridos (--hibridos): a mesma extração sobre os pcaps do 31_hibridos.py --pcaps,
só na versão corte (dado = corte nas versões *_sem_fundo, de receptores sem o
fundo; corte_com_fundo nas outras), nas 13 segmentações e nos 2 tratamentos, sem o atalho 10. A
linha do híbrido traz tipo = "hibrido", variante = tipo do par (HB-*, BH,
embaralhado) e as colunas serie, receptor e doador. Checagem: cada sessão
reconstruída com as próprias esperas ("identidade") dá as features da sessão real.

Saídas em experimentos/resultados/23_features/: features.csv.gz (uma linha por
sessão e combinação) e a2.csv.gz; com --hibridos, hibridos_<versão>.csv.gz e
a2_hibridos_<versão>.csv.gz (fora do git).

Rodar: python experimentos/23_features.py [--hibridos [--versao V1,V2]]
"""

import multiprocessing
import os
import sys
import warnings

import numpy as np
import pandas as pd

import comum

DIR_SAIDA = comum.DIR_RESULTADOS / "23_features"
DIR_PAGINAS = comum.DIR_RESULTADOS / "20_paginas"
DIR_HIBRIDOS = comum.DIR_RESULTADOS / "31_hibridos"

DADOS = ("corte", "sem_corte", "janela", "corte_com_fundo")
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
F2_FRAC = (1.0, 3.0, 5.0)  # 3 s é o do R2; 1 e 5 s de sensibilidade (§4.2, limiares internos)
NOMES_F2 = ("media", "mediana", "p10", "p90", "p99", "maximo", "cv", "hurst_dfa", "hurst_rs") + \
    tuple(f"frac_gt_{x:g}" for x in F2_FRAC)
HURST_N_MIN = 96  # decisão "hurstn" (autor, DC49): 96 nas duas versões; o R2 usava 32
MEDIDAS_F3 = ("pacotes", "bytes", "carga", "conexoes")
RESUMOS_F3 = ("media", "mediana", "minimo", "p10", "p90", "maximo", "cv")
CONEXOES_NA_NORMALIZADA = False  # decisão "f3": contagem de conexões é o atalho 6 em estado puro
CIC_SEM_DUP = True  # decisão "duplicata": f5_* da versão corrigida, atalho10_f5_* da original (§7 atalho 10)
COLUNAS_S2C = {  # nome: (coluna fwd, coluna bwd); o lado servidor→cliente sai pela src_ip
    "pkts": ("tot_fwd_pkts", "tot_bwd_pkts"),
    "bytes": ("totlen_fwd_pkts", "totlen_bwd_pkts"),
    "pkt_len_max": ("fwd_pkt_len_max", "bwd_pkt_len_max"),
    "pkt_len_min": ("fwd_pkt_len_min", "bwd_pkt_len_min"),
    "pkt_len_mean": ("fwd_pkt_len_mean", "bwd_pkt_len_mean"),
    "pkt_len_std": ("fwd_pkt_len_std", "bwd_pkt_len_std"),
    "header_len": ("fwd_header_len", "bwd_header_len"),
    "iat_tot": ("fwd_iat_tot", "bwd_iat_tot"),
    "iat_max": ("fwd_iat_max", "bwd_iat_max"),
    "iat_min": ("fwd_iat_min", "bwd_iat_min"),
    "iat_mean": ("fwd_iat_mean", "bwd_iat_mean"),
    "iat_std": ("fwd_iat_std", "bwd_iat_std"),
    "psh_flags": ("fwd_psh_flags", "bwd_psh_flags"),
    "urg_flags": ("fwd_urg_flags", "bwd_urg_flags"),
    "init_win_byts": ("init_fwd_win_byts", "init_bwd_win_byts"),
    "seg_size_avg": ("fwd_seg_size_avg", "bwd_seg_size_avg"),
    "pkts_s": ("fwd_pkts_s", "bwd_pkts_s"),
    "byts_b_avg": ("fwd_byts_b_avg", "bwd_byts_b_avg"),
    "pkts_b_avg": ("fwd_pkts_b_avg", "bwd_pkts_b_avg"),
    "blk_rate_avg": ("fwd_blk_rate_avg", "bwd_blk_rate_avg"),
    "subflow_pkts": ("subflow_fwd_pkts", "subflow_bwd_pkts"),
    "subflow_byts": ("subflow_fwd_byts", "subflow_bwd_byts"),
}


def segmentacoes(dado):
    out = [] if dado == "janela" else [("oraculo", np.nan)]
    return out + [("gap", t) for t in TAUS] + [("gap_todos", t) for t in TAUS]


def quantis(w, nomes):
    return dict(zip(nomes, np.quantile(w, [float(n[1:]) / 100 for n in nomes])))


# ---------------------------------------------------------------------------
# Pacotes, pedaços e páginas
# ---------------------------------------------------------------------------

def pacotes_s2c(pcap):
    """Tempo, bytes de payload e conexão (código) dos pacotes servidor→cliente, em ordem de tempo."""
    ps = [(p.t, p.n_payload, p.cliente) for p in comum.pacotes(pcap) if p.s2c]
    o = np.argsort([p[0] for p in ps], kind="stable")
    codigos = {c: i for i, c in enumerate(dict.fromkeys(p[2] for p in ps))}
    return (np.array([ps[i][0] for i in o]), np.array([ps[i][1] for i in o]),
            np.array([codigos[ps[i][2]] for i in o]))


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
# F2
# ---------------------------------------------------------------------------

def hurst_rs(x):
    """Hurst por alcance reescalado, multi-escala: o mesmo cálculo do R2
    (scripts/feature_common.py na tag pre-estudo-comparativo), sem o arredondamento."""
    n = len(x)
    if n < HURST_N_MIN:
        return np.nan
    tamanhos = [s for s in (8, 16, 32, 64, 128, 256, 512) if s <= n // 2]
    logn, logrs = [], []
    for s in tamanhos:
        rs = []
        for i in range(n // s):
            seg = x[i * s:(i + 1) * s]
            y = np.cumsum(seg - seg.mean())
            if seg.std() > 0:
                rs.append((y.max() - y.min()) / seg.std())
        if rs:
            logn.append(np.log(s))
            logrs.append(np.log(np.mean(rs)))
    return np.polyfit(logn, logrs, 1)[0] if len(logn) >= 2 else np.nan


def hurst_dfa(x):
    """Expoente da análise de flutuação sem tendência (DFA-1): perfil = soma
    acumulada da série centrada; janelas sem sobreposição em 10 escalas
    logarítmicas de 4 a N/4; tendência linear tirada em cada janela; inclinação
    de log F(n) contra log n. Para ruído (a série de intervalos), α estima H."""
    n = len(x)
    if n < HURST_N_MIN:
        return np.nan
    y = np.cumsum(x - x.mean())
    escalas = np.unique(np.floor(np.logspace(np.log10(4), np.log10(n // 4), 10)).astype(int))
    logn, logf = [], []
    for s in escalas:
        k = n // s
        seg = y[:k * s].reshape(k, s)
        idx = np.arange(s)
        coef = np.polyfit(idx, seg.T, 1)
        resid = seg - (np.outer(coef[0], idx) + coef[1][:, None])
        f = np.sqrt(np.mean(resid ** 2))
        if f > 0:
            logn.append(np.log(s))
            logf.append(np.log(f))
    return np.polyfit(logn, logf, 1)[0] if len(logn) >= 2 else np.nan


def f2(iat):
    out = dict.fromkeys(NOMES_F2, np.nan)
    if len(iat) == 0:
        return out
    out.update(media=iat.mean(), maximo=iat.max(), hurst_dfa=hurst_dfa(iat), hurst_rs=hurst_rs(iat),
               **quantis(iat, ("p10", "p90", "p99")), mediana=np.median(iat),
               **{f"frac_gt_{x:g}": float(np.mean(iat > x)) for x in F2_FRAC})
    if len(iat) >= 2:
        out["cv"] = iat.std(ddof=1) / iat.mean()
    return out


def intervalos(t, peds):
    """Intervalos entre pacotes seguidos dentro de cada pedaço (nenhum atravessa um buraco)."""
    return np.concatenate([np.diff(t[(t >= a) & (t < b)]) for a, b, _ in peds] or [np.array([])])


# ---------------------------------------------------------------------------
# F3 e F4
# ---------------------------------------------------------------------------

def resumo(v, nomes=RESUMOS_F3):
    v = np.asarray(v, dtype=float)
    out = dict.fromkeys(nomes, np.nan)
    if len(v) == 0:
        return out
    out.update(media=v.mean(), mediana=np.median(v), minimo=v.min(), maximo=v.max(),
               **quantis(v, ("p10", "p90")))
    if len(v) >= 2 and v.mean() > 0:
        out["cv"] = v.std(ddof=1) / v.mean()
    return out


def f3(pg, t, nb, con, trat):
    """Estrutura de cada página, resumida por sessão."""
    m_trat = np.ones(len(t), bool) if trat == "bruta" else nb > 0
    tp = t[nb > 0]
    med = {k: [] for k in MEDIDAS_F3}
    for ini, fim in pg:
        na = (t >= ini) & (t < fim)
        sel = na & m_trat
        med["pacotes"].append(sel.sum())
        med["bytes"].append(nb[na].sum())
        x = tp[(tp >= ini) & (tp < fim)]
        if not len(x) or x[0] > ini:
            x = np.r_[ini, x]
        med["carga"].append(comum.fim_da_carga(x) - ini)
        if trat == "bruta" or CONEXOES_NA_NORMALIZADA:
            med["conexoes"].append(len(np.unique(con[sel])))
    out = {"f3_n_paginas": len(pg)}
    for k, v in med.items():
        if k == "conexoes" and not (trat == "bruta" or CONEXOES_NA_NORMALIZADA):
            out.update({f"f3_{k}_{r}": np.nan for r in RESUMOS_F3})
        else:
            out.update({f"f3_{k}_{r}": x for r, x in resumo(v).items()})
    return out


def f4(t, nb, con, peds, trat):
    """Totais da sessão dentro dos pedaços."""
    na = np.zeros(len(t), bool)
    for a, b, _ in peds:
        na |= (t >= a) & (t < b)
    sel = na & (np.ones(len(t), bool) if trat == "bruta" else nb > 0)
    dur = sum(b - a for a, b, _ in peds)
    out = dict(f4_duracao=dur, f4_pacotes=int(sel.sum()), f4_bytes=int(nb[na].sum()),
               f4_conexoes=len(np.unique(con[sel])) if trat == "bruta" or CONEXOES_NA_NORMALIZADA else np.nan)
    out.update(f4_bytes_s=out["f4_bytes"] / dur, f4_pacotes_s=out["f4_pacotes"] / dur)
    return out


# ---------------------------------------------------------------------------
# F5 e A2
# ---------------------------------------------------------------------------

def fluxos_s2c(df):
    """Flows do CICFlowMeter com as colunas do lado servidor→cliente (§1: pela src_ip)."""
    s2c = df["fwd_e_s2c"].to_numpy()
    return pd.DataFrame({k: np.where(s2c, df[a], df[b]) for k, (a, b) in COLUNAS_S2C.items()})


def f5(fl, pre="f5_"):
    out = {}
    for k in COLUNAS_S2C:
        v = fl[k].to_numpy(dtype=float) if len(fl) else np.array([])
        out[f"{pre}{k}_media"] = v.mean() if len(v) else np.nan
        out[f"{pre}{k}_desvio"] = v.std(ddof=1) if len(v) >= 2 else np.nan
    return out


def unidades_pagina(det, pg):
    """A2 normalizado (decisão "a2norm", opção A): uma unidade por página, com os
    pacotes servidor→cliente com payload de todas as conexões dela, e as mesmas
    COLUNAS_S2C calculadas por colunas_s2c (sem a duplicata, se CIC_SEM_DUP)."""
    s = det[det["s2c"] & (det["payload"] > 0)]
    t = s["t"].to_numpy()
    return pd.DataFrame([colunas_s2c(s[(t >= a) & (t < b)], duplica_primeiro=not CIC_SEM_DUP)
                         for a, b in pg], columns=list(COLUNAS_S2C))


def detalhes(pcap):
    """Por pacote TCP, o que as colunas do CICFlowMeter usam, em ordem de tempo.

    Campos: t, s2c, con (código da conexão), quadro (bytes capturados, com o
    cabeçalho Ethernet: é o len(packet) do scapy), ihl (cabeçalho IP), flags
    TCP, janela, payload (pelo cabeçalho IP) e payload_cic (bytes depois do
    cabeçalho TCP no quadro, com o enchimento Ethernet: é o que o CICFlowMeter
    usa no bulk).
    """
    ticks, escala, (_, regs) = comum.registros(pcap)
    srv = bytes(int(x) for x in comum.IP_SERVIDOR.split("."))
    linhas, codigos = [], {}
    for tk, r in zip(ticks, regs):
        q = r[16:]
        ip = q[14:]
        if len(ip) < 20 or ip[0] >> 4 != 4 or ip[9] != 6:
            continue
        ihl = (ip[0] & 15) * 4
        total = int.from_bytes(ip[2:4], "big")
        tcp = ip[ihl:]
        doff = (tcp[12] >> 4) * 4
        s2c = ip[12:16] == srv
        porta = int.from_bytes(tcp[2:4] if s2c else tcp[0:2], "big")
        cli = (ip[16:20] if s2c else ip[12:16], porta)
        linhas.append((tk / escala, s2c, codigos.setdefault(cli, len(codigos)), len(q), ihl, tcp[13],
                       int.from_bytes(tcp[14:16], "big"), total - ihl - doff, len(q) - 14 - ihl - doff))
    d = pd.DataFrame(linhas, columns=["t", "s2c", "con", "quadro", "ihl", "flags", "janela",
                                      "payload", "payload_cic"])
    d.attrs["clientes"] = {v: k for k, v in codigos.items()}
    return d


def _bulk(t, lado, pay):
    """Bulk do CICFlowMeter 0.5.0 (Flow.update_flow_bulk) para o lado `True`:
    rajadas de pacotes com payload a no máximo 1 s um do outro, contadas a partir
    do 4º pacote, interrompidas por payload do outro lado."""
    st = {True: dict(last=0, start=0, ctmp=0, stmp=0, n=0, pk=0, size=0, dur=0),
          False: dict(last=0, start=0, ctmp=0, stmp=0, n=0, pk=0, size=0, dur=0)}
    for ti, li, p in zip(t, lado, pay):
        if p == 0:
            continue
        a, o = st[li], st[not li]
        if o["last"] > a["start"]:
            a["start"] = 0
        if a["start"] == 0 or ti - a["last"] > 1:
            a.update(start=ti, last=ti, ctmp=1, stmp=p)
            continue
        a["ctmp"] += 1
        a["stmp"] += p
        if a["ctmp"] == 4:
            a["n"] += 1
            a["pk"] += a["ctmp"]
            a["size"] += a["stmp"]
            a["dur"] += ti - a["start"]
        elif a["ctmp"] > 4:
            a["pk"] += 1
            a["size"] += p
            a["dur"] += ti - a["last"]
        a["last"] = ti
    a = st[True]
    return (a["size"] / a["n"] if a["n"] else 0, a["pk"] / a["n"] if a["n"] else 0,
            a["size"] / a["dur"] if a["dur"] else 0)


def colunas_s2c(u, duplica_primeiro=False):
    """As COLUNAS_S2C de uma unidade (pacotes em ordem, as duas direções), como o CICFlowMeter 0.5.0.

    duplica_primeiro=True reproduz o CICFlowMeter: ele conta duas vezes o
    primeiro pacote de cada flow (FlowSession.process cria o Flow com o pacote e
    depois chama add_packet com ele de novo); o bulk vê o pacote uma vez só.
    """
    b = u
    if duplica_primeiro and len(u):
        u = pd.concat([u.iloc[[0]], u])
    s = u[u["s2c"]]
    t = s["t"].to_numpy()
    q = s["quadro"].to_numpy(dtype=float)
    iat = np.diff(t)
    dur = u["t"].max() - u["t"].iloc[0] if len(u) else 0
    ok = len(iat) > 1
    janelas = s["janela"].to_numpy()
    byts_b, pkts_b, blk = _bulk(b["t"].to_numpy(), b["s2c"].to_numpy(), b["payload_cic"].to_numpy())
    out = dict(pkts=len(s), bytes=q.sum(), pkt_len_max=q.max() if len(q) else 0,
               pkt_len_min=q.min() if len(q) else 0, pkt_len_mean=q.mean() if len(q) else 0,
               pkt_len_std=q.std() if len(q) else 0, header_len=s["ihl"].sum(),
               iat_tot=iat.sum() if ok else 0, iat_max=iat.max() if ok else 0,
               iat_min=iat.min() if ok else 0, iat_mean=iat.mean() if ok else 0,
               iat_std=iat.std() if ok else 0,
               psh_flags=int(((s["flags"] & 0x08) > 0).sum()), urg_flags=int(((s["flags"] & 0x20) > 0).sum()),
               init_win_byts=int(janelas[janelas > 0][0]) if (janelas > 0).any() else 0,
               pkts_s=len(s) / dur if dur else 0, byts_b_avg=byts_b, pkts_b_avg=pkts_b, blk_rate_avg=blk)
    out["seg_size_avg"] = out["pkt_len_mean"]
    out["subflow_pkts"], out["subflow_byts"] = out["pkts"], out["bytes"]
    return {k: out[k] for k in COLUNAS_S2C}


def checar_colunas(cat, sem_dup=False, n_sessoes=None):
    """colunas_s2c contra o CICFlowMeter, conexão a conexão, no corte, com a
    contagem dupla (sem_dup=False) ou sem ela, que é a das unidades por página.

    Só entram as conexões que o CICFlowMeter pôs numa linha só (a mesma porta
    reaproveitada vira um flow só nele, e o fechamento por FIN pode partir uma
    conexão em duas linhas). A ordem dos pacotes é a do arquivo, como no
    CICFlowMeter."""
    difs, n = {k: 0.0 for k in COLUNAS_S2C}, 0
    for s in cat.index[:n_sessoes]:
        pcap = comum.DIR_FLUXOS / "pcap" / "corte" / f"{s}.pcap"
        d = detalhes(pcap).sort_index()
        fl = comum.ler_flows(s, "corte", sem_dup=sem_dup)
        porta_cli = np.where(fl["fwd_e_s2c"], fl["dst_port"], fl["src_port"])
        ip_cli = np.where(fl["fwd_e_s2c"], fl["dst_ip"], fl["src_ip"])
        chave = pd.Series(list(zip(ip_cli, porta_cli)))
        unicas = chave[~chave.duplicated(keep=False)]
        cli = {(".".join(map(str, k[0])), k[1]): v for v, k in d.attrs["clientes"].items()}
        for i, k in unicas.items():
            c = cli.get(k)
            if c is None:
                continue
            u = d[d["con"] == c]
            mio = colunas_s2c(u, duplica_primeiro=not sem_dup)
            linha = fl.iloc[i]
            for nome, (a, b) in COLUNAS_S2C.items():
                ref = linha[a] if linha["fwd_e_s2c"] else linha[b]
                difs[nome] = max(difs[nome], abs(mio[nome] - ref) / max(1.0, abs(ref)))
            n += 1
    return n, difs


# ---------------------------------------------------------------------------
# Extração
# ---------------------------------------------------------------------------

def extrair_versao(r, dado, pcap, pags_o, fl, fl_at):
    """Uma versão de dado de uma sessão (real ou híbrida): linhas por combinação,
    tabelas do A2 e as pausas do oráculo. pags_o = None na janela; fl_at vazio
    deixa as colunas do atalho 10 em NaN."""
    t, nb, con = pacotes_s2c(pcap)
    peds = [(t[0], np.nextafter(t[-1], np.inf), False)] if pags_o is None else pedacos(pags_o)
    id_a2 = dict(sessao=r["sessao"], tipo=r["tipo"], variante=r["variante"], dado=dado)
    linhas, a2, oraculo = [], [], None
    cp = nb > 0
    tp = t[cp]
    fam2 = {tr: {f"f2_{k}": v for k, v in f2(intervalos(t if tr == "bruta" else tp, peds)).items()}
            for tr in TRATAMENTOS}
    fam4 = {tr: f4(t, nb, con, peds, tr) for tr in TRATAMENTOS}
    a2.append(fl.assign(**id_a2, segmentacao="flow", tau=np.nan, cic="sem_dup" if CIC_SEM_DUP else "original"))
    if len(fl_at):
        a2.append(fl_at.assign(**id_a2, segmentacao="flow", tau=np.nan, cic="original" if CIC_SEM_DUP else "sem_dup"))
    det = detalhes(pcap).sort_values("t", kind="stable")
    for seg, tau in segmentacoes(dado):
        if seg == "oraculo":
            pg = [(p.t_ini, p.t_fim) for p in pags_o.itertuples() if p.completa]
        else:
            pg = paginas_gap(t, cp, peds, tau, seg == "gap_todos")
        pz = pausas(pg, tp)
        if seg == "oraculo":
            oraculo = pz
        fam1 = {"meta_n_pausas": len(pz)}
        for pre in SERIES_F1:
            fam1.update({pre + k: v for k, v in f1(pz[pre].to_numpy()).items()})
        un = unidades_pagina(det, pg)
        a2.append(un.assign(**id_a2, segmentacao=seg, tau=tau, cic="pagina"))
        fam5 = {"bruta": {**f5(fl), **f5(fl_at, "atalho10_f5_")},
                "normalizada": {**f5(un), **{k: np.nan for k in f5(fl_at, "atalho10_f5_")}}}
        for trat in TRATAMENTOS:
            linhas.append(dict(sessao=r["sessao"], tipo=r["tipo"], variante=r["variante"],
                               prova=r["prova"], dado=dado, segmentacao=seg, tau=tau,
                               tratamento=trat, **fam1, **fam2[trat], **f3(pg, t, nb, con, trat),
                               **fam4[trat], **fam5[trat]))
    return linhas, a2, oraculo


def extrair_sessao(r, pag_s):
    """Linhas da sessão real (uma por combinação), flows do A2 e as pausas do oráculo no corte (checagem)."""
    linhas, a2, oraculo_corte = [], [], {}
    for dado in DADOS:
        pcap = comum.DIR_FLUXOS / "pcap" / dado / f"{r['sessao']}.pcap"
        if dado == "janela":
            pags_o = None
        else:
            pags_o = (pag_s if dado == "sem_corte" else pag_s[pag_s["no_corte"]]).sort_values("k")
        fl = fluxos_s2c(comum.ler_flows(r["sessao"], dado, sem_dup=CIC_SEM_DUP))
        fl_at = fluxos_s2c(comum.ler_flows(r["sessao"], dado, sem_dup=not CIC_SEM_DUP))
        ls, tabs, oraculo = extrair_versao(r, dado, pcap, pags_o, fl, fl_at)
        linhas += ls
        a2 += tabs
        if dado in ("corte", "corte_com_fundo"):
            oraculo_corte[dado] = oraculo
    return linhas, pd.concat(a2, ignore_index=True), oraculo_corte


def extrair_hibrido(args):
    """Um híbrido do 31_hibridos.py, só na versão corte: (linhas, tabela do A2) em DataFrames."""
    nome, versao, g = args
    tipo, serie, receptor, doador = nome.split("__")
    r = dict(sessao=nome, tipo="hibrido", variante=tipo, prova=g["prova"].iloc[0])
    pcap = DIR_HIBRIDOS / "pcap" / versao / f"{nome}.pcap"
    fl = fluxos_s2c(comum.ler_csv_flows(DIR_HIBRIDOS / "fluxos" / versao / f"{nome}.csv"))
    dado = "corte" if versao.endswith("_sem_fundo") else "corte_com_fundo"
    ls, tabs, _ = extrair_versao(r, dado, pcap, g.sort_values("k"), fl, pd.DataFrame(columns=list(COLUNAS_S2C)))
    return pd.DataFrame(ls).assign(serie=serie, receptor=receptor, doador=doador), \
        pd.concat(tabs, ignore_index=True).assign(serie=serie, receptor=receptor, doador=doador)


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


def checar_hurst():
    """Hurst em séries com resposta conhecida: ruído branco (H = 0,5) e, só na DFA,
    passeio aleatório (α = 1,5), em 50 séries de 700 pontos (o tamanho típico humano)."""
    rng = np.random.default_rng(0)
    b = [(hurst_dfa(x), hurst_rs(x)) for x in rng.normal(size=(50, 700))]
    p = [hurst_dfa(np.cumsum(x)) for x in rng.normal(size=(50, 700))]
    b = np.array(b)
    print(f"Hurst, ruído branco (esperado 0,5): DFA {b[:, 0].mean():.3f} ± {b[:, 0].std():.3f}, "
          f"R/S {b[:, 1].mean():.3f} ± {b[:, 1].std():.3f}; passeio aleatório na DFA (esperado 1,5): "
          f"{np.mean(p):.3f} ± {np.std(p):.3f}")


def checar_nolds(cat):
    """SampEn, DFA e R/S contra o nolds (decisão "hurst"), em séries sintéticas e nos
    intervalos reais de uma sessão a cada 10, com os mesmos parâmetros. O nolds
    não é dependência do estudo: sem ele no ambiente, a checagem é pulada."""
    try:
        import nolds
    except ImportError:
        print("nolds fora do ambiente: checagem contra ele pulada")
        return
    rng = np.random.default_rng(0)
    series = [rng.lognormal(3, .8, rng.integers(5, 30)) for _ in range(300)]
    dif_s = 0.0
    for w in series:
        for m in (1, 2):
            a, b = sampen(w, m), nolds.sampen(w, emb_dim=m, tolerance=0.2 * np.std(w, ddof=1), closed=True)
            assert np.isfinite(a) == np.isfinite(b), (w, m, a, b)
            dif_s = max(dif_s, abs(a - b) if np.isfinite(a) else 0.0)
    reais = [np.diff(pacotes_s2c(comum.DIR_FLUXOS / "pcap" / "corte" / f"{s}.pcap")[0]) for s in cat.index[::10]]
    series = [g(n) for n in (50, 200, 700, 1700) for g in (lambda n: rng.normal(size=n),
                                                           lambda n: rng.lognormal(0, 2, n)) for _ in range(20)]
    dif_d, dif_r = 0.0, 0.0
    for x in [v for v in series + reais if len(v) >= HURST_N_MIN]:
        n = len(x)
        esc = np.unique(np.floor(np.logspace(np.log10(4), np.log10(n // 4), 10)).astype(int))
        tam = [s for s in (8, 16, 32, 64, 128, 256, 512) if s <= n // 2]
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            d = nolds.dfa(x, nvals=esc, overlap=False, order=1, fit_exp="poly")
            r = nolds.hurst_rs(x, nvals=tam, fit="poly", corrected=False, unbiased=False)
        dif_d = max(dif_d, abs(d - hurst_dfa(x)))
        dif_r = max(dif_r, abs(r - hurst_rs(x)))
    print(f"contra o nolds {nolds.__version__ if hasattr(nolds, '__version__') else ''}: diferença máxima "
          f"SampEn {dif_s:.2e}, DFA {dif_d:.2e}, R/S {dif_r:.2e}")


def main_hibridos():
    """Extração dos híbridos de cada versão escrita pelo 31_hibridos.py --pcaps."""
    todas = pd.read_csv(DIR_SAIDA / "features.csv.gz", low_memory=False)
    colunas = [c for c in todas.columns if c[:3] in ("f1_", "f2_", "f3_", "f4_", "f5_", "ata", "sen", "met")
               and not c.startswith("atalho10")]
    chave = ["segmentacao", "tau", "tratamento"]
    so = sys.argv[sys.argv.index("--versao") + 1].split(",") if "--versao" in sys.argv else None
    for arq in sorted((DIR_HIBRIDOS / "paginas").glob("*.csv.gz")):
        versao = arq.name.removesuffix(".csv.gz")
        if so and versao not in so:
            continue
        pag = pd.read_csv(arq)
        real = todas[todas["dado"] == ("corte" if versao.endswith("_sem_fundo") else "corte_com_fundo")]
        tarefas = [(n, versao, g) for n, g in pag.groupby("sessao", sort=False)]
        with multiprocessing.Pool(max(1, (os.cpu_count() or 2) // 2)) as pool:
            saidas = pool.map(extrair_hibrido, tarefas, chunksize=8)
        df = pd.concat([x[0] for x in saidas], ignore_index=True)
        a2 = pd.concat([x[1] for x in saidas], ignore_index=True)

        # identidade: mesma sessão, reconstruída com as próprias esperas, dá as mesmas features
        ident = df[df["variante"] == "identidade"]
        pior, n = 0.0, 0
        for rec, g in ident.groupby("receptor"):
            a = g.set_index(chave)[colunas].sort_index()
            b = real[real["sessao"] == rec].set_index(chave)[colunas].sort_index()
            assert len(a) == len(b) == 26, (rec, len(a), len(b))
            x, y = a.to_numpy(float), b.to_numpy(float)
            assert np.array_equal(np.isnan(x), np.isnan(y)), rec
            pior = max(pior, np.nanmax(np.abs(x - y) / np.maximum(1e-3, np.abs(y))))
            n += 1
        print(f"{versao}: identidade em {n} receptores, diferença relativa máxima {pior:.2e} "
              f"(o features.csv.gz guarda 6 algarismos)")
        df = df[df["variante"] != "identidade"]
        a2 = a2[a2["variante"] != "identidade"]
        df.to_csv(DIR_SAIDA / f"hibridos_{versao}.csv.gz", index=False, float_format="%.6g")
        a2.to_csv(DIR_SAIDA / f"a2_hibridos_{versao}.csv.gz", index=False, float_format="%.6g")
        print(f"{df['sessao'].nunique()} híbridos, {len(df)} linhas, A2 com {len(a2)} unidades; "
              f"saídas em {DIR_SAIDA.relative_to(comum.RAIZ)}/hibridos_{versao}.csv.gz e a2_hibridos_{versao}.csv.gz")


def main():
    checar_sampen()
    checar_hurst()
    cat = comum.catalogo()
    checar_nolds(cat)
    for sem_dup in (False, True):
        n, difs = checar_colunas(cat, sem_dup=sem_dup)
        nome, pior = max(difs.items(), key=lambda kv: kv[1])
        print(f"colunas_s2c contra o CICFlowMeter {'sem a duplicata' if sem_dup else 'original'}, "
              f"{n} conexões: diferença relativa máxima {pior:.2e} ({nome})")
    pag = pd.read_csv(DIR_PAGINAS / "paginas.csv")
    linhas, a2, dif_max, dif_fundo = [], [], 0.0, 0.0
    for s in cat.index:
        r = cat.loc[s]
        ls, fl, pz = extrair_sessao(r, pag[pag["sessao"] == s])
        linhas += ls
        a2.append(fl)
        for dado, oz in pz.items():
            ref = comum.pausas(s, pag, versao=dado)
            assert len(ref) == len(oz), s
            dif_max = max(dif_max, np.abs(ref["pausa_carga"].to_numpy() - oz["f1_"].to_numpy()).max(),
                          np.abs(ref["pausa"].to_numpy() - oz["atalho9_f1_"].to_numpy()).max())
        dif_fundo = max(dif_fundo, np.abs(pz["corte"]["f1_"].to_numpy() - pz["corte"]["atalho9_f1_"].to_numpy()).max(),
                        np.abs(pz["corte"]["f1_"].to_numpy() - pz["corte_com_fundo"]["f1_"].to_numpy()).max())
    df = pd.DataFrame(linhas)
    a2 = pd.concat(a2, ignore_index=True)
    print(f"oráculo no corte e no corte_com_fundo contra comum.pausas: diferença máxima {dif_max:.2e} s (pausa_carga e pausa)")
    print(f"sem o fundo, pausa = pausa_carga, e a pausa_carga não muda com o fundo: diferença máxima {dif_fundo:.2e} s")

    combos = df.groupby(["dado", "segmentacao", "tau", "tratamento"], dropna=False).ngroups
    assert combos == 102 and len(df) == 102 * len(cat), (combos, len(df))
    cols = [c for c in df.columns if c.startswith(tuple(SERIES_F1))]
    a = df[df["tratamento"] == "bruta"][cols].to_numpy()
    b = df[df["tratamento"] == "normalizada"][cols].to_numpy()
    assert np.array_equal(a, b, equal_nan=True)
    fam = {f: sum(c.startswith(f"f{f}_") for c in df.columns) for f in range(1, 6)}
    print(f"{len(df)} linhas = 102 combinações × {len(cat)} sessões; colunas por família "
          + ", ".join(f"F{f} {n}" for f, n in fam.items()) + "; F1 igual na bruta e na normalizada")

    red = pd.read_csv(comum.DIR_RESULTADOS / "25_testes_pausa" / "redundancia.csv")
    red = red[red["medida"] == "pausa"].set_index("sessao")
    o = df[(df["dado"] == "corte_com_fundo") & (df["segmentacao"] == "oraculo") & (df["tratamento"] == "bruta")]
    o = o.set_index("sessao").loc[red.index]
    dif = max(np.nanmax(np.abs(o[f"atalho9_f1_{k}"] - red[k])) for k in
              ("mediana", "cv", "p90", "maximo", "burstiness", "memoria"))
    print(f"atalho9_f1 contra o 25_testes_pausa.py (mediana, cv, p90, máximo, burstiness, memória): "
          f"diferença máxima {dif:.2e}")

    # F3 contra o paginas.csv (contado com o fundo): pacotes servidor→cliente por página no oráculo, bruta
    ref = pag[pag["no_corte"] & pag["completa"]].groupby("sessao")["pkts_s2c"].median()
    print(f"F3 contra o paginas.csv (mediana de pacotes por página, oráculo, corte_com_fundo, bruta): diferença máxima "
          f"{np.abs(o['f3_pacotes_mediana'] - ref.loc[o.index]).max():.2e}")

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
    print("\nNaN por coluna (versão corte, oráculo, bruta):")
    o = df[(df["dado"] == "corte") & (df["segmentacao"] == "oraculo") & (df["tratamento"] == "bruta")]
    nan = o[[c for c in df.columns if c[:2] in ("f1", "f2", "f3", "f4", "f5")]].isna().sum()
    print("  " + (", ".join(f"{k} {n}" for k, n in nan[nan > 0].items()) or "nenhum"))
    print(f"\nA2: {len(a2)} unidades (" + ", ".join(f"{c} {n}" for c, n in a2["cic"].value_counts().items()) + ")")

    DIR_SAIDA.mkdir(parents=True, exist_ok=True)
    # compactados: os dois CSVs passam de 15 MB (decisão "detalhes", §6)
    df.to_csv(DIR_SAIDA / "features.csv.gz", index=False, float_format="%.6g")
    a2.to_csv(DIR_SAIDA / "a2.csv.gz", index=False, float_format="%.6g")
    print(f"\nsaídas em {DIR_SAIDA.relative_to(comum.RAIZ)}/")


if __name__ == "__main__":
    main_hibridos() if "--hibridos" in sys.argv else main()
