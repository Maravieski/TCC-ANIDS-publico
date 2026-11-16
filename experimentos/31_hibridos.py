#!/usr/bin/env python3
"""31_hibridos.py: F3, gerador de sessões híbridas e as três checagens de validação

Implementa docs/protocolo-experimental.md §5. Um híbrido é o pcap de uma sessão
real (o receptor, que dá a estrutura de cada página) com as esperas de outra
sessão (o doador, que dá o timing):
  HB          receptor humano limpo, doador bot (o "gêmeo"): estrutura de navegador, timing de bot
  BH          receptor bot, doador humano limpo: estrutura HTTP-pura, timing humano
  embaralhado receptor humano limpo, doador outro humano limpo (nível 5 da escada)
Humano limpo = páginas 0..11 completas e sem revisita no corte (49, §5).

Construção, sempre a partir do pcap recortado na versão com corte (21_fluxos.py),
em ticks inteiros do pcap (µs) para não haver arredondamento. O receptor vem do
corte sem o tráfego de fundo (a principal, §4.2, P4, DC49), e os pcaps vão para
<CONTROLE>_sem_fundo; com --receptor corte_com_fundo, do corte com o fundo (a
versão com atalho, §7 atalho 9: a geração do DC44 e do DC46), para
<CONTROLE>_<FUNDO>. Sem o fundo no receptor, a regra FUNDO não tem o que mover e
a série pausa coincide com a pausa_carga, então só a pausa_carga é gerada.
  - espera da página k = do fim da carga (comum.fim_da_carga, X = 3 s) até o 303
    que abre a página k + 1; na versão com atalho (série "pausa", §7 atalho 9),
    do último pacote servidor→cliente com payload
  - os pacotes da carga da página k andam junto com o 303 que a abre; a página
    k + 1 começa no fim da carga de k mais a espera nova
  - pacotes do pedido: os da conexão do 303 seguinte no último LIMITE_PEDIDO_S
    da espera, menos respostas do servidor com payload (abertura da conexão,
    POST e confirmações), andam com o 303 seguinte; se a espera nova é mais
    curta que o próprio pedido (esperas de bot perto de zero), ficam logo
    depois do fim da carga
  - controle do TCP (pacotes sem payload: confirmações, fechamento e
    retransmissões do FIN) anda com a página onde a conexão teve conteúdo pela
    última vez (CONTROLE "conexao"): o fechamento de uma conexão não depende do
    que o usuário faz, então não estica a conexão. Com CONTROLE "cortar" (opção
    C da decisão "controle", só para o teste do 32_controle.py), o mesmo, e a
    conexão é cortada onde o deslocamento muda dentro dela: cada trecho depois
    do primeiro vira conexão nova, com outra porta do cliente e o checksum do
    TCP atualizado, e nenhuma conexão estica
  - a ordem dentro de uma conexão não muda: se a espera encurta, o controle do
    TCP não passa do pacote seguinte da própria conexão (um registro depois do
    conteúdo seguinte dela é impossível no TCP e dá intervalo negativo no
    CICFlowMeter)
  - o tráfego de fundo (payload depois do fim da carga: autosave) segue FUNDO
  - o híbrido é recortado na própria tentativa, como as sessões reais (§1.1):
    sai o que cair antes do primeiro 303 ou depois do fim da última página
    (controle de conexão que ficou ociosa por centenas de segundos no receptor)
O conteúdo de cada pacote não muda; só o tempo no cabeçalho do registro.

Parâmetros (protocolo §5, "Decisões do gerador"; autor, DC46):
  FUNDO           "distancia" (decidido), "proporcional" ou "retirar"
  CONTROLE        "conexao" (provisório; em teste no 32_controle.py), "fundo"
                  (controle do TCP pela regra do fundo) ou "cortar"
  LIMITE_PEDIDO_S pacotes do pedido ancorados no 303 seguinte (decidido: 1 s)
  PAREAMENTO      "mesma_prova" (decidido) ou "qualquer_prova"
  RECEPTOR_HB     só humanos limpos (decidido)
Todos os pares são gerados; o 50_grade.py usa só os que têm receptor e doador
no fold de teste da seed (§5, vazamento).

Checagens (§5, antes de qualquer detector):
  1. identidade: cada receptor reconstruído com as próprias esperas dá o mesmo
     pcap, byte a byte (FUNDO distancia e proporcional; em retirar, só a espera sai)
  2. fidelidade: a espera medida no híbrido é a do doador, página a página, e a
     carga de cada página tem exatamente os pacotes da carga do receptor
  3. emenda: conexões com pacotes em mais de uma página e deslocamentos
     diferentes (esticadas ou comprimidas pelo gerador)
  4. ordem: nenhum pacote passa o seguinte da própria conexão

Saídas em experimentos/resultados/31_hibridos/: pares.csv (todos os pares do
PAREAMENTO) e checagens.csv (receptor com fundo) ou checagens_sem_fundo.csv (uma
linha por par, série e FUNDO). Com --pcaps,
escreve em pcap/, fluxos/ e paginas/ (fora do git, como os pcaps do 21), para o
23_features.py --hibridos: os pcaps dos híbridos do FUNDO e do CONTROLE
escolhidos, mais uma "identidade" por receptor (a sessão com as próprias
esperas), os flows do CICFlowMeter sem a contagem dupla (§7 atalho 10) e as
páginas de cada híbrido. --amostra N limita a N pares por tipo (teste);
--controle C troca o CONTROLE dos pcaps; --tipos HB,BH e --series pausa_carga
limitam os tipos (por prefixo) e as séries escritas (teste do 32_controle.py).

--ociosidade: referência de plausibilidade da emenda (DC43), só humanos limpos reais,
nos dois receptores: quanto tempo uma conexão fica ociosa entre páginas antes de ser
usada (preconexão aberta numa página e usada na seguinte) ou reaproveitada
(keep-alive com conteúdo em duas páginas). Saída em ociosidade_real.csv.

Rodar: python experimentos/31_hibridos.py [--receptor corte_com_fundo] [--pcaps [--amostra N] [--controle C] [--tipos T] [--series S]]
       python experimentos/31_hibridos.py --ociosidade
"""

