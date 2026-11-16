#!/usr/bin/env python3
"""20_paginas.py: F2, fronteiras de página pelo oráculo de payload e recorte da tentativa

Implementa docs/protocolo-experimental.md §1.1 (unidade de análise: só a
tentativa), §1.2 (corte do resumo) e §4.3 (oráculo de payload). Para cada uma das 150 sessões:
  - eventos de quiz: respostas 3xx do servidor com Location para
    mod/quiz/attempt.php, summary.php ou review.php (só servidor→cliente);
    dois eventos seguidos para o mesmo lugar sem payload entre eles além do
    primeiro 303 contam uma vez (duplo clique, DC42)
  - tentativa própria: bots pelo attempt_id do bot_sessions.jsonl; humanos pela
    tentativa com o evento mais perto do timestart do manifesto
  - intervalo da tentativa: do primeiro evento próprio até o primeiro redirect
    próprio para review.php; o que o pcap não contém fica na borda do pcap
  - páginas: cada evento dentro do intervalo abre um segmento, que pertence à
    tentativa do evento; os de outra tentativa ficam fora (só o
    participante012_B, que fez a C inteira no meio da B). O tráfego da sessão é
    a união das páginas próprias. Humano: número da página pelo page= do
    Location (ausente = 0; summary = 'resumo'). Bot: o Location não traz page=,
    então a página é a ordem.
  - corte do resumo (§1.2): a versão principal tira as páginas de resumo, que
    só o humano tem (coluna no_corte = False). A versão sem corte é a lista
    inteira, guardada para mostrar depois que o corte é necessário.

Checagens:
  - bots (primeiro teste do estudo): maior intervalo entre pacotes
    servidor→cliente com payload dentro de cada página contra o delay
    programado. Espera-se gap >= delay, com excesso de dezenas de ms (POST até
    o 303).
  - humanos: sequência de páginas (revisitas, resumo), que a F3 usa.

Saídas em experimentos/resultados/20_paginas/: eventos.csv, sessoes.csv,
paginas.csv, checagem_bots.csv.

--descritivos: fatos do catálogo de atalhos (§7) contados no pcap da coleta, sem
detector: GETs de attempt.php por sessão de bot (atalho 7, o bot segue o redirect e
pede a página de novo) e sessões com payload cliente→servidor por tipo (atalho 1).
Saída em descritivos_atalhos.csv; não mexe nas outras saídas.

Rodar: python experimentos/20_paginas.py [--descritivos]
"""

import re
import sys
from urllib.parse import parse_qs

import numpy as np
import pandas as pd

import comum

DIR_SAIDA = comum.DIR_RESULTADOS / "20_paginas"

RE_STATUS_3XX = re.compile(rb"HTTP/1\.[01] 3\d\d ")
RE_LOCATION = re.compile(rb"\r\nLocation: \S*/mod/quiz/(attempt|summary|review)\.php\?(\S*)")

# Excesso do gap sobre o delay acima disso é listado (atraso do lado do bot).
LIMITE_EXCESSO_S = 0.5


def eventos_quiz(pcap):
    """Eventos de quiz de um pcap, em ordem de tempo.

    Retransmissões (mesmo cliente e mesmo seq) contam uma vez só.
    """
    out, vistos = [], set()
    for p in comum.pacotes(pcap):
        if not p.s2c or not RE_STATUS_3XX.match(p.payload):
            continue
        m = RE_LOCATION.search(p.payload)
        if not m:
            continue
        chave = (p.cliente, p.seq)
        if chave in vistos:
            continue
        vistos.add(chave)
        q = parse_qs(m.group(2).decode())
        out.append(dict(t=p.t, destino=m.group(1).decode(),
                        pagina=int(q["page"][0]) if "page" in q else None,
                        tentativa=int(q["attempt"][0])))
    return sorted(out, key=lambda e: e["t"])


def sem_duplo_clique(ev, t_payload):
    """Tira o segundo de dois eventos seguidos iguais sem payload entre eles além do 303.

    Duplo clique: dois pedidos, dois 303 para o mesmo lugar em conexões
    diferentes, e o navegador só segue um (participante111_B, 14 ms entre eles;
    só a segunda conexão recebe a página). Fica o primeiro: os dois 303 são
    tráfego real da tentativa, e o intervalo dela não muda.
    """
    out = ev[:1]
    for e in ev[1:]:
        a = out[-1]
        mesmo = (a["destino"], a["pagina"], a["tentativa"]) == (e["destino"], e["pagina"], e["tentativa"])
        if mesmo and ((t_payload >= a["t"]) & (t_payload < e["t"])).sum() <= 1:
            continue
        out.append(e)
    return out


