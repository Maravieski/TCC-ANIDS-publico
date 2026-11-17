#!/usr/bin/env python3
"""comum.py: F1, protocolo em código (dados congelados, folds, seeds, métricas, cenários)

Módulo importado por todos os scripts de experimentos/ (sem número). O porquê de
cada regra mora em docs/protocolo-experimental.md; aqui fica só a implementação:
  - §1  leitura dos dados congelados: catálogo das 150 sessões, flows do CICFlowMeter, pacotes dos pcaps;
        recorte de pcap na tentativa (§1.1); fim da carga e pausas por página (§4.6); tráfego
        de fundo (§4.2, P4, DC49)
  - §3  folds agrupados (participante / conta de bot), 20 seeds, variante de fora
  - §2  métricas: detecção a 5% de FPR e ROC AUC por variante (média por fold); cenários
  - §4  pipeline, detectores e configurações da grade (DC44)

Convenção de score: quanto MAIOR, mais parecido com bot. Detectores do sklearn
que devolvem "maior = mais normal" (ex.: IsolationForest.score_samples) precisam
ser negados antes de entrar aqui.

Pipeline, detectores e configurações ficam com as opções recomendadas na ficha de
decisões, como parâmetros; o pré-registro (F5) confirma cada uma e fixa PRE_REGISTRO.

Rodar `python -I experimentos/comum.py` faz só as checagens estruturais (contagens,
folds sem vazamento, limiar, cenários e detectores em dados sintéticos). Nenhum
detector roda em dado real.
"""

import csv
import json
import os
import re
import struct
import subprocess
from collections import namedtuple
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from itertools import combinations
from math import floor
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats
from sklearn.covariance import EmpiricalCovariance, LedoitWolf
from sklearn.decomposition import PCA
from sklearn.ensemble import IsolationForest, RandomForestClassifier
from sklearn.metrics import roc_auc_score
from sklearn.model_selection import (GroupKFold, KFold, StratifiedGroupKFold,
                                     StratifiedKFold)
from sklearn.neighbors import LocalOutlierFactor
from sklearn.svm import OneClassSVM

# ---------------------------------------------------------------------------
# Caminhos e constantes do protocolo
# ---------------------------------------------------------------------------

RAIZ = Path(__file__).resolve().parent.parent
DIR_CSV = RAIZ / "data" / "cicflow_output"
DIR_PCAP = RAIZ / "data" / "Datasets" / "sessoes"
MANIFESTO = DIR_PCAP / "manifest_recorte.csv"
BOT_SESSIONS = RAIZ / "data" / "eda" / "bot_sessions.jsonl"
DIR_RESULTADOS = RAIZ / "experimentos" / "resultados"
DIR_FLUXOS = DIR_RESULTADOS / "21_fluxos"  # CSVs do CICFlowMeter sobre o pcap recortado (§1.1)
# com e sem o corte do resumo (§1.2), sem o tráfego de fundo; corte_com_fundo é o corte com ele (§7 atalho 9, DC49)
VERSOES_FLUXOS = ("corte", "sem_corte", "corte_com_fundo")

IP_SERVIDOR = "10.0.0.59"  # §1: direção por flow sempre pela coluna src_ip

X_CARGA = 3.0  # §4.6 (DC42): silêncio que encerra a carga da página; 2 e 5 s são sensibilidade
LIMITE_PEDIDO_S = 1.0  # §5, decisão "pedido": pedido = conexão do 303 seguinte no último 1 s da página
RE_3XX = re.compile(rb"HTTP/1\.[01] 3\d\d ")

VARIANTES = ("constante", "poisson", "gamma_lognormal")

# §3, parâmetros da validação (DC39)
K_FOLDS = 5
SEEDS = tuple(range(20))

# §2
FPR_ALVO = 0.05

# §2, cenários de prevalência sobre as variantes reais (fixados antes dos resultados).
# "pior_caso" não tem pesos: é o mínimo entre as variantes.
PESOS_CENARIOS = {
    "igualmente_comuns": {"constante": 1 / 3, "poisson": 1 / 3, "gamma_lognormal": 1 / 3},
    # decisão "pesogl" (autor, DC51): GL fora do realista, constante e Poisson em 1 para 3
    "realista": {"constante": 0.25, "poisson": 0.75, "gamma_lognormal": 0.0},
}
# sensibilidade do realista (DC51): os pesos de antes, com o GL a 0,1; só na leitura (60_figuras)
PESOS_REALISTA_COM_GL = {"constante": 0.2, "poisson": 0.7, "gamma_lognormal": 0.1}
CENARIOS = ("pior_caso", "igualmente_comuns", "realista")
# §2, cenários com híbridos (decisão "pesoshib", DC50). Realista: os 0,1 do HB na
# proporção dos reais, que se reescalam para 0,9; BH e embaralhado sem peso.
# Igualmente comuns: peso igual para cada variante vista (1/8 com as 8), em resumo_cenarios.
PESOS_HIBRIDOS = {
    "realista": {"constante": 0.225, "poisson": 0.675, "gamma_lognormal": 0.0,
                 "HB-constante": 0.025, "HB-poisson": 0.075, "HB-gamma_lognormal": 0.0},
}
PRE_REGISTRO = True  # pré-registro (DC51): daqui em diante as regras do protocolo estão fixadas; o 50_grade.py aceita dado real

# Contagens esperadas do dado congelado (§1); o catálogo falha se não bater.
N_HUMANOS, N_PARTICIPANTES = 60, 33
N_BOTS, N_CONTAS = 90, 30


# ---------------------------------------------------------------------------
# §1 Leitura dos dados congelados
# ---------------------------------------------------------------------------

def catalogo():
    """Uma linha por sessão (150), na ordem humanos e depois bots.

    Colunas: sessao (nome do CSV/pcap sem extensão), tipo ('humano'/'bot'),
    grupo (login do participante ou conta do bot: é o que o GroupKFold agrupa),
    variante (None nos humanos), prova, tag (do manifesto, só humanos),
    delays (lista de esperas programadas, só bots), tentativa (attempt_id do
    Moodle, só bots), timestart (epoch UTC do manifesto, só humanos), csv, pcap.
    """
    linhas = []
    with open(MANIFESTO, newline="") as f:
        for r in csv.DictReader(f):
            if r["status"] != "ok":
                continue
            sessao = Path(r["out"]).stem
            ts = datetime.strptime(r["timestart"], "%Y-%m-%d %H:%M:%S")
            linhas.append(dict(sessao=sessao, tipo="humano", grupo=r["login"],
                               variante=None, prova=r["prova"], tag=r["tag"] or None,
                               delays=None, tentativa=None,
                               timestart=ts.replace(tzinfo=timezone.utc).timestamp()))
    with open(BOT_SESSIONS) as f:
        for l in f:
            r = json.loads(l)
            linhas.append(dict(sessao=f"{r['username']}_{r['prova']}", tipo="bot",
                               grupo=r["username"], variante=r["variante"],
                               prova=r["prova"], tag=None, delays=r["delays"],
                               tentativa=r["attempt_id"], timestart=None))
    cat = pd.DataFrame(linhas)
    cat["csv"] = [DIR_CSV / f"{s}.csv" for s in cat["sessao"]]
    cat["pcap"] = [DIR_PCAP / f"{s}.pcap" for s in cat["sessao"]]

    hum, bot = cat[cat["tipo"] == "humano"], cat[cat["tipo"] == "bot"]
    assert len(hum) == N_HUMANOS and hum["grupo"].nunique() == N_PARTICIPANTES
    assert len(bot) == N_BOTS and bot["grupo"].nunique() == N_CONTAS
    assert set(bot["variante"]) == set(VARIANTES)
    assert cat["sessao"].is_unique
    faltando = [p.name for p in cat["csv"] if not p.exists()]
    assert not faltando, f"CSVs do CICFlowMeter faltando: {faltando}"
    return cat.set_index("sessao", drop=False)


