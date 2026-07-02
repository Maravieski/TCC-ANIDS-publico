# scripts/ — Automação de coleta

Oito scripts: `recorte.py` (recorte das sessões), `qa_recorte.py` (QA dos recortes), `run_cicflow.sh` (CICFlowMeter → CSV), `build_feature_matrix.py` (matriz de features por sessão p/ EDA), `build_feature_matrix_bots.py` (idem para sessões de bot), `smoke_test.sh` (qualidade de captura) e os scripts de bot em `bots/` (`bot_base.py` + `run_bot.py`).

## Recorte automatizado das sessões

`recorte.py` automatiza o **passo 3 do Relatório 2** (recorte das sessões de prova em pcaps por sessão), de forma a **escalar quando novas sessões aparecerem**: regenera o manifesto e re-roda o corte (idempotente).

Roda **na VPS** (UTC), onde estão os pcaps brutos (`~/capturas/humano/`), o `editcap` e o MariaDB. Só usa a stdlib do Python 3 — não instala dependências Python.

## Pré-requisitos na VPS
- `python3`, `editcap` (pacote `wireshark-common`/`tshark`), `tcpdump`, `capinfos`, cliente `mysql`.
  - Se `editcap`/`capinfos` não estiverem instalados, é preciso `apt install wireshark-common` — **mudança de infra, pedir aprovação antes** (ver memória do projeto).
- Credenciais do banco. O `manifest` as obtém (nesta ordem): flags `--db-name/--db-user/--db-pass` → env `MDL_DBNAME/MDL_DBUSER/MDL_DBPASS` → leitura do `config.php`.
  - Ler o `config.php` direto exige `sudo` (é do www-data). Para evitar sudo, passe as credenciais por flag/env, ou rode `sudo python3 recorte.py manifest ...` (executa tudo como root e lê o config.php sozinho).

## Pipeline em 2 etapas

```bash
# 1) Gerar o manifesto a partir da logstore (read-only no banco). Aplica o Item 1 do gate (só 'finished').
python3 recorte.py manifest --config /var/www/html/moodle/config.php -o sessoes.csv

# 2) Revisar sessoes.csv e ajustar recorte_overrides.json (casos do gate). Depois:
python3 recorte.py cut --manifest sessoes.csv --overrides recorte_overrides.json          # DRY-RUN (default)
python3 recorte.py cut --manifest sessoes.csv --overrides recorte_overrides.json --run     # executa
```

Saída: `~/capturas/sessoes/<login>_<prova>.pcap` + `manifest_recorte.csv` (trilha de auditoria).
Transferir para o notebook com `scp` (ver [docs/referencia-tecnica.md](../docs/referencia-tecnica.md)) e seguir para o CICFlowMeter.

## Manifesto (`sessoes.csv`)
Uma linha por tentativa `finished`: `login, prova, timestart, timefinish, win_start, win_end, ips`.
`win_start/win_end` = janela real de eventos na logstore (inclui login pré-tentativa); `ips` separados por `;`.

## Como o gate é aplicado
- **Item 1 (conteúdo mínimo):** automático na SQL (`state='finished'`).
- **Item 2 (duração/ground-truth):** manual → lista `drop` no overrides (já preenchida: 101-B, 101-C, 116-B).
- **Item 3 (colisão IP+tempo):** `participante008_A` precisa **gap-cut** → `win_start` no overrides (preencher o horário real).
- **Item 4 (multi-IP intra-tentativa):** **automático** — se o manifesto trouxer >1 IP para a sessão, o script aplica `host A or host B` e marca a tag `multi_ip_handover`. Cobre 004-A, 014-B, 022-A, 022-B sem configuração.
- **Split do 011-A (2 dias):** `split` no overrides com as duas janelas (preencher inspecionando o gap no pcap).

> Os campos `TODO-...` em `recorte_overrides.json` (split do 011-A, gap-cut do 008) precisam ser preenchidos com horários reais (UTC) antes do `--run`. Enquanto estiverem como `TODO`, o script registra `bad_window` no audit e pula essas sessões — o resto é cortado normalmente.

