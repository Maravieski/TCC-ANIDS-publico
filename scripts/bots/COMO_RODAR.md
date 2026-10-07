# Como rodar a coleta de bots

São ~18-22h de execução. Deixe destacado do terminal com `nohup` (sobrevive a
fechar o terminal/SSH). O processo é **local** (o bot bate na VPS via HTTP), então
a máquina precisa ficar ligada e sem suspender o tempo todo.

Todos os comandos usam caminho absoluto: rode de qualquer diretório, sem `cd`.

## Disparar

```bash
nohup bash /home/maravieski/Documents/Poli/TCC/scripts/bots/run_all_bots.sh \
  > "/home/maravieski/Documents/Poli/TCC/data/eda/bot_run_$(date +%Y%m%d_%H%M%S).log" 2>&1 &
echo "PID: $!"
```

O `PID` é do orquestrador. Para parar de verdade, ver **Como parar** abaixo
(matar só esse PID não mata o filho `run_bot.py` que já estiver rodando).

## Acompanhar

```bash
# log ao vivo (qualquer terminal novo)
tail -f /home/maravieski/Documents/Poli/TCC/data/eda/bot_run_*.log

# progresso: quantos (bot × prova) já fecharam, de 90
wc -l < /home/maravieski/Documents/Poli/TCC/data/eda/bot_run_progress.txt
```

## Como parar

O orquestrador (`run_all_bots.sh`) e o filho (`run_bot.py`) são processos
separados: matar só o pai deixa o filho rodando (adotado pelo `init`). Mate os
dois de uma vez:

```bash
pkill -f "run_all_bots.sh"; pkill -f "run_bot.py"
```

Confirme que zerou:

```bash
pgrep -af "run_all_bots|run_bot.py" | grep -v pgrep || echo "tudo parado"
```

## Se a internet cair

As sessões em curso falham, mas é só rodar **o mesmo comando** de disparar de
novo quando a conexão voltar: o resume por `usuario:prova` pula o que já completou
e retoma de onde parou.
