#!/usr/bin/env bash
# run_all_bots.sh: aquisição, coleta completa dos bots (90 sessões)
#
# 3 variantes × 10 "personalidades" × 3 provas = 90 sessões de bot.
#
# Cada conta bot tem parâmetros de timing únicos ("personalidade") e faz as 3 provas
# (A, B, C) com a MESMA personalidade — máxima gama de comportamento:
#   constante:       delay cresce de 5s → 180s
#   poisson:         scale (média) cresce de 5s → 180s
#   gamma_lognormal: mean E sigma crescem juntos (bot 01 = rápido/baixa variância;
#                    bot 10 = lento/alta variância, CV_mix≈5.3, sobreposição com humano)
#
# Cada personalidade × prova é uma realização independente: para poisson/GL as 3 provas
# dão 3 amostras estocásticas distintas do mesmo perfil → mais cobertura da distribuição.
#
# Fundamentação: Suchacka & Iwanski (2020) "different traffic profiles";
#                Vitorino et al. (2024) robustez por variação de parâmetros;
#                Sharafaldin et al. (2018) diversidade de ataque em datasets.
#
# Para gamma_lognormal:
#   shape=0.5 fixo → CV_gamma = 1/√0.5 ≈ 1.41
#   gscale = 2 × mean_alvo  (pois E[Gamma] = shape × gscale = 0.5 × gscale)
#   lnmu   = ln(mean_alvo) − sigma²/2  (para E[LogNormal] = mean_alvo também)
#
# Uso:
#   bash scripts/bots/run_all_bots.sh 2>&1 | tee data/eda/bot_run_$(date +%Y%m%d_%H%M%S).log
#   (para rodar destacado do terminal, ver COMO_RODAR.md)
#
# Resume automático: cada (bot × prova) concluído é registrado em bot_run_progress.txt
# como "usuario:prova" e pulado em execuções posteriores. Ctrl+C é seguro.

set -uo pipefail

ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
BOT="python3 $ROOT/scripts/bots/run_bot.py"

# ── parâmetros fixos ──────────────────────────────────────────────────────────
SESSOES=1        # 1 tentativa por (bot × prova); a variação vem da personalidade
INTERVALO=5      # segundos entre sessões (irrelevante com SESSOES=1)
PAUSA_BLOCO=30   # segundos entre (bot × prova) consecutivos (separa janelas no pcap)
PROVAS=(A B C)   # cada personalidade roda as 3 provas
GL_SHAPE=0.5     # shape do Gamma fixo em todos os GL bots

LOG="$ROOT/data/eda/bot_sessions.jsonl"
PROGRESS="$ROOT/data/eda/bot_run_progress.txt"

TOTAL_OK=0
TOTAL_ERR=0
TOTAL_SKIP=0

# ── personalidades: constante ─────────────────────────────────────────────────
# delay fixo por página; cobre bots muito rápidos a muito lentos
C_USERS=(
    bot_constante_01 bot_constante_02 bot_constante_03 bot_constante_04 bot_constante_05
    bot_constante_06 bot_constante_07 bot_constante_08 bot_constante_09 bot_constante_10
)
C_DELAYS=(5 10 20 30 45 60 75 90 120 180)

# ── personalidades: poisson ───────────────────────────────────────────────────
# scale = média do exponencial; mesma faixa de mean que constante
P_USERS=(
    bot_poisson_01 bot_poisson_02 bot_poisson_03 bot_poisson_04 bot_poisson_05
    bot_poisson_06 bot_poisson_07 bot_poisson_08 bot_poisson_09 bot_poisson_10
)
P_SCALES=(5 10 20 30 45 60 75 90 120 180)

# ── personalidades: gamma_lognormal ──────────────────────────────────────────
# mean e sigma crescem juntos: bot 01 quase-Poisson (CV_mix≈1.15),
# bot 10 entra no território humano (CV_mix≈5.3) para stress-testar o hurst
GL_USERS=(
    bot_gamma_lognormal_01 bot_gamma_lognormal_02 bot_gamma_lognormal_03
    bot_gamma_lognormal_04 bot_gamma_lognormal_05 bot_gamma_lognormal_06
    bot_gamma_lognormal_07 bot_gamma_lognormal_08 bot_gamma_lognormal_09
    bot_gamma_lognormal_10
)
# mean_alvo:  5   10   20   30   45   60   75   90  120  180
GL_GSCALES=( 10   20   40   60   90  120  150  180  240  360)
# lnmu = ln(mean_alvo) - sigma²/2
GL_LNMUS=(1.36 1.90 2.50 2.80 3.09 3.25 3.34 3.22 3.17 3.19)
GL_LNSIGMAS=(0.7  0.9  1.0  1.1  1.2  1.3  1.4  1.6  1.8  2.0)

