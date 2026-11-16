#!/usr/bin/env python3
"""21_fluxos.py: F2, CICFlowMeter determinístico sobre os pcaps recortados na tentativa

Implementa docs/protocolo-experimental.md §1.1 (flows na borda da tentativa).
Os flows do CSV congelado não podem ser cortados depois de prontos (média,
desvio e duração de um flow não se desmontam), então o corte é feito antes:
  1. para cada sessão e versão, um pcap só com os pacotes das páginas que ficam
     (paginas.csv do 20_paginas.py): "corte" sem o resumo, "sem_corte" com ele,
     os dois sem o tráfego de fundo (comum.registros_de_fundo, §4.2, P4, DC49);
     "corte_com_fundo" é o corte com o fundo (§7 atalho 9)
  2. o mesmo CICFlowMeter da coleta (python 0.5.0) roda sobre esse pcap

O CICFlowMeter 0.5.0 tem uma thread de coleta de lixo que usa a hora atual
(time.time()) contra o horário do pcap e escreve flows fora do lock: a mesma
entrada dá saídas diferentes, com linhas duplicadas. O runner (comum.cicflow) desliga só
essa thread; os flows continuam sendo fechados por FIN, a cada 1000 pacotes e
no fim, sempre pelo horário do pacote.

O runner também roda sobre o pcap original sem o fundo (janela inteira da
coleta, em pcap/janela/): a versão "janela" é o atalho do pré-roll (§1.1,
catálogo de atalhos §7), guardado para mostrar que ele existia, e difere da
principal só no recorte.

Checagens:
  - coleta: o runner sobre o pcap original (com o fundo, numa pasta
    temporária) reproduz o CSV congelado, tirando as linhas duplicadas
  - determinismo: rodar de novo dá arquivos idênticos
  - conexões partidas pelo corte (limitação): contadas por sessão e versão

A contagem dupla do primeiro pacote de cada flow (outro defeito do 0.5.0, DC43,
§7 atalho 10) é corrigida numa segunda execução, em <versao>_sem_dup/; a
original fica como a versão com o atalho. `--so-sem-dup` roda só essa parte.

Saídas em experimentos/resultados/21_fluxos/: corte/, sem_corte/, corte_com_fundo/ e janela/ (um
CSV por sessão; os pcaps recortados ficam em pcap/, fora do git), sessoes.csv,
checagem_coleta.csv.

Conferência do DC49 (`--conferir-fundo`): o corte_com_fundo novo tem de ser idêntico,
byte a byte, ao corte de antes da retirada do fundo, lido do git (REV_ANTES_DO_FUNDO),
nas versões com e sem a contagem dupla. Prova que tirar o fundo só mexeu onde devia.

Rodar: python experimentos/21_fluxos.py [--so-sem-dup | --conferir-fundo]
"""

import filecmp
import sys
import tempfile
from collections import defaultdict
from pathlib import Path

import numpy as np
import pandas as pd

import comum

DIR_SAIDA = comum.DIR_FLUXOS
DIR_PAGINAS = comum.DIR_RESULTADOS / "20_paginas"


def intervalos(paginas):
    """União das páginas, juntando as contíguas."""
    out = []
    for a, b in paginas.sort_values("t_ini")[["t_ini", "t_fim"]].itertuples(index=False):
        if out and a == out[-1][1]:
            out[-1][1] = b
        else:
            out.append([a, b])
    return out