def ler_flows(sessao, versao="corte", sem_dup=False):
    """Flows do CICFlowMeter de uma sessão, com a coluna booleana `fwd_e_s2c`.

    versao: "corte" (padrão do estudo: pcap recortado na tentativa, sem o
    resumo e sem o tráfego de fundo), "sem_corte" (recortado na tentativa, com o
    resumo, sem fundo), "corte_com_fundo" (o corte com o tráfego de fundo: §7
    atalho 9, DC49), "janela" (pcap original sem o fundo, janela inteira da
    coleta: a versão com o atalho do pré-roll, §7) ou "coleta" (CSV congelado da
    janela inteira, só como registro; tem 19 linhas duplicadas pelo bug do
    CICFlowMeter, §1.3). As quatro primeiras saem do 21_fluxos.py, pelo
    CICFlowMeter determinístico; sem_dup=True lê a versão com a correção da
    contagem dupla do primeiro pacote (pasta <versao>_sem_dup).

    Cuidado (§1): nas 48 humanas unidirecionais o fwd é servidor→cliente; nas
    bidirecionais (12 humanas e os 90 bots) o fwd é cliente→servidor. Toda coluna
    fwd_*/bwd_* precisa ser lida através de `fwd_e_s2c`, nunca pelo nome.
    """
    if versao == "coleta":
        caminho = DIR_CSV / f"{sessao}.csv"
    elif versao in VERSOES_FLUXOS + ("janela",):
        caminho = DIR_FLUXOS / (versao + ("_sem_dup" if sem_dup else "")) / f"{sessao}.csv"
    else:
        raise ValueError(f"versão de flows desconhecida: {versao}")
    return ler_csv_flows(caminho)


def ler_csv_flows(caminho):
    """Um CSV do CICFlowMeter (sessão real ou híbrido) com a coluna `fwd_e_s2c` (§1)."""
    df = pd.read_csv(caminho)
    df["fwd_e_s2c"] = df["src_ip"] == IP_SERVIDOR
    return df


Pacote = namedtuple("Pacote", "t s2c cliente seq n_payload payload")


def pacotes(pcap, todos=False):
    """Pacotes TCP/IPv4 de um pcap, na ordem do arquivo, só com a biblioteca padrão.

    Cada Pacote traz t (epoch), s2c (True se saiu do servidor), cliente (ip, porta
    do outro lado), seq (número de sequência TCP), n_payload (bytes de payload
    pelo cabeçalho IP, não afetado pelo snaplen) e payload (bytes capturados).
    Lê pcap clássico (micro ou nanossegundo); pcapng dá erro.
    todos=True devolve None no lugar de cada registro que não é TCP/IPv4, para
    alinhar com `registros`.
    """
    b = Path(pcap).read_bytes()
    magic = b[:4]
    if magic in (b"\xd4\xc3\xb2\xa1", b"\x4d\x3c\xb2\xa1"):
        fim = "<"
    elif magic in (b"\xa1\xb2\xc3\xd4", b"\xa1\xb2\x3c\x4d"):
        fim = ">"
    else:
        raise ValueError(f"{pcap}: não é pcap clássico (magic {magic.hex()})")
    escala = 1e9 if magic in (b"\x4d\x3c\xb2\xa1", b"\xa1\xb2\x3c\x4d") else 1e6
    link = struct.unpack(fim + "I", b[20:24])[0]
    cab_link = {1: 14, 113: 16, 276: 20}  # Ethernet, Linux SLL, Linux SLL2
    if link not in cab_link:
        raise ValueError(f"{pcap}: link-type {link} não suportado")
    srv = bytes(int(x) for x in IP_SERVIDOR.split("."))
    off = 24
    while off + 16 <= len(b):
        seg, frac, incl, _ = struct.unpack(fim + "IIII", b[off:off + 16])
        ip = b[off + 16 + cab_link[link]:off + 16 + incl]
        off += 16 + incl
        if len(ip) < 20 or ip[0] >> 4 != 4 or ip[9] != 6:
            if todos:
                yield None
            continue
        ihl = (ip[0] & 15) * 4
        total = struct.unpack(">H", ip[2:4])[0]
        tcp = ip[ihl:total]
        doff = (tcp[12] >> 4) * 4
        porta_src, porta_dst, seq = struct.unpack(">HHI", tcp[:8])
        s2c = ip[12:16] == srv
        outro, porta = (ip[16:20], porta_dst) if s2c else (ip[12:16], porta_src)
        yield Pacote(seg + frac / escala, s2c, (".".join(map(str, outro)), porta), seq,
                     total - ihl - doff, tcp[doff:])


def recortar_pcap(origem, destino, intervalos, fora=None):
    """Copia para `destino` só os registros de `origem` com tempo em algum [a, b).

    intervalos=None mantém todos os tempos; `fora` é um conjunto de índices de
    registro (na ordem do arquivo, como `pacotes(todos=True)`) que não entram
    (tráfego de fundo, `registros_de_fundo`). Os registros são copiados byte a
    byte (cabeçalho do pcap e de cada pacote), sem reescrever nada. Devolve
    quantos pacotes ficaram.
    """
    b = Path(origem).read_bytes()
    fim = "<" if b[:4] in (b"\xd4\xc3\xb2\xa1", b"\x4d\x3c\xb2\xa1") else ">"
    escala = 1e9 if b[:4] in (b"\x4d\x3c\xb2\xa1", b"\xa1\xb2\x3c\x4d") else 1e6
    iv = None if intervalos is None else np.asarray(intervalos, dtype=float).reshape(-1, 2)
    fora = fora or set()
    partes, n, off, i = [b[:24]], 0, 24, 0
    while off + 16 <= len(b):
        seg, frac, incl, _ = struct.unpack(fim + "IIII", b[off:off + 16])
        t = seg + frac / escala
        if i not in fora and (iv is None or ((t >= iv[:, 0]) & (t < iv[:, 1])).any()):
            partes.append(b[off:off + 16 + incl])
            n += 1
        off += 16 + incl
        i += 1
    Path(destino).parent.mkdir(parents=True, exist_ok=True)
    Path(destino).write_bytes(b"".join(partes))
    return n