## Flags úteis (`cut`)
- `--margin N` — margem ± em segundos em torno da janela (default 120).
- `--pcap-dir` / `--out-dir` — defaults `~/capturas/humano` e `~/capturas/sessoes`.
- `--force` — re-corta mesmo se o pcap de saída já existir (default: pula = idempotente).
- `--audit FILE` — CSV de auditoria (default `manifest_recorte.csv`).

---

## `qa_recorte.py` — QA dos recortes (offline)

Auditoria em lote dos pcaps de `data/Datasets/sessoes/` contra o `manifest_recorte.csv`: para cada sessão `ok`, extrai IPs distintos (+ contagem de pacotes) e a janela temporal real (`tcpdump -ttn`) e cruza com o esperado. Roda **offline** (só precisa de `tcpdump` + os pcaps), útil quando a VPS está inacessível.

```bash
python3 scripts/qa_recorte.py     # lê data/Datasets/sessoes/ (caminho fixo no topo do script)
```

Flags: `IP_EXTRA` (vazamento de outra sessão), `IP_FALTANDO`, `FORA_JANELA`, `VAZIO`, `SEM_SERVIDOR`. Entende `split_gap` (cada bloco num IP/sub-janela) e `multi_ip_handover` (vários IPs esperados). Foi como se achou a contaminação do `participante011_A_b2` (DC12).

---

## `run_cicflow.sh` — CICFlowMeter → CSV por sessão

Roda o `cicflowmeter` (python 0.5.0, no virtualenv `default`) sobre cada sessão `ok` do `manifest_recorte.csv` → 1 CSV de 82 features por sessão em `data/cicflow_output/`. Dirigido pelo manifesto, então exclui backups (`.contaminated`/`.multidevice`) e `_dropped/` sozinho; idempotente (pula CSV que já existe, `FORCE=1` reprocessa).

```bash
scripts/run_cicflow.sh            # processa as 60 sessões válidas
FORCE=1 scripts/run_cicflow.sh    # reprocessa tudo
```

Nas sessões unidirecionais (janela do bug) o 1º pacote do flow é do servidor → `fwd_*` populado, `bwd_*` zerado (esperado; o sinal de timing vem dos timestamps a nível de sessão, não das colunas `*_iat` por flow — ver DC8 e [docs/features-cicflowmeter.md](../docs/features-cicflowmeter.md)).

---

## `build_feature_matrix.py` — matriz de features por sessão (EDA)

Monta `data/eda/feature_matrix_sessao.csv` (1 linha por sessão `ok`). Núcleo = timing servidor→cliente extraído dos **timestamps dos pacotes** (`src=10.0.0.59`), não das colunas `*_iat` por flow (que zeram no dado uni). Features: `rate_pps`, `iat_mean/std/cv`, `max_gap`, `frac_gt1s/3s/5s`, `burstiness`=(σ−μ)/(σ+μ), `hurst_iat` (R/S, exploratório) + metadados (participante, prova, direção) + `n_flows`/`bytes_s2c` do CSV. Requer `numpy` (venv `default`).

```bash
python3 scripts/build_feature_matrix.py
```

---

## `bots/` — Scripts de bot para comparação humano/bot

Dois arquivos: `bot_base.py` (classe `MoodleBot`) e `run_bot.py` (entry point CLI).
Rodam da **máquina local** e conectam ao Moodle em `http://198.18.0.2/moodle`.
A captura acontece automaticamente pelo `captura.service` da VPS.

### Pré-requisitos

```bash
# venv `default` já tem requests e numpy; se não:
pip install requests numpy
```

### 1. Criar contas bot no Moodle admin

Criar usuários separados dos participante001–200 no painel admin do Moodle:
`bot_constante_01` ... `bot_constante_10`, `bot_poisson_01` ... etc., senha `prova2026`.

### 2. Obter o CMID das provas

O CMID é o `id` na URL `/mod/quiz/view.php?id=<CMID>`.
Preencher o dict `QUIZ_CMID` no topo de `run_bot.py`, ou passar `--cmid` em cada chamada.

### 3. Rodar as sessões

```bash
# Variante constante (CV≈0) — 10 sessões na prova A
python3 scripts/bots/run_bot.py \
  --variante constante --usuario bot_constante_01 --prova A --cmid <ID> --sessoes 10

# Variante Poisson (CV≈1)
python3 scripts/bots/run_bot.py \
  --variante poisson --usuario bot_poisson_01 --prova A --cmid <ID> --sessoes 10 --scale 3.0

# Variante gamma-lognormal (CV>1) — caso difícil
python3 scripts/bots/run_bot.py \
  --variante gamma_lognormal --usuario bot_gl_01 --prova A --cmid <ID> --sessoes 10
```

