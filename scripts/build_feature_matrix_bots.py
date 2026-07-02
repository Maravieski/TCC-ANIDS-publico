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
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from feature_common import compute_features

ROOT    = Path(__file__).resolve().parent.parent
SESS    = ROOT / "data/Datasets/sessoes"
CICF    = ROOT / "data/cicflow_output"
OUTDIR  = ROOT / "data/eda"
OUT     = OUTDIR / "feature_matrix_bots.csv"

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


def feats(stem: str, pcap: Path, label: str, prova: str, cicf_dir: Path) -> dict:
    row: dict = {
        "sessao":      stem,
        "label":       label,
        "participante": stem,   # bot username as identifier
        "prova":       prova,
    }
    row.update(compute_features(stem, pcap, cicf_dir))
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
