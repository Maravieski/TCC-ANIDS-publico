#!/usr/bin/env python3
"""
recorte_bots.py — Recorta as sessões de bot a partir do bot_sessions.jsonl.

Todos os bots rodaram do mesmo IP (198.18.0.20) com janelas precisas
registradas no JSONL. Usa margem pequena (default 5s) para não contaminar
sessões adjacentes (back-to-back com ~30s de gap).

Roda NA VPS onde estão os pcaps brutos.

Uso:
  python3 recorte_bots.py                        # dry-run
  python3 recorte_bots.py --run                  # executa
  python3 recorte_bots.py --force --run          # re-corta mesmo se já existir
  python3 recorte_bots.py --margin 10 --run      # margem de 10s (default: 5)
"""

import argparse
import glob
import json
import os
import re
import subprocess
import sys
from datetime import datetime, timedelta, timezone

BOT_IP   = "198.18.0.20"
PCAP_RE  = re.compile(r"coleta_(\d{8})_(\d{6})\.pcap$")
FMT_EDIT = "%Y-%m-%d %H:%M:%S"   # formato do editcap (UTC na VPS)


def log(msg):
    print(msg, file=sys.stderr)


def run(cmd, dry):
    printable = " ".join(cmd)
    if dry:
        print(f"  [dry] {printable}")
        return 0
    log(f"  $ {printable}")
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        log(r.stderr.strip())
    return r.returncode


def index_pcaps(pcap_dir):
    out = []
    for p in glob.glob(os.path.join(pcap_dir, "coleta_*.pcap")):
        m = PCAP_RE.search(os.path.basename(p))
        if not m:
            continue
        dt = datetime.strptime(m.group(1) + m.group(2), "%Y%m%d%H%M%S").replace(tzinfo=timezone.utc)
        out.append((dt, p))
    return sorted(out)


def pcaps_for_window(pcaps, ws, we):
    res = []
    for i, (start, path) in enumerate(pcaps):
        end = pcaps[i + 1][0] if i + 1 < len(pcaps) else None
        if start <= we and (end is None or end > ws):
            res.append(path)
    return res


def parse_iso(s):
    # suporta +00:00 e Z
    s = s.replace("Z", "+00:00")
    return datetime.fromisoformat(s).astimezone(timezone.utc)


def stem_from(username, prova):
    # bot_constante_01 + A → bot_constante_01_A
    return f"{username}_{prova}"


def main():
    ap = argparse.ArgumentParser(description="Recorte dos pcaps de sessão de bot.")
    ap.add_argument("--jsonl",    default=os.path.expanduser("~/bot_sessions.jsonl"))
    ap.add_argument("--pcap-dir", default=os.path.expanduser("~/capturas/humano"))
    ap.add_argument("--out-dir",  default=os.path.expanduser("~/capturas/sessoes"))
    ap.add_argument("--margin",   type=int, default=5, help="margem em segundos (default 5)")
    ap.add_argument("--run",      action="store_true")
    ap.add_argument("--force",    action="store_true")
    args = ap.parse_args()

    if not os.path.isfile(args.jsonl):
        log(f"ERRO: jsonl não encontrado: {args.jsonl}")
        sys.exit(1)

    sessions = [json.loads(l) for l in open(args.jsonl) if l.strip()]
    pcaps    = index_pcaps(args.pcap_dir)
    if not pcaps:
        log(f"ERRO: nenhum coleta_*.pcap em {args.pcap_dir}")
        sys.exit(1)

    os.makedirs(args.out_dir, exist_ok=True)
    margin = timedelta(seconds=args.margin)
    dry    = not args.run

    if dry:
        log("=== DRY-RUN (passe --run para executar) ===")

    ok = skip = err = 0
    for s in sessions:
        stem     = stem_from(s["username"], s["prova"])
        out_path = os.path.join(args.out_dir, f"{stem}.pcap")

        if os.path.exists(out_path) and not args.force:
            log(f"  EXISTS  {stem}.pcap — pulando (use --force)")
            skip += 1
            continue

        t_start = parse_iso(s["t_start"])
        t_end   = parse_iso(s["t_end"])
        ws      = t_start - margin
        we      = t_end   + margin

        srcs = pcaps_for_window(pcaps, ws, we)
        if not srcs:
            log(f"  NO_SRC  {stem} — nenhum pcap cobre {ws:%H:%M:%S}–{we:%H:%M:%S}")
            err += 1
            continue

        cross = len(srcs) > 1
        log(f"  {'MERGE ' if cross else 'CUT   '} {stem}.pcap  "
            f"[{ws:%H:%M:%S}–{we:%H:%M:%S} UTC]"
            f"{'  (' + str(len(srcs)) + ' pcaps)' if cross else ''}")

        tmp    = os.path.join(args.out_dir, f".tmp_{stem}.pcap")
        merged = os.path.join(args.out_dir, f".merge_{stem}.pcap")
        rc     = 0

        if cross:
            rc = run(["mergecap", "-w", merged] + srcs, dry)
            src_for_edit = merged
        else:
            src_for_edit = srcs[0]

        if rc == 0:
            rc = run(["editcap",
                      "-A", ws.strftime(FMT_EDIT),
                      "-B", we.strftime(FMT_EDIT),
                      src_for_edit, tmp], dry)

        if rc == 0:
            rc = run(["tcpdump", "-r", tmp, "-w", out_path, f"host {BOT_IP}"], dry)

        if not dry:
            for f in (tmp, merged):
                if os.path.exists(f):
                    os.remove(f)

        if not dry and rc == 0:
            r = subprocess.run(["capinfos", "-c", out_path], capture_output=True, text=True)
            pkts = re.search(r"Number of packets:\s+(\d+)", r.stdout)
            log(f"          → {pkts.group(1) if pkts else '?'} pkts")

        if rc == 0:
            ok += 1
        else:
            err += 1

    log(f"\nok={ok}  skip={skip}  err={err}  {'(dry-run)' if dry else ''}")


if __name__ == "__main__":
    main()