import filecmp
import re
import sys
import tempfile
from pathlib import Path

import numpy as np
import pandas as pd

import comum

DIR_SAIDA = comum.DIR_RESULTADOS / "31_hibridos"
DIR_PAGINAS = comum.DIR_RESULTADOS / "20_paginas"

FUNDOS = ("distancia", "proporcional", "retirar")
FUNDO = "distancia"
CONTROLES = ("conexao", "fundo", "cortar")
CONTROLE = "conexao"
LIMITE_PEDIDO_S = comum.LIMITE_PEDIDO_S  # 1 s (decidido)
PAREAMENTO = "mesma_prova"
SERIES = ("pausa_carga", "pausa")  # pausa = versão com atalho (§7 atalho 9)
PAGINAS_LIMPAS = [str(i) for i in range(12)]

RE_3XX = comum.RE_3XX
RECEPTORES = ("corte", "corte_com_fundo")


class Sessao:
    """Pcap recortado (corte) de uma sessão receptora ou doadora, em ticks."""

    def __init__(self, r, pag, receptor="corte"):
        self.nome, self.tipo, self.variante, self.prova = r["sessao"], r["tipo"], r["variante"], r["prova"]
        self.pcap = comum.DIR_FLUXOS / "pcap" / receptor / f"{self.nome}.pcap"
        self.ticks, self.escala, _ = comum.registros(self.pcap)
        pk = list(comum.pacotes(self.pcap, todos=True))
        assert len(pk) == len(self.ticks)
        tk = lambda x: int(round(x * self.escala))
        self.s2c_payload = np.array([bool(p and p.s2c and p.n_payload) for p in pk])
        clientes = [p.cliente if p else None for p in pk]
        codigos = {c: i for i, c in enumerate(dict.fromkeys(c for c in clientes if c))}
        self.conexao = np.array([codigos[c] if c else -1 for c in clientes])
        self.portas_usadas = {c[1] for c in codigos}

        pz = comum.pausas(self.nome, pag, versao=receptor)
        self.paginas = pz["pagina"].astype(str).tolist()
        self.ini = np.array([tk(x) for x in pz["t_ini"]])
        self.fim = np.array([tk(x) for x in pz["t_fim"]])
        # fim da espera trocada, por série: fim da carga ou último pacote com payload
        self.marco = {"pausa_carga": np.array([tk(a - b) for a, b in zip(pz["t_fim"], pz["pausa_carga"])]),
                      "pausa": np.array([tk(a - b) for a, b in zip(pz["t_fim"], pz["pausa"])])}
        self.espera = {s: self.fim - m for s, m in self.marco.items()}
        self.limpa = self.paginas == PAGINAS_LIMPAS

        # conexão do 303 que fecha cada página, no pcap original (o de fechamento fica fora do corte)
        r303 = {int(round(p.t * self.escala)): p.cliente for p in comum.pacotes(r["pcap"])
                if p.s2c and p.n_payload and RE_3XX.match(p.payload)}
        self.conexao_303 = [codigos.get(r303.get(int(f))) for f in self.fim]

        # página de cada registro pelo tempo, e a página "dona" dos pacotes sem
        # payload: onde a conexão teve conteúdo (payload em qualquer direção) pela
        # última vez até ali; antes de qualquer conteúdo, onde a conexão abriu
        self.payload = np.array([bool(p and p.n_payload) for p in pk])
        self.pg = np.clip(np.searchsorted(self.ini, self.ticks, side="right") - 1, 0, len(self.ini) - 1)
        self.dono = self.pg.copy()
        ultima = {}
        for i in np.argsort(self.ticks, kind="stable"):
            c = self.conexao[i]
            if c < 0:
                continue
            if self.payload[i] or c not in ultima:
                ultima[c] = self.pg[i]
            else:
                self.dono[i] = ultima[c]
        ordem = np.argsort(self.ticks, kind="stable")
        self.por_conexao = [ordem[self.conexao[ordem] == c] for c in np.unique(self.conexao) if c >= 0]

    def contigua(self):
        return (self.fim[:-1] == self.ini[1:]).all() and self.ticks.min() >= self.ini[0] \
            and self.ticks.max() < self.fim[-1]