# CICFlowMeter determinístico (§1.3): o mesmo ambiente do scripts/04_run_cicflow.sh,
# com a thread de coleta por relógio desligada. Usado pelo 21 (reais) e pelo 31 (híbridos).
CICFLOW_PYTHON = Path.home() / ".virtualenvs" / "default" / "bin" / "python"
CICFLOW_VERSAO = "0.5.0"
CICFLOW_RUNNER = """
import sys
from cicflowmeter import sniffer
sniffer._start_periodic_gc = lambda session, interval=None: None
sys.argv = ["cicflowmeter", "-f", sys.argv[1], "-c", sys.argv[2]]
sniffer.main()
"""
# Correção adotada (autor, DC44; §7 atalho 10): o 0.5.0 conta duas vezes o
# primeiro pacote de cada flow (FlowSession.process cria o Flow com o pacote e
# chama add_packet com ele de novo). Começar o Flow com a lista vazia deixa o
# add_packet seguinte contar o pacote uma vez; o resto do Flow não muda.
CICFLOW_SEM_DUPLICATA = """
from cicflowmeter import flow as _f
_init = _f.Flow.__init__
def _sem_dup(self, packet, direction):
    _init(self, packet, direction)
    self.packets = []
_f.Flow.__init__ = _sem_dup
"""


def cicflow_versao():
    return subprocess.run([str(CICFLOW_PYTHON), "-c",
                           "import importlib.metadata as m; print(m.version('cicflowmeter'))"],
                          check=True, capture_output=True, text=True).stdout.strip()


def cicflow(pcap, csv, sem_dup=False):
    """CICFlowMeter determinístico sobre um pcap (sem a thread de coleta por relógio);
    sem_dup=True também corrige a contagem dupla do primeiro pacote de cada flow."""
    Path(csv).parent.mkdir(parents=True, exist_ok=True)
    codigo = (CICFLOW_SEM_DUPLICATA if sem_dup else "") + CICFLOW_RUNNER
    subprocess.run([str(CICFLOW_PYTHON), "-c", codigo, str(pcap), str(csv)],
                   check=True, capture_output=True)


