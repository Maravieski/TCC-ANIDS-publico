#!/usr/bin/env python3
"""Passo 1 (DC22): baseline HUMANO no NÍVEL DE PÁGINA, para decidir se o timing
inter-página separa humano de bot (poisson/GL) — coisa que o CV de pacote NÃO faz (DC21).

Operacionalização (consistente com a decomposição do DC21):
  gap inter-página = IAT servidor->cliente > THRESHOLD (1.0s).
  São as pausas cognitivas entre carregamentos de página; abaixo disso é burst de resposta.

Para cada sessão humana `ok` do manifesto computa, SOBRE OS GAPS (não sobre todos os pacotes):
  n_gaps, gap_mean, gap_cv, max_gap, min_gap, frac_gt3s, frac_gt5s
e compara com os bots (delays ground-truth do bot_sessions.jsonl), aplicando o MESMO
filtro >1s aos delays do bot para ser maçã-com-maçã.

Saída: data/eda/page_gap_summary.txt  +  data/eda/plots/page_gap_cv.png
"""
import csv, json, math, subprocess, sys
from pathlib import Path
import statistics as st

ROOT = Path(__file__).resolve().parent.parent
SESS = ROOT / "data/Datasets/sessoes"
MAN = SESS / "manifest_recorte.csv"
BOTS = ROOT / "data/eda/bot_sessions.jsonl"
OUTTXT = ROOT / "data/eda/page_gap_summary.txt"
PLOTDIR = ROOT / "data/eda/plots"
SERVER = "10.0.0.59"
THRESH = 1.0  # s; fronteira página vs intra-burst (DC21)


def s2c_iats(pcap):
    p = subprocess.run(["tcpdump", "-ttnr", str(pcap)], capture_output=True, text=True)
    ts = []
    for line in p.stdout.splitlines():
        tok = line.split()
        if len(tok) < 5 or tok[1] != "IP":
            continue
        try:
            t = float(tok[0])
        except ValueError:
            continue
        if tok[2].rsplit(".", 1)[0] == SERVER:
            ts.append(t)
    ts.sort()
    return [ts[i + 1] - ts[i] for i in range(len(ts) - 1)]


def cv(xs):
    if len(xs) < 2:
        return float("nan")
    m = st.mean(xs)
    return st.pstdev(xs) / m if m else float("nan")


def gap_feats(gaps):
    if not gaps:
        return None
    return dict(
        n=len(gaps), mean=st.mean(gaps), cv=cv(gaps),
        mx=max(gaps), mn=min(gaps),
        f3=sum(g > 3 for g in gaps) / len(gaps),
        f5=sum(g > 5 for g in gaps) / len(gaps),
    )


def summarize(label, feats_list, lines):
    lines.append(f"\n=== {label}  (N={len(feats_list)} sessões) ===")
    keys = [("n", "n_gaps"), ("mean", "gap_mean_s"), ("cv", "gap_CV"),
            ("mx", "max_gap_s"), ("mn", "min_gap_s"), ("f3", "frac_gt3s")]
    for k, lab in keys:
        v = [f[k] for f in feats_list if not math.isnan(f[k])]
        if not v:
            continue
        lines.append(f"  {lab:12s} med={st.median(v):8.3f}  min={min(v):8.3f}  max={max(v):8.3f}")
    return [f["cv"] for f in feats_list if not math.isnan(f["cv"])]


def main():
    lines = ["=" * 62, "  BASELINE PÁGINA: gaps inter-página (IAT s2c > 1.0s)  —  DC22", "=" * 62]

    # ---- humanos ----
    human = []
    for r in csv.DictReader(MAN.open()):
        if r["status"] != "ok":
            continue
        pcap = SESS / r["out"]
        if not pcap.exists():
            print(f"  AUSENTE {r['out']}", file=sys.stderr)
            continue
        iats = s2c_iats(pcap)
        gaps = [d for d in iats if d > THRESH]
        f = gap_feats(gaps)
        if f:
            f["sessao"] = r["out"][:-5]
            human.append(f)
    human_cv = summarize("HUMANO (gaps>1s inferidos do pcap)", human, lines)

    # ---- bots: mesmo filtro >1s sobre os delays ground-truth ----
    bots = {}
    if BOTS.exists():
        rows = [json.loads(l) for l in BOTS.read_text().splitlines() if l.strip()]
        for var in ("constante", "poisson", "gamma_lognormal"):
            fl = []
            for rr in rows:
                if rr["variante"] != var:
                    continue
                gaps = [d for d in rr["delays"] if d > THRESH]
                f = gap_feats(gaps)
                if f:
                    fl.append(f)
            if fl:
                bots[var] = summarize(f"BOT {var} (delays>1s)", fl, lines)

    # ---- veredito de separação ----
    lines.append("\n" + "=" * 62)
    lines.append("  SEPARAÇÃO no gap_CV (página)")
    lines.append("=" * 62)
    if human_cv:
        hmin, hmed = min(human_cv), st.median(human_cv)
        lines.append(f"  Humano gap_CV: min={hmin:.3f}  med={hmed:.3f}  (N={len(human_cv)})")
        for var, cvs in bots.items():
            if not cvs:
                continue
            bmax, bmed = max(cvs), st.median(cvs)
            # quantas sessões humanas caem ABAIXO do bot mais "humano" (max bot CV) => overlap
            overlap = sum(1 for h in human_cv if h <= bmax)
            lines.append(
                f"  {var:16s} bot_CV med={bmed:5.3f} max={bmax:5.3f}  |  "
                f"humanos com CV<=bot_max: {overlap}/{len(human_cv)} "
                f"({100*overlap/len(human_cv):.0f}%)")
        lines.append("\n  Leitura: overlap baixo => gap_CV separa; overlap alto => precisa IF multi-feature.")

    txt = "\n".join(lines)
    OUTTXT.write_text(txt + "\n")
    print(txt)
    print(f"\n[ok] resumo -> {OUTTXT.relative_to(ROOT)}")

    # ---- plot ----
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        PLOTDIR.mkdir(exist_ok=True)
        fig, ax = plt.subplots(figsize=(8, 4.5))
        data, labs = [], []
        if human_cv:
            data.append(human_cv); labs.append(f"humano\n(n={len(human_cv)})")
        for var in ("constante", "poisson", "gamma_lognormal"):
            if bots.get(var):
                data.append(bots[var]); labs.append(f"{var}\n(n={len(bots[var])})")
        ax.boxplot(data, labels=labs, showfliers=True)
        ax.axhline(1.0, ls="--", c="gray", lw=0.8, label="CV=1 (Poisson teórico)")
        ax.set_ylabel("gap_CV (IAT inter-página)")
        ax.set_title("Separação humano vs bot no nível de PÁGINA (DC22)")
        ax.legend(fontsize=8)
        fig.tight_layout()
        out = PLOTDIR / "page_gap_cv.png"
        fig.savefig(out, dpi=120)
        print(f"[ok] plot   -> {out.relative_to(ROOT)}")
    except Exception as e:
        print(f"[skip plot] {e}")


if __name__ == "__main__":
    main()
