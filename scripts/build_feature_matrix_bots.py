#!/usr/bin/env python3
"""Monta a matriz de features das sessões de bot (análoga a build_feature_matrix.py).

Lê pcaps em data/Datasets/sessoes/bot_*.pcap e CSVs em data/cicflow_output/bot_*.csv.
Infere a variante a partir do nome do arquivo:
  bot_constante_01_A.pcap   → label = bot_constante
  bot_poisson_03_B.pcap     → label = bot_poisson
  bot_gamma_lognormal_02_C  → label = bot_gamma_lognormal

Saída: data/eda/feature_matrix_bots.csv
  (mesmas colunas de feature_matrix_sessao.csv + coluna `label`)

Uso:
  python3 scripts/build_feature_matrix_bots.py
  python3 scripts/build_feature_matrix_bots.py --sess-dir data/Datasets/sessoes --out data/eda/feature_matrix_bots.csv
"""
import argparse
import csv
import math
import re
import subprocess
import sys
from pathlib import Path

ROOT    = Path(__file__).resolve().parent.parent
SESS    = ROOT / "data/Datasets/sessoes"
CICF    = ROOT / "data/cicflow_output"
OUTDIR  = ROOT / "data/eda"
OUT     = OUTDIR / "feature_matrix_bots.csv"
SERVER  = "10.0.0.59"
N_PAGES = 12  # todas as provas têm 12 questões/páginas

VARIANTES = ("constante", "poisson", "gamma_lognormal")
STEM_RE   = re.compile(
    r"^bot_(constante|poisson|gamma_lognormal)_(\d+)_([ABC])$"
)
COLS = [
    "sessao", "label", "participante", "prova", "direcao",
    "n_pkts_s2c", "n_pkts_c2s", "pkts_s2c_per_page",
    "duration_s", "rate_pps", "iat_mean", "iat_std", "iat_cv",
    "max_gap", "frac_gt1s", "frac_gt3s", "frac_gt5s",
    "burstiness", "hurst_iat", "n_flows", "bytes_s2c", "bytes_s2c_per_page",
]


def read_pcap(pcap: Path):
    """Retorna (lista de timestamps srv→cli, contagem cli→srv)."""
    p = subprocess.run(["tcpdump", "-ttnr", str(pcap)], capture_output=True, text=True)
    s2c: list[float] = []
    c2s = 0
    for line in p.stdout.splitlines():
        tok = line.split()
        if len(tok) < 5 or tok[1] != "IP":
            continue
        try:
            ts = float(tok[0])
        except ValueError:
            continue
        src_ip = tok[2].rsplit(".", 1)[0]
        if src_ip == SERVER:
            s2c.append(ts)
        else:
            c2s += 1
    s2c.sort()
    return s2c, c2s


