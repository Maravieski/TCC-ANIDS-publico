# scripts/: pipeline de dados do A-NIDS

Tudo o que leva o tráfego capturado na VPS até as matrizes de features que o notebook `data/eda/eda_baseline.ipynb` usa. Este README é o mapa: o que cada arquivo faz, onde roda e em que ordem. Os bots têm documentação própria em [bots/README.md](bots/README.md).

## Visão geral

```
                 VPS (UTC)                                       Notebook
┌────────────────────────────────────────┐      ┌───────────────────────────────────────────┐
│ captura.service → coleta_*.pcap diário │      │ bots/ ──HTTP──► Moodle (gera sessões bot) │
│ smoke_test.sh (cron, qualidade diária) │      │                                           │
│                                        │      │ 3. qa_recorte.py         (confere cortes) │
│ 2a. recorte.py manifest → sessoes.csv  │ scp  │ 4. run_cicflow.sh        (82 feat./flow)  │
│ 2b. recorte.py cut      → humanos.pcap │─────►│ 5. build_feature_matrix.py       (humano) │
│ 2c. recorte_bots.py     → bot_*.pcap   │      │    build_feature_matrix_bots.py  (bot)    │
│     (recorte_common.py, overrides.json)│      │ 6. page_gap_baseline.py / _violin_plot.py │
│                                        │      │ 7. ablacao_volume_timing.py   (ablação IF)│
└────────────────────────────────────────┘      └───────────────────────────────────────────┘
```

| Passo | Arquivo | Onde roda | Entrada | Saída |
|---|---|---|---|---|
| 1 | `smoke_test.sh` | VPS (cron) | pcap mais recente | `~/smoke.log` + exit code |
| 2a | `recorte.py manifest` | VPS | logstore do Moodle | `sessoes.csv` |
| 2b | `recorte.py cut` | VPS | `sessoes.csv` + `recorte_overrides.json` + pcaps diários | `~/capturas/sessoes/<login>_<prova>.pcap` + `manifest_recorte.csv` |
| 2c | `recorte_bots.py` | VPS | `bot_sessions.jsonl` + pcaps diários | `~/capturas/sessoes/bot_*.pcap` |
| 3 | `qa_recorte.py` | notebook | pcaps em `data/Datasets/sessoes/` + manifesto | relatório de flags no terminal |
| 4 | `run_cicflow.sh` | notebook | pcaps `ok` do manifesto | `data/cicflow_output/*.csv` |
| 5 | `build_feature_matrix.py` / `_bots.py` | notebook | pcaps + CSVs do CICFlowMeter | `data/eda/feature_matrix_sessao.csv` / `feature_matrix_bots.csv` |
| 6 | `page_gap_baseline.py` / `page_gap_violin_plot.py` | notebook | pcaps humanos + `bot_sessions.jsonl` | `data/eda/page_gap_summary.txt` + plots |
| 7 | `ablacao_volume_timing.py` | notebook | as duas matrizes + CSVs do CICFlowMeter | `data/eda/ablacao_summary.txt` |

Entre o passo 2 e o 3, os pcaps recortados vêm da VPS para `data/Datasets/sessoes/` por `scp` (comando em [docs/referencia-tecnica.md](../docs/referencia-tecnica.md)). O estado atual: 60 sessões humanas e 90 de bot já recortadas, processadas e com matriz pronta; os passos só precisam rodar de novo se entrar sessão nova ou mudar uma feature.

Módulos importados (não rodam sozinhos): `recorte_common.py` (passo 2) e `feature_common.py` (passos 5 e 6).

---

## 1. `smoke_test.sh`: qualidade diária da captura

Conta pacotes por sentido no pcap mais recente e alerta se um lado zerar. Existe por causa do bug do filtro BPF (DC8): por dois dias só as respostas do servidor foram capturadas, e o UptimeRobot não viu nada porque o servidor seguiu no ar. Só usa `tcpdump`.

```bash
./smoke_test.sh                 # avalia o pcap mais recente em ~/capturas/humano
./smoke_test.sh caminho.pcap    # avalia um pcap específico
```

- **Exit codes:** `0` OK bidirecional · `1` CRÍTICO unidirecional (o bug) · `2` vazio/sem tráfego · `3` assimetria suspeita (`req/resp < MIN_RATIO`).
- **Env:** `SRV` (default `10.0.0.59`), `PORT` (`80`), `PCAP_DIR` (`~/capturas/humano`), `MIN_RATIO` (`0.10`).
- **Validado** contra os pcaps conhecidos: `coleta_20260611` (janela do bug) → exit 1; `coleta_20260612_211032` (pós-fix) → exit 0.
- **Cuidado já tratado:** o pcap do dia ainda está sendo escrito; o `tcpdump` pode bater num pacote truncado no fim e sair com código != 0. As contagens usam `|| true` para não morrer sob `set -e`.
- **Instalado na VPS (DC11):** `~/scripts/smoke_test.sh` + cron diário em `~/smoke.log` (alerta por log, não por e-mail):
  ```cron
  10 23 * * *  /home/ubuntu/scripts/smoke_test.sh >> /home/ubuntu/smoke.log 2>&1
  ```

