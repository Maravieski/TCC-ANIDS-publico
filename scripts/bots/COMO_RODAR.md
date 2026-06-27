# Como rodar a coleta de bots

São ~18-22h de execução. Deixe destacado do terminal com `nohup` (sobrevive a
fechar o terminal/SSH). O processo é **local** (o bot bate na VPS via HTTP), então
a máquina precisa ficar ligada e sem suspender o tempo todo.

## Disparar

```bash
cd /home/maravieski/Documents/Poli/TCC && \
nohup bash scripts/bots/run_all_bots.sh \
  > "bot_run_$(date +%Y%m%d_%H%M%S).log" 2>&1 &
echo "PID: $!"
```

O `PID` serve para abortar depois: `kill <PID>`.

## Acompanhar

```bash
# log ao vivo (qualquer terminal novo)
cd /home/maravieski/Documents/Poli/TCC && tail -f bot_run_*.log

# progresso: quantos (bot × prova) já fecharam, de 90
wc -l < /home/maravieski/Documents/Poli/TCC/eda/bot_run_progress.txt
```

## Se a internet cair

As sessões em curso falham, mas é só rodar **o mesmo comando** de novo quando a
conexão voltar: o resume por `usuario:prova` pula o que já completou e retoma de
onde parou.
