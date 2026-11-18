#!/usr/bin/env python3
"""para_docx.py: entrega, versão .docx da monografia para revisão com comentários (Google Docs)

Converte a monografia em LaTeX (abnTeX2) num .docx que o Google Docs importa, para a
orientadora comentar. O PDF compilado continua sendo a versão oficial: aqui a formatação
é simplificada (sem capa ABNT, sumário e listas; referências no estilo padrão do pandoc).

Passos: (1) lê os números de seções, tabelas, quadros e figuras dos .aux de uma compilação
feita numa pasta temporária; (2) achata o LaTeX trocando as macros próprias por LaTeX
simples e os \\ref pelos números; (3) pandoc LaTeX -> Markdown, com as referências postas
antes dos apêndices; (4) pandoc Markdown -> .docx com citeproc.

Rodar: python Arquivos/monografia/para_docx.py SAIDA.docx
Requer: pdflatex, bibtex e pandoc (3.x).
"""

import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

AQUI = Path(__file__).resolve().parent
RAIZ = AQUI.parents[1]
FIGS = [RAIZ / "experimentos" / "resultados", AQUI / "figuras"]
CAPS = ["01-introducao", "02-fundamentacao", "03-dados", "04-desenho", "05-resultados",
        "06-discussao", "07-uso-de-ia", "08-conclusao"]
APENDICES = ["A-video", "B-atalhos"]