---

## 2. Recorte: do pcap diário ao pcap por sessão

A captura grava um pcap por dia com o tráfego de todo mundo. Recortar é extrair um pcap por tentativa de prova, pela janela de tempo e pelo IP de quem fez. Tudo roda **na VPS** (UTC), onde estão os pcaps brutos, o `editcap` e o MariaDB, e usa só a stdlib do Python 3.

**Pré-requisitos na VPS:** `python3`, `editcap`/`mergecap`/`capinfos` (pacote `wireshark-common`), `tcpdump`, cliente `mysql`. Instalar pacote na VPS é mudança de infra: pedir aprovação antes.

### 2a/2b. `recorte.py`: sessões humanas

Dois subcomandos:

```bash
# a) Manifesto a partir da logstore (read-only no banco). Aplica o Item 1 do gate (só 'finished').
python3 recorte.py manifest --config /var/www/html/moodle/config.php -o sessoes.csv

# b) Revisar sessoes.csv e o recorte_overrides.json. Depois:
python3 recorte.py cut --manifest sessoes.csv --overrides recorte_overrides.json          # DRY-RUN (default)
python3 recorte.py cut --manifest sessoes.csv --overrides recorte_overrides.json --run     # executa
```

**`manifest`** emite uma linha por tentativa `finished`: `login, prova, timestart, timefinish, win_start, win_end, ips`. A janela vem dos eventos da logstore (inclui o login antes da tentativa; `--pre-roll 300`/`--post-roll 60` s por padrão); `ips` separados por `;`. O `participante001` (teste) é excluído por padrão. Credenciais do banco, nesta ordem: flags `--db-name/--db-user/--db-pass` → env `MDL_DBNAME/MDL_DBUSER/MDL_DBPASS` → leitura do `config.php` (que exige `sudo`, pois é do www-data).

**`cut`** processa cada linha do manifesto:
1. Pula as tentativas listadas em `drop` no overrides.
2. Aplica a margem de ±120 s à janela (exceto bordas explícitas do overrides, que são decisões precisas e não ganham margem).
3. Acha os pcaps diários que cobrem a janela; se a sessão cruza a rotação, junta com `mergecap`.
4. `editcap -A/-B` corta o tempo; `tcpdump -r ... host <IP>` filtra pelo participante. Com mais de um IP, usa `host A or host B` e marca a tag `multi_ip_handover` (Item 4 do gate, automático).
5. Tentativas repetidas da mesma prova recebem a data no nome (ex.: `participante004_A_0610-2254.pcap`).
6. Grava `manifest_recorte.csv`: o manifesto mais `status` (`ok`, `dropped`, `exists`, `no_source`, `bad_window`, `error`), `source_pcap`, `out` e `tag`. **É esse arquivo que dirige os passos 3 a 6.**

É idempotente: pula o pcap que já existe (`--force` re-corta). Outras flags: `--margin N`, `--pcap-dir` (default `~/capturas/humano`), `--out-dir` (default `~/capturas/sessoes`), `--audit FILE`.

### `recorte_overrides.json`: decisões do gate que não saem da SQL

| Chave | Caso | Decisão |
|---|---|---|
| `drop` | 101-B, 101-C, 116-B | duração implausível (Item 2 do gate) |
| `participante011_A` | prova aberta ~13 h, dois blocos | `split` em b1/b2; o fim do b2 foi corrigido no DC12 (14:16:00) porque o IP da tarde foi reusado em B e C |
| `participante008_A` | vizinho 007 no mesmo IP 19 s antes | `win_start` explícito em 23:52:00 (gap-cut, sem margem) |
| `participante004` | dois dispositivos no dia 1, tentativas emaranhadas no dia 2 | **só nota**: o schema não expressa o caso; re-corte na VPS exige os passos manuais descritos no `_note` |

Detalhe de cada item: [docs/gate-qualidade.md](../docs/gate-qualidade.md).

### 2c. `recorte_bots.py`: sessões de bot

