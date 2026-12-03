#!/usr/bin/env python3
"""verificar.py: entrega, verificação automática da monografia antes da passada geral

Confere o texto LaTeX contra as saídas dos scripts e contra as decisões de redação
já tomadas na revisão. Não altera nada: escreve um relatório para o autor ler.

Verificações:
  1. Números: cada porcentagem, decimal e inteiro de 100 para cima do texto é procurado
     nas fontes das tabelas e figuras que o parágrafo cita (comentário "% dados:" depois do
     \\fonte, \\tabgerada e pasta da figura) e,
     se não achar, em todas as saídas pequenas de experimentos/resultados/. Heurística:
     um número achado pode ter vindo de outra coluna; um não achado é para conferir.
  2. Termos proibidos pelas decisões de redação (travessão, "o autor" fora do capítulo
     de IA, repositório, commit, sessões e documentos de decisão, "sementes",
     "e colaboradores", "bots reais", "ferramenta real" no singular, F1 como métrica).
  3. Siglas: as da lista que não aparecem no texto e as do texto que não estão na lista.
  4. Termos antes de apresentados: primeira ocorrência de cada termo cunhado no estudo,
     e checagem dos três cuja seção de apresentação foi decidida (grade e F1-F5 na 1.4,
     núcleo na 4.3.1, id no começo do capítulo 5).
  5. Citações e rótulos: chave citada sem entrada no .bib, entrada do .bib não citada,
     \\ref sem \\label.
  6. Caixas de pendente (\\pendente).
  7. Posição de quadros, tabelas e figuras: compila numa cópia, grava a página de cada
     \\ref e compara com a página do quadro, tabela ou figura (antes da primeira menção,
     ou mais de uma página depois dela).

Rodar: python Arquivos/monografia/verificar.py   (relatório em Arquivos/monografia/verificacao.txt)
Requer: pdflatex e bibtex (só para a verificação 7; --sem-compilar pula).
"""

import csv
import io
import re
import shutil
import subprocess
import sys
import tempfile
from collections import defaultdict
from pathlib import Path

AQUI = Path(__file__).resolve().parent
RAIZ = AQUI.parents[1]
RESULTADOS = RAIZ / "experimentos" / "resultados"
# pastas de resultados com tabelas de captura ou de fluxo inteiras: não têm número citado
# no texto e são grandes demais para varrer
FORA = {"21_fluxos", "23_features", "61_shap"}
SO_TOPO = {"31_hibridos"}   # só os arquivos da raiz (pares, checagens); o resto são capturas
MAX_BYTES = 5_000_000
CAPS = ["00-resumo", "01-introducao", "02-fundamentacao", "03-dados", "04-desenho", "05-resultados",
        "06-discussao", "07-conclusao", "08-uso-de-ia", "A-video", "B-atalhos", "C-detalhes"]
SAIDA = AQUI / "verificacao.txt"


# ---------------------------------------------------------------- leitura do texto

def sem_comentario(linha):
    return re.sub(r"(?<!\\)%.*", "", linha)


def ler_capitulos():
    """[(arquivo, nº da linha, seção, texto da linha sem comentário)] na ordem do texto."""
    linhas, num = [], [0, 0, 0]
    apendice = 0
    for cap in CAPS:
        secao = cap
        for i, lin in enumerate((AQUI / "capitulos" / f"{cap}.tex").read_text().splitlines(), 1):
            # a origem dos dados de cada tabela fica num comentário "% dados: a.csv b.csv" depois
            # do \\fonte (a fonte impressa é "Elaboração própria"); vira \\fontedados para não sumir
            dados = re.search(r"(?<!\\)%\s*dados:\s*(.+)$", lin)
            lin = sem_comentario(lin) + (f" \\fontedados{{{dados.group(1).strip()}}}" if dados else "")
            # título curto opcional ([...]) aceito: o cap. 2 usa \chapter[título]{\raggedright título} (DC67)
            m = re.match(r"\\(chapter|section|subsection)(\*?)(?:\[([^\]]*)\])?\{(?:\\raggedright\s*)?(.+?)\}\s*$", lin.strip())
            if m and not m.group(2):
                nivel = ["chapter", "section", "subsection"].index(m.group(1))
                if nivel == 0 and cap[0] in "AB":
                    apendice += 1
                num[nivel] += 1
                num[nivel + 1:] = [0] * (2 - nivel)
                cab = chr(64 + apendice) if cap[0] in "AB" else str(num[0])
                secao = ".".join([cab] + [str(n) for n in num[1:nivel + 1]]) + " " + (m.group(3) or m.group(4))
            linhas.append((cap, i, secao, lin))
    return linhas