def gerar(rec, esperas, serie, fundo=FUNDO, controle=CONTROLE, limite_pedido=LIMITE_PEDIDO_S):
    """Deslocamento (ticks; NaN = sai) de cada registro do receptor, e o início novo de cada página.

    Página k: carga (até o marco da série) com o deslocamento D_k da página;
    pedido da página seguinte com D_k+1 (nunca antes do fim da carga); controle
    do TCP (sem payload) com o D da página dona da conexão, se controle =
    "conexao" ou "cortar", ou pela regra do fundo, se controle = "fundo";
    tráfego de fundo (payload depois do marco) pela regra `fundo`. Em "cortar"
    não há o ajuste de ordem dentro da conexão: onde o deslocamento muda, a
    conexão vira outra (`trechos`), e a ordem só vale dentro de cada trecho,
    onde o deslocamento é constante.
    """
    t, pg = rec.ticks, rec.pg
    marco, w = rec.marco[serie], rec.espera[serie]
    v = np.asarray(esperas, dtype=np.int64)
    D = np.r_[0, np.cumsum(v - w)]
    d = np.full(len(t), np.nan)
    carga = t <= marco[pg]
    d[carga] = D[pg[carga]]
    espera = ~carga
    lim = int(round(limite_pedido * rec.escala))
    c303 = np.array([-2 if c is None else c for c in rec.conexao_303])
    pedido = espera & (rec.conexao == c303[pg]) & (t >= rec.fim[pg] - lim) & ~rec.s2c_payload
    sem_payload = ~rec.payload & ~pedido
    if controle in ("conexao", "cortar"):
        d[sem_payload] = D[rec.dono[sem_payload]]
        regra = espera & rec.payload & ~pedido
    elif controle == "fundo":
        regra = espera & ~pedido
    else:
        raise ValueError(controle)
    o = t - marco[pg]
    if fundo == "distancia":
        fica = regra & (o < v[pg])
        d[fica] = D[pg[fica]]
    elif fundo == "proporcional":
        d[regra] = D[pg[regra]] + np.round(o[regra] * (v[pg[regra]] / w[pg[regra]] - 1))
    elif fundo != "retirar":
        raise ValueError(fundo)
    d[pedido] = np.maximum(D[pg[pedido] + 1], (marco[pg[pedido]] + D[pg[pedido]] + 1) - t[pedido])
    # ordem dentro da conexão: o controle do TCP não passa do pacote seguinte dela
    for idx in (rec.por_conexao if controle != "cortar" else []):
        idx = idx[~np.isnan(d[idx])]
        teto = np.minimum.accumulate((t[idx] + d[idx])[::-1])[::-1]
        ctrl = sem_payload[idx]
        d[idx[ctrl]] = teto[ctrl] - t[idx[ctrl]]
    ini = np.r_[rec.ini + D[:-1], rec.fim[-1] + D[-1]]
    # recorte na tentativa nova (§1.1): controle de conexão ociosa pode cair fora dela
    novo = t + d
    d[(novo < ini[0]) | (novo >= ini[-1])] = np.nan
    return d, ini


