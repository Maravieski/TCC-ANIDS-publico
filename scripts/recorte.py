#!/usr/bin/env python3
"""
recorte.py — Recorte automatizado das sessões de prova para o dataset A-NIDS/EAD.

Roda NA VPS (UTC), onde estão os pcaps brutos (~/capturas/humano/), o editcap e o
MariaDB do Moodle. Stdlib apenas — não instala nada.

Dois subcomandos (pipeline em 2 etapas, pensado para escalar a novas sessões):

  1) manifest  — consulta a logstore do Moodle e emite um CSV com 1 linha por
                 tentativa `finished` (login, prova, janela de tempo, IP(s)).
                 Aplica o Item 1 do gate (só `finished`). Revisar antes de cortar.

  2) cut       — lê o manifesto + um arquivo de exceções (overrides JSON) e recorta
                 cada sessão: editcap (janela ±margem) -> tcpdump (filtro por IP) ->
                 sessoes/<login>_<prova>.pcap. Idempotente (pula o que já existe).
                 Multi-IP é tratado automaticamente (host A or host B + tag handover).

Fluxo típico na VPS:
    python3 recorte.py manifest --config /var/www/html/moodle/config.php -o sessoes.csv
    # revisar sessoes.csv
    python3 recorte.py cut --manifest sessoes.csv --overrides recorte_overrides.json   # dry-run
    python3 recorte.py cut --manifest sessoes.csv --overrides recorte_overrides.json --run

Ver scripts/README.md para detalhes e tratamento dos casos do gate.
"""

import argparse
import csv
import glob
import json
import os
import re
import subprocess
import sys
from collections import Counter
from datetime import datetime, timedelta

# ----------------------------------------------------------------------------- helpers

FMT = "%Y-%m-%d %H:%M:%S"          # formato editcap / logstore (UTC na VPS)
PCAP_RE = re.compile(r"coleta_(\d{8})_(\d{6})\.pcap$")


def log(msg):
    print(msg, file=sys.stderr)


def die(msg, code=1):
    log(f"ERRO: {msg}")
    sys.exit(code)


def run(cmd, dry):
    """Executa (ou só imprime) um comando. Retorna (rc, stdout)."""
    printable = " ".join(_shquote(c) for c in cmd)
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


def parse_dt(s):
    return datetime.strptime(s.strip(), FMT)


def prova_code(quiz_name):
    """'Prova A - Raciocínio Lógico' -> 'A'; fallback = slug curto."""
    m = re.search(r"\bprova\s*([A-C])\b", quiz_name, re.IGNORECASE)
    if m:
        return m.group(1).upper()
    slug = re.sub(r"[^A-Za-z0-9]+", "-", quiz_name).strip("-")
    return slug[:20] or "X"


# ----------------------------------------------------------------------------- subcomando: manifest

MANIFEST_FIELDS = ["login", "prova", "timestart", "timefinish", "win_start", "win_end", "ips"]


def read_moodle_config(path):
    """Extrai dbhost/dbname/dbuser/dbpass/prefix de um config.php do Moodle."""
    txt = open(path, "r", errors="replace").read()

    def grab(key, default=None):
        m = re.search(r"\$CFG->%s\s*=\s*['\"](.*?)['\"]" % key, txt)
        return m.group(1) if m else default

    cfg = {
        "dbhost": grab("dbhost", "localhost"),
        "dbname": grab("dbname"),
        "dbuser": grab("dbuser"),
        "dbpass": grab("dbpass"),
        "prefix": grab("prefix", "mdl_"),
    }
    if not all([cfg["dbname"], cfg["dbuser"], cfg["dbpass"] is not None]):
        die(f"não consegui extrair credenciais de {path}")
    return cfg