def normaliza(t):
    return t.replace("{,}", ",").replace("{.}", ".").replace("~", " ")


# ---------------------------------------------------------------- 1. números

TOKEN = re.compile(r"-?\d+(?:[.,]\d+)?(?:[eE]-?\d+)?")


def representacoes(arquivo):
    """Todas as formas em que um número do arquivo pode aparecer no texto."""
    rep = set()
    try:
        texto = arquivo.read_text(errors="ignore")
    except OSError:
        return rep
    if arquivo.suffix == ".csv":
        # vírgula separa campos; dentro de um campo entre aspas (tabelas do 62_leitura) é decimal
        celulas = []
        for linha in csv.reader(io.StringIO(texto)):
            celulas += linha
        toks = [tok for c in celulas for tok in (TOKEN.findall(c) if not re.fullmatch(r"-?[\d.eE+-]+", c)
                                                  else [c] if c else [])]
    else:
        toks = TOKEN.findall(texto)
    for tok in toks:
        rep.add(tok.replace(".", ","))
        try:
            v = float(tok.replace(",", "."))
        except ValueError:
            continue
        for casas in (0, 1, 2, 3):
            rep.add(f"{v:.{casas}f}".replace(".", ","))
            if abs(v) <= 1:
                rep.add(f"{v * 100:.{casas}f}".replace(".", ","))
    return rep


def arquivos_resultado():
    """Saídas pequenas dos scripts e os notebooks de exploração (com as saídas gravadas)."""
    for p in sorted(RESULTADOS.rglob("*")):
        partes = p.relative_to(RESULTADOS).parts
        if (p.is_file() and p.suffix in (".csv", ".tex", ".txt", ".json") and p.stat().st_size <= MAX_BYTES
                and partes[0] not in FORA and not (partes[0] in SO_TOPO and len(partes) > 2)):
            yield p
    yield from sorted((RAIZ / "experimentos").glob("*.ipynb"))


LIMPA = [r"\\(?:ref|label|cite|citeonline|includegraphics|tabgerada|input|include|pageref|fontedados)\*?(?:\[[^\]]*\])?\{[^}]*\}",
         r"\\texttt\{[^}]*\}", r"\b[FA][1-5]\b", r"\b(?:HB|BH)-\w+", r"\bid \d+",
         r"\b(?:Seção|Seções|Capítulo|Tabela|Figura|Quadro|Apêndice)~?\s*[\d.]+"]


def numeros(texto):
    """(token, tipo) de cada número verificável do trecho."""
    t = normaliza(texto)
    for padrao in LIMPA:
        t = re.sub(padrao, " ", t)
    out = []
    for m in re.finditer(r"(?<![\w.,])(\d{1,3}(?:\.\d{3})+|\d+)(,\d+)?(\s*\\%)?", t):
        inteiro, dec, pct = m.group(1), m.group(2) or "", m.group(3)
        if "." in inteiro and not dec:          # 147.920: milhar
            out.append((inteiro.replace(".", ""), "inteiro"))
        elif pct:
            out.append((inteiro + dec, "%"))
        elif dec:
            out.append((inteiro + dec, "decimal"))
        elif int(inteiro) >= 100 and not 1950 <= int(inteiro) <= 2030:
            out.append((inteiro, "inteiro"))
    return out


def fontes_dos_floats(linhas):
    """rótulo do float -> arquivos de resultado da sua fonte; e o texto de cada float."""
    fontes, corpo, dentro = {}, {}, None
    for cap, i, sec, lin in linhas:
        if re.search(r"\\begin\{(table|figure|quadro)\}", lin):
            dentro = {"rotulo": None, "arquivos": set(), "texto": [], "onde": (cap, i)}
        if dentro is None:
            continue
        dentro["texto"].append(lin)
        for lab in re.findall(r"\\label\{([^}]+)\}", lin):
            dentro["rotulo"] = lab
        for nome in re.findall(r"\\tabgerada\{([^}]+)\}", lin):
            dentro["arquivos"].add(RESULTADOS / "62_leitura" / f"{nome}.csv")
        for nome in re.findall(r"\\includegraphics(?:\[[^\]]*\])?\{([^}]+)\}", lin):
            d = (RESULTADOS / nome).parent
            if d.is_dir():
                dentro["arquivos"].update(p for p in d.glob("*.csv"))
        for grupo in re.findall(r"\\fontedados\{([^}]+)\}", lin):
            dentro["arquivos"].update(RESULTADOS / c for c in grupo.split())
        if re.search(r"\\end\{(table|figure|quadro)\}", lin):
            if dentro["rotulo"]:
                fontes[dentro["rotulo"]] = {p for p in dentro["arquivos"] if p.exists()}
                corpo[dentro["rotulo"]] = (dentro["onde"], "\n".join(dentro["texto"]))
            dentro = None
    return fontes, corpo


