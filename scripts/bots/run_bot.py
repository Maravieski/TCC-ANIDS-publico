#!/usr/bin/env python3
"""run_bot.py: aquisição, roda sessões de bot com a variante de espera escolhida

Roda sessões de bot contra o Moodle com variante de sleep configurável.

Uso básico (da raiz do repo; o --log default é relativo a ela):
  python3 scripts/bots/run_bot.py --variante constante       --usuario bot_constante_01       --prova A
  python3 scripts/bots/run_bot.py --variante poisson         --usuario bot_poisson_01         --prova B --sessoes 5
  python3 scripts/bots/run_bot.py --variante gamma_lognormal --usuario bot_gamma_lognormal_01 --prova C --sessoes 5

O CMID de cada prova já está em QUIZ_CMID abaixo (A=8, B=9, C=10); --cmid só sobrescreve.

Requisitos: pip install requests  (só a stdlib `random` para os sorteios)
"""

import argparse
import logging
import random
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from bot_base import MOODLE_URL, MoodleBot

# ── CMIDs das provas ──────────────────────────────────────────────────────────
# Encontrar em: /mod/quiz/view.php?id=<CMID>  ou  /course/view.php?id=<courseid>
QUIZ_CMID: dict[str, int | None] = {
    "A": 8,    # Prova A — lógica       /mod/quiz/view.php?id=8
    "B": 9,    # Prova B — texto PT     /mod/quiz/view.php?id=9
    "C": 10,   # Prova C — texto EN     /mod/quiz/view.php?id=10
}

# ── funções de sleep por variante ─────────────────────────────────────────────

def make_sleep_fn(variante: str, args: argparse.Namespace):
    """
    Retorna uma função callable () → float (segundos).

    Propriedades estatísticas esperadas (no espaço de IAT gerado):
      constante      CV ≈ 0   (totalmente regular)
      poisson        CV ≈ 1   (memoryless, Poisson arrivals)
      gamma_lognormal CV > 1  (cauda pesada, caso difícil de detectar)
    """
    if variante == "constante":
        d = args.delay
        return lambda: d

    elif variante == "poisson":
        # Distribuição exponencial → processo de Poisson, CV = 1 exatamente
        # random.expovariate(lambd) tem média 1/lambd → lambd = 1/scale
        scale = args.scale
        return lambda: random.expovariate(1.0 / scale)

    elif variante == "gamma_lognormal":
        # Mix 50/50 de gamma(shape<1) + lognormal(sigma>0.83)
        # Gamma(shape=0.5, scale=4): CV = 1/√shape = √2 ≈ 1.41
        # LogNormal(mu=0.5, sigma=1.2): CV ≈ √(exp(σ²)-1) ≈ 2.1
        shape  = args.shape
        gscale = args.gscale
        mu     = args.lnmu
        sigma  = args.lnsigma
        # gammavariate(alpha, beta): média = alpha*beta  → alpha=shape, beta=gscale
        # lognormvariate(mu, sigma): mesma parametrização do numpy (normal subjacente)
        def _gl():
            if random.random() < 0.5:
                return random.gammavariate(shape, gscale)
            else:
                return random.lognormvariate(mu, sigma)
        return _gl

    else:
        raise ValueError(f"Variante desconhecida: {variante!r}")


# ── CLI ───────────────────────────────────────────────────────────────────────