def tempos_s2c(pcap):
    """Tempos dos pacotes servidor→cliente: todos e só os com payload."""
    todos, com_payload = [], []
    for p in comum.pacotes(pcap):
        if p.s2c:
            todos.append(p.t)
            if p.n_payload > 0:
                com_payload.append(p.t)
    return np.sort(todos), np.sort(com_payload)


def processar(r):
    """Eventos, resumo e páginas de uma sessão do catálogo."""
    ev = eventos_quiz(r["pcap"])
    t_s2c, t_payload = tempos_s2c(r["pcap"])
    ev = sem_duplo_clique(ev, t_payload)
    assert ev, f"{r['sessao']}: nenhum evento de quiz"

    if r["tipo"] == "bot":
        propria = int(r["tentativa"])
    else:
        propria = min(ev, key=lambda e: abs(e["t"] - r["timestart"]))["tentativa"]
    proprios = [e for e in ev if e["tentativa"] == propria]
    assert proprios, f"{r['sessao']}: tentativa {propria} não aparece no pcap"

    ini = proprios[0]["t"]
    fechamento = next((e for e in proprios if e["destino"] == "review"), None)
    fim = fechamento["t"] if fechamento else float(t_s2c[-1])
    dentro = [e for e in ev if ini <= e["t"] <= fim]

    # páginas: cada evento abre um segmento; o fechamento só fecha o último
    abertura = dentro[:-1] if fechamento else dentro
    paginas, n_alheios, alheio_s, pkts_dentro = [], 0, 0.0, 0
    for i, e in enumerate(abertura):
        t_fim = dentro[i + 1]["t"] if i + 1 < len(dentro) else fim
        if e["tentativa"] != propria:
            n_alheios += 1
            alheio_s += t_fim - e["t"]
            continue
        k = len(paginas)
        if r["tipo"] == "bot":
            rotulo = str(k)
        elif e["destino"] == "summary":
            rotulo = "resumo"
        else:
            rotulo = str(e["pagina"] or 0)
        x = t_payload[(t_payload >= e["t"]) & (t_payload <= t_fim)]
        n_pkts = int(((t_s2c >= e["t"]) & (t_s2c < t_fim)).sum())
        pkts_dentro += n_pkts
        paginas.append(dict(sessao=r["sessao"], k=k, pagina=rotulo, t_ini=e["t"], t_fim=t_fim,
                            duracao=t_fim - e["t"], no_corte=rotulo != "resumo",
                            pkts_s2c=n_pkts, completa=i + 1 < len(dentro),
                            gap_max=float(np.diff(x).max()) if len(x) > 1 else np.nan))

    rotulos = [p["pagina"] for p in paginas]
    sessao = dict(
        sessao=r["sessao"], tipo=r["tipo"], tentativa=propria,
        outras_tentativas=" ".join(str(a) for a in sorted({e["tentativa"] for e in ev} - {propria})),
        t_ini=ini, t_fim=fim,
        ini_menos_timestart=ini - r["timestart"] if r["tipo"] == "humano" else np.nan,
        fim_no_review=fechamento is not None,
        n_paginas=len(paginas),
        n_paginas_corte=sum(1 for p in paginas if p["no_corte"]),
        n_revisitas=sum(1 for i, p in enumerate(rotulos) if p in rotulos[:i]),
        n_resumo=rotulos.count("resumo"),
        sequencia=" ".join(rotulos),
        segmentos_alheios=n_alheios, alheio_s=alheio_s,
        eventos_proprios_depois=sum(1 for e in proprios if e["t"] > fim),
        pre_s=ini - t_s2c[0], pos_s=t_s2c[-1] - fim,
        pkts_s2c=len(t_s2c),
        pkts_s2c_dentro=pkts_dentro + (0 if fechamento else int((t_s2c == fim).sum())),
        pkts_s2c_corte=sum(p["pkts_s2c"] for p in paginas if p["no_corte"]),
    )
    eventos = [dict(sessao=r["sessao"], ordem=i, **e, propria=e["tentativa"] == propria,
                    no_intervalo=ini <= e["t"] <= fim)
               for i, e in enumerate(ev)]
    return eventos, sessao, paginas


def checagem_bots(cat, pag):
    """Gap máximo por página contra o delay programado (uma linha por página de bot)."""
    linhas = []
    for s, g in pag[pag["sessao"].isin(cat.index[cat["tipo"] == "bot"])].groupby("sessao"):
        delays = cat.loc[s, "delays"]
        assert len(g) == len(delays), f"{s}: {len(g)} páginas, {len(delays)} delays"
        for (_, p), d in zip(g.sort_values("k").iterrows(), delays):
            linhas.append(dict(sessao=s, variante=cat.loc[s, "variante"], k=p["k"],
                               delay=d, gap_max=p["gap_max"], excesso=p["gap_max"] - d))
    return pd.DataFrame(linhas)