def hurst_rs(x: list[float]) -> float:
    n = len(x)
    if n < 32:
        return float("nan")
    import numpy as np
    x = np.asarray(x, float)
    sizes = [s for s in (8, 16, 32, 64, 128, 256, 512) if s <= n // 2]
    if len(sizes) < 2:
        return float("nan")
    logn, logrs = [], []
    for s in sizes:
        nch = n // s
        rs_vals = []
        for i in range(nch):
            seg = x[i * s:(i + 1) * s]
            m   = seg.mean()
            y   = np.cumsum(seg - m)
            R   = y.max() - y.min()
            S   = seg.std()
            if S > 0:
                rs_vals.append(R / S)
        if rs_vals:
            logn.append(math.log(s))
            logrs.append(math.log(sum(rs_vals) / len(rs_vals)))
    if len(logn) < 2:
        return float("nan")
    H = float(np.polyfit(logn, logrs, 1)[0])
    return round(H, 4)


def csv_struct(stem: str, cicf_dir: Path):
    f = cicf_dir / f"{stem}.csv"
    if not f.exists():
        return None, None
    rows = list(csv.DictReader(f.open()))
    n_flows = len(rows)
    byts    = sum(int(r.get("totlen_fwd_pkts", 0) or 0) for r in rows)
    return n_flows, byts


def feats(stem: str, pcap: Path, label: str, prova: str, cicf_dir: Path) -> dict:
    s2c, c2s = read_pcap(pcap)
    n = len(s2c)
    row: dict = {
        "sessao":      stem,
        "label":       label,
        "participante": stem,   # bot username as identifier
        "prova":       prova,
        "direcao":     "BI" if c2s > 0 else "UNI",
        "n_pkts_s2c":  n,
        "n_pkts_c2s":  c2s,
    }
    if n < 2:
        return row
    iat = [s2c[i + 1] - s2c[i] for i in range(n - 1)]
    dur  = s2c[-1] - s2c[0]
    mean = sum(iat) / len(iat)
    var  = sum((d - mean) ** 2 for d in iat) / len(iat)
    std  = math.sqrt(var)
    row["duration_s"]  = round(dur,  3)
    row["rate_pps"]    = round(n / dur, 4) if dur > 0 else ""
    row["iat_mean"]    = round(mean,  5)
    row["iat_std"]     = round(std,   5)
    row["iat_cv"]      = round(std / mean, 4) if mean > 0 else ""
    row["max_gap"]     = round(max(iat), 3)
    row["frac_gt1s"]   = round(sum(d > 1 for d in iat) / len(iat), 4)
    row["frac_gt3s"]   = round(sum(d > 3 for d in iat) / len(iat), 4)
    row["frac_gt5s"]   = round(sum(d > 5 for d in iat) / len(iat), 4)
    row["burstiness"]  = round((std - mean) / (std + mean), 4) if (std + mean) > 0 else ""
    row["hurst_iat"]          = hurst_rs(iat)
    row["pkts_s2c_per_page"]  = round(n / N_PAGES, 2)
    nf, by = csv_struct(stem, cicf_dir)
    row["n_flows"]            = nf if nf is not None else ""
    row["bytes_s2c"]          = by if by is not None else ""
    row["bytes_s2c_per_page"] = round(by / N_PAGES, 1) if by is not None else ""
    return row


def main():
    ap = argparse.ArgumentParser(description="Feature matrix para sessões de bot")
    ap.add_argument("--sess-dir", default=str(SESS),
                    help="Diretório com os pcaps de bot")
    ap.add_argument("--cicf-dir", default=str(CICF),
                    help="Diretório com os CSVs do CICFlowMeter")
    ap.add_argument("--out",  default=str(OUT),
                    help="CSV de saída")
    args = ap.parse_args()

    sess_dir = Path(args.sess_dir)
    cicf_dir = Path(args.cicf_dir)
    out_path = Path(args.out)
    out_path.parent.mkdir(exist_ok=True)

    pcaps = sorted(sess_dir.glob("bot_*.pcap"))
    if not pcaps:
        print(f"Nenhum pcap bot_*.pcap encontrado em {sess_dir}", file=sys.stderr)
        print("Execute os bots e o recorte primeiro.", file=sys.stderr)
        sys.exit(1)

    rows = []
    for pcap in pcaps:
        stem = pcap.stem
        m = STEM_RE.match(stem)
        if not m:
            print(f"  SKIP {stem!r} — não bate com padrão bot_<variante>_<NN>_<PROVA>",
                  file=sys.stderr)
            continue
        variante, _num, prova = m.group(1), m.group(2), m.group(3)
        label = f"bot_{variante}"
        rows.append(feats(stem, pcap, label, prova, cicf_dir))
        print(f"  OK  {stem}  ({label})")

    with out_path.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=COLS, extrasaction="ignore")
        w.writeheader()
        for row in rows:
            w.writerow(row)

    print(f"\n{len(rows)} sessões de bot → {out_path.relative_to(ROOT)}")
    by_label = {}
    for row in rows:
        lbl = row.get("label", "?")
        by_label[lbl] = by_label.get(lbl, 0) + 1
    for lbl, cnt in sorted(by_label.items()):
        print(f"  {lbl}: {cnt}")


if __name__ == "__main__":
    main()