def conexoes_partidas(pcap, ivs):
    """Conexões (cliente ip, porta) com pacotes dentro e fora dos intervalos.

    Devolve (conexões com algum pacote dentro, partidas, partidas com payload
    servidor→cliente dos dois lados), contadas no pcap original. Só o payload
    servidor→cliente conta para o último número porque é o que as features usam
    (§1): nos bots, o POST de abertura e o de fechamento caem do lado oposto ao
    303 que responde a eles, e isso não parte nenhum dado de feature.
    """
    iv = np.asarray(ivs)
    lados = defaultdict(lambda: [False, False, False, False])  # dentro, fora, payload s2c dentro, payload s2c fora
    for p in comum.pacotes(pcap):
        d = bool(((p.t >= iv[:, 0]) & (p.t < iv[:, 1])).any())
        x = lados[p.cliente]
        x[0 if d else 1] = True
        if p.s2c and p.n_payload:
            x[2 if d else 3] = True
    partidas = [x for x in lados.values() if x[0] and x[1]]
    tocadas = sum(1 for x in lados.values() if x[0])
    return tocadas, len(partidas), sum(1 for x in partidas if x[2] and x[3])


def distintas(csv):
    return set(map(tuple, pd.read_csv(csv).astype(str).values))


def sem_dup(tarefas):
    """As mesmas tarefas, com saída na pasta <versao>_sem_dup."""
    return [(pcap, csv.parent.parent / f"{csv.parent.name}_sem_dup" / csv.name) for pcap, csv in tarefas]


REV_ANTES_DO_FUNDO = "55f3b12~1"  # último commit com o corte ainda com o fundo (DC49)


def conferir_fundo():
    """corte_com_fundo atual contra o corte do git antes da retirada do fundo, byte a byte."""
    import subprocess
    cat = comum.catalogo()
    dif = []
    for v in ("corte", "corte_sem_dup"):
        for s in cat.index:
            novo = (DIR_SAIDA / v.replace("corte", "corte_com_fundo") / f"{s}.csv").read_bytes()
            velho = subprocess.run(["git", "show", f"{REV_ANTES_DO_FUNDO}:experimentos/resultados/21_fluxos/{v}/{s}.csv"],
                                   capture_output=True, check=True, cwd=comum.RAIZ).stdout
            if novo != velho:
                dif.append((v, s))
    n = 2 * len(cat)
    print(f"corte_com_fundo idêntico ao corte de {REV_ANTES_DO_FUNDO} byte a byte em {n - len(dif)} de {n} CSVs"
          f"{'; diferentes: ' + str(dif[:5]) if dif else ''}")


