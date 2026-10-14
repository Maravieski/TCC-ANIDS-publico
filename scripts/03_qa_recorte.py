#!/usr/bin/env python3
"""03_qa_recorte.py: aquisição, conferência dos recortes (offline)

QA fino dos recortes: cruza cada pcap de data/Datasets/sessoes/ com o manifesto.

Para cada linha 'ok' do manifesto:
  - extrai IPs distintos (+ contagem de pacotes) e janela [t0,t1] real do pcap (tcpdump -ttn)
  - confere: IPs presentes == IPs esperados (descontando o servidor 10.0.0.59)
             janela do pcap dentro de [win_start-margin, win_end+margin]
  - flags: IP_EXTRA (vazamento), IP_FALTANDO (esperado não apareceu),
           FORA_JANELA, VAZIO
"""
import csv, subprocess, sys
from datetime import datetime, timezone
from pathlib import Path

SESS = Path(__file__).resolve().parent.parent / "data/Datasets/sessoes"
MANIFEST = SESS / "manifest_recorte.csv"
SERVER = "10.0.0.59"
MARGIN = 120  # editcap cortou com ±2 min

def to_epoch(s):
    return datetime.strptime(s, "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc).timestamp()

def scan_pcap(path):
    """Retorna (n_pkts, {ip: count}, t0, t1) lendo o pcap uma vez."""
    p = subprocess.run(["tcpdump", "-ttnr", str(path)],
                       capture_output=True, text=True)
    ips, n, t0, t1 = {}, 0, None, None
    for line in p.stdout.splitlines():
        tok = line.split()
        if len(tok) < 5 or tok[1] not in ("IP", "IP6"):
            continue
        try:
            ts = float(tok[0])
        except ValueError:
            continue
        n += 1
        t0 = ts if t0 is None else min(t0, ts)
        t1 = ts if t1 is None else max(t1, ts)
        for endpoint in (tok[2], tok[4].rstrip(":")):
            ip = endpoint.rsplit(".", 1)[0]  # tira a porta
            ips[ip] = ips.get(ip, 0) + 1
    return n, ips, t0, t1

def fmt(ep):
    return datetime.fromtimestamp(ep, tz=timezone.utc).strftime("%H:%M:%S") if ep else "—"

rows = list(csv.DictReader(MANIFEST.open()))
problems = []
print(f"{'pcap':42} {'pkts':>6}  veredito")
print("-" * 90)
for r in rows:
    if r["status"] != "ok":
        continue
    out = r["out"]
    path = SESS / out
    if not path.exists():
        problems.append((out, "ARQUIVO AUSENTE no backup local"))
        print(f"{out:42} {'--':>6}  ❌ ARQUIVO AUSENTE")
        continue
    expected = {ip for ip in r["ips"].split(";") if ip}
    n, ips, t0, t1 = scan_pcap(path)
    clients = {ip: c for ip, c in ips.items() if ip != SERVER}
    present = set(clients)
    extra = present - expected
    # Em split_gap, cada bloco fica num IP só (o manifesto lista os IPs da
    # tentativa inteira); present ⊆ expected é o esperado, não falta IP.
    missing = set() if "split" in r["tag"] else (expected - present)
    win0, win1 = to_epoch(r["win_start"]), to_epoch(r["win_end"])
    flags = []
    if n == 0:
        flags.append("VAZIO")
    if extra:
        flags.append("IP_EXTRA=" + ",".join(sorted(extra)))
    if missing:
        flags.append("IP_FALTANDO=" + ",".join(sorted(missing)))
    # Em split_gap a janela do manifesto é a da tentativa inteira (abrange o gap);
    # cada bloco cai num sub-intervalo, então a checagem de janela não se aplica.
    if "split" not in r["tag"] and t0 is not None and (t0 < win0 - MARGIN - 5 or t1 > win1 + MARGIN + 5):
        flags.append(f"FORA_JANELA(pcap {fmt(t0)}-{fmt(t1)} vs win {fmt(win0)}-{fmt(win1)})")
    if SERVER not in ips and n > 0:
        flags.append("SEM_SERVIDOR")
    verd = "✅ ok" if not flags else "⚠️  " + " | ".join(flags)
    if flags:
        problems.append((out, " | ".join(flags)))
    ipsum = ",".join(f"{ip}:{c}" for ip, c in sorted(clients.items(), key=lambda x: -x[1]))
    tag = f" [{r['tag']}]" if r["tag"] else ""
    print(f"{out:42} {n:>6}  {verd}{tag}")
    if flags or r["tag"]:
        print(f"{'':42}        clientes: {ipsum or '(nenhum)'}  | janela_pcap {fmt(t0)}-{fmt(t1)}")

print("-" * 90)
print(f"\n{len(problems)} pcap(s) com flag de atenção.")
for o, p in problems:
    print(f"  - {o}: {p}")