def trechos(rec, d):
    """CONTROLE "cortar": trecho de cada registro dentro da própria conexão (0 = o original).

    Em ordem de tempo, um trecho novo começa onde o deslocamento muda dentro da
    conexão; registros retirados (NaN) não contam. Sem deslocamento diferente
    dentro da conexão, tudo fica no trecho 0 e nada muda no pcap."""
    tr = np.zeros(len(d), dtype=np.int64)
    for idx in rec.por_conexao:
        idx = idx[~np.isnan(d[idx])]
        if len(idx):
            tr[idx] = np.r_[0, np.cumsum(np.diff(d[idx]) != 0)]
    return tr


def conexoes(rec, d, controle):
    """Conexão de cada registro no híbrido: a do receptor ou, em "cortar", (conexão, trecho)."""
    if controle != "cortar":
        return rec.conexao
    return np.where(rec.conexao >= 0, rec.conexao * 100_000 + trechos(rec, d), -1)


def portas_novas(rec, d):
    """CONTROLE "cortar": porta nova do cliente por registro (0 = manter), uma por trecho
    depois do primeiro, escolhida entre as portas que o receptor não usa."""
    tr = trechos(rec, d)
    livres = (p for p in range(40000, 65536) if p not in rec.portas_usadas)
    porta, out = {}, np.zeros(len(d), dtype=np.int64)
    for i in np.flatnonzero(tr > 0):
        chave = (rec.conexao[i], tr[i])
        if chave not in porta:
            porta[chave] = next(livres)
        out[i] = porta[chave]
    return out


