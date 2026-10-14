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

## Rodar a coleta completa

Comandos de disparar / acompanhar / retomar: ver **[COMO_RODAR.md](COMO_RODAR.md)**.

## Rodar uma sessão avulsa

Da raiz do repo (o `--log` default é relativo: `data/eda/bot_sessions.jsonl`):

```bash
python3 scripts/bots/run_bot.py --variante constante       --usuario bot_constante_01       --prova A --delay 30
python3 scripts/bots/run_bot.py --variante poisson         --usuario bot_poisson_01         --prova B --scale 30
python3 scripts/bots/run_bot.py --variante gamma_lognormal --usuario bot_gamma_lognormal_01 --prova C
```

O CMID de cada prova já está no dict `QUIZ_CMID` do `run_bot.py` (A=8, B=9, C=10); `--cmid` só serve para sobrescrever.

### Parâmetros de espera por variante (defaults do `run_bot.py`)

| Flag | Default | Variante | Efeito |
|---|---|---|---|
| `--delay` | 3.0 s | constante | espera fixa por página |
| `--scale` | 3.0 s | poisson | média do exponencial (CV=1) |
| `--shape` | 0.5 | gamma_lognormal | shape do gamma (< 1 → CV > 1) |
| `--gscale` | 4.0 s | gamma_lognormal | scale do gamma |
| `--lnmu` | 0.5 | gamma_lognormal | log-média do lognormal |
| `--lnsigma` | 1.2 | gamma_lognormal | log-desvio do lognormal (> 0.83 → CV > 1) |

O `gamma_lognormal` sorteia, a cada página, gamma ou lognormal com 50% de chance. Os valores usados na coleta real (as 10 "personalidades" por variante, de 5 s a 180 s) estão no topo do `run_all_bots.sh`.

## Saída

Cada sessão vira uma linha em `data/eda/bot_sessions.jsonl`: `username`, `variante`, `prova`, `attempt_id`, `t_start`/`t_end` (UTC), `n_pages` e a lista de `delays` sorteados. Esse arquivo alimenta o recorte (`../02_recorte_bots.py`) e guarda o ground truth de cada sessão (delays programados). Pipeline completo em [../README.md](../README.md).

## Antes de disparar

- Contas `bot_constante_01..10`, `bot_poisson_01..10` e `bot_gamma_lognormal_01..10` já existem no Moodle (senha `prova2026`).
- Confirmar que os quizzes A/B/C estão **sem limite de tentativas**: os bots
  07/08/09 já gastaram 1 tentativa no smoke test (DC16).
