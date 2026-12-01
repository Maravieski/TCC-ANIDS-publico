#!/usr/bin/env python3
"""para_docx.py: entrega, versão .docx da monografia para revisão com comentários (Google Docs)

Converte a monografia em LaTeX (abnTeX2) num .docx que o Google Docs importa, para a
orientadora comentar, imitando o visual do PDF: capa e folha de rosto, sumário e listas
(sem número de página, que muda no Docs), títulos numerados, legendas acima, fonte
abaixo, citações e referências no formato ABNT exato do PDF (tirado do .bbl do abntex2cite),
margens ABNT e número de página no alto. O PDF compilado continua sendo a versão oficial.

Passos: (1) compila a monografia numa pasta temporária e lê os rótulos (.aux) e as
referências (.bbl); (2) achata o LaTeX trocando as macros próprias, \\ref e \\cite por
texto; (3) pandoc LaTeX -> Markdown; (4) monta o Markdown final com a parte pré-textual
em OpenXML; (5) pandoc Markdown -> .docx; (6) ajusta o XML do .docx (estilos, página,
cabeçalho, bordas das tabelas).

Rodar: python Arquivos/monografia/para_docx.py SAIDA.docx
Requer: pdflatex, bibtex e pandoc (3.x).
"""

import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path
from xml.sax.saxutils import escape

AQUI = Path(__file__).resolve().parent
RAIZ = AQUI.parents[1]
FIGS = [RAIZ / "experimentos" / "resultados", AQUI / "figuras"]
CAPS = ["01-introducao", "02-fundamentacao", "03-dados", "04-desenho", "05-resultados",
        "06-discussao", "07-conclusao", "08-uso-de-ia"]
APENDICES = ["A-video", "B-atalhos", "C-detalhes"]
SERIFA, SEM_SERIFA = "Times New Roman", "Arial"
TRAVESSAO = "\u2013"  # meia-risca da ABNT entre número e título ("Tabela 1 – ...")


# ---------------------------------------------------------------- compilação e leitura