def paragrafos(linhas):
    """Parágrafos fora de floats: [(cap, linha inicial, seção, texto)]."""
    out, atual, dentro = [], [], False
    for cap, i, sec, lin in linhas:
        if re.search(r"\\begin\{(table|figure|quadro)\}", lin):
            dentro = True
        if not dentro:
            if lin.strip():
                atual.append((cap, i, sec, lin))
            elif atual:
                out.append((atual[0][0], atual[0][1], atual[0][2], " ".join(x[3] for x in atual)))
                atual = []
        if re.search(r"\\end\{(table|figure|quadro)\}", lin):
            dentro = False
    if atual:
        out.append((atual[0][0], atual[0][1], atual[0][2], " ".join(x[3] for x in atual)))
    return out


def verifica_numeros(linhas, rel):
    fontes, corpo = fontes_dos_floats(linhas)
    rep_arquivo = {}

    def rep(arqs):
        s = set()
        for a in arqs:
            if a not in rep_arquivo:
                rep_arquivo[a] = representacoes(a)
            s |= rep_arquivo[a]
        return s

    todos = rep(arquivos_resultado())
    sem_fonte, fora_da_citada, total = [], [], 0
    blocos = [(cap, i, sec, txt, re.findall(r"\\ref\{([^}]+)\}", txt)) for cap, i, sec, txt in paragrafos(linhas)]
    blocos += [(onde[0], onde[1], f"[{lab}]", txt, [lab]) for lab, (onde, txt) in corpo.items()]
    for cap, i, sec, txt, refs in blocos:
        citadas = rep(set().union(*[fontes.get(r, set()) for r in refs])) if refs else set()
        for tok, tipo in numeros(txt):
            total += 1
            if tok in citadas:
                continue
            if tok not in todos:
                sem_fonte.append((cap, i, sec, tok, tipo))
            elif citadas:
                fora_da_citada.append((cap, i, sec, tok, tipo))
    rel.append(f"## 1. Números ({total} verificados)\n")
    rel.append("Não achados em nenhuma saída de experimentos/resultados/ (conferir a origem um a um; "
               "contagens da coleta e números da literatura são esperados aqui):")
    for cap, i, sec, tok, tipo in sem_fonte:
        rel.append(f"  {cap}.tex:{i}  [{sec}]  {tok}{' %' if tipo == '%' else ''}")
    rel.append(f"\nAchados em alguma saída, mas não nas fontes das tabelas e figuras citadas no mesmo "
               f"parágrafo ({len(fora_da_citada)}; podem estar certos, vindo de outra tabela):")
    for cap, i, sec, tok, tipo in fora_da_citada:
        rel.append(f"  {cap}.tex:{i}  [{sec}]  {tok}{' %' if tipo == '%' else ''}")
    return len(sem_fonte)


# ---------------------------------------------------------------- 2. termos proibidos

PROIBIDOS = [
    (r"—|–|(?<!-)---?(?!-)", "travessão ou meia-risca", set()),
    (r"\b(?:o|do|pelo|ao|ele|o próprio) autor\b", "\"o autor\" fora do capítulo de IA", {"08-uso-de-ia"}),
    # o repositório público passou a ser citado (autor, DC66); commit e hash continuam fora, porque mudam no filtro
    (r"\bcommits?\b", "commit", set()),
    (r"\bDC\d+|roadmap|protocolo-experimental|dossi[êe]|\bficha\b|hist[óo]rico de sess",
     "registro interno de decisões", set()),
    (r"relat[óo]rio parcial|\bR[12]\b", "relatório parcial", set()),
    (r"\bsementes?\b", "\"sementes\" (usar seeds)", set()),
    (r"e colaboradores", "\"e colaboradores\" (usar et al.)", set()),
    (r"bots? reais|bot real\b(?! não)", "\"bots reais\" (usar bots da coleta)", set()),
    (r"ferramenta real\b", "\"ferramenta real\" no singular", set()),
    (r"F1[- ]score|escore F1|\bF-score|F1 macro", "F1 como métrica (usar medida F1)", set()),
    (r"\\todo|TODO|XXX|\?\?", "marca de rascunho", set()),
]