def checar(rec, esperas, serie, fundo, controle):
    """Checagens 2 e 3 de um híbrido (sem escrever o pcap)."""
    d, ini = gerar(rec, esperas, serie, fundo, controle)
    fica = ~np.isnan(d)
    novo = rec.ticks[fica] + d[fica].astype(np.int64)
    pay = rec.s2c_payload[fica]
    cx = conexoes(rec, d, controle)
    con = cx[fica]
    erro, estrutura_ok = 0, True
    for k in range(len(rec.ini)):
        x = np.sort(novo[pay & (novo >= ini[k]) & (novo < ini[k + 1])])
        if serie == "pausa_carga":
            marco = comum.fim_da_carga(x, comum.X_CARGA * rec.escala)
        else:
            marco = x[-1]
        erro = max(erro, abs(int(ini[k + 1] - marco) - int(esperas[k])))
        # o conteúdo da carga do híbrido (payload servidor→cliente) é o da carga do receptor
        orig = np.flatnonzero((rec.ticks >= rec.ini[k]) & (rec.ticks <= rec.marco[serie][k]) & rec.s2c_payload)
        hib = np.flatnonzero(fica)[(novo >= ini[k]) & (novo <= marco) & pay]
        estrutura_ok &= np.array_equal(np.sort(orig), np.sort(hib))
    pagina = np.searchsorted(ini, novo, side="right") - 1
    dd = d[fica]
    entre, esticadas, reuso, estica_max = 0, 0, 0, 0
    for c in np.unique(con[con >= 0]):
        m = con == c
        if pagina[m].min() != pagina[m].max():
            entre += 1
            amp = dd[m].max() - dd[m].min()
            if amp:
                esticadas += 1
                estica_max = max(estica_max, amp)
                # reuso: conteúdo do servidor em mais de uma página (keep-alive);
                # o resto é conexão aberta numa página e usada em outra (preconexão)
                reuso += len(np.unique(pagina[m & pay])) > 1
    ordem = np.argsort(rec.ticks, kind="stable")
    grupos = rec.por_conexao if controle != "cortar" else \
        [ordem[cx[ordem] == c] for c in np.unique(cx) if c >= 0]
    inversoes = sum(int((np.diff((rec.ticks[idx] + d[idx])[~np.isnan(d[idx])]) < 0).sum()) for idx in grupos)
    return dict(erro_espera_us=erro, estrutura_ok=bool(estrutura_ok), inversoes_na_conexao=inversoes,
                registros_retirados=int((~fica).sum()),
                conexoes_novas=int(len(np.unique(con[con >= 0])) - len(np.unique(rec.conexao[fica][con >= 0]))),
                conexoes_entre_paginas=entre,
                conexoes_esticadas=esticadas, esticadas_com_reuso=reuso,
                esticamento_max_s=estica_max / rec.escala)


def pares(ses, pareamento=PAREAMENTO):
    """Todos os pares (tipo, receptor, doador) do pareamento."""
    limpos = [s for s in ses.values() if s.tipo == "humano" and s.limpa]
    bots = [s for s in ses.values() if s.tipo == "bot"]
    junta = (lambda a, b: a.prova == b.prova) if pareamento == "mesma_prova" else (lambda a, b: True)
    out = []
    for h in limpos:
        out += [("HB-" + b.variante, h, b) for b in bots if junta(h, b)]
        out += [("embaralhado", h, h2) for h2 in limpos if h2 is not h and junta(h, h2)]
    for b in bots:
        out += [("BH", b, h) for h in limpos if junta(b, h)]
    return out


def escrever(rec, esperas, serie, fundo, controle, destino):
    """Escreve o pcap do híbrido e devolve o início de cada página, em ticks."""
    d, ini = gerar(rec, esperas, serie, fundo, controle)
    portas = portas_novas(rec, d) if controle == "cortar" else None
    comum.reescrever_pcap(rec.pcap, destino, d / rec.escala, ordenar=bool(np.nan_to_num(d).any()), portas=portas)
    return ini


def ociosidade_real():
    """Ociosidade das conexões entre páginas nos humanos limpos reais (s), por receptor."""
    cat = comum.catalogo()
    pag = pd.read_csv(DIR_PAGINAS / "paginas.csv")
    linhas = []
    for receptor in RECEPTORES:
        for s in cat.index[cat["tipo"] == "humano"]:
            x = Sessao(cat.loc[s], pag, receptor)
            if not x.limpa:
                continue
            for c in np.unique(x.conexao[x.conexao >= 0]):
                m = np.flatnonzero(x.conexao == c)
                m = m[np.argsort(x.ticks[m])]
                p = m[x.payload[m]]
                if not len(p):
                    continue
                if x.pg[m[0]] < x.pg[p[0]]:
                    linhas.append((receptor, s, "preconexao", (x.ticks[p[0]] - x.ticks[m[0]]) / 1e6))
                tp, pgp = x.ticks[p], x.pg[p]
                linhas.extend((receptor, s, "keep_alive", (tp[i] - tp[i - 1]) / 1e6)
                              for i in range(1, len(p)) if pgp[i] != pgp[i - 1])
    d = pd.DataFrame(linhas, columns=["receptor", "sessao", "tipo", "ociosa_s"])
    r = d.groupby(["receptor", "tipo"])["ociosa_s"].describe(percentiles=[.1, .5, .9])
    r.to_csv(DIR_SAIDA / "ociosidade_real.csv", float_format="%.3f")
    print(r.round(1).to_string())


