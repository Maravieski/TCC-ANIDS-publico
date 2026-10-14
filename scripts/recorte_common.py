#!/usr/bin/env python3
"""recorte_common.py: aquisição, módulo comum dos recortes (importado, sem número)

Helpers compartilhados por 01_recorte.py e 02_recorte_bots.py.

Ambos rodam NA VPS: indexam os pcaps diários (coleta_*.pcap), acham quais cobrem
uma janela de tempo e executam (ou só imprimem, em dry-run) os comandos externos
de recorte (mergecap/editcap/tcpdump/capinfos).
"""
import glob
import os
import re
import subprocess
import sys
from datetime import datetime

PCAP_RE = re.compile(r"coleta_(\d{8})_(\d{6})\.pcap$")


def log(msg):
    print(msg, file=sys.stderr)


def run(cmd, dry, quote=False):
    """Executa (ou só imprime) um comando. Retorna (rc, stdout)."""
    if quote:
        printable = " ".join(_shquote(c) for c in cmd)
    else:
        printable = " ".join(cmd)
    if dry:
        print(f"  [dry-run] {printable}")
        return 0, ""
    log(f"  $ {printable}")
    p = subprocess.run(cmd, capture_output=True, text=True)
    if p.returncode != 0:
        log(p.stderr.strip())
    return p.returncode, p.stdout


def _shquote(s):
    return s if re.fullmatch(r"[A-Za-z0-9_./:=-]+", s) else "'" + s.replace("'", "'\\''") + "'"


def index_pcaps(pcap_dir, tz=None):
    """Lista (start_dt, path) ordenado por início, a partir do nome coleta_*.

    tz: se fornecido (ex: timezone.utc), o datetime resultante fica tz-aware.
    """
    out = []
    for p in glob.glob(os.path.join(pcap_dir, "coleta_*.pcap")):
        m = PCAP_RE.search(os.path.basename(p))
        if not m:
            continue
        start = datetime.strptime(m.group(1) + m.group(2), "%Y%m%d%H%M%S")
        if tz is not None:
            start = start.replace(tzinfo=tz)
        out.append((start, p))
    return sorted(out)


def pcaps_for_window(pcaps, win_start, win_end):
    """Todos os pcaps diários cuja cobertura intersecta [win_start, win_end].

    Cada pcap i cobre [start_i, start_{i+1}); o último é aberto à direita. Uma sessão
    que cruza a rotação diária aparece em 2+ pcaps -> devolve a lista p/ mergecap.
    """
    res = []
    for i, (start, path) in enumerate(pcaps):
        end = pcaps[i + 1][0] if i + 1 < len(pcaps) else None
        if start <= win_end and (end is None or end > win_start):
            res.append(path)
    return res
