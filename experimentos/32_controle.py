#!/usr/bin/env python3
"""32_controle.py: F3, teste do controle do TCP no gerador de híbridos (decisão "controle")

Implementa o teste fixado no protocolo §5 ("Decisões do gerador", DC46) antes de
rodar: o autor pediu para medir o efeito de cada opção antes de decidir. Compara
os híbridos de cada opção entre si, sem detector e sem rótulo humano/bot:
  A "conexao"  controle do TCP acompanha a conexão (ociosas esticam)
  B "fundo"    controle do TCP pela regra do fundo
  C "cortar"   conexão cortada onde o deslocamento muda (porta nova do cliente)
Só a série pausa_carga, FUNDO "distancia" (decidido), HB dos três bots e BH
(o BH não estica conexão e serve de sanidade).

Medidas:
  1. A de Vargha & Delaney (2000) entre os híbridos de A e de B e entre os de A e
     de C, para cada coluna de F1 a F5 (sem o bulk do atalho 11), em cada
     segmentação e tratamento, e para cada coluna do A2, em cada segmentação.
     A = P(X_outra > X_A) + 0,5·P(=), a mesma conta da AUC.
     A F1 não depende do controle e deve dar A = 0,5 (conferência).
  2. Plausibilidade: maior intervalo entre pacotes de uma mesma conexão, nos pcaps
     dos híbridos de cada opção e nos 49 humanos limpos reais (o CICFlowMeter
     0.5.0 deixa idle_* em zero, então a medida sai do pcap).
  3. Conexões e pacotes por híbrido em cada opção (a C cria conexões e, sem o
     ajuste de ordem, perde para o recorte na tentativa o controle que cai fora).
Regra (fixada antes, autor DC46): se toda coluna fica com A entre 0,44 e 0,56
(abaixo de efeito pequeno, Vargha & Delaney 2000, Tabela 1, nos dois sentidos),
a escolha não importa e fica a A; se alguma passa, a escolha importa naquela
família, a A fica na principal e B e C entram como sensibilidade na grade.

Entradas: 31_hibridos.py --pcaps --controle {fundo,cortar} --tipos HB,BH
--series pausa_carga e 23_features.py --hibridos (a versão conexao_distancia é
a geração completa de 30/out). Saídas em experimentos/resultados/32_controle/.

Rodar: python experimentos/32_controle.py
"""

import numpy as np
import pandas as pd
from scipy.stats import rankdata

import comum

DIR_FEAT = comum.DIR_RESULTADOS / "23_features"
DIR_HIB = comum.DIR_RESULTADOS / "31_hibridos"
DIR_SAIDA = comum.DIR_RESULTADOS / "32_controle"
OPCOES = {"A": "conexao_distancia", "B": "fundo_distancia", "C": "cortar_distancia"}
FAMILIAS = ("f1", "f2", "f3", "f4", "f5")
LIMITE = 0.56          # efeito pequeno, Vargha & Delaney 2000, Tabela 1
GRUPOS = {"HB-constante": "HB-constante", "HB-poisson": "HB-poisson",
          "HB-gamma_lognormal": "HB-gamma_lognormal", "BH": "BH"}


def vd_a(x, y):
    """A de Vargha & Delaney: P(Y > X) + 0,5·P(Y = X), sem NaN; NaN se um lado fica vazio."""
    x, y = x[~np.isnan(x)], y[~np.isnan(y)]
    if not len(x) or not len(y):
        return np.nan
    r = rankdata(np.r_[x, y])
    return (r[len(x):].sum() - len(y) * (len(y) + 1) / 2) / (len(x) * len(y))


def tabela(arquivo, opcao):
    df = pd.read_csv(DIR_FEAT / arquivo.format(OPCOES[opcao]), low_memory=False)
    df = df[(df["serie"] == "pausa_carga") & df["variante"].isin(GRUPOS)].copy()
    return df.assign(opcao=opcao)


def comparar(tabs, chave, colunas):
    linhas = []
    for outra in ("B", "C"):
        for (grupo, *k), ga in tabs["A"].groupby(["variante"] + chave, dropna=False):
            go = tabs[outra]
            m = go["variante"] == grupo
            for c, v in zip(chave, k):
                m &= go[c].isna() if pd.isna(v) else go[c] == v
            go = go[m]
            for col in colunas:
                a = vd_a(ga[col].to_numpy(float), go[col].to_numpy(float))
                linhas.append(dict(contra=outra, grupo=grupo, **dict(zip(chave, k)), coluna=col,
                                   familia=col.split("_")[0], A=a, n_A=len(ga), n_outra=len(go)))
    return pd.DataFrame(linhas)


def maior_ociosidade(pcap):
    """Maior intervalo entre pacotes de uma mesma conexão (s), por conexão."""
    t = {}
    for p in comum.pacotes(pcap):
        t.setdefault(p.cliente, []).append(p.t)
    return [float(np.diff(np.sort(v)).max()) for v in t.values() if len(v) > 1]


