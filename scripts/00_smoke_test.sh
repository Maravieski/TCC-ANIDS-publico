#!/usr/bin/env bash
# 00_smoke_test.sh: aquisição, monitor diário da captura (VPS)
#
# Teste diário de qualidade de captura (direcionalidade).
#
# Por que existe: o bug do filtro BPF (10–12/jun, DC8) fez os pcaps capturarem
# SÓ o sentido servidor->cliente. O servidor ficou no ar o tempo todo, então o
# UptimeRobot ficou verde durante toda a falha — uptime não cobre direcionalidade.
# Este teste conta pacotes por sentido no pcap mais recente e alerta se um lado
# zerar (sinal exato do bug).
#
# Uso:
#   ./00_smoke_test.sh              # avalia o pcap mais recente em ~/capturas/humano
#   ./00_smoke_test.sh caminho.pcap # avalia um pcap específico
#
# Saída: relatório + exit code (0=OK, 1=CRÍTICO unidirecional, 2=vazio/sem tráfego,
# 3=assimetria suspeita). Pensado para cron diário com alerta por e-mail no exit!=0.

set -euo pipefail

SRV="${SRV:-10.0.0.59}"          # IP privado da VNIC (servidor na interface ens3)
PORT="${PORT:-80}"
PCAP_DIR="${PCAP_DIR:-$HOME/capturas/humano}"
MIN_RATIO="${MIN_RATIO:-0.10}"   # req/resp abaixo disto = assimetria suspeita

# 1. Selecionar o pcap-alvo
if [[ $# -ge 1 ]]; then
  PCAP="$1"
else
  PCAP=$(ls -t "$PCAP_DIR"/coleta_*.pcap 2>/dev/null | head -1 || true)
fi
if [[ -z "${PCAP:-}" || ! -f "$PCAP" ]]; then
  echo "[SMOKE][ERRO] nenhum pcap encontrado em $PCAP_DIR" >&2
  exit 2
fi

# 2. Contar por sentido (-n evita DNS reverso, que torna a leitura lentíssima).
#    `|| true`: o pcap do dia ainda está sendo escrito pelo captura.service, então
#    o tcpdump pode bater num pacote truncado no fim e sair com código != 0. Sob
#    `set -e`+`pipefail` isso mataria o script em silêncio; o `wc -l` conta os
#    pacotes válidos lidos até ali, o que basta para o smoke test.
req=$(tcpdump -nr "$PCAP" "dst host $SRV and dst port $PORT" 2>/dev/null | wc -l) || true
resp=$(tcpdump -nr "$PCAP" "src host $SRV and src port $PORT" 2>/dev/null | wc -l) || true

ts=$(date -u +"%Y-%m-%dT%H:%M:%SZ")
base=$(basename "$PCAP")
echo "[SMOKE] $ts pcap=$base req(cli->srv)=$req resp(srv->cli)=$resp"

# 3. Decidir status
if [[ "$req" -eq 0 && "$resp" -eq 0 ]]; then
  echo "[SMOKE][WARN] pcap sem tráfego HTTP — sessões nulas ou captura parada?"
  exit 2
fi
if [[ "$req" -eq 0 ]]; then
  echo "[SMOKE][CRÍTICO] captura UNIDIRECIONAL (só servidor->cliente) — bug do BPF!"
  echo "[SMOKE]          verifique os parênteses no ExecStart do captura.service."
  exit 1
fi
if [[ "$resp" -eq 0 ]]; then
  echo "[SMOKE][CRÍTICO] captura UNIDIRECIONAL (só cliente->servidor) — anômalo."
  exit 1
fi

# ratio = req/resp (respostas naturalmente >= requisições por causa do payload)
ratio=$(awk -v a="$req" -v b="$resp" 'BEGIN{printf "%.3f", a/b}')
cmp=$(awk -v r="$ratio" -v m="$MIN_RATIO" 'BEGIN{print (r<m)?"low":"ok"}')
if [[ "$cmp" == "low" ]]; then
  echo "[SMOKE][WARN] assimetria suspeita: req/resp=$ratio < $MIN_RATIO"
  exit 3
fi

echo "[SMOKE][OK] bidirecional saudável (req/resp=$ratio)"
exit 0
