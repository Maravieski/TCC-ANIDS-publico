#!/usr/bin/env bash
# run_test_bots.sh: aquisição, teste rápido dos bots (9 sessões)
#
# Smoke test completo: 1 sessão por variante × prova (9 no total).
# USA OS MESMOS PARÂMETROS DE TIMING do run_all_bots.sh — valida antes de rodar de noite.
#
# Uso:
#   bash scripts/bots/run_test_bots.sh 2>&1 | tee data/eda/bot_test_$(date +%Y%m%d_%H%M%S).log

set -uo pipefail

ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
BOT="python3 $ROOT/scripts/bots/run_bot.py"

# Mesmos parâmetros do run_all_bots.sh
SESSOES=1
INTERVALO=5
PAUSA_BLOCO=15
DELAY_CONSTANTE=75
SCALE_POISSON=75
GL_SHAPE=0.5; GL_GSCALE=150; GL_LNMU=3.5; GL_LNSIGMA=1.2

LOG="$ROOT/data/eda/bot_sessions.jsonl"
TOTAL_OK=0; TOTAL_ERR=0

ts()  { date -u '+%H:%M:%S UTC'; }
sep() { echo ""; echo "████████████████████████████████████████████████████"; }

run_bloco() {
    local variante=$1 usuario=$2 prova=$3
    shift 3
    local extra_args=("$@")
    sep
    echo "  TEST  variante=$variante  prova=$prova  usuario=$usuario"
    echo "  início $(ts)"
    echo "████████████████████████████████████████████████████"
    $BOT --variante "$variante" --usuario "$usuario" --prova "$prova" \
         --sessoes "$SESSOES" --intervalo "$INTERVALO" --log "$LOG" \
         "${extra_args[@]}"
    local rc=$?
    if [ $rc -eq 0 ]; then
        echo "  ✓ OK   variante=$variante  prova=$prova  dur_esperada=~$(( 12 * 75 / 60 ))min  fim=$(ts)"
        TOTAL_OK=$(( TOTAL_OK + 1 ))
    else
        echo "  ✗ ERRO variante=$variante  prova=$prova  rc=$rc  fim=$(ts)"
        TOTAL_ERR=$(( TOTAL_ERR + 1 ))
    fi
    echo "  Pausa ${PAUSA_BLOCO}s…"
    sleep "$PAUSA_BLOCO"
}

echo "======================================================"
echo "  run_test_bots.sh — início $(date -u '+%Y-%m-%d %H:%M:%S UTC')"
echo "  1 sessão × 9 combinações — timing IDÊNTICO ao run_all_bots.sh"
echo "  estimativa: ~$(( 9 * 12 * 75 / 60 + 9 * PAUSA_BLOCO / 60 )) min"
echo "======================================================"

run_bloco constante       bot_constante_07 A --delay "$DELAY_CONSTANTE"
run_bloco constante       bot_constante_08 B --delay "$DELAY_CONSTANTE"
run_bloco constante       bot_constante_09 C --delay "$DELAY_CONSTANTE"

run_bloco poisson         bot_poisson_07   A --scale "$SCALE_POISSON"
run_bloco poisson         bot_poisson_08   B --scale "$SCALE_POISSON"
run_bloco poisson         bot_poisson_09   C --scale "$SCALE_POISSON"

run_bloco gamma_lognormal bot_gamma_lognormal_07 A \
    --shape "$GL_SHAPE" --gscale "$GL_GSCALE" --lnmu "$GL_LNMU" --lnsigma "$GL_LNSIGMA"
run_bloco gamma_lognormal bot_gamma_lognormal_08 B \
    --shape "$GL_SHAPE" --gscale "$GL_GSCALE" --lnmu "$GL_LNMU" --lnsigma "$GL_LNSIGMA"
run_bloco gamma_lognormal bot_gamma_lognormal_09 C \
    --shape "$GL_SHAPE" --gscale "$GL_GSCALE" --lnmu "$GL_LNMU" --lnsigma "$GL_LNSIGMA"

sep
echo "  RESULTADO  $(date -u '+%Y-%m-%d %H:%M:%S UTC')"
echo "  OK: $TOTAL_OK / $(( TOTAL_OK + TOTAL_ERR ))"
[ $TOTAL_ERR -eq 0 ] \
    && echo "  ✓ Tudo OK — pode rodar run_all_bots.sh" \
    || echo "  ✗ $TOTAL_ERR erro(s) — corrija antes de rodar run_all_bots.sh"
echo "██████████████████████████████████████████████████████"
