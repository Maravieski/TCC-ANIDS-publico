#!/usr/bin/env python3
"""Ablação volume vs. timing do Isolation Forest (item 3 de docs/proximos-passos.md).

Decisão do DC19: o IF da tese treina só nas 4 features de timing; as de volume entram
só aqui, para medir quanto da separação humano/bot viria de um atalho (shortcut
learning) que um bot com navegador real anularia. Conjuntos comparados:

  timing          iat_cv, hurst_iat, frac_gt3s, max_gap        (o IF da tese)
  timing+volume   timing + n_pkts_c2s, pkts_s2c_per_page, bytes_s2c_per_page
  timing+vol_s2c  timing + pkts_s2c_per_page, bytes_s2c_per_page
  volume          só as 3 de volume

`timing+vol_s2c` existe porque `n_pkts_c2s` é zero nas 48 sessões humanas da janela do
bug de captura (DC8) e positivo em todos os bots: separa por artefato de captura, não
por comportamento. O conjunto sem ele mostra quanto sobra do volume legítimo.

Avaliação fora da amostra (os scores do notebook são in-sample, item 2):
  - GroupKFold por participante nos humanos: o IF de cada fold treina nos outros
    participantes e pontua os humanos do fold; nenhuma sessão é pontuada por um modelo
    que viu o mesmo participante.
  - Os bots são pontuados por todos os modelos de fold; o score é a média.
  - Métricas: ROC AUC humano vs. bot (geral e por variante) e taxa de detecção no
    limiar = 5º percentil do score humano fora da amostra (FPR ~5%).
  - Repetido em várias seeds do IF; reporta média e desvio.

Leitura (esboco-ideias.md, DC19): se `timing` já separa e `timing+volume` não acrescenta,
o modelo aprendeu comportamento; se só os conjuntos com volume separam, o resultado
depende de um sinal frágil a evasão.

Pré-requisito: fix do `bytes_s2c` (item 1) com as matrizes regeneradas. O script confere
`bytes_s2c` de cada sessão contra os CSVs do CICFlowMeter, com a direção decidida pelo
`src_ip` de cada flow, e aborta se não bater (`--skip-check` pula a conferência).

Saída: data/eda/ablacao_summary.txt. Requer numpy, pandas e scikit-learn.

Uso:
  python3 scripts/ablacao_volume_timing.py
  python3 scripts/ablacao_volume_timing.py --seeds 20 --folds 10
"""
import argparse
import csv
import sys
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.ensemble import IsolationForest
from sklearn.metrics import roc_auc_score
from sklearn.model_selection import GroupKFold
from sklearn.preprocessing import StandardScaler

sys.path.insert(0, str(Path(__file__).resolve().parent))
from feature_common import SERVER

ROOT  = Path(__file__).resolve().parent.parent
EDA   = ROOT / "data/eda"
CICF  = ROOT / "data/cicflow_output"
HUMAN = EDA / "feature_matrix_sessao.csv"
BOTS  = EDA / "feature_matrix_bots.csv"
OUT   = EDA / "ablacao_summary.txt"

TIMING  = ["iat_cv", "hurst_iat", "frac_gt3s", "max_gap"]
VOL_S2C = ["pkts_s2c_per_page", "bytes_s2c_per_page"]
VOLUME  = ["n_pkts_c2s"] + VOL_S2C
SETS = {
    "timing":         TIMING,
    "timing+volume":  TIMING + VOLUME,
    "timing+vol_s2c": TIMING + VOL_S2C,
    "volume":         VOLUME,
}
VARIANTES = ["bot_constante", "bot_poisson", "bot_gamma_lognormal"]

# mesmos parâmetros do IF da seção 10 do notebook
IF_PARAMS = dict(n_estimators=200, contamination=0.05)
FPR_ALVO = 0.05


def s2c_bytes_csv(stem, cicf_dir):
    """Bytes servidor→cliente do CSV do CICFlowMeter, direção decidida por flow pelo src_ip."""
    f = cicf_dir / f"{stem}.csv"
    if not f.exists():
        return None
    total = 0
    for r in csv.DictReader(f.open()):
        col = "totlen_fwd_pkts" if r["src_ip"] == SERVER else "totlen_bwd_pkts"
        total += int(float(r.get(col) or 0))
    return total


def check_bytes_s2c(df, cicf_dir):
    """Aborta se `bytes_s2c` da matriz não bate com a direção correta (bug do item 1)."""
    ruins = []
    for stem, by in zip(df["sessao"], df["bytes_s2c"]):
        if pd.isna(by):
            continue
        ref = s2c_bytes_csv(stem, cicf_dir)
        if ref is not None and int(by) != ref:
            ruins.append((stem, int(by), ref))
    if ruins:
        print(f"ERRO: bytes_s2c diverge da direção correta em {len(ruins)} sessões, ex.:",
              file=sys.stderr)
        for stem, by, ref in ruins[:5]:
            print(f"  {stem}: matriz={by}  correto={ref}", file=sys.stderr)
        print("Aplicar o fix do item 1 (docs/proximos-passos.md) e regenerar as matrizes.",
              file=sys.stderr)
        sys.exit(1)


def load(human_path, bots_path):
    h = pd.read_csv(human_path, dtype={"participante": str})
    b = pd.read_csv(bots_path)
    faltam = [c for c in TIMING + VOLUME if c not in h.columns or c not in b.columns]
    if faltam:
        sys.exit(f"ERRO: colunas ausentes nas matrizes: {faltam}. "
                 "Regenerar com build_feature_matrix.py / build_feature_matrix_bots.py.")
    h["label"] = "humano"
    return h, b


