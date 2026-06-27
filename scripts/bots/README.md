# Bots de coleta — comparação humano/bot

Gera sessões de bot contra o Moodle da VPS para comparar com o baseline humano
no Isolation Forest. Três variantes de timing, cada login com uma "personalidade"
(parâmetros únicos). Fundamentação e decisão de design: ver **DC17** em
[../../docs/historico-sessoes.md](../../docs/historico-sessoes.md).

| Script | Papel |
|---|---|
| `bot_base.py` | Classe `MoodleBot` (login, navegação de quiz, log JSONL) |
| `run_bot.py` | Entry point CLI de **uma** sessão/variante |
| `run_test_bots.sh` | Smoke test: 1 sessão × 9 combinações (validar antes da coleta) |
| `run_all_bots.sh` | Coleta completa: 3 variantes × 10 personalidades × 3 provas = **90 sessões** |

## Rodar a coleta completa (deixar em background ~18-22h)

O processo é **local** (o bot bate na VPS via HTTP) — a máquina precisa ficar
ligada e sem suspender durante toda a execução.

```bash
cd /home/maravieski/Documents/Poli/TCC && \
nohup bash scripts/bots/run_all_bots.sh \
  > "bot_run_$(date +%Y%m%d_%H%M%S).log" 2>&1 &
echo "PID: $!"
```

Guarde o PID (para `kill <PID>` se precisar abortar).

### Acompanhar

```bash
# log ao vivo
cd /home/maravieski/Documents/Poli/TCC && tail -f bot_run_*.log

# progresso: quantos (bot × prova) já fecharam, de 90
wc -l < eda/bot_run_progress.txt
```

### Retomar após queda de internet

Rode **o mesmo comando** de novo. O resume por `usuario:prova` em
`eda/bot_run_progress.txt` pula tudo que já completou e retoma de onde parou.
`Ctrl+C` a qualquer momento também é seguro.

## Antes de disparar

- Confirmar que os quizzes A/B/C estão **sem limite de tentativas** — os bots
  07/08/09 já gastaram 1 tentativa no smoke test (DC16).
- CMIDs das provas estão em `run_bot.py` (A=8, B=9, C=10).