Mesmo recorte para os pcaps de bot, mas sem banco: as janelas vêm do `bot_sessions.jsonl` (`t_start`/`t_end` gravados pelo próprio bot) e o filtro é o IP fixo dos bots (`198.18.0.20`). A margem é de **5 s**, não 120, porque as sessões de bot rodaram coladas (~30 s de intervalo) do mesmo IP.

```bash
python3 recorte_bots.py                  # dry-run
python3 recorte_bots.py --run            # executa
python3 recorte_bots.py --force --run    # re-corta mesmo se já existir
```

Defaults: `--jsonl ~/bot_sessions.jsonl` (copiar de `data/eda/` para a VPS antes), `--pcap-dir ~/capturas/humano`, `--out-dir ~/capturas/sessoes`. Saída: `bot_<variante>_<NN>_<PROVA>.pcap`.

### `recorte_common.py` (módulo)

Funções compartilhadas pelos dois recortes: indexar os pcaps diários pelo nome `coleta_AAAAMMDD_HHMMSS.pcap`, achar quais cobrem uma janela (`pcaps_for_window`) e executar ou só imprimir (dry-run) os comandos externos.

---

## 3. `qa_recorte.py`: conferência dos recortes

Roda **offline** sobre `data/Datasets/sessoes/` (só precisa de `tcpdump` e dos pcaps). Para cada linha `ok` do manifesto, extrai os IPs presentes e a janela real do pcap e cruza com o esperado.

```bash
python3 scripts/qa_recorte.py
```

Flags: `IP_EXTRA` (tráfego de outra sessão vazou), `IP_FALTANDO`, `FORA_JANELA`, `VAZIO`, `SEM_SERVIDOR`. Entende `split_gap` (cada bloco num IP e sub-janela) e `multi_ip_handover`. Foi como se achou a contaminação do `participante011_A_b2` (DC12).

---

## 4. `run_cicflow.sh`: CICFlowMeter → CSV por sessão

Roda o `cicflowmeter` (Python 0.5.0, virtualenv `default`) em cada sessão `ok` do `manifest_recorte.csv` e grava um CSV de 82 features por flow TCP em `data/cicflow_output/`. Por ser dirigido pelo manifesto, ignora sozinho os backups (`.contaminated`, `.multidevice`) e a pasta `_dropped/`.

```bash
scripts/run_cicflow.sh            # processa as que faltam
FORCE=1 scripts/run_cicflow.sh    # reprocessa tudo
```

O script só percorre o manifesto humano. Os 90 CSVs de bot (`bot_*.csv`, DC24) saíram do mesmo `cicflowmeter` no mesmo venv, rodado à mão: `cicflowmeter -f data/Datasets/sessoes/<stem>.pcap -c data/cicflow_output/<stem>.csv`.

Nas sessões unidirecionais (janela do bug) o 1º pacote do flow é do servidor: `fwd_*` populado, `bwd_*` zerado. É esperado; por isso o timing vem dos timestamps do pcap, não das colunas `*_iat` por flow (DC8).

---

## 5. Matrizes de features

### `feature_common.py` (módulo)

O núcleo da extração, compartilhado por humano e bot para que os dois grupos sejam medidos exatamente do mesmo jeito.

- `read_pcap`: uma passada no pcap (`tcpdump -ttnr`); devolve os timestamps servidor→cliente (`src=10.0.0.59`) e a contagem de pacotes cliente→servidor.
- `hurst_rs`: expoente de Hurst por rescaled range multi-escala (NaN se a série tiver menos de 32 pontos).
- `compute_features`: a partir da série de IATs servidor→cliente calcula `duration_s`, `rate_pps`, `iat_mean/std/cv`, `max_gap`, `frac_gt1s/3s/5s`, `burstiness` = (σ−μ)/(σ+μ), `hurst_iat`, `pkts_s2c_per_page` e a direção (`UNI`/`BI`).
- `csv_struct`: lê `n_flows` e `bytes_s2c` do CSV do CICFlowMeter. **Tem o bug pendente:** assume `fwd` = servidor→cliente, o que só vale nas sessões unidirecionais. Ver item 1 de [docs/proximos-passos.md](../docs/proximos-passos.md).

O IF usa só `iat_cv`, `hurst_iat`, `frac_gt3s` e `max_gap`; as demais colunas servem à EDA e à ablação de volume.

### `build_feature_matrix.py`

Uma linha por sessão humana `ok` do manifesto → `data/eda/feature_matrix_sessao.csv` (hoje 60 linhas). Acrescenta `sessao`, `participante` e `prova` às features de `compute_features`. Requer `numpy`.

### `build_feature_matrix_bots.py`