def build_query(prefix, pre_roll, post_roll, exclude_users):
    excl = ""
    if exclude_users:
        lst = ", ".join("'" + u.replace("'", "''") + "'" for u in exclude_users)
        excl = f"\n  AND u.username NOT IN ({lst})"
    return f"""
SELECT u.username,
       q.name AS prova,
       FROM_UNIXTIME(qa.timestart),
       FROM_UNIXTIME(qa.timefinish),
       FROM_UNIXTIME(MIN(l.timecreated)),
       FROM_UNIXTIME(MAX(l.timecreated)),
       GROUP_CONCAT(DISTINCT l.ip)
FROM {prefix}quiz_attempts qa
JOIN {prefix}user u ON u.id = qa.userid
JOIN {prefix}quiz q ON q.id = qa.quiz
LEFT JOIN {prefix}logstore_standard_log l
       ON l.userid = qa.userid
      AND l.timecreated BETWEEN qa.timestart - {pre_roll} AND qa.timefinish + {post_roll}
WHERE qa.state = 'finished'{excl}
GROUP BY qa.id
ORDER BY u.username, prova, qa.timestart;
""".strip()


def resolve_db_config(args):
    """Credenciais do banco: flags > env (MDL_DB*) > config.php.

    Evita precisar de sudo para ler o config.php — basta passar --db-* ou exportar
    MDL_DBNAME/MDL_DBUSER/MDL_DBPASS (e opcionalmente MDL_DBHOST/MDL_DBPREFIX).
    """
    cfg = {
        "dbhost": args.db_host or os.environ.get("MDL_DBHOST", "localhost"),
        "dbname": args.db_name or os.environ.get("MDL_DBNAME"),
        "dbuser": args.db_user or os.environ.get("MDL_DBUSER"),
        "dbpass": args.db_pass if args.db_pass is not None else os.environ.get("MDL_DBPASS"),
        "prefix": args.db_prefix or os.environ.get("MDL_DBPREFIX", "mdl_"),
    }
    if cfg["dbname"] and cfg["dbuser"] and cfg["dbpass"] is not None:
        return cfg
    return read_moodle_config(args.config)