def compila(tmp):
    """Compila numa cópia e devolve (rótulos, referências do .bbl)."""
    src = tmp / "src"
    shutil.copytree(AQUI, src, ignore=shutil.ignore_patterns("*.pdf", "__pycache__"))
    tex = (src / "monografia.tex").read_text()
    tex = tex.replace("../../experimentos", str(RAIZ / "experimentos"))
    tex = tex.replace("{figuras/}", "{" + str(AQUI / "figuras") + "/}")
    (src / "monografia.tex").write_text(tex)
    for cmd in (["pdflatex", "-interaction=nonstopmode", "monografia.tex"], ["bibtex", "monografia"],
                ["pdflatex", "-interaction=nonstopmode", "monografia.tex"]):
        subprocess.run(cmd, cwd=src, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    rotulos = {}
    for aux in [src / "monografia.aux", *sorted((src / "capitulos").glob("*.aux"))]:
        if aux.exists():
            for lab, num in re.findall(r"\\newlabel\{([^}]+)\}\{\{([^}]*)\}", aux.read_text()):
                rotulos[lab] = num
    bbl = (src / "monografia.bbl").read_text()
    refs = {}
    for m in re.finditer(r"\\bibitem\[[^\]]*\]\{([^}]+)\}\s*\\abntrefinfo", bbl):
        chave_ref, i = m.group(1), m.end()
        expl, i = chave(bbl, i)
        impl, i = chave(bbl, i)
        ano, i = chave(bbl, i)
        while bbl[i] in " \n":
            i += 1
        texto, _ = chave(bbl, i)
        refs[chave_ref] = {"expl": expl, "impl": impl, "ano": ano, "texto": " ".join(texto.split())}
    return rotulos, refs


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


# ---------------------------------------------------------------- achatamento do LaTeX

class Monografia:
    def __init__(self, rotulos, refs):
        self.rotulos, self.refs = rotulos, refs
        self.sumario = []        # (nível, número, título)
        self.listas = {"Figura": [], "Quadro": [], "Tabela": []}

    def cita(self, chaves_cit, narrativa):
        ks = [k.strip() for k in chaves_cit.split(",")]
        if narrativa:
            return ", ".join(f"{self.refs[k]['expl']} ({self.refs[k]['ano']})" for k in ks)
        return "(" + "; ".join(f"{self.refs[k]['impl']}, {self.refs[k]['ano']}" for k in ks) + ")"

    def flutuantes(self, texto):
        nomes = {"table": "Tabela", "quadro": "Quadro", "figure": "Figura"}

        def um(m):
            amb, corpo = m.group(1), m.group(2)
            lab = re.search(r"\\label\{([^}]+)\}", corpo)
            num = self.rotulos.get(lab.group(1), "?") if lab else "?"
            nome = nomes[amb]
            legenda, _ = chave(corpo, corpo.index(r"\caption{") + len(r"\caption"))
            self.listas[nome].append(f"{nome} {num} {TRAVESSAO} {legenda}")
            rotulo = f"{nome} {num} {TRAVESSAO} "
            if amb == "figure":
                # legenda acima da figura, como no PDF; a imagem num parágrafo próprio
                corpo = corpo.replace(r"\caption{" + legenda + "}", "", 1)
                corpo = re.sub(r"\\label\{[^}]*\}", "", corpo)
                # largura do texto na página A4 com margens ABNT: 16 cm
                corpo = re.sub(r"width=([\d.]*)\\textwidth",
                               lambda w: f"width={16 * float(w.group(1) or 1):.1f}cm", corpo)
                return f"\n\nLEGENDAINI {rotulo}{legenda} LEGENDAFIM\n\n{corpo}\n\n"
            corpo = corpo.replace(r"\caption{", r"\caption{" + rotulo, 1)
            return f"\\begin{{table}}{corpo}\\end{{table}}"
        return re.sub(r"\\begin\{(table|quadro|figure)\}(?:\[[^\]]*\])?(.*?)\\end\{\1\}", um, texto, flags=re.S)

    def titulos(self, texto, cap, apendice):
        sec = sub = 0

        def um(m):
            nonlocal sec, sub
            nivel, estrela, titulo = m.group(1), m.group(2), m.group(3)
            if estrela:
                return m.group(0)
            if nivel == "chapter":
                if apendice:
                    rot = f"APÊNDICE {cap} {TRAVESSAO} {titulo}"
                    self.sumario.append((1, "", rot))
                    return f"\\chapter*{{{rot}}}"
                self.sumario.append((1, cap, titulo))
                return f"\\chapter*{{{cap} {titulo}}}"
            if nivel == "section":
                sec, sub = sec + 1, 0
                self.sumario.append((2, f"{cap}.{sec}", titulo))
                return f"\\section*{{{cap}.{sec} {titulo}}}"
            sub += 1
            self.sumario.append((3, f"{cap}.{sec}.{sub}", titulo))
            return f"\\subsection*{{{cap}.{sec}.{sub} {titulo}}}"
        return re.sub(r"\\(chapter|section|subsection)(\*?)\{([^{}]*)\}", um, texto)

    def achata(self, nome, cap, apendice=False):
        t = (AQUI / "capitulos" / f"{nome}.tex").read_text()
        t = "\n".join(l for l in t.splitlines() if not l.lstrip().startswith("%"))
        t = troca_macro(t, "tabgerada", lambda a: (RAIZ / "experimentos/resultados/62_leitura" / f"{a}.tex").read_text())
        t = troca_macro(t, "resizebox", lambda a, b, c: c, nargs=3)
        t = troca_macro(t, "shortstack", lambda a: a.replace(r"\\", " "))
        t = troca_macro(t, "fonte", lambda a: "\n\nFONTEINI Fonte: " + a + " FONTEFIM\n\n")
        t = troca_macro(t, "pendente", lambda a: "\n\nPENDENTEINI Pendente" + (": " + a if a.strip() else "") + " PENDENTEFIM\n\n")
        t = troca_macro(t, "atalhoref", lambda a: a)
        t = troca_macro(t, "atalho", lambda a: "atalho " + a)
        t = troca_macro(t, "hypertarget", lambda a, b: b, nargs=2)
        t = troca_macro(t, "ref", lambda a: self.rotulos.get(a, "??"))
        t = troca_macro(t, "citeonline", lambda a: self.cita(a, True))
        t = troca_macro(t, "cite", lambda a: self.cita(a, False))
        for tira in (r"\small", r"\scriptsize", r"\footnotesize", r"\centering"):
            t = t.replace(tira, "")
        t = t.replace(r"\begin{citacao}", r"\begin{quote}").replace(r"\end{citacao}", r"\end{quote}")
        # pontuação no fim da equação faz o texmath desistir de converter para equação do Word
        t = re.sub(r"[,.]\s*\\end\{equation\}", r"\n\\end{equation}", t)
        t = self.flutuantes(t)
        return self.titulos(t, cap, apendice)


# ---------------------------------------------------------------- pré-textual em OpenXML

def par(texto="", estilo=None, jc=None, negrito=False, tam=None, antes=0, depois=0,
        recuo_esq=None, quebra_antes=False, fonte=None, espaco=None):
    ppr = []
    if estilo:
        ppr.append(f'<w:pStyle w:val="{estilo}"/>')
    if quebra_antes:
        ppr.append("<w:pageBreakBefore/>")
    sp = f'<w:spacing w:before="{antes}" w:after="{depois}"' + (f' w:line="{espaco}" w:lineRule="auto"' if espaco else "") + "/>"
    ppr.append(sp)
    if recuo_esq is not None:
        ppr.append(f'<w:ind w:left="{recuo_esq}" w:firstLine="0"/>')
    else:
        ppr.append('<w:ind w:firstLine="0"/>')
    if jc:
        ppr.append(f'<w:jc w:val="{jc}"/>')
    rpr = []
    if fonte:
        rpr.append(f'<w:rFonts w:ascii="{fonte}" w:hAnsi="{fonte}" w:cs="{fonte}"/>')
    if negrito:
        rpr.append("<w:b/>")
    if tam:
        rpr.append(f'<w:sz w:val="{tam * 2}"/>')
    run = f'<w:r><w:rPr>{"".join(rpr)}</w:rPr><w:t xml:space="preserve">{escape(texto)}</w:t></w:r>' if texto else ""
    return f'<w:p><w:pPr>{"".join(ppr)}</w:pPr>{run}</w:p>'


def ox(*pars):
    return "\n```{=openxml}\n" + "".join(pars) + "\n```\n"


def campo(principal, n):
    return chave(principal, principal.index("\\" + n + "{") + len(n) + 1)[0]


def texto_simples(latex):
    return subprocess.run(["pandoc", "-f", "latex", "-t", "plain", "--wrap=none"], input=latex,
                          capture_output=True, text=True, check=True).stdout.strip()


def pre_textual(mono):
    principal = (AQUI / "monografia.tex").read_text()
    titulo = texto_simples(campo(principal, "titulo"))
    autor, local, ano = campo(principal, "autor"), campo(principal, "local"), campo(principal, "data")
    orientador = campo(principal, "orientador")
    preambulo = texto_simples(campo(principal, "preambulo"))
    inst = [texto_simples(x) for x in campo(principal, "instituicao").split(r"\par")]
    capa = ox(
        par(autor, jc="center", fonte=SEM_SERIFA),
        par(titulo, jc="center", negrito=True, tam=14, antes=4200, fonte=SEM_SERIFA, espaco=360),
        par(local, jc="center", antes=5000, fonte=SEM_SERIFA),
        par(ano, jc="center", antes=120, fonte=SEM_SERIFA),
    )
    rosto = ox(
        par(autor, jc="center", fonte=SEM_SERIFA, quebra_antes=True),
        par(titulo, jc="center", negrito=True, tam=14, antes=2400, fonte=SEM_SERIFA, espaco=360),
        par(preambulo, jc="both", recuo_esq=4535, antes=1200, tam=11, espaco=240),
        *[par(x, jc="center", antes=(1000 if i == 0 else 120), tam=11) for i, x in enumerate(inst)],
        par(f"Orientadora: {orientador}", jc="center", antes=800),
        par(local, jc="center", antes=1200),
        par(ano, jc="center", antes=120),
    )
    return capa + rosto


def lista_pre(titulo, itens, sumario=False):
    """Sumário e listas estáticos (sem página: no Docs a paginação é outra)."""
    pars = [par(titulo, estilo="TituloCentro", quebra_antes=True)]
    for it in itens:
        if sumario:
            nivel, num, tit = it
            caixa = tit.upper() if nivel == 1 else tit
            pars.append(par(f"{num}  {caixa}" if num else caixa, negrito=nivel <= 2,
                            antes=(240 if nivel == 1 else 0), depois=60, fonte=SEM_SERIFA, tam=(11 if nivel < 3 else 10)))
        else:
            pars.append(par(texto_simples(it), depois=120, espaco=240))
    return ox(*pars)


# ---------------------------------------------------------------- montagem

def bloco(md, ini, fim, estilo):
    """Põe num div de estilo próprio o parágrafo marcado com ini ... fim."""
    return re.sub(ini + r"\s*(.*?)\s*" + fim, lambda m: f'\n::: {{custom-style="{estilo}"}}\n{m.group(1)}\n:::\n', md, flags=re.S)


def para_md(tex, tmp, nome):
    (tmp / f"{nome}.tex").write_text("\\documentclass{report}\n\\usepackage{amsmath}\n\\begin{document}\n" + tex + "\n\\end{document}\n")
    return subprocess.run(["pandoc", "-f", "latex", "-t", "markdown-raw_html", "--wrap=none", f"{nome}.tex"],
                          cwd=tmp, capture_output=True, text=True, check=True).stdout


def resumo_tex():
    t = (AQUI / "capitulos" / "00-resumo.tex").read_text()
    t = "\n".join(l for l in t.splitlines() if not l.lstrip().startswith("%"))
    t = t.replace(r"\begin{resumo}[Abstract]", r"\chapter*{Abstract}").replace(r"\begin{resumo}", r"\chapter*{Resumo}")
    return t.replace(r"\end{resumo}", "").replace(r"\vspace{\onelineskip}", "").replace(r"\noindent", "")


def agradecimentos_tex():
    principal = (AQUI / "monografia.tex").read_text()
    t = re.search(r"\\begin\{agradecimentos\}(.*?)\\end\{agradecimentos\}", principal, re.S).group(1)
    return r"\chapter*{Agradecimentos}" + "\n" + t


def siglas_md():
    principal = (AQUI / "monografia.tex").read_text()
    bloco_s = re.search(r"\\begin\{siglas\}(.*?)\\end\{siglas\}", principal, re.S).group(1)
    itens = re.findall(r"\\item\[([^\]]+)\]\s*(.+)", bloco_s)
    linhas = "\n".join(f"| {s} | {texto_simples(d.strip())} |" for s, d in itens)
    return "\n# Lista de abreviaturas e siglas\n\n|  |  |\n|:--|:--|\n" + linhas + "\n"


def monta(tmp, mono):
    corpo_tex = [mono.achata(n, str(i + 1)) for i, n in enumerate(CAPS)]
    apend_tex = [mono.achata(n, chr(ord("A") + i), apendice=True) for i, n in enumerate(APENDICES)]
    refs_tex = "\n\n".join(f"REFINI {r['texto']} REFFIM" for _, r in sorted(mono.refs.items(), key=lambda kv: kv[1]["texto"]))
    md_res = para_md(resumo_tex(), tmp, "resumo")
    md_corpo = para_md("\n\n".join(corpo_tex), tmp, "corpo")
    md_refs = para_md("\\chapter*{Referências}\n\n" + refs_tex, tmp, "refs")
    md_apend = para_md("\n\n".join(apend_tex), tmp, "apendices")
    partes = [
        pre_textual(mono),
        para_md(agradecimentos_tex(), tmp, "agradecimentos"),
        md_res,
        lista_pre("Lista de ilustrações", mono.listas["Figura"]),
        lista_pre("Lista de quadros", mono.listas["Quadro"]),
        lista_pre("Lista de tabelas", mono.listas["Tabela"]),
        siglas_md(),
        lista_pre("Sumário", mono.sumario, sumario=True),
        md_corpo, md_refs, md_apend,
    ]
    md = "\n\n".join(partes)
    md = bloco(md, "FONTEINI", "FONTEFIM", "Fonte")
    md = bloco(md, "PENDENTEINI", "PENDENTEFIM", "Pendente")
    md = bloco(md, "REFINI", "REFFIM", "Referencia")
    md = bloco(md, "LEGENDAINI", "LEGENDAFIM", "Legenda")
    # imagem sozinha num parágrafo: estilo próprio, centrada e sem recuo
    md = re.sub(r"^(!\[[^\]]*\]\([^)]*\)(\{[^}]*\})?)\s*$", lambda m: f'\n::: {{custom-style="Imagem"}}\n{m.group(1)}\n:::\n', md, flags=re.M)
    return md


# ---------------------------------------------------------------- ajustes no .docx

def estilo(id_, nome, base="Normal", ppr="", rpr="", tipo="paragraph", proximo=None):
    prox = f'<w:next w:val="{proximo}"/>' if proximo else ""
    return (f'<w:style w:type="{tipo}" w:customStyle="1" w:styleId="{id_}"><w:name w:val="{nome}"/>'
            f'<w:basedOn w:val="{base}"/>{prox}<w:qFormat/><w:pPr>{ppr}</w:pPr><w:rPr>{rpr}</w:rPr></w:style>')


def fonte_rpr(f, tam, extra=""):
    return f'<w:rFonts w:ascii="{f}" w:hAnsi="{f}" w:cs="{f}" w:eastAsia="{f}"/>{extra}<w:color w:val="000000"/><w:sz w:val="{tam}"/><w:szCs w:val="{tam}"/>'


CORPO_PPR = '<w:spacing w:before="0" w:after="0" w:line="360" w:lineRule="auto"/><w:ind w:firstLine="709"/><w:jc w:val="both"/>'
SEM_RECUO = '<w:ind w:left="0" w:firstLine="0"/>'
ESTILOS = {
    "Normal": estilo("Normal", "Normal", base="", ppr=CORPO_PPR, rpr=fonte_rpr(SERIFA, 24)),
    "BodyText": estilo("BodyText", "Body Text", ppr=CORPO_PPR),
    "FirstParagraph": estilo("FirstParagraph", "First Paragraph", base="BodyText", ppr=CORPO_PPR),
    "Compact": estilo("Compact", "Compact", base="BodyText", ppr='<w:spacing w:before="0" w:after="60" w:line="360" w:lineRule="auto"/>'),
    "Heading1": estilo("Heading1", "heading 1", proximo="BodyText", ppr='<w:keepNext/><w:pageBreakBefore/><w:spacing w:before="0" w:after="480"/>' + SEM_RECUO + '<w:jc w:val="left"/><w:outlineLvl w:val="0"/>', rpr=fonte_rpr(SEM_SERIFA, 34)),
    "Heading2": estilo("Heading2", "heading 2", proximo="BodyText", ppr='<w:keepNext/><w:spacing w:before="480" w:after="240"/>' + SEM_RECUO + '<w:jc w:val="left"/><w:outlineLvl w:val="1"/>', rpr=fonte_rpr(SEM_SERIFA, 28)),
    "Heading3": estilo("Heading3", "heading 3", proximo="BodyText", ppr='<w:keepNext/><w:spacing w:before="360" w:after="200"/>' + SEM_RECUO + '<w:jc w:val="left"/><w:outlineLvl w:val="2"/>', rpr=fonte_rpr(SEM_SERIFA, 24)),
    "TituloCentro": estilo("TituloCentro", "Título centrado", ppr='<w:keepNext/><w:spacing w:before="0" w:after="480"/>' + SEM_RECUO + '<w:jc w:val="center"/>', rpr=fonte_rpr(SEM_SERIFA, 34)),
    "TableCaption": estilo("TableCaption", "Table Caption", ppr='<w:keepNext/><w:spacing w:before="240" w:after="120" w:line="240" w:lineRule="auto"/>' + SEM_RECUO + '<w:jc w:val="center"/>', rpr=fonte_rpr(SERIFA, 22)),
    "Legenda": estilo("Legenda", "Legenda", ppr='<w:keepNext/><w:spacing w:before="240" w:after="120" w:line="240" w:lineRule="auto"/>' + SEM_RECUO + '<w:jc w:val="center"/>', rpr=fonte_rpr(SERIFA, 22)),
    "Fonte": estilo("Fonte", "Fonte", ppr='<w:spacing w:before="80" w:after="240" w:line="240" w:lineRule="auto"/>' + SEM_RECUO + '<w:jc w:val="center"/>', rpr=fonte_rpr(SERIFA, 18)),
    "Imagem": estilo("Imagem", "Imagem", ppr='<w:keepNext/><w:spacing w:before="0" w:after="0" w:line="240" w:lineRule="auto"/>' + SEM_RECUO + '<w:jc w:val="center"/>'),
    "TabelaTexto": estilo("TabelaTexto", "Texto de tabela", ppr='<w:spacing w:before="20" w:after="20" w:line="240" w:lineRule="auto"/>' + SEM_RECUO + '<w:jc w:val="left"/>', rpr=fonte_rpr(SERIFA, 18)),
    "BlockText": estilo("BlockText", "Block Text", ppr='<w:spacing w:before="240" w:after="240" w:line="240" w:lineRule="auto"/><w:ind w:left="2268" w:firstLine="0"/><w:jc w:val="both"/>', rpr=fonte_rpr(SERIFA, 20)),
    "Referencia": estilo("Referencia", "Referência", ppr='<w:spacing w:before="0" w:after="240" w:line="240" w:lineRule="auto"/>' + SEM_RECUO + '<w:jc w:val="left"/>'),
    "Pendente": estilo("Pendente", "Pendente", ppr='<w:pBdr><w:top w:val="single" w:sz="6" w:space="4" w:color="FF0000"/><w:left w:val="single" w:sz="6" w:space="4" w:color="FF0000"/><w:bottom w:val="single" w:sz="6" w:space="4" w:color="FF0000"/><w:right w:val="single" w:sz="6" w:space="4" w:color="FF0000"/></w:pBdr><w:shd w:val="clear" w:color="auto" w:fill="FFF5CC"/><w:spacing w:before="120" w:after="120" w:line="240" w:lineRule="auto"/>' + SEM_RECUO, rpr="<w:b/>"),
}


def ajusta_estilos(xml):
    for id_, novo in ESTILOS.items():
        velho = re.search(r'<w:style [^>]*w:styleId="' + id_ + r'"[^>]*>.*?</w:style>', xml, re.S)
        xml = xml.replace(velho.group(0), novo) if velho else xml.replace("</w:styles>", novo + "</w:styles>")
    # o Normal não tem base
    xml = xml.replace('<w:basedOn w:val=""/>', "")
    # tira cor e fonte de tema que o pandoc põe nos padrões do documento
    return re.sub(r"<w:rFonts [^>]*w:asciiTheme[^>]*/>", f'<w:rFonts w:ascii="{SERIFA}" w:hAnsi="{SERIFA}" w:cs="{SERIFA}" w:eastAsia="{SERIFA}"/>', xml)


def larguras(tbl, total=9070):
    """O Docs usa as larguras de coluna da grade: reparte os 16 cm pelo tamanho do texto de cada coluna."""
    cols = re.findall(r'<w:gridCol w:w="\d+" ?/>', tbl)
    n = len(cols)
    peso = [0.0] * n
    conta = [0] * n
    for tr in re.findall(r"<w:tr>.*?</w:tr>", tbl, flags=re.S):
        if "gridSpan" in tr:
            continue
        for k, tc in enumerate(re.findall(r"<w:tc>.*?</w:tc>", tr, flags=re.S)[:n]):
            texto = "".join(re.findall(r"<w:t[^>]*>([^<]*)</w:t>", tc))
            peso[k] += len(texto)
            conta[k] += 1
    peso = [min(max(p / c if c else 4, 3), 45) + 2 for p, c in zip(peso, conta)]
    w = [round(total * p / sum(peso)) for p in peso]
    # mínimo de 1,2 cm por coluna (cabe o número e a margem da célula)
    falta = sum(max(0, 680 - x) for x in w)
    folga = sum(x for x in w if x > 680)
    w = [680 if x <= 680 else round(x - falta * x / folga) for x in w]
    grade = "<w:tblGrid>" + "".join(f'<w:gridCol w:w="{x}"/>' for x in w) + "</w:tblGrid>"
    tbl = re.sub(r"<w:tblGrid>.*?</w:tblGrid>", grade, tbl, count=1, flags=re.S)
    return re.sub(r"<w:tblW [^>]*/>", f'<w:tblW w:w="{total}" w:type="dxa"/>', tbl, count=1)


BORDA = '<w:{l} w:val="single" w:sz="6" w:space="0" w:color="000000"/>'
SEM_BORDA = '<w:{l} w:val="nil"/>'


def ajusta_tabela(tbl):
    legenda = re.search(r'<w:tblCaption w:val="([^"]*)"', tbl)
    quadro = bool(legenda and legenda.group(1).startswith("Quadro"))
    if legenda:
        lados = {l: (BORDA if (quadro or l in ("top", "bottom")) else SEM_BORDA).format(l=l)
                 for l in ("top", "left", "bottom", "right", "insideH", "insideV")}
        bordas = "<w:tblBorders>" + "".join(lados.values()) + "</w:tblBorders>"
        largura = '<w:tblW w:w="5000" w:type="pct"/>'
    else:  # lista de siglas
        bordas = "<w:tblBorders>" + "".join(SEM_BORDA.format(l=l) for l in ("top", "left", "bottom", "right", "insideH", "insideV")) + "</w:tblBorders>"
        largura = '<w:tblW w:w="0" w:type="auto"/>'
    tbl = re.sub(r"<w:tblBorders>.*?</w:tblBorders>", "", tbl, flags=re.S)
    tbl = re.sub(r'<w:jc w:val="start" ?/>', "", tbl, count=1)
    tbl = re.sub(r"<w:tblW [^>]*/>", largura, tbl, count=1)
    if legenda:
        tbl = larguras(tbl)
    tbl = tbl.replace("</w:tblPr>", bordas + '<w:jc w:val="center"/></w:tblPr>', 1)
    tbl = tbl.replace('<w:pStyle w:val="Compact" />', '<w:pStyle w:val="TabelaTexto" />').replace('<w:pStyle w:val="Compact"/>', '<w:pStyle w:val="TabelaTexto"/>')
    if legenda and not quadro:  # traço sob o cabeçalho, como o booktabs
        def cab(m):
            return re.sub(r"<w:tcPr ?/>|<w:tcPr>", '<w:tcPr><w:tcBorders><w:bottom w:val="single" w:sz="4" w:space="0" w:color="000000"/></w:tcBorders>', m.group(0)).replace("</w:tcBorders><w:tcPr>", "</w:tcBorders>")
        tbl = re.sub(r"<w:tr>(?:(?!</w:tr>).)*?<w:tblHeader\s*/>.*?</w:tr>", cab, tbl, count=1, flags=re.S)
    return tbl


SECAO = ('<w:sectPr><w:headerReference w:type="default" r:id="rIdCabecalho"/>'
         '<w:pgSz w:w="11906" w:h="16838"/>'
         '<w:pgMar w:top="1701" w:right="1134" w:bottom="1134" w:left="1701" w:header="709" w:footer="709" w:gutter="0"/>'
         '<w:titlePg/></w:sectPr>')
CABECALHO = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
             '<w:hdr xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
             '<w:p><w:pPr><w:jc w:val="right"/></w:pPr><w:r><w:rPr><w:sz w:val="20"/></w:rPr><w:fldChar w:fldCharType="begin"/></w:r>'
             '<w:r><w:rPr><w:sz w:val="20"/></w:rPr><w:instrText xml:space="preserve"> PAGE </w:instrText></w:r>'
             '<w:r><w:rPr><w:sz w:val="20"/></w:rPr><w:fldChar w:fldCharType="separate"/></w:r>'
             '<w:r><w:rPr><w:sz w:val="20"/></w:rPr><w:t>1</w:t></w:r>'
             '<w:r><w:rPr><w:sz w:val="20"/></w:rPr><w:fldChar w:fldCharType="end"/></w:r></w:p></w:hdr>')