def main():
    arg = lambda k, padrao: sys.argv[sys.argv.index(k) + 1] if k in sys.argv else padrao
    if "--ociosidade" in sys.argv:
        ociosidade_real()
        return
    receptor = arg("--receptor", "corte")
    assert receptor in RECEPTORES, receptor
    com_fundo = receptor == "corte_com_fundo"
    series_rec = SERIES if com_fundo else ("pausa_carga",)
    print(f"receptor: {receptor}; séries {', '.join(series_rec)}")
    cat = comum.catalogo()
    pag = pd.read_csv(DIR_PAGINAS / "paginas.csv")
    ses = {}
    for s in cat.index:
        r = cat.loc[s]
        x = Sessao(r, pag, receptor)
        if r["tipo"] == "bot" or x.limpa:
            assert x.contigua(), s
            assert len(x.ini) == 12, s
            ses[s] = x
    n_limpos = sum(1 for x in ses.values() if x.tipo == "humano")
    print(f"sessões utilizáveis: {n_limpos} humanos limpos, {len(ses) - n_limpos} bots")
    sem_303 = sum(c is None for x in ses.values() for c in x.conexao_303)
    print(f"conexão do 303 seguinte achada em {sum(len(x.fim) for x in ses.values()) - sem_303} "
          f"de {sum(len(x.fim) for x in ses.values())} páginas")

    # 1. identidade
    tmp = Path(tempfile.mkdtemp())
    falhas, retirar_ok = [], True
    for x in ses.values():
        for serie in series_rec:
            espera = (x.ticks > x.marco[serie][x.pg])
            for controle in CONTROLES:
                for fundo in ("distancia", "proporcional"):
                    d, _ = gerar(x, x.espera[serie], serie, fundo, controle)
                    if np.isnan(d).any() or (d != 0).any():
                        falhas.append((x.nome, serie, fundo, controle, "deslocamento"))
                d, _ = gerar(x, x.espera[serie], serie, "retirar", controle)
                fora = np.isnan(d)
                retirar_ok &= bool(not (fora & ~espera).any() and (d[~fora] == 0).all())
        for controle in dict.fromkeys((CONTROLE, "cortar")):
            escrever(x, x.espera["pausa_carga"], "pausa_carga", FUNDO, controle, tmp / "id.pcap")
            if not filecmp.cmp(x.pcap, tmp / "id.pcap", shallow=False):
                falhas.append((x.nome, "pausa_carga", FUNDO, controle, "bytes"))
    print(f"1. identidade: {len(ses)} receptores × {len(series_rec)} séries × {len(CONTROLES)} CONTROLE × 2 FUNDO, deslocamento zero, e pcap "
          f"igual byte a byte: {'ok' if not falhas else falhas[:5]}; retirar só tira a espera: {retirar_ok}")

    # 2 e 3, em todos os pares
    lista = pares(ses)
    DIR_SAIDA.mkdir(parents=True, exist_ok=True)
    pd.DataFrame([dict(tipo=t, receptor=a.nome, doador=b.nome, prova=a.prova) for t, a, b in lista]) \
        .to_csv(DIR_SAIDA / "pares.csv", index=False)
    linhas = []
    for tipo, rec, doa in lista:
        for serie in series_rec:
            for controle in CONTROLES:
                for fundo in FUNDOS:
                    linhas.append(dict(tipo=tipo, receptor=rec.nome, doador=doa.nome, serie=serie,
                                       controle=controle, fundo=fundo,
                                       **checar(rec, doa.espera[serie], serie, fundo, controle)))
    chk = pd.DataFrame(linhas)
    chk.to_csv(DIR_SAIDA / ("checagens.csv" if com_fundo else "checagens_sem_fundo.csv"), index=False, float_format="%.6f")
    print(f"\n{len(lista)} pares ({PAREAMENTO}): " +
          ", ".join(f"{t} {n}" for t, n in pd.Series([p[0] for p in lista]).value_counts().sort_index().items()))
    print("2. fidelidade: espera medida contra a do doador; conteúdo da carga igual ao do receptor")
    for (serie, controle, fundo), g in chk.groupby(["serie", "controle", "fundo"], sort=False):
        print(f"  {serie:11s} {controle:8s} {fundo:12s} erro máx {g['erro_espera_us'].max():>9d} µs, "
              f"pares com erro {(g['erro_espera_us'] > 0).sum():4d}, carga diferente {(~g['estrutura_ok']).sum():4d}")
    print(f"4. ordem: pacotes que passam o seguinte da própria conexão, em todas as combinações: "
          f"{chk['inversoes_na_conexao'].sum()}")
    print("3. emenda: conexões em mais de uma página, quantas esticadas (com reuso = conteúdo em duas páginas), "
          "esticamento máximo; mediana [p90] por híbrido, série pausa_carga, FUNDO distancia")
    for controle in CONTROLES:
        g = chk[(chk["serie"] == "pausa_carga") & (chk["fundo"] == "distancia") & (chk["controle"] == controle)]
        print(f"  CONTROLE {controle}")
        for tipo, gt in g.groupby("tipo"):
            q = lambda c, f=".0f": f"{gt[c].median():{f}} [{gt[c].quantile(.9):{f}}]"
            print(f"    {tipo:20s} entre páginas {q('conexoes_entre_paginas')}, esticadas {q('conexoes_esticadas')} "
                  f"(com reuso {q('esticadas_com_reuso')}), esticamento máx {q('esticamento_max_s', '.1f')} s, "
                  f"híbridos com reuso esticado {(gt['esticadas_com_reuso'] > 0).mean():.0%}, "
                  f"conexões novas {q('conexoes_novas')}")

    if "--pcaps" in sys.argv:
        controle = arg("--controle", CONTROLE)
        assert controle in CONTROLES, controle
        tipos = tuple(arg("--tipos", "").split(",")) if "--tipos" in sys.argv else ("",)
        series = tuple(arg("--series", ",".join(series_rec)).split(","))
        assert set(series) <= set(series_rec), series
        versao = f"{controle}_{FUNDO}" if com_fundo else f"{controle}_sem_fundo"
        dest = DIR_SAIDA / "pcap" / versao
        lista = [p for p in lista if p[0].startswith(tipos)]
        if "--amostra" in sys.argv:
            n = int(arg("--amostra", 0))
            vistos = {}
            lista = [p for p in lista if vistos.setdefault(p[0], []).append(p) or len(vistos[p[0]]) <= n]
        fila = [(t, s, rec, doa) for t, rec, doa in lista for s in series]
        fila += [("identidade", "pausa_carga", x, x) for x in ses.values()]
        tarefas, paginas = [], []
        for tipo, serie, rec, doa in fila:
            nome = f"{tipo}__{serie}__{rec.nome}__{doa.nome}"
            ini = escrever(rec, doa.espera[serie], serie, FUNDO, controle, dest / f"{nome}.pcap")
            tarefas.append((dest / f"{nome}.pcap", DIR_SAIDA / "fluxos" / versao / f"{nome}.csv"))
            paginas += [dict(sessao=nome, prova=rec.prova, k=k, pagina=rec.paginas[k], t_ini=ini[k] / rec.escala,
                             t_fim=ini[k + 1] / rec.escala, no_corte=True, completa=True)
                        for k in range(len(rec.paginas))]
        comum.cicflow_varios(tarefas, sem_dup=True)
        (DIR_SAIDA / "paginas").mkdir(exist_ok=True)
        pd.DataFrame(paginas).to_csv(DIR_SAIDA / "paginas" / f"{versao}.csv.gz", index=False, float_format="%.6f")
        print(f"pcaps e flows de {len(tarefas)} híbridos em {dest.relative_to(comum.RAIZ)}/")
    print(f"saídas em {DIR_SAIDA.relative_to(comum.RAIZ)}/")


if __name__ == "__main__":
    main()