def main():
    DIR_SAIDA.mkdir(parents=True, exist_ok=True)

    # 1. A de Vargha & Delaney, features de sessão
    ses = {o: tabela("hibridos_{}.csv.gz", o) for o in OPCOES}
    cols = comum.colunas_de(ses["A"], FAMILIAS, cortes=False)
    r1 = comparar(ses, ["segmentacao", "tau", "tratamento"], cols).assign(tabela="sessao")
    # A2: unidades (conexões ou páginas), distribuições não pareadas
    a2 = {o: tabela("a2_hibridos_{}.csv.gz", o) for o in OPCOES}
    cols2 = [c for c in comum.COLUNAS_S2C_A2 if c not in comum.COLUNAS_BULK]
    r2 = comparar(a2, ["segmentacao", "tau"], cols2).assign(tabela="a2", familia="a2")
    r = pd.concat([r1, r2], ignore_index=True)
    r["desvio"] = (r["A"] - 0.5).abs()
    r.to_csv(DIR_SAIDA / "vd_a.csv", index=False, float_format="%.4f")

    print(f"híbridos por opção (série pausa_carga): " + ", ".join(
        f"{o} {ses[o]['sessao'].nunique()}" for o in OPCOES))
    f1 = r[r["familia"] == "f1"]
    print(f"conferência: F1 com A = 0,5 em {(f1['desvio'] < 1e-12).sum()} de {f1['A'].notna().sum()} comparações "
          f"(desvio máximo {f1['desvio'].max():.2e})")
    print(f"\n1. A de Vargha & Delaney; regra: desprezível se 0,44 < A < 0,56. Por família e grupo: "
          f"desvio máximo |A − 0,5| e colunas×combinações acima do limite")
    lim = LIMITE - 0.5
    resumo = (r[r["familia"] != "f1"].groupby(["contra", "familia", "grupo"])
              .agg(desvio_max=("desvio", "max"), acima=("desvio", lambda s: int((s >= lim).sum())),
                   comparacoes=("desvio", "size"),
                   colunas_acima=("coluna", lambda s: int(s[r.loc[s.index, "desvio"] >= lim].nunique())))
              .reset_index())
    resumo.to_csv(DIR_SAIDA / "resumo.csv", index=False, float_format="%.4f")
    print(resumo.to_string(index=False))
    pior = r[r["desvio"] >= lim].sort_values("desvio", ascending=False)
    print(f"\ncolunas acima do limite, as 25 maiores de {len(pior)}:")
    print(pior.head(25)[["contra", "grupo", "tabela", "segmentacao", "tau", "tratamento", "coluna", "A"]]
          .to_string(index=False))
    # leitura no núcleo do estudo: oráculo e τ = 1 s
    nuc = r[(r["segmentacao"].isin(["oraculo", "flow"])) | (r["tau"] == comum.TAU_NUCLEO)]
    print("\nsó no oráculo, τ = 1 s e por conexão: desvio máximo por família e contra")
    print(nuc[nuc["familia"] != "f1"].groupby(["contra", "familia"])["desvio"].max().unstack().round(3).to_string())

    # 2 e 3. plausibilidade e contagens, a partir dos pcaps
    print("\n2. maior ociosidade dentro de uma conexão (s): p50 / p99 / máximo, e fração das conexões acima do "
          "máximo dos humanos limpos reais")
    cat = comum.catalogo()
    limpos = pd.read_csv(DIR_HIB / "pares.csv").query("tipo == 'embaralhado'")["receptor"].unique()
    real = [x for s in limpos for x in maior_ociosidade(comum.DIR_FLUXOS / "pcap" / "corte_com_fundo" / f"{s}.pcap")]
    teto = max(real)
    print(f"  humanos limpos reais ({len(limpos)}): {np.median(real):.1f} / {np.quantile(real, .99):.1f} / {teto:.1f}")
    linhas = []
    for o, v in OPCOES.items():
        nomes = ses[o]["sessao"].unique()
        for n in nomes:
            oc = maior_ociosidade(DIR_HIB / "pcap" / v / f"{n}.pcap")
            linhas.append(dict(opcao=o, sessao=n, grupo=n.split("__")[0], conexoes=len(oc),
                               ociosidade_max=max(oc), acima_do_real=sum(x > teto for x in oc),
                               pacotes=sum(1 for _ in comum.pacotes(DIR_HIB / "pcap" / v / f"{n}.pcap"))))
    pl = pd.DataFrame(linhas)
    pl.to_csv(DIR_SAIDA / "plausibilidade.csv", index=False, float_format="%.4f")
    for (o, g), x in pl.groupby(["opcao", "grupo"]):
        print(f"  {o} {g:20s} ociosidade máx p50 {x['ociosidade_max'].median():6.1f} p99 "
              f"{x['ociosidade_max'].quantile(.99):7.1f} máx {x['ociosidade_max'].max():7.1f}; "
              f"conexões acima do real {x['acima_do_real'].sum()}; conexões/híbrido p50 {x['conexoes'].median():.0f}; "
              f"pacotes/híbrido p50 {x['pacotes'].median():.0f}")
    print(f"\nsaídas em {DIR_SAIDA.relative_to(comum.RAIZ)}/")


if __name__ == "__main__":
    main()