def main():
    if "--conferir-fundo" in sys.argv:
        conferir_fundo()
        return
    if "--so-sem-dup" in sys.argv:
        # só a versão corrigida, sobre os pcaps recortados que já existem
        cat = comum.catalogo()
        tarefas = [(DIR_SAIDA / "pcap" / v / f"{s}.pcap", DIR_SAIDA / v / f"{s}.csv")
                   for s in cat.index for v in comum.VERSOES_FLUXOS]
        tarefas += [(DIR_SAIDA / "pcap" / "janela" / f"{s}.pcap", DIR_SAIDA / "janela" / f"{s}.csv") for s in cat.index]
        comum.cicflow_varios(sem_dup(tarefas), sem_dup=True)
        print(f"{len(tarefas)} execuções sem a contagem dupla, em <versao>_sem_dup/")
        return
    versao = comum.cicflow_versao()
    assert versao == comum.CICFLOW_VERSAO, f"cicflowmeter {versao}, esperado {comum.CICFLOW_VERSAO}"

    cat = comum.catalogo()
    pag = pd.read_csv(DIR_PAGINAS / "paginas.csv")
    tarefas, linhas = [], []
    for s in cat.index:
        g = pag[pag["sessao"] == s]
        fundo = comum.registros_de_fundo(cat.loc[s, "pcap"], g)
        for v in comum.VERSOES_FLUXOS:
            ivs = intervalos(g[g["no_corte"]] if v != "sem_corte" else g)
            pcap = DIR_SAIDA / "pcap" / v / f"{s}.pcap"
            n = comum.recortar_pcap(cat.loc[s, "pcap"], pcap, ivs, None if v == "corte_com_fundo" else fundo)
            conexoes, partidas, dois_lados = conexoes_partidas(cat.loc[s, "pcap"], ivs)
            linhas.append(dict(sessao=s, tipo=cat.loc[s, "tipo"], versao=v, pacotes=n,
                               registros_de_fundo=0 if v == "corte_com_fundo" else len(fundo),
                               conexoes_tocadas=conexoes, conexoes_partidas=partidas,
                               partidas_payload_s2c_dois_lados=dois_lados))
            (DIR_SAIDA / v).mkdir(parents=True, exist_ok=True)
            tarefas.append((pcap, DIR_SAIDA / v / f"{s}.csv"))
        comum.recortar_pcap(cat.loc[s, "pcap"], DIR_SAIDA / "pcap" / "janela" / f"{s}.pcap", None, fundo)

    tmp = Path(tempfile.mkdtemp())
    (DIR_SAIDA / "janela").mkdir(parents=True, exist_ok=True)
    for s in cat.index:
        tarefas.append((DIR_SAIDA / "pcap" / "janela" / f"{s}.pcap", DIR_SAIDA / "janela" / f"{s}.csv"))
    (tmp / "coleta").mkdir()
    comum.cicflow_varios(tarefas + [(cat.loc[s, "pcap"], tmp / "coleta" / f"{s}.csv") for s in cat.index])
    # versão com a correção da contagem dupla do primeiro pacote (DC43, §7 atalho 10)
    comum.cicflow_varios(sem_dup(tarefas), sem_dup=True)

    ses = pd.DataFrame(linhas)
    ses["flows"] = [len(pd.read_csv(DIR_SAIDA / v / f"{s}.csv")) for s, v in zip(ses["sessao"], ses["versao"])]

    # coleta: runner sobre o pcap original contra o CSV congelado
    chk = []
    for s in cat.index:
        congelado = pd.read_csv(comum.DIR_CSV / f"{s}.csv")
        novo = tmp / "coleta" / f"{s}.csv"
        chk.append(dict(sessao=s, linhas_congelado=len(congelado),
                        duplicadas_congelado=int(congelado.duplicated().sum()),
                        linhas_runner=len(pd.read_csv(novo)),
                        mesmo_conjunto=distintas(comum.DIR_CSV / f"{s}.csv") == distintas(novo)))
    chk = pd.DataFrame(chk)

    # determinismo: segunda execução sobre 3 pcaps recortados
    repetidos = [t for t in tarefas if t[1].parent.name == "corte"][:3]
    iguais = []
    for pcap, csv in repetidos:
        comum.cicflow(pcap, tmp / "repetido.csv")
        iguais.append(filecmp.cmp(csv, tmp / "repetido.csv", shallow=False))

    ses.to_csv(DIR_SAIDA / "sessoes.csv", index=False)
    chk.to_csv(DIR_SAIDA / "checagem_coleta.csv", index=False)

    print(f"cicflowmeter {versao}, {len(tarefas)} execuções")
    print(f"coleta: {chk['mesmo_conjunto'].sum()}/{len(chk)} sessões com o mesmo conjunto de flows do CSV congelado; "
          f"duplicadas no congelado: {chk['duplicadas_congelado'].sum()} linhas em "
          f"{(chk['duplicadas_congelado'] > 0).sum()} sessões; no runner: "
          f"{(chk['linhas_runner'] != chk['linhas_congelado'] - chk['duplicadas_congelado']).sum()} sessões fora disso")
    print(f"determinismo: {sum(iguais)}/{len(iguais)} reexecuções idênticas")
    for (t, v), g in ses.groupby(["tipo", "versao"]):
        print(f"{t:6s} {v:15s} fundo {g['registros_de_fundo'].sum():4d} registros em "
              f"{(g['registros_de_fundo'] > 0).sum():2d} sessões | flows {g['flows'].sum():5d} | conexões partidas {g['conexoes_partidas'].sum():4d} "
              f"de {g['conexoes_tocadas'].sum():5d} tocadas, com payload s2c dos dois lados "
              f"{g['partidas_payload_s2c_dois_lados'].sum():3d}")
    print(f"saídas em {DIR_SAIDA.relative_to(comum.RAIZ)}/")


if __name__ == "__main__":
    main()