# ── helpers ───────────────────────────────────────────────────────────────────
ts()  { date -u '+%H:%M:%S UTC'; }
sep() { echo ""; echo "████████████████████████████████████████████████████"; }

is_done()  { grep -qxF "$1" "$PROGRESS" 2>/dev/null; }
mark_done(){ echo "$1" >> "$PROGRESS"; }

# roda uma personalidade nas 3 provas; recebe variante, usuario e os params de sleep
run_personalidade() {
    local variante=$1 usuario=$2
    shift 2
    local extra_args=("$@")

    local prova key
    for prova in "${PROVAS[@]}"; do
        key="${usuario}:${prova}"
        sep
        if is_done "$key"; then
            echo "  SKIP (já concluído): $key"
            TOTAL_SKIP=$(( TOTAL_SKIP + 1 ))
            continue
        fi

        echo "  BLOCO  variante=$variante  usuario=$usuario  prova=$prova"
        echo "  início $(ts)  params: ${extra_args[*]}"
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
            echo "  ✓ OK   $key  fim=$(ts)"
            mark_done "$key"
            TOTAL_OK=$(( TOTAL_OK + 1 ))
        else
            echo "  ✗ ERRO $key  rc=$rc  fim=$(ts)"
            TOTAL_ERR=$(( TOTAL_ERR + 1 ))
        fi

        echo "  Pausa ${PAUSA_BLOCO}s…"
        sleep "$PAUSA_BLOCO"
    done
}

# ── início ────────────────────────────────────────────────────────────────────
echo "======================================================"
echo "  run_all_bots.sh — início $(date -u '+%Y-%m-%d %H:%M:%S UTC')"
echo "  3 variantes × 10 personalidades × 3 provas = 90 sessões"
echo "  constante: delay 5→180s"
echo "  poisson:   scale 5→180s"
echo "  gl:        (mean,sigma) = (5s,0.7)→(180s,2.0)  CV_mix 1.15→5.3"
echo "  progresso em: $PROGRESS"
echo "  log em:       $LOG"
echo "======================================================"

if [ -f "$PROGRESS" ]; then
    echo "  Já concluídos (serão pulados):"
    sed 's/^/    /' "$PROGRESS"
    echo ""
fi

# ── constante ─────────────────────────────────────────────────────────────────
for i in "${!C_DELAYS[@]}"; do
    run_personalidade constante "${C_USERS[$i]}" --delay "${C_DELAYS[$i]}"
done

# ── poisson ───────────────────────────────────────────────────────────────────
for i in "${!P_SCALES[@]}"; do
    run_personalidade poisson "${P_USERS[$i]}" --scale "${P_SCALES[$i]}"
done

# ── gamma_lognormal ───────────────────────────────────────────────────────────
for i in "${!GL_GSCALES[@]}"; do
    run_personalidade gamma_lognormal "${GL_USERS[$i]}" \
        --shape    "$GL_SHAPE"         \
        --gscale   "${GL_GSCALES[$i]}" \
        --lnmu     "${GL_LNMUS[$i]}"   \
        --lnsigma  "${GL_LNSIGMAS[$i]}"
done

# ── resumo ────────────────────────────────────────────────────────────────────
sep
echo "  RESUMO FINAL  $(date -u '+%Y-%m-%d %H:%M:%S UTC')"
echo "  Blocos OK:      $TOTAL_OK"
echo "  Blocos ERRO:    $TOTAL_ERR"
echo "  Blocos PULADOS: $TOTAL_SKIP"
echo ""
echo "  Sessões no log:"
LOG="$LOG" python3 - <<'PY'
import json, collections, os
from pathlib import Path
log = Path(os.environ["LOG"])
if log.exists():
    rows = [json.loads(l) for l in log.read_text().splitlines() if l.strip()]
    cnt = collections.Counter((r.get("variante","?"), r.get("usuario", r.get("prova","?"))) for r in rows)
    by_var = collections.Counter(r.get("variante","?") for r in rows)
    for v, n in sorted(by_var.items()):
        print(f"    {v:20s}  {n} sessoes")
    print(f"  Total: {len(rows)} sessoes")
else:
    print("  (log nao encontrado)")
PY
echo "██████████████████████████████████████████████████████"