Cada sessão é registrada em `bot_sessions.jsonl` com `t_start`/`t_end` (UTC) para o recorte.

### 4. Recorte das sessões de bot

Usar os campos `t_start` e `t_end` do `bot_sessions.jsonl` nos mesmos comandos `editcap`/`tcpdump`
da pipeline humana (ver [docs/referencia-tecnica.md](../docs/referencia-tecnica.md)).
Convenção de nome: `bot_<variante>_<NN>_<PROVA>.pcap`
(ex: `bot_constante_01_A.pcap`) em `data/Datasets/sessoes/` e `data/cicflow_output/`.

### 5. Feature matrix de bot

```bash
python3 scripts/build_feature_matrix_bots.py   # lê data/Datasets/sessoes/bot_*.pcap
# Saída: data/eda/feature_matrix_bots.csv (mesmas features + coluna `label`)
```

O notebook `data/eda/eda_baseline.ipynb` (seções 9 e 10) carrega este CSV automaticamente
para a comparação humano/bot e o scoring do Isolation Forest.

### Parâmetros de sleep por variante

| Flag | Padrão | Variante | Efeito |
|---|---|---|---|
| `--delay` | 3.0 s | constante | Sleep fixo |
| `--scale` | 3.0 s | poisson | Média do exponencial (CV=1) |
| `--shape` | 0.5 | gamma_lognormal | Shape gamma (< 1 → CV > 1) |
| `--gscale` | 4.0 s | gamma_lognormal | Scale gamma |
| `--lnmu` | 0.5 | gamma_lognormal | Log-mean do lognormal |
| `--lnsigma` | 1.2 | gamma_lognormal | Log-std (> 0.83 → CV > 1) |

---

## `build_feature_matrix_bots.py` — matriz de features das sessões de bot

Análogo ao `build_feature_matrix.py`, mas sem manifesto: lê todos os
`data/Datasets/sessoes/bot_*.pcap` e infere a variante do nome do arquivo.

```bash
python3 scripts/build_feature_matrix_bots.py
# Saída: data/eda/feature_matrix_bots.csv
```

Convenção de nome obrigatória: `bot_(constante|poisson|gamma_lognormal)_<NN>_<PROVA>.pcap`

---

## `smoke_test.sh` — qualidade diária da captura

Conta pacotes por sentido no pcap mais recente e alerta se um lado zerar — exatamente a falha que o bug do BPF (DC8) causou e que o UptimeRobot **não** detecta (servidor ficou no ar o tempo todo). Só usa `tcpdump` (já presente na VPS).

```bash
./smoke_test.sh                 # avalia o pcap mais recente em ~/capturas/humano
./smoke_test.sh caminho.pcap    # avalia um pcap específico
```

- **Exit codes:** `0`=OK bidirecional · `1`=CRÍTICO unidirecional (o bug) · `2`=vazio/sem tráfego · `3`=assimetria suspeita (`req/resp < MIN_RATIO`).
- **Env:** `SRV` (default `10.0.0.59`), `PORT` (`80`), `PCAP_DIR` (`~/capturas/humano`), `MIN_RATIO` (`0.10`).
- **Validado** contra os pcaps conhecidos: `coleta_20260611` (janela do bug) → exit 1; `coleta_20260612_211032` (pós-fix) → exit 0.
- **Cuidado (já tratado):** o pcap do dia ainda está sendo escrito pelo `captura.service`; o `tcpdump` pode bater num pacote truncado no fim e sair com código != 0. As linhas de contagem usam `|| true` para não morrer sob `set -e` — sem isso o script falhava em silêncio (log 0 bytes, exit 1 sem saída).
- **Instalado na VPS (DC11, 2026-06-25):** `~/scripts/smoke_test.sh` + cron diário escrevendo em `~/smoke.log` (alerta por log, não e-mail — ver decisão no `historico-sessoes.md`):
  ```cron
  10 23 * * *  /home/ubuntu/scripts/smoke_test.sh >> /home/ubuntu/smoke.log 2>&1
  ```