def verifica_termos(linhas, rel):
    rel.append("\n## 2. Termos proibidos pelas decisões de redação\n")
    n = 0
    for padrao, nome, permitido in PROIBIDOS:
        achados = [(cap, i, lin) for cap, i, _, lin in linhas
                   if cap not in permitido and re.search(padrao, lin, re.IGNORECASE if "autor" in nome else 0)]
        if achados:
            rel.append(f"{nome}: {len(achados)}")
            for cap, i, lin in achados:
                m = re.search(padrao, lin, re.IGNORECASE if "autor" in nome else 0)
                trecho = lin[max(0, m.start() - 50): m.end() + 50].strip()
                rel.append(f"  {cap}.tex:{i}  ...{trecho}...")
            n += len(achados)
    if not n:
        rel.append("nenhum")
    pega = sum(len(re.findall(r"\bpeg(?:a|am|ar|ou|aram|ando|aria|ariam|o|os|as)\b", lin)) for _, _, _, lin in linhas)
    rel.append(f"\n(Informativo, sem regra decidida: \"pegar\" e flexões aparecem {pega} vezes.)")
    return n


# ---------------------------------------------------------------- 3. siglas

NOMES_PROPRIOS = {"CICFlowMeter", "CIC-IDS2017", "UNSW-NB15", "NSL-KDD", "JavaScript", "GroupKFold", "LaTeX",
                  "abnTeX2", "PostgreSQL", "MariaDB", "SQLite", "WiFi", "Wi-Fi", "YouTube", "PyOD", "MacOS",
                  "GitHub", "OpenAI", "ChatGPT", "TCPDump", "CICIDS2017",
                  # decididos pelo autor como nomes, e não siglas (30/nov)
                  "AdaBoost", "XGBoost", "Ledoit-Wolf", "Benjamini-Hochberg", "RNNoise", "ON", "OFF", "Poli-USP",
                  # fora da lista de siglas por decisão do autor (passada nas siglas, 30/nov)
                  "PDF", "TCC"}


def verifica_siglas(linhas, rel):
    mono = (AQUI / "monografia.tex").read_text()
    bloco = mono[mono.index("\\begin{siglas}"): mono.index("\\end{siglas}")]
    lista = re.findall(r"\\item\[([^\]]+)\]", bloco)
    texto = "\n".join(normaliza(lin) for cap, _, _, lin in linhas)
    texto_sem_cmd = re.sub(r"\\[a-zA-Z]+\*?(?:\[[^\]]*\])?(?:\{[^}]*\})?", " ", texto)
    nao_usadas = [s for s in lista if not re.search(rf"(?<![\w-]){re.escape(s)}(?![\w])", texto_sem_cmd)]
    candidatas = defaultdict(int)
    for tok in re.findall(r"(?<![\w-])[A-Za-z][A-Za-z0-9-]*[A-Z][A-Za-z0-9-]*(?![\w])", texto_sem_cmd):
        tok = tok.rstrip("-")
        if sum(ch.isupper() for ch in tok) >= 2 and tok not in lista and tok not in NOMES_PROPRIOS \
                and not re.fullmatch(r"[FA][1-5]|HB-\w+|BH|id", tok):
            candidatas[tok] += 1
    rel.append("\n## 3. Siglas\n")
    rel.append(f"Na lista e não usadas no texto: {', '.join(nao_usadas) or 'nenhuma'}")
    rel.append("No texto e fora da lista (decidir quais são siglas): " +
               (", ".join(f"{k} ({v})" for k, v in sorted(candidatas.items())) or "nenhuma"))
    return len(nao_usadas)


# ---------------------------------------------------------------- 4. termos antes de apresentados

