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
import csv, re, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from feature_common import compute_features

ROOT = Path(__file__).resolve().parent.parent
SESS = ROOT / "data/Datasets/sessoes"
CICF = ROOT / "data/cicflow_output"
MAN = SESS / "manifest_recorte.csv"
OUTDIR = ROOT / "data/eda"
OUT = OUTDIR / "feature_matrix_sessao.csv"

def feats(stem, pcap):
    row = {"sessao": stem}
    m = re.match(r"participante(\d+)_([ABC])", stem)
    row["participante"] = m.group(1) if m else ""
    row["prova"] = m.group(2) if m else ""
    row.update(compute_features(stem, pcap, CICF))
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
