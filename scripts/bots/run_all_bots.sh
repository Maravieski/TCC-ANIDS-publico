#!/usr/bin/env bash
# run_all_bots.sh — 3 variantes × 3 provas × 10 sessões = 90 sessões de bot
#
# Uso:
#   bash scripts/bots/run_all_bots.sh 2>&1 | tee bot_run_$(date +%Y%m%d_%H%M%S).log
#
# Monitorar em outro terminal:
#   tail -f bot_run_*.log
#
# Resume automático: blocos já concluídos são marcados em bot_run_progress.txt
# e pulados em execuções posteriores. Ctrl+C a qualquer momento é seguro.

set -uo pipefail

ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
BOT="python3 $ROOT/scripts/bots/run_bot.py"

# ── parâmetros de timing ──────────────────────────────────────────────────────
# Alvo: ~15 min por sessão (compatível com humanos, mediana 938s)
# 12 páginas × 75s de sleep médio ≈ 900s + overhead HTTP

SESSOES=10
INTERVALO=30        # segundos entre sessões do mesmo bloco
PAUSA_BLOCO=120     # segundos entre blocos (separa janelas de captura na VPS)

# Constante: sleep fixo de 75s
DELAY_CONSTANTE=75

# Poisson: média 75s (exponencial, CV=1)
SCALE_POISSON=75

# Gamma-lognormal: mix 50/50, ambos com média ~75s e CV>1
#   Gamma(shape=0.5, scale=150): mean=75s, CV=1/√0.5≈1.41
#   LogNormal(mu=3.5, sigma=1.2): mean≈68s, CV≈2.1
GL_SHAPE=0.5
GL_GSCALE=150
GL_LNMU=3.5
GL_LNSIGMA=1.2

# ── arquivos de log e progresso ───────────────────────────────────────────────
LOG="$ROOT/eda/bot_sessions.jsonl"
PROGRESS="$ROOT/eda/bot_run_progress.txt"

TOTAL_OK=0
TOTAL_ERR=0
TOTAL_SKIP=0

# ── helpers ───────────────────────────────────────────────────────────────────

ts()  { date -u '+%H:%M:%S UTC'; }
sep() { echo ""; echo "████████████████████████████████████████████████████"; }

is_done() {
    grep -qF "${1}:${2}" "$PROGRESS" 2>/dev/null
}

mark_done() {
    echo "${1}:${2}" >> "$PROGRESS"
}

run_bloco() {
    local variante=$1 usuario=$2 prova=$3
    shift 3
    local extra_args=("$@")   # params de sleep específicos da variante

    sep
    if is_done "$variante" "$prova"; then
        echo "  SKIP (já concluído): variante=$variante  prova=$prova"
        TOTAL_SKIP=$(( TOTAL_SKIP + 1 ))
        return 0
    fi

    echo "  BLOCO  variante=$variante  prova=$prova  usuario=$usuario"
    echo "  início $(ts)"
    echo "████████████████████████████████████████████████████"

    $BOT \
        --variante  "$variante" \
        --usuario   "$usuario"  \
        --prova     "$prova"    \
        --sessoes   "$SESSOES"  \
        --intervalo "$INTERVALO" \
        --log       "$LOG"      \
        "${extra_args[@]}"
    local rc=$?

    if [ $rc -eq 0 ]; then
        echo ""
        echo "  ✓ BLOCO OK   variante=$variante  prova=$prova  fim=$(ts)"
        mark_done "$variante" "$prova"
        TOTAL_OK=$(( TOTAL_OK + 1 ))
    else
        echo ""
        echo "  ✗ BLOCO ERRO variante=$variante  prova=$prova  rc=$rc  fim=$(ts)"
        TOTAL_ERR=$(( TOTAL_ERR + 1 ))
    fi

    echo "  Pausa ${PAUSA_BLOCO}s antes do próximo bloco…"
    sleep "$PAUSA_BLOCO"
}

# ── início ────────────────────────────────────────────────────────────────────

echo "======================================================"
echo "  run_all_bots.sh — início $(date -u '+%Y-%m-%d %H:%M:%S UTC')"
echo "  $SESSOES sessões × 3 provas × 3 variantes = $(( SESSOES * 9 )) sessões"
echo "  sleep alvo: constante=${DELAY_CONSTANTE}s  poisson=~${SCALE_POISSON}s  gl=~75s"
echo "  estimativa por sessão: ~$(( 12 * 75 / 60 )) min | por bloco: ~$(( SESSOES * 12 * 75 / 60 )) min"
echo "  progresso em: $PROGRESS"
echo "  log em:       $LOG"
echo "======================================================"

if [ -f "$PROGRESS" ]; then
    echo "  Blocos já concluídos (serão pulados):"
    cat "$PROGRESS" | sed 's/^/    /'
    echo ""
fi

# ── constante ─────────────────────────────────────────────────────────────────
run_bloco constante bot_constante_01 A --delay "$DELAY_CONSTANTE"
run_bloco constante bot_constante_02 B --delay "$DELAY_CONSTANTE"
run_bloco constante bot_constante_03 C --delay "$DELAY_CONSTANTE"

# ── poisson ───────────────────────────────────────────────────────────────────
run_bloco poisson bot_poisson_01 A --scale "$SCALE_POISSON"
run_bloco poisson bot_poisson_02 B --scale "$SCALE_POISSON"
run_bloco poisson bot_poisson_03 C --scale "$SCALE_POISSON"

# ── gamma-lognormal ───────────────────────────────────────────────────────────
run_bloco gamma_lognormal bot_gamma_lognormal_01 A \
    --shape "$GL_SHAPE" --gscale "$GL_GSCALE" --lnmu "$GL_LNMU" --lnsigma "$GL_LNSIGMA"
run_bloco gamma_lognormal bot_gamma_lognormal_02 B \
    --shape "$GL_SHAPE" --gscale "$GL_GSCALE" --lnmu "$GL_LNMU" --lnsigma "$GL_LNSIGMA"
run_bloco gamma_lognormal bot_gamma_lognormal_03 C \
    --shape "$GL_SHAPE" --gscale "$GL_GSCALE" --lnmu "$GL_LNMU" --lnsigma "$GL_LNSIGMA"

# ── resumo ────────────────────────────────────────────────────────────────────

sep
echo "  RESUMO FINAL  $(date -u '+%Y-%m-%d %H:%M:%S UTC')"
echo "  Blocos OK:     $TOTAL_OK"
echo "  Blocos ERRO:   $TOTAL_ERR"
echo "  Blocos PULADOS: $TOTAL_SKIP"
echo ""
echo "  Sessões no log:"
python3 - <<'PY'
import json, collections
from pathlib import Path
log = Path("eda/bot_sessions.jsonl")
if log.exists():
    rows = [json.loads(l) for l in log.read_text().splitlines() if l.strip()]
    cnt = collections.Counter((r.get("variante","?"), r.get("prova","?")) for r in rows)
    for (v,p), n in sorted(cnt.items()):
        print(f"    {v:20s}  prova {p}  →  {n} sessões")
    print(f"  Total: {len(rows)} sessões")
else:
    print("  (log não encontrado)")
PY
echo "██████████████████████████████████████████████████████"