def cicflow_varios(tarefas, sem_dup=False):
    """cicflow em paralelo sobre uma lista de (pcap, csv), conferindo a versão antes."""
    versao = cicflow_versao()
    assert versao == CICFLOW_VERSAO, f"cicflowmeter {versao}, esperado {CICFLOW_VERSAO}"
    with ThreadPoolExecutor(max_workers=max(1, (os.cpu_count() or 2) // 2)) as ex:
        list(ex.map(lambda t: cicflow(*t, sem_dup=sem_dup), tarefas))


def registros(pcap):
    """Todos os registros de um pcap clássico, na ordem do arquivo.

    Devolve (ticks, escala, partes): ticks é o tempo de cada registro em unidades
    do arquivo (inteiro, µs ou ns), escala é quantos ticks há num segundo e
    partes são (cabeçalho do pcap, lista com os bytes de cada registro). Tempo
    inteiro para deslocar pacotes sem erro de arredondamento.
    """
    b = Path(pcap).read_bytes()
    fim = "<" if b[:4] in (b"\xd4\xc3\xb2\xa1", b"\x4d\x3c\xb2\xa1") else ">"
    escala = 10**9 if b[:4] in (b"\x4d\x3c\xb2\xa1", b"\xa1\xb2\x3c\x4d") else 10**6
    ticks, regs, off = [], [], 24
    while off + 16 <= len(b):
        seg, frac, incl, _ = struct.unpack(fim + "IIII", b[off:off + 16])
        ticks.append(seg * escala + frac)
        regs.append(b[off:off + 16 + incl])
        off += 16 + incl
    return np.array(ticks, dtype=np.int64), escala, (b[:24], regs)


def _soma_ck(ck, antigo, novo):
    """Checksum da internet atualizado quando uma palavra de 16 bits muda (RFC 1624, eq. 3)."""
    s = (~ck & 0xFFFF) + (~antigo & 0xFFFF) + novo
    s = (s & 0xFFFF) + (s >> 16)
    s = (s & 0xFFFF) + (s >> 16)
    return ~s & 0xFFFF


def trocar_porta_cliente(reg, link, nova):
    """Registro de pcap (cabeçalho de 16 bytes incluído) com a porta do cliente trocada.

    O lado do cliente é o que não é IP_SERVIDOR (porta de destino nos pacotes do
    servidor, de origem nos do cliente). O checksum do TCP é atualizado pela
    diferença (RFC 1624), sem recalcular sobre o payload: funciona com payload
    cortado pelo snaplen e preserva um checksum já inválido na captura (offload
    da placa), que o CICFlowMeter não confere.
    """
    cab_link = {1: 14, 113: 16, 276: 20}[link]
    b = bytearray(reg)
    ip = 16 + cab_link
    tcp = ip + (b[ip] & 15) * 4
    s2c = bytes(b[ip + 12:ip + 16]) == bytes(int(x) for x in IP_SERVIDOR.split("."))
    p = tcp + (2 if s2c else 0)
    antiga = struct.unpack(">H", b[p:p + 2])[0]
    ck = struct.unpack(">H", b[tcp + 16:tcp + 18])[0]
    b[p:p + 2] = struct.pack(">H", nova)
    b[tcp + 16:tcp + 18] = struct.pack(">H", _soma_ck(ck, antiga, nova))
    return bytes(b)


def reescrever_pcap(origem, destino, deslocamento, ordenar=False, portas=None):
    """Escreve em `destino` os registros de `origem` deslocados no tempo.

    deslocamento: um valor por registro (alinhado com `registros`), em segundos;
    NaN tira o registro. Cada deslocamento vira um número inteiro de ticks. Os
    registros ficam na ordem do arquivo de origem (alguns pcaps da coleta têm
    registro fora de ordem de tempo, e reordenar mudaria o arquivo) ou, com
    ordenar=True, em ordem de tempo, como numa captura. Só o tempo do cabeçalho
    de cada registro muda; o resto é copiado byte a byte, a não ser que
    `portas` (um inteiro por registro, 0 = manter) troque a porta do cliente
    (`trocar_porta_cliente`; usado pelo CONTROLE "cortar" do 31_hibridos.py).
    Devolve os tempos novos (em segundos) dos registros escritos, na ordem escrita.
    """
    ticks, escala, (cab, regs) = registros(origem)
    fim = "<" if cab[:4] in (b"\xd4\xc3\xb2\xa1", b"\x4d\x3c\xb2\xa1") else ">"
    d = np.asarray(deslocamento, dtype=float)
    assert len(d) == len(regs)
    if portas is not None:
        link = struct.unpack(fim + "I", cab[20:24])[0]
        regs = [trocar_porta_cliente(r, link, int(q)) if q else r for r, q in zip(regs, portas)]
    fica = ~np.isnan(d)
    novos = ticks[fica] + np.round(d[fica] * escala).astype(np.int64)
    indices = np.flatnonzero(fica)
    if ordenar:
        o = np.argsort(novos, kind="stable")
        indices, novos = indices[o], novos[o]
    partes = [cab]
    for i, n in zip(indices, novos):
        seg, frac = divmod(int(n), escala)
        partes.append(struct.pack(fim + "II", seg, frac) + regs[i][8:])
    Path(destino).parent.mkdir(parents=True, exist_ok=True)
    Path(destino).write_bytes(b"".join(partes))
    return novos / escala


def fim_da_carga(t, x=X_CARGA):
    """Fim da carga de uma página (§4.6, DC42).

    t: tempos em ordem do início da página e dos pacotes servidor→cliente com
    payload dela. A carga acaba no primeiro intervalo > x; sem nenhum, no último pacote.
    """
    quebra = np.where(np.diff(t) > x)[0]
    return t[quebra[0]] if len(quebra) else t[-1]


def registros_de_fundo(pcap, pag_s, x=X_CARGA, limite_pedido=LIMITE_PEDIDO_S):
    """Índices (ordem do arquivo) dos registros de tráfego de fundo de uma sessão (§4.2, P4, DC49).

    pcap: o pcap original da sessão; pag_s: as páginas dela no paginas.csv
    (todas, com e sem corte). Em cada página com payload servidor→cliente, a
    carga acaba em `fim_da_carga` (X = 3 s), como na `pausa_carga`. Pedido da
    página seguinte: registros sem payload do servidor da conexão do 303 que
    fecha a página, no último `limite_pedido` s dela (a mesma regra do
    31_hibridos.py). Fundo = as conexões com payload servidor→cliente depois do
    fim da carga e antes do fim da página (autosave, AJAX, recarga); delas saem:
      - todos os registros, nas duas direções, nessa janela, menos o pedido
        (resposta, pedido do cliente, abertura, confirmações)
      - os sem payload depois do fim da página, até o próximo payload da
        conexão (fechamento)
    O gatilho é só o payload servidor→cliente, visível igual nas 48 sessões
    unidirecionais e nas 12 bidirecionais: payload cliente→servidor sozinho (o
    keep-alive de 1 byte do navegador) só aparece nas bidirecionais e criaria
    uma diferença entre os dois tipos de captura (P7).
    """
    pk = list(pacotes(pcap, todos=True))
    t = np.array([p.t if p else np.nan for p in pk])
    pl = np.array([bool(p and p.n_payload) for p in pk])
    s2c_pl = np.array([bool(p and p.s2c and p.n_payload) for p in pk])
    cli = [p.cliente if p else None for p in pk]
    us = lambda v: int(round(v * 1e6))
    c303 = {us(p.t): p.cliente for p in pk if p and p.s2c and p.n_payload and RE_3XX.match(p.payload)}
    por_con = {}
    for i in np.argsort(t, kind="stable"):
        if cli[i] is not None:
            por_con.setdefault(cli[i], []).append(i)
    fora = set()
    for r in pag_s.itertuples():
        dentro = (t >= r.t_ini) & (t < r.t_fim)
        tp = np.sort(t[dentro & s2c_pl])
        if not len(tp):
            continue
        fc = fim_da_carga(tp, x)
        c_fim = c303.get(us(r.t_fim))
        pedido = lambda i: cli[i] == c_fim and t[i] >= r.t_fim - limite_pedido and not s2c_pl[i]
        conexoes = {cli[i] for i in np.where(dentro & (t > fc) & s2c_pl)[0]}
        for c in conexoes:
            for i in por_con[c]:
                if fc < t[i] < r.t_fim and not pedido(i):
                    fora.add(int(i))
                elif t[i] >= r.t_fim:
                    if pl[i]:
                        break
                    fora.add(int(i))
    return fora


def pausas(sessao, pag, xs=(X_CARGA,), versao="corte"):
    """Pausas das páginas completas de uma sessão na versão com corte (§4.6).

    versao: o pcap recortado lido, "corte" (sem fundo, a principal) ou
    "corte_com_fundo"; a pausa_carga é a mesma nas duas, e a `pausa` só é a
    do atalho 9 na com fundo (na sem fundo coincide com a pausa_carga).

    pag: o paginas.csv do 20_paginas.py (todas as sessões ou só esta). Uma linha
    por página completa no corte, em ordem, com k, pagina, t_ini, t_fim e, sobre
    os pacotes servidor→cliente com payload do pcap recortado pelo 21_fluxos.py:
      duracao        303 a 303
      pausa          último pacote com payload até t_fim (DC41; versão com atalho, §7 atalho 9)
      carga          duracao - pausa
      pausa_carga_x  fim da carga até t_fim, para cada x de xs; a carga acaba no
                     primeiro intervalo > x (DC42)
      pausa_carga    a de X_CARGA, a série da F1
    """
    t_all = np.sort([p.t for p in pacotes(DIR_FLUXOS / "pcap" / versao / f"{sessao}.pcap")
                     if p.s2c and p.n_payload])
    g = pag[(pag["sessao"] == sessao) & pag["no_corte"] & pag["completa"]].sort_values("k")
    linhas = []
    for _, p in g.iterrows():
        t = t_all[(t_all >= p["t_ini"]) & (t_all < p["t_fim"])]
        linha = dict(sessao=sessao, k=p["k"], pagina=str(p["pagina"]), t_ini=p["t_ini"], t_fim=p["t_fim"],
                     duracao=p["t_fim"] - p["t_ini"], pausa=p["t_fim"] - t[-1], carga=t[-1] - p["t_ini"])
        for x in sorted(set(xs) | {X_CARGA}):
            linha[f"pausa_carga_{x:g}"] = p["t_fim"] - fim_da_carga(t, x)
        linha["pausa_carga"] = linha[f"pausa_carga_{X_CARGA:g}"]
        linhas.append(linha)
    return pd.DataFrame(linhas)


# ---------------------------------------------------------------------------
# §3 Folds
# ---------------------------------------------------------------------------

def folds(cat, seed, agrupado=True):
    """Fold de teste (0..K-1) de cada sessão, para uma seed.

    Humanos e bots são divididos separadamente e o fold k junta os dois:
      agrupado=True  (padrão do estudo): GroupKFold por participante nos humanos;
                     StratifiedGroupKFold por conta nos bots, estratificado por
                     variante (2 contas de cada variante por fold).
      agrupado=False (só para o 40_groupkfold.py): KFold comum por sessão nos
                     humanos e StratifiedKFold por variante nos bots, ignorando
                     participante e conta.
    """
    fold = pd.Series(-1, index=cat.index, name="fold")
    hum = cat[cat["tipo"] == "humano"]
    bot = cat[cat["tipo"] == "bot"]
    if agrupado:
        div_h = GroupKFold(n_splits=K_FOLDS, shuffle=True, random_state=seed)
        div_b = StratifiedGroupKFold(n_splits=K_FOLDS, shuffle=True, random_state=seed)
        it_h = div_h.split(hum, groups=hum["grupo"])
        it_b = div_b.split(bot, bot["variante"], groups=bot["grupo"])
    else:
        it_h = KFold(n_splits=K_FOLDS, shuffle=True, random_state=seed).split(hum)
        it_b = StratifiedKFold(n_splits=K_FOLDS, shuffle=True,
                               random_state=seed).split(bot, bot["variante"])
    for k, (_, te) in enumerate(it_h):
        fold.loc[hum.index[te]] = k
    for k, (_, te) in enumerate(it_b):
        fold.loc[bot.index[te]] = k
    assert (fold >= 0).all()
    return fold


def variantes_de_fora():
    """As 3 combinações (vistas, fora) da regra da variante de fora (§3)."""
    return [(tuple(v for v in VARIANTES if v != fora), fora) for fora in VARIANTES]


def scores_fora_da_amostra(cat, X, pontuar, seed, supervisionado=False,
                           variantes_treino=None, agrupado=True):
    """Score fora da amostra de cada sessão, para uma seed.

    X: DataFrame de features indexado por sessao (mesmo índice do catálogo).
    pontuar(X_treino, y_treino, X_teste) -> array de scores (maior = mais bot).
      y_treino é 1 para bot e 0 para humano.
    supervisionado=False: o treino usa só os humanos fora do fold (one-class).
    supervisionado=True: o treino usa humanos e bots fora do fold; com
      `variantes_treino`, só bots dessas variantes entram no treino (variante de fora).

    Devolve DataFrame com sessao, tipo, variante, fold, score. Sessões sintéticas
    (híbridos) nunca entram aqui como treino: chegam só como teste, pela F3.
    """
    X = X.loc[cat.index]
    fold = folds(cat, seed, agrupado=agrupado)
    y = (cat["tipo"] == "bot").astype(int)
    score = pd.Series(np.nan, index=cat.index)
    for k in range(K_FOLDS):
        teste = fold == k
        treino = ~teste
        if supervisionado:
            if variantes_treino is not None:
                treino &= (cat["tipo"] == "humano") | cat["variante"].isin(variantes_treino)
        else:
            treino &= cat["tipo"] == "humano"
        score[teste] = pontuar(X[treino], y[treino], X[teste])
    assert score.notna().all()
    return pd.DataFrame({"sessao": cat.index, "tipo": cat["tipo"].values,
                         "variante": cat["variante"].values, "fold": fold.values,
                         "score": score.values})


# ---------------------------------------------------------------------------
# §2 Métricas
# ---------------------------------------------------------------------------

def limiar_fpr(scores_humanos, fpr=FPR_ALVO):
    """Maior limiar t que deixa no máximo floor(fpr·n) humanos com score > t.

    Com n=60 e 5%, no máximo 3 humanos ficam acima. Empates no limiar ficam
    abaixo, então o FPR realizado nunca passa do alvo.
    """
    s = np.sort(np.asarray(scores_humanos, dtype=float))[::-1]
    return float(s[floor(fpr * len(s))])


def metricas(oof, fpr=FPR_ALVO):
    """Métricas de uma seed a partir dos scores fora da amostra.

    oof: saída de `scores_fora_da_amostra` (ou o mesmo formato, com híbridos como
    variantes extras). Devolve dict com limiar, fpr_realizado e, por variante,
    deteccao[v] (fração acima do limiar) e auc[v] (humanos vs. bots da variante).

    O limiar junta os humanos de todos os folds (não há alternativa por fold);
    a AUC é calculada dentro de cada fold e depois tirada a média (AUC_avg,
    Forman & Scholz 2010), para não misturar escalas de modelos diferentes (§3).
    """
    humanos = oof["tipo"] == "humano"
    hum = oof.loc[humanos, "score"].to_numpy()
    t = limiar_fpr(hum, fpr)
    out = {"limiar": t, "fpr_realizado": float(np.mean(hum > t)),
           "deteccao": {}, "auc": {}, "deteccao_fold": {}, "auc_fold": {}}
    for v, g in oof[~humanos].groupby("variante"):
        out["deteccao"][v] = float(np.mean(g["score"].to_numpy() > t))
        aucs = {}
        for k, gk in g.groupby("fold"):
            h = oof.loc[humanos & (oof["fold"] == k), "score"].to_numpy()
            b = gk["score"].to_numpy()
            y = np.r_[np.zeros(len(h)), np.ones(len(b))]
            aucs[k] = roc_auc_score(y, np.r_[h, b])
        out["auc"][v] = float(np.mean(list(aucs.values())))
        # por fold, para o teste corrigido (decisão "diferença", §2): detecção com o limiar da seed
        out["deteccao_fold"][v] = {k: float(np.mean(gk["score"].to_numpy() > t)) for k, gk in g.groupby("fold")}
        out["auc_fold"][v] = {k: float(a) for k, a in aucs.items()}
    return out


def teste_corrigido(dif, k=K_FOLDS):
    """Teste t corrigido para k-fold repetido (decisão "diferença", §2).

    Bouckaert & Frank (2004), §3.3, sobre a correção de Nadeau & Bengio (1999/2003):
    dif = as k·r diferenças pareadas (mesmo fold e seed) entre duas configurações;
    t = média / √((1/(k·r) + n₂/n₁)·s²), com n₂/n₁ = 1/(k − 1) no k-fold, e k·r − 1
    graus de liberdade. Devolve (média, t, p bilateral)."""
    d = np.asarray(dif, dtype=float)
    d = d[~np.isnan(d)]
    n, m = len(d), float(d.mean())
    s2 = float(d.var(ddof=1))
    if s2 == 0.0:
        return m, (0.0 if m == 0 else np.inf * np.sign(m)), (1.0 if m == 0 else 0.0)
    t = m / np.sqrt((1.0 / n + 1.0 / (k - 1)) * s2)
    return m, float(t), float(2 * stats.t.sf(abs(t), n - 1))


def benjamini_hochberg(p, alfa=0.05):
    """Quais p passam no Benjamini-Hochberg a `alfa` (decisão "diferença": uma família por pergunta)."""
    p = np.asarray(p, dtype=float)
    ordem = np.argsort(p)
    lim = alfa * np.arange(1, len(p) + 1) / len(p)
    ok = p[ordem] <= lim
    passa = np.zeros(len(p), dtype=bool)
    if ok.any():
        passa[ordem[: np.nonzero(ok)[0].max() + 1]] = True
    return passa


def resumo_cenarios(deteccao):
    """Resumo entre variantes nos três cenários do §2.

    deteccao: {variante: taxa}. Com 2 variantes (escolha pela variante de fora),
    os pesos são renormalizados sobre as vistas. Com híbridos, usa PESOS_HIBRIDOS.
    """
    vs = set(deteccao)
    out = {"pior_caso": min(deteccao.values())}
    if vs <= set(VARIANTES):
        tabelas = PESOS_CENARIOS
    elif PESOS_HIBRIDOS is None:
        raise NotImplementedError(
            f"pesos de cenário para {sorted(vs - set(VARIANTES))} ainda não fixados (roadmap F5)")
    else:
        tabelas = {"igualmente_comuns": dict.fromkeys(vs, 1.0), **PESOS_HIBRIDOS}
    for nome, pesos in tabelas.items():
        total = sum(pesos.get(v, 0.0) for v in vs)
        # só híbridos sem peso no cenário (BH, embaralhado no realista): sem resumo
        out[nome] = sum(pesos.get(v, 0.0) / total * deteccao[v] for v in vs) if total else float("nan")
    return out


def resumo_seeds(valores):
    """Média, desvio, mínimo e máximo de uma métrica ao longo das seeds."""
    a = np.asarray(valores, dtype=float)
    return {"media": float(a.mean()), "desvio": float(a.std(ddof=1)) if len(a) > 1 else 0.0,
            "min": float(a.min()), "max": float(a.max())}


# ---------------------------------------------------------------------------
# §4 Pipeline, detectores e configurações (opções recomendadas na ficha, DC44)
# ---------------------------------------------------------------------------

FAMILIAS = ("f1", "f2", "f3", "f4", "f5")
# §7 atalho 11: bulk do CICFlowMeter depende do payload cliente→servidor capturado
COLUNAS_BULK = ("byts_b_avg", "pkts_b_avg", "blk_rate_avg")
# decisão "pipeline": razões e índices ficam como estão; o resto é escala positiva
INDICES = ("_cv", "iqr_mediana", "burstiness", "memoria", "sampen", "log_media", "log_desvio",
           "hurst", "frac_gt")
COLUNAS_S2C_A2 = ("pkts", "bytes", "pkt_len_max", "pkt_len_min", "pkt_len_mean", "pkt_len_std", "header_len",
                  "iat_tot", "iat_max", "iat_min", "iat_mean", "iat_std", "psh_flags", "urg_flags", "init_win_byts",
                  "seg_size_avg", "pkts_s", "byts_b_avg", "pkts_b_avg", "blk_rate_avg", "subflow_pkts", "subflow_byts")
DETECTORES = ("if", "lof", "ocsvm", "gauss")
# Gaussiano (decisão "gauss", §4.4): quatro formas da covariância. "gauss" aponta para a
# principal, escolhida pela regra só com humanos (42_gaussiano.py) antes do pré-registro;
# as outras três rodam como sensibilidade ("gauss_<forma>").
GAUSS_FORMAS = ("lw", "diag", "pca", "pinv")   # A Ledoit-Wolf, B diagonal, C componentes, D pseudo-inversa
GAUSS_PRINCIPAL = "lw"     # pela regra só com humanos do 42_gaussiano.py (DC50)
GAUSS_PCA_FRACAO = 0.95    # fração da variância guardada pela C (autor, DC50)
SUPERVISIONADO = "rf"
AGREGACOES = ("media", "maximo")     # decisão "agreg": as duas, como configurações
TAU_NUCLEO = 1.0
# decisão "baselines" (autor, DC50): A, lista curta fixada (as quatro do R2 e uma por família
# nova), e B, a melhor feature única escolhida pela variante de fora ("baseline_melhor")
BASELINES = ("f2_cv", "f2_hurst_rs", "f2_frac_gt_3", "f2_maximo",     # as quatro do R2
             "f1_mediana", "f3_bytes_mediana", "f4_bytes")            # uma por família nova


# decisão "cortes" (autor, DC50; §4.2): saem da grade as colunas que a 24_eda.ipynb
# propôs (resultados/24_eda/cortes_propostos.csv). As 6 de bulk saem por COLUNAS_BULK
# (atalho 11) e voltam na robustez "atalho11"; as 14 abaixo saem sempre.
CORTES = (
    "f1_burstiness", "f4_pacotes_s",                                   # redundantes (fórmula)
    "f5_header_len_media", "f5_header_len_desvio", "f5_seg_size_avg_media", "f5_seg_size_avg_desvio",
    "f5_subflow_pkts_media", "f5_subflow_pkts_desvio", "f5_subflow_byts_media", "f5_subflow_byts_desvio",
    "f5_psh_flags_desvio",                                             # redundante só nos humanos
    "f5_urg_flags_media", "f5_urg_flags_desvio",                       # constantes
    "f1_sampen_m2",                                                    # indefinida em mais da metade
)


# decisão "cortes" no A2 (autor, DC50): a mesma regra da 24_eda.ipynb, só humanos, nas
# três versões do A2 (flow, página oráculo, página τ = 1 s): uma constante e 4 cópias exatas
CORTES_A2 = ("urg_flags", "subflow_pkts", "subflow_byts", "seg_size_avg", "header_len")


def colunas_a2(bulk=False):
    """Colunas do A2: as do CICFlowMeter servidor→cliente, sem bulk (atalho 11) e sem os cortes."""
    return [c for c in COLUNAS_S2C_A2 if (bulk or c not in COLUNAS_BULK) and c not in CORTES_A2]


def colunas_de(df, familias, bulk=False, cortes=True):
    """Colunas das famílias (prefixo = família, §4.6), sem variações e sem colunas só NaN.

    `cortes=False` mantém as colunas da decisão "cortes"; só os testes registrados antes
    dela (32, 40 e 41) usam, para reproduzir os números do protocolo."""
    cols = [c for c in df.columns if c.split("_")[0] in familias]
    if not bulk:
        cols = [c for c in cols if not any(b in c for b in COLUNAS_BULK)]
    if cortes:
        cols = [c for c in cols if c not in CORTES]
    return [c for c in cols if df[c].notna().any()]


def _escala(col):
    """Log pelo tipo da feature, nunca pelo dado (decisão "pipeline"): a pausa é > 0
    por construção; o resto pode dar zero. Índice e razão não transformam."""
    if any(i in col for i in INDICES):
        return None
    return np.log if "f1_" in col else np.log1p


def preparar(X_tr, X_te):
    """Log, imputação pela mediana e padronização, ajustados só nos humanos de treino (§6)."""
    def log(X):
        Y = X.astype(float).copy()
        for c in Y.columns:
            f = _escala(c)
            if f is not None:
                Y[c] = f(np.maximum(Y[c], 1e-9 if f is np.log else 0.0))
        return Y
    a, b = log(X_tr), log(X_te)
    med = a.median()
    a, b = a.fillna(med).fillna(0.0), b.fillna(med).fillna(0.0)
    mu, dp = a.mean(), a.std(ddof=0).replace(0.0, 1.0)
    return ((a - mu) / dp).to_numpy(), ((b - mu) / dp).to_numpy()


def mahalanobis(a, b, forma, fracao=None):
    """Distância de Mahalanobis ao quadrado das linhas de b à nuvem a (já padronizada
    por `preparar`), com a covariância na forma pedida (decisão "gauss", §4.4).

    lw   Ledoit-Wolf: encolhimento automático para a identidade escalada.
    diag só a diagonal: com as colunas padronizadas no treino, soma dos z².
    pca  componentes principais guardando `fracao` da variância (padrão GAUSS_PCA_FRACAO),
         covariância completa nos componentes; o que fica fora deles não conta.
    pinv pseudo-inversa da covariância amostral: direções sem variância são ignoradas
         (autovalor abaixo da tolerância do posto do numpy, maior autovalor · max(n, p) · eps).
    """
    a, b = np.asarray(a, float), np.asarray(b, float)
    if forma == "lw":
        return LedoitWolf().fit(a).mahalanobis(b)
    if forma == "diag":
        dp = a.std(axis=0)
        dp[dp == 0] = 1.0
        return (((b - a.mean(axis=0)) / dp) ** 2).sum(axis=1)
    if forma == "pca":
        fracao = GAUSS_PCA_FRACAO if fracao is None else fracao
        if fracao is None:
            raise NotImplementedError("fração da variância da variante C ainda não fixada (§4.4)")
        pca = PCA(n_components=fracao, svd_solver="full").fit(a)
        return EmpiricalCovariance().fit(pca.transform(a)).mahalanobis(pca.transform(b))
    if forma == "pinv":
        mu = a.mean(axis=0)
        val, vec = np.linalg.eigh(np.cov(a - mu, rowvar=False, bias=True))
        ok = val > val.max() * max(a.shape) * np.finfo(float).eps
        z = (b - mu) @ vec[:, ok]
        return (z ** 2 / val[ok]).sum(axis=1)
    raise ValueError(forma)


def componentes_pca(a, fracao):
    """Quantos componentes principais guardam `fracao` da variância de a (padronizada)."""
    return PCA(n_components=fracao, svd_solver="full").fit(np.asarray(a, float)).n_components_


def pontuador(nome, seed, prep=None):
    """pontuar(X_treino, y_treino, X_teste) -> scores (maior = mais bot), default do sklearn (§4.4).

    `prep` troca o pipeline (padrão: `preparar`); só o 41_pipeline.py usa, para comparar alternativas."""
    prep = prep or preparar

    def pontuar(X_tr, y_tr, X_te):
        a, b = prep(X_tr, X_te)
        if nome == "if":
            return -IsolationForest(random_state=seed).fit(a).score_samples(b)
        if nome == "lof":
            return -LocalOutlierFactor(novelty=True, n_neighbors=min(20, len(a) - 1)).fit(a).score_samples(b)
        if nome == "ocsvm":
            return -OneClassSVM().fit(a).score_samples(b)
        if nome == "gauss" or nome.startswith("gauss_"):
            return mahalanobis(a, b, GAUSS_PRINCIPAL if nome == "gauss" else nome.removeprefix("gauss_"))
        if nome == "rf":
            return RandomForestClassifier(random_state=seed).fit(a, y_tr).predict_proba(b)[:, 1]
        raise ValueError(nome)
    return pontuar


def pontuar_baseline(X_tr, y_tr, X_te):
    """Uma feature só: distância à mediana dos humanos de treino, em IQR (decisão "baselines")."""
    x = X_tr.iloc[:, 0].astype(float)
    med = x.median()
    iqr = x.quantile(.75) - x.quantile(.25)
    d = (X_te.iloc[:, 0].astype(float) - med).abs() / (iqr if iqr > 0 else 1.0)
    return d.fillna(0.0).to_numpy()


def configuracoes():
    """Configurações da grade, opção A da decisão "atalhos": núcleo completo e robustez
    mudando um eixo por vez. Cada uma é um dict; a variação da série é `prefixo`
    (f1 ou f5 trocados por uma versão com atalho ou sensibilidade)."""
    fam = [(f,) for f in FAMILIAS] + [FAMILIAS] + [tuple(x for x in FAMILIAS if x != f) for f in FAMILIAS]
    dets = DETECTORES + (SUPERVISIONADO,)
    base = dict(eixo="A1", dado="corte", agreg=None, trocar=None, bulk=False, serie="pausa_carga", nome="nucleo")
    out = []
    segs = [("oraculo", None), ("gap", TAU_NUCLEO)]
    for (seg, tau) in segs:
        for trat in ("bruta", "normalizada"):
            for f in fam:
                out += [dict(base, segmentacao=seg, tau=tau, tratamento=trat, familias=f, detector=d) for d in dets]
            out += [dict(base, segmentacao=seg, tau=tau, tratamento=trat, familias=(b.split("_")[0],),
                         detector="baseline", baseline=b) for b in BASELINES]
            # decisão "baselines", parte B: a melhor feature única, escolhida com 2 variantes
            # e medida na terceira, uma escolha por cenário (critério)
            out += [dict(base, segmentacao=seg, tau=tau, tratamento=trat, familias=FAMILIAS,
                         detector="baseline_melhor", criterio=cen) for cen in CENARIOS]
    # A2: bruta = flows; normalizada = páginas, em cada segmentação
    for seg, tau, trat in (("flow", None, "bruta"), ("oraculo", None, "normalizada"), ("gap", TAU_NUCLEO, "normalizada")):
        for ag in AGREGACOES:
            out += [dict(base, eixo="A2", segmentacao=seg, tau=tau, tratamento=trat, familias=(), detector=d, agreg=ag)
                    for d in dets]
    # controles B e C do TCP nos HB (decisão "atalhos", parte 3): só avaliação, no núcleo,
    # menos as configurações só com F1, que não mudam por construção (§5, teste do DC46)
    for c in out:
        c["controles"] = c["familias"] != ("f1",)
    # sensibilidade da forma do Gaussiano (decisão "atalhos", parte 2): as 3 formas reserva
    # em cada configuração do núcleo em que o Gaussiano roda; nunca nas de robustez
    out += [dict(c, detector=f"gauss_{f}", nome=f"gauss_{f}", controles=False) for c in list(out)
            if c["detector"] == "gauss" for f in GAUSS_FORMAS if f != GAUSS_PRINCIPAL]
    # robustez: um eixo por vez, com "todas" e a família que a versão afeta, em todos os detectores
    def rob(nome, fams, **muda):
        for trat in ("bruta", "normalizada"):
            for f in fams:
                if nome == "atalho10" and trat != "bruta":
                    continue
                c = {**base, "segmentacao": "oraculo", "tau": None, "tratamento": trat, "familias": f,
                     "nome": nome, "controles": False, **muda}
                out.extend(dict(c, detector=d) for d in dets)
    todas = FAMILIAS
    rob("atalho3", [todas], dado="sem_corte")
    rob("atalho2", [todas, ("f4",)], dado="janela", segmentacao="gap", tau=TAU_NUCLEO)
    rob("atalho5", [todas, ("f1",), ("f3",)], segmentacao="gap_todos", tau=TAU_NUCLEO)
    rob("fundo", [todas], dado="corte_com_fundo")  # §7 atalho 9 nas famílias de pacote (DC49)
    rob("atalho9", [todas, ("f1",)], dado="corte_com_fundo", trocar=("f1_", "atalho9_f1_"), serie="pausa")
    rob("atalho10", [todas, ("f5",)], trocar=("f5_", "atalho10_f5_"))
    rob("atalho11", [todas, ("f5",)], bulk=True)
    rob("x2", [todas, ("f1",)], trocar=("f1_", "sens_x2_f1_"))
    rob("x5", [todas, ("f1",)], trocar=("f1_", "sens_x5_f1_"))
    for t in (0.5, 2.0, 3.0, 5.0, 10.0):
        rob(f"tau{t:g}", [todas, ("f1",), ("f3",)], segmentacao="gap", tau=t)
    for i, c in enumerate(out):
        c["id"] = i
    return out


# ---------------------------------------------------------------------------
# Checagens estruturais (sem rodar detector em dado real)
# ---------------------------------------------------------------------------

def _checar():
    cat = catalogo()
    print(f"catálogo: {len(cat)} sessões, "
          f"{(cat['tipo'] == 'humano').sum()} humanas / {cat.loc[cat['tipo'] == 'humano', 'grupo'].nunique()} participantes, "
          f"{(cat['tipo'] == 'bot').sum()} bots / {cat.loc[cat['tipo'] == 'bot', 'grupo'].nunique()} contas")

    vistos = set()
    for seed in SEEDS:
        f = folds(cat, seed)
        # nenhum participante ou conta em mais de um fold
        assert (pd.DataFrame({"g": cat["grupo"], "f": f}).groupby("g")["f"].nunique() == 1).all()
        bots = cat["tipo"] == "bot"
        contas = pd.DataFrame({"f": f[bots], "v": cat.loc[bots, "variante"],
                               "g": cat.loc[bots, "grupo"]}).drop_duplicates("g")
        # 2 contas de cada variante por fold
        assert (contas.groupby(["f", "v"]).size() == 2).all() and len(contas.groupby(["f", "v"])) == K_FOLDS * 3
        vistos.add(tuple(f))
    print(f"folds: {len(SEEDS)} seeds, {len(vistos)} divisões distintas, sem grupo partido, 2 contas/variante/fold")
    tam = folds(cat, 0).groupby(cat["tipo"]).value_counts().unstack()
    print("tamanho dos folds de teste (seed 0):\n" + tam.to_string())

    # limiar em scores sintéticos: 60 humanos distintos, 3 acima do limiar
    h = np.arange(60, dtype=float)
    t = limiar_fpr(h)
    assert t == 56 and (h > t).sum() == 3
    # empate no limiar não estoura o FPR
    h2 = np.r_[np.zeros(55), np.full(5, 10.0)]
    assert (h2 > limiar_fpr(h2)).mean() <= FPR_ALVO

    r = resumo_cenarios({"constante": 1.0, "poisson": 0.5, "gamma_lognormal": 0.0})
    assert r["pior_caso"] == 0.0 and abs(r["igualmente_comuns"] - 0.5) < 1e-12
    assert abs(r["realista"] - 0.625) < 1e-12
    r2 = resumo_cenarios({"constante": 1.0, "poisson": 0.0})  # renormaliza 0,25/0,75
    assert abs(r2["realista"] - 0.25) < 1e-12
    r3 = resumo_cenarios({"constante": 0.0, "gamma_lognormal": 1.0})  # GL visto, sem peso no realista
    assert r3["realista"] == 0.0 and r3["pior_caso"] == 0.0
    assert abs(sum(PESOS_HIBRIDOS["realista"].values()) - 1) < 1e-12
    print("limiar e cenários: ok (scores sintéticos)")

    # teste corrigido e Benjamini-Hochberg (decisão "diferença") em diferenças inventadas
    rng0 = np.random.default_rng(1)
    zero = rng0.normal(0, 0.1, size=K_FOLDS * len(SEEDS))
    m, t, p = teste_corrigido(zero)
    s2 = zero.var(ddof=1)
    assert abs(t - zero.mean() / np.sqrt((1 / 100 + 1 / 4) * s2)) < 1e-12 and p > 0.05
    _, _, p_desl = teste_corrigido(zero + 0.2)
    _, t_ing, _ = teste_corrigido(zero + 0.02)
    assert p_desl < 0.01 and abs(t_ing) < abs((zero + 0.02).mean() / np.sqrt(s2 / 100))  # mais exigente que o t comum
    assert list(benjamini_hochberg([0.01, 0.04, 0.03, 0.5])) == [True, False, False, False]
    assert list(benjamini_hochberg([0.01, 0.02, 0.03, 0.04])) == [True, True, True, True]
    print(f"teste corrigido e Benjamini-Hochberg: ok (sem diferença p = {p:.2f}; deslocado 0,2 p = {p_desl:.1e})")

    # detectores em dado sintético: bot deslocado em 4 desvios fica acima dos humanos
    rng = np.random.default_rng(0)
    cols = [f"f4_x{i}" for i in range(80)]
    X_tr = pd.DataFrame(np.exp(rng.normal(size=(48, 80))), columns=cols)
    h = pd.DataFrame(np.exp(rng.normal(size=(12, 80))), columns=cols)
    b = pd.DataFrame(np.exp(rng.normal(4, 1, size=(12, 80))), columns=cols)
    X_tr.iloc[3, 5] = np.nan
    te = pd.concat([h, b], ignore_index=True)
    for d in DETECTORES:
        s = pontuador(d, 0)(X_tr, None, te)
        assert np.isfinite(s).all() and s[12:].min() > np.median(s[:12]), d
    print(f"detectores: {', '.join(DETECTORES)} ok (sintético, 80 features, 48 de treino, com NaN)")
    cfg = configuracoes()
    assert len({c["id"] for c in cfg}) == len(cfg)
    print(f"configurações: {len(cfg)} (A1 núcleo, A2, baselines e robustez um eixo por vez)")


if __name__ == "__main__":
    _checar()