TERMOS = {
    "grade": r"\bgrade\b", "núcleo": r"(?<!função de )\bnúcleo\b", "id": r"\bid\b", "F1 a F5": r"\bF[1-5]\b",
    "A1/A2": r"\bA[12]\b", "oráculo": r"oráculo", "HB": r"\bHB\b", "BH": r"\bBH\b", "atalho": r"\batalhos?\b",
    "grupo das 23": r"grupo das 23", "cenário realista": r"cenário realista", "híbrido": r"híbrid",
    "silêncio/τ": r"\\tau|silêncio", "pré-registro": r"pré-regist", "linha de base": r"linhas? de base",
    "versão bruta/normalizada": r"versão (?:bruta|normalizada)", "variante GL": r"\bGL\b",
    "embaralhado": r"embaralhad", "final mais simples": r"final mais simples",
    "ferramenta de leitura": r"ferramenta de leitura", "tabela de leitura": r"tabela de leitura",
    "regra de leitura": r"regra de leitura", "demonstração": r"demonstração",
}
# seção de apresentação decidida na revisão (DC56/DC57): a primeira ocorrência fora do
# resumo tem de estar nela ou depois dela
APRESENTACAO = {"grade": "1.4", "F1 a F5": "1.4", "núcleo": "4.3.1", "id": "5 "}


def chave_secao(sec):
    num = sec.split(" ")[0]
    partes = []
    for p in num.split("."):
        partes.append(int(p) if p.isdigit() else 100 + ord(p[0]) if p and p[0].isalpha() and len(p) == 1 else -1)
    return partes


def verifica_apresentacao(linhas, rel):
    rel.append("\n## 4. Primeira ocorrência dos termos do estudo (fora do resumo)\n")
    n = 0
    corpo = [x for x in linhas if x[0] != "00-resumo"]
    for nome, padrao in TERMOS.items():
        prim = next(((cap, i, sec, lin) for cap, i, sec, lin in corpo if re.search(padrao, lin)), None)
        if prim is None:
            rel.append(f"  {nome}: não aparece")
            continue
        cap, i, sec, lin = prim
        alerta = ""
        if nome in APRESENTACAO and chave_secao(sec) < chave_secao(APRESENTACAO[nome]):
            alerta = f"  <-- antes da {APRESENTACAO[nome].strip()}, onde é apresentado"
            n += 1
        m = re.search(padrao, lin)
        trecho = lin[max(0, m.start() - 40): m.end() + 40].strip()
        rel.append(f"  {nome}: {cap}.tex:{i} [{sec}] ...{trecho}...{alerta}")
    return n


# ---------------------------------------------------------------- 5. citações e rótulos

def verifica_citacoes(linhas, rel):
    bib = (AQUI / "referencias.bib").read_text()
    entradas = set(re.findall(r"@\w+\{([^,\s]+),", bib))
    texto = "\n".join(lin for _, _, _, lin in linhas)
    citadas = set()
    for grupo in re.findall(r"\\cite\w*\*?(?:\[[^\]]*\])*\{([^}]+)\}", texto):
        citadas |= {k.strip() for k in grupo.split(",")}
    mono = sem_comentario_texto((AQUI / "monografia.tex").read_text())
    rotulos = set(re.findall(r"\\label\{([^}]+)\}", texto + mono))
    refs = set(re.findall(r"\\(?:ref|pageref)\{([^}]+)\}", texto))
    sem_bib = sorted(citadas - entradas)
    nao_citadas = sorted(entradas - citadas)
    sem_label = sorted(refs - rotulos)
    rel.append("\n## 5. Citações e rótulos\n")
    rel.append(f"Citadas sem entrada no .bib: {', '.join(sem_bib) or 'nenhuma'}")
    rel.append(f"No .bib e não citadas: {', '.join(nao_citadas) or 'nenhuma'}")
    rel.append(f"\\ref sem \\label: {', '.join(sem_label) or 'nenhum'}")
    return len(sem_bib) + len(sem_label), nao_citadas


def sem_comentario_texto(t):
    return "\n".join(sem_comentario(x) for x in t.splitlines())


# ---------------------------------------------------------------- 6. pendentes

def verifica_pendentes(linhas, rel):
    mono = sem_comentario_texto((AQUI / "monografia.tex").read_text())
    mono_corpo = mono[mono.index("\\begin{document}"):]
    achados = [(cap, i) for cap, i, _, lin in linhas if "\\pendente" in lin]
    achados += [("monografia", n) for n, lin in enumerate(mono_corpo.splitlines()) if "\\pendente" in lin]
    rel.append("\n## 6. Caixas de pendente\n")
    rel.append(f"{len(achados)}: " + (", ".join(f"{c}.tex:{i}" if c != "monografia" else "monografia.tex (agradecimentos)"
                                                for c, i in achados) or "nenhuma"))
    return len(achados)