def cmd_manifest(args):
    cfg = resolve_db_config(args)
    exclude = [u.strip() for u in args.exclude.split(",") if u.strip()]
    query = build_query(cfg["prefix"], args.pre_roll, args.post_roll, exclude)
    mysql_cmd = [
        "mysql", "-h", cfg["dbhost"], "-u", cfg["dbuser"],
        f"-p{cfg['dbpass']}", cfg["dbname"], "-N", "-B", "-e", query,
    ]
    log("Consultando a logstore...")
    p = subprocess.run(mysql_cmd, capture_output=True, text=True)
    if p.returncode != 0:
        die("falha na query MySQL:\n" + p.stderr.strip())

    rows = []
    for line in p.stdout.splitlines():
        if not line.strip():
            continue
        parts = line.split("\t")
        if len(parts) < 7:
            continue
        login, quiz, ts, tf, ws, we, ips = parts[:7]
        if ips in ("", "NULL"):
            log(f"  aviso: {login}/{quiz} sem IP na logstore — pulando")
            continue
        rows.append({
            "login": login,
            "prova": prova_code(quiz),
            "timestart": ts, "timefinish": tf,
            "win_start": ws, "win_end": we,
            "ips": ";".join(sorted(set(ips.split(",")))),
        })

    out = args.output
    with open(out, "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=MANIFEST_FIELDS)
        w.writeheader()
        w.writerows(rows)
    log(f"OK: {len(rows)} sessões finished escritas em {out}")
    log("Revise o CSV (Item 2/3/4 do gate) e ajuste recorte_overrides.json antes de cortar.")


# ----------------------------------------------------------------------------- subcomando: cut

def index_pcaps(pcap_dir):
    """Lista (start_dt, path) ordenado por início, a partir do nome coleta_*."""
    out = []
    for p in glob.glob(os.path.join(pcap_dir, "coleta_*.pcap")):
        m = PCAP_RE.search(os.path.basename(p))
        if not m:
            continue
        start = datetime.strptime(m.group(1) + m.group(2), "%Y%m%d%H%M%S")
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


def ip_filter_expr(ips):
    return " or ".join(f"host {ip}" for ip in ips)


def expand_blocks(login, prova, base, ov):
    """Gera a lista de blocos a cortar para uma sessão, aplicando overrides."""
    key = f"{login}_{prova}"
    spec = ov.get("sessions", {}).get(key, {})

    # split: vários blocos com janelas explícitas (ex: 011-A, sessão de 2 dias)
    if "split" in spec:
        blocks = []
        for b in spec["split"]:
            blk = dict(base)
            blk["win_start"] = b["win_start"]
            blk["win_end"] = b["win_end"]
            blk["ws_explicit"] = True   # janela precisa: não aplicar margem
            blk["we_explicit"] = True
            blk["suffix"] = "_" + b["suffix"]
            blk["tag"] = b.get("tag", "split")
            blocks.append(blk)
        return blocks

    blk = dict(base)
    blk["suffix"] = ""
    blk["tag"] = ""
    # gap-cut / override de janela (ex: 008 — começar após o último pacote do vizinho 007).
    # Bordas explícitas são decisões precisas e NÃO recebem a margem ±.
    if "win_start" in spec:
        blk["win_start"] = spec["win_start"]
        blk["ws_explicit"] = True
    if "win_end" in spec:
        blk["win_end"] = spec["win_end"]
        blk["we_explicit"] = True
    # override de IPs (raro; multi-IP normalmente já vem do manifesto)
    if "ips" in spec:
        blk["ips"] = spec["ips"]
    if spec.get("tag"):
        blk["tag"] = spec["tag"]
    return [blk]


def cmd_cut(args):
    if not os.path.isfile(args.manifest):
        die(f"manifesto não encontrado: {args.manifest}")
    ov = json.load(open(args.overrides)) if args.overrides and os.path.isfile(args.overrides) else {}
    margin = timedelta(seconds=ov.get("margin_seconds", args.margin))
    drop = {tuple(x) for x in ov.get("drop", [])}

    pcaps = index_pcaps(args.pcap_dir)
    if not pcaps:
        die(f"nenhum coleta_*.pcap em {args.pcap_dir}")
    os.makedirs(args.out_dir, exist_ok=True)

    dry = not args.run
    if dry:
        log("=== DRY-RUN (use --run para executar de verdade) ===")

    audit = []
    with open(args.manifest, newline="") as fh:
        sessions = list(csv.DictReader(fh))

    # (login,prova) repetido (várias tentativas) -> desambigua o nome por data do timestart
    dup = Counter((s["login"], s["prova"]) for s in sessions)

    for s in sessions:
        login, prova = s["login"], s["prova"]
        if (login, prova) in drop:
            log(f"- {login}_{prova}: DROP (gate Item 2) — pulando")
            audit.append({**s, "status": "dropped", "source_pcap": "", "out": "", "tag": "drop"})
            continue

        base = {
            "login": login, "prova": prova,
            "win_start": s["win_start"], "win_end": s["win_end"],
            "ips": [ip for ip in s["ips"].split(";") if ip],
        }

        for blk in expand_blocks(login, prova, base, ov):
            ips = blk["ips"] if isinstance(blk["ips"], list) else [i for i in blk["ips"].split(";") if i]
            tag = blk["tag"]
            if len(ips) > 1 and not tag:
                tag = "multi_ip_handover"   # Item 4 automático

            try:
                ws = parse_dt(blk["win_start"]) - (timedelta(0) if blk.get("ws_explicit") else margin)
                we = parse_dt(blk["win_end"]) + (timedelta(0) if blk.get("we_explicit") else margin)
            except ValueError as e:
                log(f"- {login}_{prova}{blk['suffix']}: janela inválida ({e}) — pulando")
                audit.append({**s, "status": "bad_window", "source_pcap": "",
                              "out": f"{login}_{prova}{blk['suffix']}.pcap", "tag": tag})
                continue

            srcs = pcaps_for_window(pcaps, ws, we)
            disambig = ""
            if dup[(login, prova)] > 1:
                try:
                    disambig = "_" + parse_dt(s["timestart"]).strftime("%m%d-%H%M")
                except ValueError:
                    disambig = ""
            out_name = f"{login}_{prova}{disambig}{blk['suffix']}.pcap"
            out_path = os.path.join(args.out_dir, out_name)
            src_label = ",".join(os.path.basename(p) for p in srcs)
            if not srcs:
                log(f"- {out_name}: sem pcap fonte — pulando")
                audit.append({**s, "status": "no_source", "source_pcap": "", "out": out_name, "tag": tag})
                continue
            if os.path.exists(out_path) and not args.force:
                log(f"- {out_name}: já existe — pulando (use --force)")
                audit.append({**s, "status": "exists", "source_pcap": src_label, "out": out_name, "tag": tag})
                continue

            cross = f" [cruza rotação: {len(srcs)} pcaps -> mergecap]" if len(srcs) > 1 else ""
            log(f"- {out_name}  [{ws:%H:%M:%S}–{we:%H:%M:%S}]  ips={','.join(ips)}  tag={tag or '-'}{cross}")
            tmp = os.path.join(args.out_dir, f".tmp_{out_name}")
            merged = os.path.join(args.out_dir, f".merge_{out_name}")
            rc = 0
            if len(srcs) > 1:                         # sessão cruza a rotação diária -> junta os pcaps
                rc, _ = run(["mergecap", "-w", merged] + srcs, dry)
                editcap_src = merged
            else:
                editcap_src = srcs[0]
            if rc == 0:
                rc, _ = run(["editcap", "-A", ws.strftime(FMT), "-B", we.strftime(FMT), editcap_src, tmp], dry)
            if rc == 0:
                rc, _ = run(["tcpdump", "-r", tmp, "-w", out_path, ip_filter_expr(ips)], dry)
            if not dry:
                for f in (tmp, merged):
                    if os.path.exists(f):
                        os.remove(f)
            run(["capinfos", "-c", "-u", out_path], dry)  # validação rápida (não-fatal)
            audit.append({**s, "status": "ok" if rc == 0 else "error",
                          "source_pcap": src_label, "out": out_name, "tag": tag})

    if args.audit:
        cols = MANIFEST_FIELDS + ["status", "source_pcap", "out", "tag"]
        with open(args.audit, "w", newline="") as fh:
            w = csv.DictWriter(fh, fieldnames=cols, extrasaction="ignore")
            w.writeheader()
            w.writerows(audit)
        log(f"Trilha de auditoria: {args.audit}")
    n_ok = sum(1 for a in audit if a["status"] == "ok")
    log(f"Concluído: {n_ok} cortes {'(dry-run)' if dry else 'executados'}; {len(audit)} linhas no manifesto de saída.")


# ----------------------------------------------------------------------------- CLI

def main():
    ap = argparse.ArgumentParser(description="Recorte automatizado das sessões (A-NIDS/EAD).")
    sub = ap.add_subparsers(dest="cmd", required=True)

    m = sub.add_parser("manifest", help="logstore -> CSV de sessões finished")
    m.add_argument("--config", default="/var/www/html/moodle/config.php",
                   help="config.php do Moodle (fallback p/ credenciais, se --db-*/MDL_DB* ausentes)")
    m.add_argument("--db-host", help="host do banco (ou env MDL_DBHOST)")
    m.add_argument("--db-name", help="nome do banco (ou env MDL_DBNAME)")
    m.add_argument("--db-user", help="usuário do banco (ou env MDL_DBUSER)")
    m.add_argument("--db-pass", help="senha do banco (ou env MDL_DBPASS)")
    m.add_argument("--db-prefix", help="prefixo das tabelas (ou env MDL_DBPREFIX, default mdl_)")
    m.add_argument("-o", "--output", default="sessoes.csv")
    m.add_argument("--pre-roll", type=int, default=300, help="segundos de logstore antes do timestart")
    m.add_argument("--post-roll", type=int, default=60, help="segundos depois do timefinish")
    m.add_argument("--exclude", default="participante001",
                   help="usuários a excluir, separados por vírgula (default: conta de teste participante001)")
    m.set_defaults(func=cmd_manifest)

    c = sub.add_parser("cut", help="CSV + overrides -> pcaps recortados")
    c.add_argument("--manifest", default="sessoes.csv")
    c.add_argument("--overrides", default="recorte_overrides.json")
    c.add_argument("--pcap-dir", default=os.path.expanduser("~/capturas/humano"))
    c.add_argument("--out-dir", default=os.path.expanduser("~/capturas/sessoes"))
    c.add_argument("--margin", type=int, default=120, help="margem ± em segundos (default 120)")
    c.add_argument("--audit", default="manifest_recorte.csv", help="CSV de auditoria de saída")
    c.add_argument("--run", action="store_true", help="executa de verdade (default: dry-run)")
    c.add_argument("--force", action="store_true", help="re-corta mesmo se o pcap de saída existir")
    c.set_defaults(func=cmd_cut)

    args = ap.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
