#!/usr/bin/env python3
"""feature_common.py — funções compartilhadas de extração de timing a partir do pcap.

Usado por build_feature_matrix.py, build_feature_matrix_bots.py e page_gap_baseline.py.
Núcleo = timing servidor→cliente extraído dos TIMESTAMPS dos pacotes (não das colunas
*_iat por flow do CICFlowMeter, que zeram/quebram no dado unidirecional — ver DC8).
"""
import csv
import math
import subprocess

SERVER = "10.0.0.59"
N_PAGES = 12  # todas as provas têm 12 questões/páginas


def read_pcap(pcap, server=SERVER):
    """Uma passada no pcap: timestamps servidor→cliente (ordenados) e contagem cliente→servidor."""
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
        src_ip = tok[2].rsplit(".", 1)[0]  # tira a porta
        if src_ip == server:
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
            seg = x[i * s:(i + 1) * s]
            m = seg.mean()
            y = np.cumsum(seg - m)
            R = y.max() - y.min()
            S = seg.std()
            if S > 0:
                rs.append(R / S)
        if rs:
            logn.append(math.log(s))
            logrs.append(math.log(sum(rs) / len(rs)))
    if len(logn) < 2:
        return float("nan")
    H = np.polyfit(logn, logrs, 1)[0]
    return round(float(H), 4)


def csv_struct(stem, cicf_dir):
    """n_flows e bytes servidor→cliente (fwd, pois servidor é a origem) do CSV do CICFlowMeter."""
    f = cicf_dir / f"{stem}.csv"
    if not f.exists():
        return None, None
    rows = list(csv.DictReader(f.open()))
    n_flows = len(rows)
    byts = sum(int(r.get("totlen_fwd_pkts", 0) or 0) for r in rows)
    return n_flows, byts


def compute_features(stem, pcap, cicf_dir, server=SERVER, n_pages=N_PAGES):
    """Features de timing + volume comuns a uma sessão (sem identidade: sessao/participante/prova/label)."""
    s2c, c2s = read_pcap(pcap, server)
    n = len(s2c)
    row = {
        "direcao": "BI" if c2s > 0 else "UNI",
        "n_pkts_s2c": n,
        "n_pkts_c2s": c2s,
    }
    if n < 2:
        return row
    iat = [s2c[i + 1] - s2c[i] for i in range(n - 1)]
    dur = s2c[-1] - s2c[0]
    mean = sum(iat) / len(iat)
    var = sum((d - mean) ** 2 for d in iat) / len(iat)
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
    row["pkts_s2c_per_page"] = round(n / n_pages, 2)
    nf, by = csv_struct(stem, cicf_dir)
    row["n_flows"] = nf if nf is not None else ""
    row["bytes_s2c"] = by if by is not None else ""
    row["bytes_s2c_per_page"] = round(by / n_pages, 1) if by is not None else ""
    return row