def ajusta_docx(caminho):
    tmp = caminho.with_suffix(".tmp.docx")
    with zipfile.ZipFile(caminho) as zin, zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as zout:
        for item in zin.infolist():
            dado = zin.read(item.filename)
            if item.filename == "word/styles.xml":
                dado = ajusta_estilos(dado.decode()).encode()
            elif item.filename == "word/document.xml":
                xml = dado.decode()
                xml = re.sub(r"<w:tbl>.*?</w:tbl>", lambda m: ajusta_tabela(m.group(0)), xml, flags=re.S)
                # títulos sem número (Resumo, Referências...) centrados, como no PDF
                def centra(m):
                    p = m.group(0)
                    texto = "".join(re.findall(r"<w:t[^>]*>([^<]*)</w:t>", p))
                    if re.match(r"\d", texto):
                        return p
                    return p.replace('<w:pStyle w:val="Heading1" />', '<w:pStyle w:val="Heading1" /><w:jc w:val="center" />', 1)
                xml = re.sub(r'<w:p><w:pPr><w:pStyle w:val="Heading1" />.*?</w:p>', centra, xml, flags=re.S)
                xml = re.sub(r"<w:sectPr.*?</w:sectPr>", SECAO, xml, flags=re.S)
                dado = xml.encode()
            elif item.filename == "word/_rels/document.xml.rels":
                dado = dado.decode().replace("</Relationships>",
                    '<Relationship Id="rIdCabecalho" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/header" Target="cabecalho.xml"/></Relationships>').encode()
            elif item.filename == "[Content_Types].xml":
                dado = dado.decode().replace("</Types>",
                    '<Override PartName="/word/cabecalho.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.header+xml"/></Types>').encode()
            zout.writestr(item, dado)
        zout.writestr("word/cabecalho.xml", CABECALHO)
    tmp.replace(caminho)


def main():
    saida = Path(sys.argv[1]).resolve()
    with tempfile.TemporaryDirectory() as d:
        tmp = Path(d)
        mono = Monografia(*compila(tmp))
        md = monta(tmp, mono)
        (tmp / "final.md").write_text(md)
        if len(sys.argv) > 2:
            shutil.copy(tmp / "final.md", sys.argv[2])
        subprocess.run(["pandoc", "final.md", "-f", "markdown-implicit_figures", "-o", str(saida),
                        "--resource-path", ":".join(str(p) for p in FIGS)], cwd=tmp, check=True)
    ajusta_docx(saida)
    print(f"escrito {saida}")


if __name__ == "__main__":
    main()