Lê todos os `data/Datasets/sessoes/bot_*.pcap` (sem manifesto) e infere a variante pelo nome, que precisa seguir `bot_(constante|poisson|gamma_lognormal)_<NN>_<PROVA>.pcap`. Saída: `data/eda/feature_matrix_bots.csv` (hoje 90 linhas), com as mesmas colunas mais `label`.

```bash
python3 scripts/build_feature_matrix.py
python3 scripts/build_feature_matrix_bots.py
```

---

## 6. Análise no nível de página (DC22)

### `page_gap_baseline.py`

Testa se o tempo **entre páginas** separa humano de bot. Gap entre páginas = IAT maior que 1 s: para humanos, extraído do pcap; para bots, dos delays programados no `bot_sessions.jsonl`, com o mesmo filtro. Calcula o CV dos gaps por sessão e quantos humanos caem abaixo do bot mais "humano" de cada variante. Saída: `data/eda/page_gap_summary.txt` (constante 0%, Poisson 48%, gamma-lognormal 85% de sobreposição) e o boxplot `data/eda/plots/page_gap_cv.png`.

Ressalva registrada na revisão de 01/jul: humano usa gaps observados no pcap, bot usa delays programados, então a comparação não é exatamente maçã com maçã ([docs/arquivo/analise-fable5.md](../docs/arquivo/analise-fable5.md), item 3b).

### `page_gap_violin_plot.py`

Mesma conta (importa as funções do anterior), só troca o boxplot por violinos na estética das figuras do R2. Saída: `data/eda/plots/page_gap_cv_violin.png`. Requer `matplotlib` e `seaborn`.

---

## 7. `ablacao_volume_timing.py`: ablação volume vs. timing do IF

Item 3 de [docs/proximos-passos.md](../docs/proximos-passos.md). Treina o Isolation Forest (mesmos parâmetros da seção 10 do notebook) em quatro conjuntos de features e compara a separação humano/bot:

| Conjunto | Features |
|---|---|
| `timing` | `iat_cv`, `hurst_iat`, `frac_gt3s`, `max_gap` (o IF da tese) |
| `timing+volume` | timing + `n_pkts_c2s`, `pkts_s2c_per_page`, `bytes_s2c_per_page` |
| `timing+vol_s2c` | timing + `pkts_s2c_per_page`, `bytes_s2c_per_page` (sem `n_pkts_c2s`, que é zero nas 48 humanas da janela do bug de captura e separa por artefato) |
| `volume` | só as 3 de volume |

A avaliação é fora da amostra: `GroupKFold` por participante nos humanos (nenhuma sessão é pontuada por um modelo que viu o mesmo participante), bots pontuados pela média dos modelos de fold, repetido em várias seeds. Reporta ROC AUC (geral e por variante) e a detecção no limiar do 5º percentil do score humano (FPR ~5%).

```bash
python3 scripts/ablacao_volume_timing.py                       # 5 folds, 10 seeds (~30 s)
python3 scripts/ablacao_volume_timing.py --seeds 20 --folds 10
```

**Depende do fix do `bytes_s2c` (item 1) e das matrizes regeneradas.** Antes de treinar, o script recalcula os bytes servidor→cliente de cada sessão a partir dos CSVs do CICFlowMeter (direção decidida pelo `src_ip` de cada flow) e aborta se a matriz divergir; `--skip-check` desliga a conferência. Também aborta se faltarem colunas de volume, o que acontece com a `feature_matrix_sessao.csv` versionada hoje (gerada antes de `n_pkts_c2s`, `pkts_s2c_per_page` e `bytes_s2c_per_page` existirem). Requer `numpy`, `pandas` e `scikit-learn`.

---

## `bots/`: geração das sessões de bot

Bots em Python puro (`requests`, sem navegador) que fazem a prova no Moodle da VPS com três padrões de espera entre páginas: `constante` (CV≈0), `poisson` (CV≈1) e `gamma_lognormal` (CV>1, o mímico difícil). Rodam do notebook; a captura acontece sozinha pelo `captura.service`. Cada sessão é registrada em `data/eda/bot_sessions.jsonl`, que alimenta os passos 2c e 6.

| Arquivo | Papel |
|---|---|
| `bot_base.py` | classe `MoodleBot`: login, navegação, envio das páginas, log JSONL |
| `run_bot.py` | CLI de uma sessão (variante e parâmetros de espera) |
| `run_test_bots.sh` | teste rápido: 9 sessões (3 variantes × 3 provas) |
| `run_all_bots.sh` | coleta completa: 3 variantes × 10 personalidades × 3 provas = 90 sessões |

Detalhes, parâmetros e como disparar/parar: [bots/README.md](bots/README.md) e [bots/COMO_RODAR.md](bots/COMO_RODAR.md).
