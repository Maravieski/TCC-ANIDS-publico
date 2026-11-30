#!/usr/bin/env python3
"""05_palavras_provas.py: aquisição, palavras que o aluno lê em cada prova (offline)

Conta as palavras de cada prova a partir dos arquivos GIFT em Provas/: enunciado e
alternativas, sem a sintaxe GIFT, sem HTML e sem feedback. Nas provas de texto, o
GIFT repete o texto-base (o <blockquote>) em cada questão que depende dele; o aluno
lê o texto uma vez, então cada texto-base distinto entra uma vez só.

É a contagem que define o piso físico de leitura do filtro de qualidade
(docs/gate-qualidade.md) e as palavras citadas na Seção 3.1 da monografia.
Escrito depois da coleta para que esses números venham de um script versionado.

Uso: python scripts/05_palavras_provas.py
Saída: experimentos/resultados/05_palavras_provas/palavras.csv (lida pelo verificar.py da monografia).
"""
import csv
import html
import re
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
PROVAS = {"A": "prova_a_logica.gift", "B": "prova_b_texto_pt.gift", "C": "prova_c_texto_en.gift"}
WPM_PISO = 300  # leitor rápido (Brysbaert, 2019)
SAIDA = RAIZ / "experimentos" / "resultados" / "05_palavras_provas" / "palavras.csv"


def texto_limpo(s: str) -> str:
    s = re.sub(r"\\([:=~#{}])", r"\1", s)          # escapes do GIFT
    s = re.sub(r"<[^>]+>", " ", s)                  # tags HTML
    return html.unescape(s)


def palavras(s: str) -> int:
    return len(re.findall(r"[^\W_]+(?:[-'’][^\W_]+)*", texto_limpo(s)))


def questoes(gift: str):
    """Devolve (enunciado, alternativas) de cada questão ::id::...{...}."""
    sem_coment = "\n".join(l for l in gift.splitlines() if not l.lstrip().startswith("//"))
    for m in re.finditer(r"::[^:]+::(?:\[html\])?(.*?)(?<!\\)\{(.*?)(?<!\\)\}", sem_coment, re.S):
        enunciado, bloco = m.group(1), m.group(2)
        alts = []
        for linha in bloco.splitlines():
            linha = linha.strip()
            if linha[:1] in ("=", "~"):
                alts.append(re.split(r"(?<!\\)#", linha[1:], maxsplit=1)[0])
        yield enunciado, alts


def conta(caminho: Path):
    textos_base, n_enunciados, n_alts, n_q = {}, 0, 0, 0
    for enunciado, alts in questoes(caminho.read_text(encoding="utf-8")):
        n_q += 1
        for bq in re.findall(r"<blockquote>.*?</blockquote>", enunciado, re.S):
            textos_base.setdefault(bq, palavras(bq))
        n_enunciados += palavras(re.sub(r"<blockquote>.*?</blockquote>", " ", enunciado, flags=re.S))
        n_alts += sum(palavras(a) for a in alts)
    n_textos = sum(textos_base.values())
    return dict(questoes=n_q, textos_base=len(textos_base), palavras_textos=n_textos,
                palavras_enunciados=n_enunciados, palavras_alternativas=n_alts,
                total=n_textos + n_enunciados + n_alts)


def main():
    SAIDA.parent.mkdir(parents=True, exist_ok=True)
    linhas = [dict(prova=p, **conta(RAIZ / "Provas" / n)) for p, n in PROVAS.items()]
    for r in linhas:
        r["piso_min"] = round(r["total"] / WPM_PISO, 2)
    with SAIDA.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(linhas[0]))
        w.writeheader()
        w.writerows(linhas)
    print("prova | questões | textos-base | palavras (textos, enunciados, alternativas) | total | piso @300 wpm")
    for r in linhas:
        prova = r["prova"]
        print(f"{prova} | {r['questoes']} | {r['textos_base']} | {r['palavras_textos']}, "
              f"{r['palavras_enunciados']}, {r['palavras_alternativas']} | {r['total']} | "
              f"{r['total'] / WPM_PISO:.1f} min")


if __name__ == "__main__":
    main()