def descritivos():
    from collections import Counter
    cat = comum.catalogo()
    linhas = []
    for s, r in cat.iterrows():
        ps = list(comum.pacotes(r["pcap"]))
        gets = sum(1 for p in ps if not p.s2c and p.payload.startswith(b"GET /moodle/mod/quiz/attempt.php"))
        c2s = sum(1 for p in ps if not p.s2c and p.n_payload)
        linhas.append(dict(sessao=s, tipo=r["tipo"], gets_attempt=gets, pacotes_c2s_com_payload=c2s))
    d = pd.DataFrame(linhas)
    d.to_csv(DIR_SAIDA / "descritivos_atalhos.csv", index=False)
    print("GETs de attempt.php por sessão de bot:", dict(Counter(d.loc[d["tipo"] == "bot", "gets_attempt"])))
    print("sessões com payload cliente→servidor:",
          d.groupby("tipo")["pacotes_c2s_com_payload"].apply(lambda x: f"{(x > 0).sum()} de {len(x)}").to_dict())


def main():
    if "--descritivos" in sys.argv:
        descritivos()
        return
    cat = comum.catalogo()
    eventos, sessoes, paginas = [], [], []
    for _, r in cat.iterrows():
        e, s, p = processar(r)
        eventos += e
        sessoes.append(s)
        paginas += p
    ev, ses, pag = pd.DataFrame(eventos), pd.DataFrame(sessoes), pd.DataFrame(paginas)
    chk = checagem_bots(cat, pag)

    DIR_SAIDA.mkdir(parents=True, exist_ok=True)
    for nome, df in [("eventos", ev), ("sessoes", ses), ("paginas", pag), ("checagem_bots", chk)]:
        df.to_csv(DIR_SAIDA / f"{nome}.csv", index=False, float_format="%.6f")

    hum, bot = ses[ses["tipo"] == "humano"], ses[ses["tipo"] == "bot"]
    fora = 1 - hum["pkts_s2c_dentro"] / hum["pkts_s2c"]
    print(f"humanos: {len(hum)} sessões, {(hum['outras_tentativas'] != '').sum()} com outra tentativa no pcap; "
          f"pacotes s2c fora da tentativa: mediana {fora.median():.1%} ({fora.min():.1%} a {fora.max():.1%})")
    print(f"  sem review no pcap: {', '.join(hum.loc[~hum['fim_no_review'], 'sessao'])}")
    normal = hum["ini_menos_timestart"].abs() < 60
    print(f"  início - timestart: {hum.loc[normal, 'ini_menos_timestart'].min():.1f} a "
          f"{hum.loc[normal, 'ini_menos_timestart'].max():.1f} s; fora disso: "
          f"{', '.join(hum.loc[~normal, 'sessao'])}")
    alh = hum[hum["segmentos_alheios"] > 0]
    print("  com outra tentativa dentro do intervalo: " + ", ".join(
        f"{s} ({n} segmentos, {a:.0f} s)" for s, n, a in
        zip(alh["sessao"], alh["segmentos_alheios"], alh["alheio_s"])))
    print(f"  páginas por sessão: {hum['n_paginas'].min()} a {hum['n_paginas'].max()} "
          f"(mediana {hum['n_paginas'].median():.0f}); com revisita: {(hum['n_revisitas'] > 0).sum()}; "
          f"sem resumo: {(hum['n_resumo'] == 0).sum()}")
    res = pag[pag["pagina"] == "resumo"]
    print(f"  corte do resumo: {len(res)} páginas de resumo fora, duração mediana "
          f"{res['duracao'].median():.1f} s ({res['duracao'].quantile(.1):.1f} a "
          f"{res['duracao'].quantile(.9):.1f} s, p10 a p90); pacotes s2c da tentativa no resumo: "
          f"mediana {(1 - hum['pkts_s2c_corte'] / hum['pkts_s2c_dentro']).median():.1%}")
    print(f"bots: {len(bot)} sessões, páginas por sessão: {sorted(bot['n_paginas'].unique())}, "
          f"todas com review: {bot['fim_no_review'].all()}, fora da tentativa: "
          f"mediana {(1 - bot['pkts_s2c_dentro'] / bot['pkts_s2c']).median():.1%}")
    x = chk["excesso"]
    print(f"checagem bots ({len(chk)} páginas): excesso gap - delay mín {x.min():.3f} s, "
          f"p50 {x.median():.3f}, p95 {x.quantile(.95):.3f}, p99 {x.quantile(.99):.3f}, máx {x.max():.3f}")
    print(f"  excesso > {LIMITE_EXCESSO_S} s:")
    print(chk[x > LIMITE_EXCESSO_S].to_string(index=False))
    print(f"saídas em {DIR_SAIDA.relative_to(comum.RAIZ)}/")


if __name__ == "__main__":
    main()