# ---------------------------------------------------------------- 7. posição dos floats

GANCHO = r"""
\makeatletter
\newcommand{\verifuso}[2]{}
\AtBeginDocument{\let\verifrefantigo\ref
  \renewcommand*{\ref}[1]{\verifrefantigo{#1}\write\@auxout{\string\verifuso{#1}{\thepage}}}}
\makeatother
\begin{document}"""


def verifica_floats(rel):
    rel.append("\n## 7. Posição de quadros, tabelas e figuras\n")
    with tempfile.TemporaryDirectory() as d:
        src = Path(d) / "src"
        shutil.copytree(AQUI, src, ignore=shutil.ignore_patterns("*.pdf", "__pycache__", "*.txt", "*.py"))
        tex = (src / "monografia.tex").read_text()
        tex = tex.replace("../../experimentos", str(RAIZ / "experimentos"))
        tex = tex.replace("{figuras/}", "{" + str(AQUI / "figuras") + "/}")
        tex = tex.replace("\\begin{document}", GANCHO, 1)
        (src / "monografia.tex").write_text(tex)
        for cmd in (["pdflatex", "-interaction=nonstopmode", "monografia.tex"], ["bibtex", "monografia"],
                    ["pdflatex", "-interaction=nonstopmode", "monografia.tex"],
                    ["pdflatex", "-interaction=nonstopmode", "monografia.tex"]):
            subprocess.run(cmd, cwd=src, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        aux = "\n".join(a.read_text(errors="ignore") for a in [src / "monografia.aux", *(src / "capitulos").glob("*.aux")]
                        if a.exists())
        log = (src / "monografia.log").read_text(errors="ignore")
    pagina = {lab: int(p) for lab, p in re.findall(r"\\newlabel\{([^}]+)\}\{\{[^}]*\}\{(\d+)\}", aux)}
    usos = defaultdict(list)
    for lab, p in re.findall(r"\\verifuso\{([^}]+)\}\{(\d+)\}", aux):
        usos[lab].append(int(p))
    avisos = re.findall(r"(LaTeX Warning: (?:Reference|Citation)[^\n]*)", log)
    n = 0
    for lab in sorted(pagina, key=lambda k: (pagina[k], k)):
        if not lab.startswith(("tab:", "fig:", "qua:")):
            continue
        if not usos[lab]:
            rel.append(f"  {lab}: página {pagina[lab]}, nunca citado no texto")
            n += 1
            continue
        prim = min(usos[lab])
        if pagina[lab] < prim:
            rel.append(f"  {lab}: na página {pagina[lab]}, antes da primeira menção (página {prim})")
            n += 1
        elif pagina[lab] > prim + 1:
            rel.append(f"  {lab}: na página {pagina[lab]}, {pagina[lab] - prim} páginas depois da primeira menção "
                       f"(página {prim})")
            n += 1
    if not n:
        rel.append("  todos na página da primeira menção ou na seguinte")
    rel.append(f"Avisos de referência ou citação indefinida no LaTeX: {len(avisos)}")
    rel.extend(f"  {a}" for a in avisos)
    return n + len(avisos)


# ---------------------------------------------------------------- main

def main():
    linhas = ler_capitulos()
    rel = ["Verificação automática da monografia (gerado por Arquivos/monografia/verificar.py; não editar à mão)\n"]
    res = {"números sem fonte": verifica_numeros(linhas, rel),
           "termos proibidos": verifica_termos(linhas, rel),
           "siglas não usadas": verifica_siglas(linhas, rel),
           "termos antes da apresentação": verifica_apresentacao(linhas, rel)}
    erros_cit, _ = verifica_citacoes(linhas, rel)
    res["citações e rótulos"] = erros_cit
    res["pendentes"] = verifica_pendentes(linhas, rel)
    if "--sem-compilar" not in sys.argv:
        res["floats fora do lugar"] = verifica_floats(rel)
    rel.insert(1, "Resumo: " + "; ".join(f"{k} {v}" for k, v in res.items()) + "\n")
    SAIDA.write_text("\n".join(rel) + "\n")
    print(rel[1])
    print(f"relatório em {SAIDA.relative_to(RAIZ)}")


if __name__ == "__main__":
    main()
