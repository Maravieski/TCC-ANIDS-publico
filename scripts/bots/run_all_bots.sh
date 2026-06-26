#!/usr/bin/env bash
# run_all_bots.sh — 3 variantes × 3 provas × 10 sessões = 90 sessões de bot
#
# Uso:
#   bash scripts/bots/run_all_bots.sh 2>&1 | tee bot_run_$(date +%Y%m%d_%H%M%S).log
#
# Monitorar em tempo real em outro terminal:
#   tail -f bot_run_*.log
#
# Contas usadas (1 por variante+prova, múltiplas tentativas no mesmo usuário):
#   constante_01 → prova A  |  constante_02 → prova B  |  constante_03 → prova C
#   poisson_01   → prova A  |  poisson_02   → prova B  |  poisson_03   → prova C
#   gl_01        → prova A  |  gl_02        → prova B  |  gl_03        → prova C
#
# A pausa de 60s entre cada bloco garante janelas de captura bem separadas no
# pcap da VPS — necessário porque todos os bots vêm do mesmo IP local.

set -uo pipefail

ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
BOT="python3 $ROOT/scripts/bots/run_bot.py"
SESSOES=10        # tentativas por variante+prova
INTERVALO=5       # segundos entre tentativas consecutivas
PAUSA_BLOCO=60    # segundos entre blocos variante+prova (separa janelas de captura)
LOG="$ROOT/eda/bot_sessions.jsonl"
TOTAL_OK=0
TOTAL_ERR=0

# ── helpers ───────────────────────────────────────────────────────────────────

ts()  { date -u '+%H:%M:%S UTC'; }
sep() { echo ""; echo "████████████████████████████████████████████████████"; }

run_bloco() {
    local variante=$1 usuario=$2 prova=$3
    sep
    echo "  BLOCO  variante=$variante  prova=$prova  usuario=$usuario"
    echo "  início $(ts)"
    echo "████████████████████████████████████████████████████"

    $BOT \
        --variante  "$variante" \
        --usuario   "$usuario"  \
        --prova     "$prova"    \
        --sessoes   "$SESSOES"  \
        --intervalo "$INTERVALO" \
        --log       "$LOG"
    local rc=$?

    if [ $rc -eq 0 ]; then
        echo ""
        echo "  ✓ BLOCO OK   variante=$variante  prova=$prova  fim=$(ts)"
        TOTAL_OK=$(( TOTAL_OK + 1 ))
    else
        echo ""
        echo "  ✗ BLOCO ERRO variante=$variante  prova=$prova  rc=$rc  fim=$(ts)"
        TOTAL_ERR=$(( TOTAL_ERR + 1 ))
    fi

    echo "  Pausa ${PAUSA_BLOCO}s antes do próximo bloco…"
    sleep "$PAUSA_BLOCO"
}

# ── execução ──────────────────────────────────────────────────────────────────

echo "======================================================"
echo "  run_all_bots.sh — início $(date -u '+%Y-%m-%d %H:%M:%S UTC')"
echo "  $SESSOES sessões × 3 provas × 3 variantes = $(( SESSOES * 9 )) sessões"
echo "  log JSONL → $LOG"
echo "======================================================"

# Constante
run_bloco constante      bot_constante_01 A
run_bloco constante      bot_constante_02 B
run_bloco constante      bot_constante_03 C

# Poisson
run_bloco poisson        bot_poisson_01   A
run_bloco poisson        bot_poisson_02   B
run_bloco poisson        bot_poisson_03   C

# Gamma-lognormal
run_bloco gamma_lognormal bot_gl_01       A
run_bloco gamma_lognormal bot_gl_02       B
run_bloco gamma_lognormal bot_gl_03       C

# ── resumo ────────────────────────────────────────────────────────────────────

sep
echo "  RESUMO FINAL  fim=$(date -u '+%Y-%m-%d %H:%M:%S UTC')"
echo "  Blocos OK:    $TOTAL_OK / $(( TOTAL_OK + TOTAL_ERR ))"
echo "  Blocos ERRO:  $TOTAL_ERR"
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