def rotulos(tmp):
    """label -> número, lidos dos .aux de uma compilação em pasta temporária."""
    src = tmp / "src"
    shutil.copytree(AQUI, src, ignore=shutil.ignore_patterns("*.pdf", "__pycache__"))
    # o \graphicspath e o \tabgerada usam caminhos relativos à pasta original
    tex = (src / "monografia.tex").read_text()
    tex = tex.replace("../../experimentos", str(RAIZ / "experimentos"))
    tex = tex.replace("{figuras/}", "{" + str(AQUI / "figuras") + "/}")
    (src / "monografia.tex").write_text(tex)
    for cmd in (["pdflatex", "-interaction=nonstopmode", "monografia.tex"], ["bibtex", "monografia"],
                ["pdflatex", "-interaction=nonstopmode", "monografia.tex"]):
        subprocess.run(cmd, cwd=src, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    mapa = {}
    for aux in [src / "monografia.aux", *sorted((src / "capitulos").glob("*.aux"))]:
        if aux.exists():
            for lab, num in re.findall(r"\\newlabel\{([^}]+)\}\{\{([^}]*)\}", aux.read_text()):
                mapa[lab] = num
    return mapa


def chave(texto, i):
    """Devolve (conteúdo, fim) do grupo {...} que começa em texto[i] == '{'."""
    d = 0
    for k in range(i, len(texto)):
        if texto[k] == "{":
            d += 1
        elif texto[k] == "}":
            d -= 1
            if d == 0:
                return texto[i + 1:k], k + 1
    raise ValueError("chave sem par")


def troca_macro(texto, nome, func, nargs=1):
    """Troca \\nome{a}{b}... por func(a, b, ...), respeitando chaves aninhadas."""
    saida, i = [], 0
    padrao = re.compile(r"\\" + nome + r"(?![A-Za-z])")
    while True:
        m = padrao.search(texto, i)
        if not m:
            saida.append(texto[i:])
            return "".join(saida)
        saida.append(texto[i:m.start()])
        j, args = m.end(), []
        for _ in range(nargs):
            while texto[j] in " \t\n":
                j += 1
            if texto[j] == "[":  # argumento opcional, ignorado
                j = texto.index("]", j) + 1
                while texto[j] in " \t\n":
                    j += 1
            arg, j = chave(texto, j)
            args.append(arg)
        saida.append(func(*args))
        i = j


def numera_flutuantes(texto, mapa):
    """Põe 'Tabela N:', 'Quadro N:' e 'Figura N:' no começo de cada legenda."""
    nomes = {"table": "Tabela", "quadro": "Quadro", "figure": "Figura"}

    def um(m):
        amb, corpo = m.group(1), m.group(2)
        lab = re.search(r"\\label\{([^}]+)\}", corpo)
        num = mapa.get(lab.group(1), "?") if lab else "?"
        corpo = corpo.replace(r"\caption{", r"\caption{" + f"{nomes[amb]} {num}: ", 1)
        amb_saida = "table" if amb == "quadro" else amb
        return f"\\begin{{{amb_saida}}}{corpo}\\end{{{amb_saida}}}"
    return re.sub(r"\\begin\{(table|quadro|figure)\}(?:\[[^\]]*\])?(.*?)\\end\{\1\}", um, texto, flags=re.S)


def numera_titulos(texto, cap, apendice=False):
    """Escreve o número no título de capítulos e seções (o .docx não numera sozinho)."""
    sec = sub = 0
    pref = cap if not apendice else cap

    def um(m):
        nonlocal sec, sub
        nivel, estrela, titulo = m.group(1), m.group(2), m.group(3)
        if estrela:
            return m.group(0)
        if nivel == "chapter":
            rot = f"Apêndice {cap} – " if apendice else f"{cap} "
            return f"\\chapter*{{{rot}{titulo}}}"
        if nivel == "section":
            sec, sub = sec + 1, 0
            return f"\\section*{{{pref}.{sec} {titulo}}}"
        sub += 1
        return f"\\subsection*{{{pref}.{sec}.{sub} {titulo}}}"
    return re.sub(r"\\(chapter|section|subsection)(\*?)\{([^{}]*)\}", um, texto)


def achata(nome, mapa, cap, apendice=False):
    t = (AQUI / "capitulos" / f"{nome}.tex").read_text()
    t = "\n".join(l for l in t.splitlines() if not l.lstrip().startswith("%"))
    t = troca_macro(t, "tabgerada", lambda a: (RAIZ / "experimentos/resultados/62_leitura" / f"{a}.tex").read_text())
    t = troca_macro(t, "resizebox", lambda a, b, c: c, nargs=3)
    t = troca_macro(t, "shortstack", lambda a: a.replace(r"\\", " "))
    t = troca_macro(t, "fonte", lambda a: "\n\n\\emph{Fonte: " + a + "}\n\n")
    t = troca_macro(t, "pendente", lambda a: "\n\n\\textbf{[PENDENTE" + (": " + a if a.strip() else "") + "]}\n\n")
    t = troca_macro(t, "ref", lambda a: mapa.get(a, "??"))
    t = troca_macro(t, "citeonline", lambda a: "\\citet{" + a + "}")
    t = t.replace(r"\small", "").replace(r"\centering", "")
    t = re.sub(r"\\begin\{citacao\}", r"\\begin{quote}", t).replace(r"\end{citacao}", r"\end{quote}")
    # pontuação no fim da equação faz o texmath desistir de converter para equação do Word
    t = re.sub(r"[,.]\s*\\end\{equation\}", r"\n\\end{equation}", t)
    t = numera_flutuantes(t, mapa)
    return numera_titulos(t, cap, apendice)


def resumo():
    t = (AQUI / "capitulos" / "00-resumo.tex").read_text()
    t = "\n".join(l for l in t.splitlines() if not l.lstrip().startswith("%"))
    t = t.replace(r"\begin{resumo}[Abstract]", r"\chapter*{Abstract}").replace(r"\begin{resumo}", r"\chapter*{Resumo}")
    t = t.replace(r"\end{resumo}", "").replace(r"\vspace{\onelineskip}", "").replace(r"\noindent", "")
    return t


def siglas():
    principal = (AQUI / "monografia.tex").read_text()
    bloco = re.search(r"\\begin\{siglas\}(.*?)\\end\{siglas\}", principal, re.S).group(1)
    itens = re.findall(r"\\item\[([^\]]+)\]\s*(.+)", bloco)
    linhas = " \\\\\n".join(f"{s} & {d.strip()}" for s, d in itens)
    return "\\chapter*{Lista de abreviaturas e siglas}\n\\begin{tabular}{ll}\n" + linhas + " \\\\\n\\end{tabular}\n"


def capa():
    principal = (AQUI / "monografia.tex").read_text()
    def campo(n):
        return chave(principal, principal.index("\\" + n + "{") + len(n) + 1)[0]
    return (f"\\begin{{center}}\n\\textbf{{{campo('titulo')}}}\n\n{campo('autor')}\n\n"
            f"Orientadora: {campo('orientador')}\n\n{campo('preambulo')}\n\n{campo('local')}, {campo('data')}\n\\end{{center}}\n\n"
            "\\emph{Versão para revisão com comentários. A versão oficial, com a formatação ABNT, é o PDF.}\n\n"
            "\\chapter*{Agradecimentos}\n\n\\textbf{[PENDENTE]}\n\n")


def main():
    saida = Path(sys.argv[1]).resolve()
    with tempfile.TemporaryDirectory() as d:
        tmp = Path(d)
        mapa = rotulos(tmp)
        corpo = [capa(), resumo(), siglas()]
        corpo += [achata(n, mapa, str(i + 1)) for i, n in enumerate(CAPS)]
        corpo.append("\\chapter*{Referências}\n\nMARCADOR-REFERENCIAS\n\n")
        corpo += [achata(n, mapa, chr(ord("A") + i), apendice=True) for i, n in enumerate(APENDICES)]
        tex = "\\documentclass{report}\n\\usepackage{amsmath}\n\\begin{document}\n" + "\n\n".join(corpo) + "\n\\end{document}\n"
        (tmp / "plano.tex").write_text(tex)
        md = subprocess.run(["pandoc", "-f", "latex", "-t", "markdown-raw_html", "plano.tex"], cwd=tmp,
                            capture_output=True, text=True, check=True).stdout
        md = md.replace("MARCADOR-REFERENCIAS", "::: {#refs}\n:::")
        (tmp / "plano.md").write_text(md)
        if len(sys.argv) > 2:
            shutil.copy(tmp / "plano.md", sys.argv[2])
        subprocess.run(["pandoc", "plano.md", "-o", str(saida), "--citeproc",
                        "--bibliography", str(AQUI / "referencias.bib"), "-M", "lang=pt-BR",
                        "-M", "link-citations=true", "--resource-path", ":".join(str(p) for p in FIGS)],
                       cwd=tmp, check=True)
    print(f"escrito {saida}")


if __name__ == "__main__":
    main()
