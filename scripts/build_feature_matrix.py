#!/usr/bin/env python3
"""Monta a matriz de features a nível de sessão (1 linha por sessão) para a EDA do R2.

Núcleo = timing servidor→cliente extraído dos TIMESTAMPS dos pacotes (não das
colunas *_iat por flow, que zeram/quebram no dado unidirecional — ver DC8).
Para cada sessão `ok` do manifesto:
  - lê os timestamps dos pacotes src=servidor (10.0.0.59) → série de IAT
  - features: rate, iat_mean/std/cv, max_gap, frac_gaps_>1/3/5s, burstiness, hurst(R/S)
  - direção (UNI/BI) pela presença de pacotes cliente→servidor
  - n_flows e bytes servidor→cliente do CSV do CICFlowMeter

Saída: data/eda/feature_matrix_sessao.csv
"""
import csv, glob, math, os, re, subprocess, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SESS = ROOT / "data/Datasets/sessoes"
CICF = ROOT / "data/cicflow_output"
MAN = SESS / "manifest_recorte.csv"
OUTDIR = ROOT / "data/eda"
OUT = OUTDIR / "feature_matrix_sessao.csv"
SERVER = "10.0.0.59"
N_PAGES = 12  # todas as provas têm 12 questões/páginas

def read_pcap_dirs(pcap):
    """Uma passada no pcap: timestamps servidor→cliente e contagem cliente→servidor."""
    p = subprocess.run(["tcpdump", "-ttnr", str(pcap)], capture_output=True, text=True)
    s2c, c2s = [], 0
    for line in p.stdout.splitlines():
        tok = line.split()
        if len(tok) < 5 or tok[1] != "IP":
            continue
        try:
            ts = float(tok[0])
        except ValueError:
            continue
        src_ip = tok[2].rsplit(".", 1)[0]   # tira a porta
        if src_ip == SERVER:
            s2c.append(ts)
        else:
            c2s += 1
    s2c.sort()
    return s2c, c2s

def hurst_rs(x):
    """Expoente de Hurst por rescaled-range multi-escala. Exploratório; NaN se série curta."""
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
        rs = []
        for i in range(nch):
            seg = x[i*s:(i+1)*s]
            m = seg.mean()
            y = np.cumsum(seg - m)
            R = y.max() - y.min()
            S = seg.std()
            if S > 0:
                rs.append(R / S)
        if rs:
            logn.append(math.log(s))
            logrs.append(math.log(sum(rs)/len(rs)))
    if len(logn) < 2:
        return float("nan")
    # regressão linear log(R/S) ~ H*log(n)
    import numpy as np
    H = np.polyfit(logn, logrs, 1)[0]
    return round(float(H), 4)

def csv_struct(stem):
    """n_flows e bytes servidor→cliente (fwd, pois servidor é a origem) do CSV."""
    f = CICF / f"{stem}.csv"
    if not f.exists():
        return None, None
    rows = list(csv.DictReader(f.open()))
    n_flows = len(rows)
    byts = sum(int(r["totlen_fwd_pkts"]) for r in rows)
    return n_flows, byts

def feats(stem, pcap):
    s2c, c2s = read_pcap_dirs(pcap)
    n = len(s2c)
    row = {"sessao": stem}
    m = re.match(r"participante(\d+)_([ABC])", stem)
    row["participante"] = m.group(1) if m else ""
    row["prova"] = m.group(2) if m else ""
    row["direcao"] = "BI" if c2s > 0 else "UNI"
    row["n_pkts_s2c"] = n
    row["n_pkts_c2s"] = c2s
    if n < 2:
        return row
    iat = [s2c[i+1] - s2c[i] for i in range(n-1)]
    dur = s2c[-1] - s2c[0]
    mean = sum(iat) / len(iat)
    var = sum((d-mean)**2 for d in iat) / len(iat)
    std = math.sqrt(var)
    row["duration_s"] = round(dur, 3)
    row["rate_pps"] = round(n / dur, 4) if dur > 0 else ""
    row["iat_mean"] = round(mean, 5)
    row["iat_std"] = round(std, 5)
    row["iat_cv"] = round(std / mean, 4) if mean > 0 else ""
    row["max_gap"] = round(max(iat), 3)
    row["frac_gt1s"] = round(sum(d > 1 for d in iat) / len(iat), 4)
    row["frac_gt3s"] = round(sum(d > 3 for d in iat) / len(iat), 4)
    row["frac_gt5s"] = round(sum(d > 5 for d in iat) / len(iat), 4)
    row["burstiness"] = round((std - mean) / (std + mean), 4) if (std + mean) > 0 else ""
    row["hurst_iat"] = hurst_rs(iat)
    row["pkts_s2c_per_page"]  = round(n / N_PAGES, 2)
    nf, by = csv_struct(stem)
    row["n_flows"]            = nf if nf is not None else ""
    row["bytes_s2c"]          = by if by is not None else ""
    row["bytes_s2c_per_page"] = round(by / N_PAGES, 1) if by is not None else ""
    return row

def main():
    OUTDIR.mkdir(exist_ok=True)
    rows = []
    for r in csv.DictReader(MAN.open()):
        if r["status"] != "ok":
            continue
        stem = r["out"][:-5] if r["out"].endswith(".pcap") else r["out"]
        pcap = SESS / r["out"]
        if not pcap.exists():
            print(f"  AUSENTE {r['out']}", file=sys.stderr)
            continue
        rows.append(feats(stem, pcap))
    cols = ["sessao","participante","prova","direcao","n_pkts_s2c","n_pkts_c2s",
            "pkts_s2c_per_page","duration_s","rate_pps",
            "iat_mean","iat_std","iat_cv","max_gap","frac_gt1s","frac_gt3s","frac_gt5s",
            "burstiness","hurst_iat","n_flows","bytes_s2c","bytes_s2c_per_page"]
    with OUT.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols)
        w.writeheader()
        for row in rows:
            w.writerow(row)
    print(f"{len(rows)} sessões -> {OUT.relative_to(ROOT)}")

if __name__ == "__main__":
    main()
