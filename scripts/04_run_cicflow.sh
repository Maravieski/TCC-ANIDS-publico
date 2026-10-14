#!/usr/bin/env bash
# 04_run_cicflow.sh: aquisição, CICFlowMeter sobre as sessões válidas
#
# Roda o CICFlowMeter (python, 0.5.0) sobre as sessões válidas.
#
# Dirigido pelo manifesto: processa só as linhas status='ok' de
# data/Datasets/sessoes/manifest_recorte.csv (exclui backups .contaminated/.multidevice
# e a pasta _dropped/ automaticamente). Saída: 1 CSV por sessão em data/cicflow_output/.
#
# Os pcaps são HTTP servidor↔cliente; nas sessões unidirecionais (janela do bug)
# o 1º pacote do flow é do servidor → fwd_* populado, bwd_* zerado (esperado).
#
# Uso: scripts/04_run_cicflow.sh            # processa as que faltam
#      FORCE=1 scripts/04_run_cicflow.sh    # reprocessa mesmo se o CSV já existir
set -euo pipefail
cd "$(dirname "$0")/.."

SESS=data/Datasets/sessoes
OUT=data/cicflow_output
MAN=$SESS/manifest_recorte.csv
mkdir -p "$OUT"

# venv com o cicflowmeter
[[ -f "$HOME/.virtualenvs/default/bin/activate" ]] && source "$HOME/.virtualenvs/default/bin/activate"
command -v cicflowmeter >/dev/null || { echo "[ERRO] cicflowmeter não encontrado no PATH"; exit 1; }

ok=0; skip=0; fail=0; total_flows=0
# Parsing via Python (csv): o campo source_pcap pode ter vírgula entre aspas
# (mergecap 015_C/057_C), o que quebra um split por IFS=, no bash.
# Emite "status<TAB>out" por linha ok.
while IFS=$'\t' read -r status out; do
  [[ "$status" == "ok" ]] || continue
  pcap="$SESS/$out"
  csv="$OUT/${out%.pcap}.csv"
  if [[ ! -f "$pcap" ]]; then echo "  AUSENTE  $out"; fail=$((fail+1)); continue; fi
  if [[ -f "$csv" && "${FORCE:-0}" != "1" ]]; then skip=$((skip+1)); continue; fi
  if cicflowmeter -f "$pcap" -c "$csv" >/dev/null 2>&1 && [[ -s "$csv" ]]; then
    n=$(($(wc -l < "$csv") - 1))
    printf "  ok       %-34s %4d flows\n" "$out" "$n"
    ok=$((ok+1)); total_flows=$((total_flows+n))
  else
    echo "  FALHOU   $out"; fail=$((fail+1))
  fi
done < <(python3 -c "
import csv,sys
for r in csv.DictReader(open('$MAN')):
    print(r['status'] + '\t' + r['out'])
")

echo "----"
echo "processadas=$ok  puladas(já existiam)=$skip  falhas=$fail  flows_totais=$total_flows"