def oof_scores(h, b, feats, folds, seed):
    """Scores fora da amostra: humanos por GroupKFold, bots pela média dos modelos de fold."""
    Xh = h[feats].to_numpy(float)
    Xb = b[feats].to_numpy(float)
    sh = np.empty(len(h))
    sb = np.zeros(len(b))
    for tr, te in GroupKFold(n_splits=folds).split(Xh, groups=h["participante"]):
        sc = StandardScaler().fit(Xh[tr])
        iforest = IsolationForest(random_state=seed, **IF_PARAMS).fit(sc.transform(Xh[tr]))
        sh[te] = iforest.decision_function(sc.transform(Xh[te]))
        sb += iforest.decision_function(sc.transform(Xb)) / folds
    return sh, sb


def metricas(sh, sb, bot_labels):
    """AUC (score de anomalia = -decision_function) e detecção no limiar de FPR alvo."""
    thr = np.percentile(sh, FPR_ALVO * 100)
    m = {"auc_todos": roc_auc_score(np.r_[np.zeros(len(sh)), np.ones(len(sb))],
                                    -np.r_[sh, sb]),
         "fpr": (sh < thr).mean()}
    for v in VARIANTES:
        s = sb[bot_labels == v]
        m[f"auc_{v}"] = roc_auc_score(np.r_[np.zeros(len(sh)), np.ones(len(s))], -np.r_[sh, s])
        m[f"det_{v}"] = (s < thr).mean()
    return m


def fmt(vals, pct=False):
    a = np.asarray(vals) * (100 if pct else 1)
    return f"{a.mean():.1f}±{a.std():.1f}" if pct else f"{a.mean():.3f}±{a.std():.3f}"


def main():
    ap = argparse.ArgumentParser(description="Ablação volume vs. timing do Isolation Forest")
    ap.add_argument("--human", default=str(HUMAN), help="Matriz humana")
    ap.add_argument("--bots", default=str(BOTS), help="Matriz de bots")
    ap.add_argument("--cicf-dir", default=str(CICF), help="CSVs do CICFlowMeter (conferência)")
    ap.add_argument("--out", default=str(OUT), help="Resumo de saída")
    ap.add_argument("--folds", type=int, default=5, help="Folds do GroupKFold por participante")
    ap.add_argument("--seeds", type=int, default=10, help="Repetições com random_state 0..N-1")
    ap.add_argument("--skip-check", action="store_true",
                    help="Não conferir bytes_s2c contra os CSVs do CICFlowMeter")
    args = ap.parse_args()

    h, b = load(args.human, args.bots)
    if not args.skip_check:
        check_bytes_s2c(pd.concat([h, b]), Path(args.cicf_dir))

    linhas = []
    for nome, feats in SETS.items():
        hh, bb = h.dropna(subset=feats), b.dropna(subset=feats)
        perdas = (len(h) - len(hh), len(b) - len(bb))
        bot_labels = bb["label"].to_numpy()
        runs = [metricas(*oof_scores(hh, bb, feats, args.folds, s), bot_labels)
                for s in range(args.seeds)]
        col = {k: [r[k] for r in runs] for k in runs[0]}
        linhas.append((nome, len(feats), perdas, col))

    n_part = h["participante"].nunique()
    cont = b["label"].value_counts()
    out = [
        "Ablação volume vs. timing: Isolation Forest, avaliação fora da amostra",
        f"Gerado por scripts/ablacao_volume_timing.py em {date.today().isoformat()}",
        "",
        f"Humanos: {len(h)} sessões / {n_part} participantes, GroupKFold({args.folds}) por participante",
        "Bots: " + ", ".join(f"{v.removeprefix('bot_')} {cont.get(v, 0)}" for v in VARIANTES),
        f"IF: n_estimators={IF_PARAMS['n_estimators']}, contamination={IF_PARAMS['contamination']}, "
        f"StandardScaler por fold; {args.seeds} seeds (média±desvio)",
        f"Limiar: {FPR_ALVO * 100:.0f}º percentil do score humano fora da amostra",
        "",
        "Conjuntos:",
    ]
    out += [f"  {nome:<15} {', '.join(SETS[nome])}" for nome in SETS]
    out += [
        "",
        f"{'conjunto':<15} {'n':>2}  {'AUC todos':>12}  {'AUC const':>12}  {'AUC poisson':>12}  "
        f"{'AUC GL':>12}",
    ]
    for nome, n, _, c in linhas:
        out.append(f"{nome:<15} {n:>2}  {fmt(c['auc_todos']):>12}  "
                   + "  ".join(f"{fmt(c[f'auc_{v}']):>12}" for v in VARIANTES))
    out += [
        "",
        f"Detecção no limiar (% dos bots abaixo dele) e FPR humano realizado:",
        f"{'conjunto':<15} {'const':>11}  {'poisson':>11}  {'GL':>11}  {'FPR humano':>11}",
    ]
    for nome, _, _, c in linhas:
        out.append(f"{nome:<15} "
                   + "  ".join(f"{fmt(c[f'det_{v}'], pct=True):>11}" for v in VARIANTES)
                   + f"  {fmt(c['fpr'], pct=True):>11}")
    descartes = [(nome, p) for nome, _, p, _ in linhas if any(p)]
    if descartes:
        out += ["", "Sessões descartadas por NaN (humanos, bots):"]
        out += [f"  {nome}: {p}" for nome, p in descartes]

    texto = "\n".join(out) + "\n"
    print(texto)
    Path(args.out).write_text(texto)
    print(f"-> {args.out}")


if __name__ == "__main__":
    main()