def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description="Bot Moodle — coleta de tráfego para A-NIDS TCC",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    p.add_argument("--variante", required=True,
                   choices=["constante", "poisson", "gamma_lognormal"],
                   help="Estratégia de timing do bot")
    p.add_argument("--usuario", required=True,
                   help="Username da conta bot no Moodle (ex: bot_constante_01)")
    p.add_argument("--senha", default="prova2026",
                   help="Senha da conta bot")
    p.add_argument("--prova", required=True, choices=["A", "B", "C"],
                   help="Prova: A=lógica  B=texto PT  C=texto EN")
    p.add_argument("--cmid", type=int, default=None,
                   help="Course module ID do quiz (sobrescreve QUIZ_CMID dict)")
    p.add_argument("--sessoes", type=int, default=1,
                   help="Número de tentativas a executar")
    p.add_argument("--intervalo", type=float, default=60.0,
                   help="Segundos entre sessões consecutivas")
    p.add_argument("--log", default="data/eda/bot_sessions.jsonl",
                   help="Arquivo de log (JSONL); appenda se já existe")
    p.add_argument("--url", default=MOODLE_URL,
                   help="URL base do Moodle")
    p.add_argument("--verbose", action="store_true")
    # Params constante
    p.add_argument("--delay", type=float, default=3.0,
                   help="[constante] sleep fixo em segundos")
    # Params poisson
    p.add_argument("--scale", type=float, default=3.0,
                   help="[poisson] média do exponencial em segundos")
    # Params gamma_lognormal
    p.add_argument("--shape", type=float, default=0.5,
                   help="[gamma_lognormal] shape do gamma (< 1 → CV > 1)")
    p.add_argument("--gscale", type=float, default=4.0,
                   help="[gamma_lognormal] scale do gamma")
    p.add_argument("--lnmu", type=float, default=0.5,
                   help="[gamma_lognormal] log-mean do lognormal")
    p.add_argument("--lnsigma", type=float, default=1.2,
                   help="[gamma_lognormal] log-std do lognormal (> 0.83 → CV > 1)")
    return p


def main():
    args = build_parser().parse_args()

    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s  %(levelname)-7s  %(name)s  %(message)s",
        datefmt="%H:%M:%S",
    )
    log = logging.getLogger("run_bot")

    cmid = args.cmid if args.cmid else QUIZ_CMID.get(args.prova)
    if not cmid:
        log.error(
            "CMID da prova %r não configurado.\n"
            "  Passe --cmid <ID>  ou preencha QUIZ_CMID no topo de run_bot.py.",
            args.prova,
        )
        sys.exit(1)

    sleep_fn = make_sleep_fn(args.variante, args)

    log.info(
        "variante=%-16s  usuario=%-20s  prova=%s  cmid=%d  sessoes=%d",
        args.variante, args.usuario, args.prova, cmid, args.sessoes,
    )

    _print_sleep_stats(args.variante, sleep_fn, log)

    ok = erros = 0
    for i in range(args.sessoes):
        log.info("── Sessão %d / %d ──", i + 1, args.sessoes)
        try:
            bot = MoodleBot(args.url, args.usuario, args.senha)
            bot.run_session(
                cmid=cmid,
                sleep_fn=sleep_fn,
                log_path=args.log,
                variante=args.variante,
                prova=args.prova,
            )
            ok += 1
        except Exception as e:
            log.error("Sessão %d falhou: %s", i + 1, e, exc_info=args.verbose)
            erros += 1

        if i < args.sessoes - 1:
            log.info("Aguardando %.0fs antes da próxima sessão…", args.intervalo)
            time.sleep(args.intervalo)

    log.info("Concluído: %d OK  %d erros  log → %s", ok, erros, args.log)
    if erros:
        sys.exit(1)


def _print_sleep_stats(variante: str, sleep_fn, log):
    """Estima CV da função de sleep (simulação rápida, para conferência)."""
    samples = [sleep_fn() for _ in range(2000)]
    mu = sum(samples) / len(samples)
    std = (sum((x - mu) ** 2 for x in samples) / len(samples)) ** 0.5
    cv = std / mu if mu > 0 else float("inf")
    log.info(
        "Sleep stats (N=2000): mean=%.2fs  std=%.2fs  CV=%.3f  "
        "min=%.2fs  max=%.2fs",
        mu, std, cv, min(samples), max(samples),
    )


if __name__ == "__main__":
    main()
