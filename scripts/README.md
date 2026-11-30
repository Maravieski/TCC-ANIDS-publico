# scripts/: pipeline de dados do A-NIDS

Tudo o que leva o tráfego capturado na VPS até os pcaps por sessão e os CSVs do CICFlowMeter. É a parte congelada do projeto: dados e coleta não mudam mais. O feature engineering e as análises herdadas foram removidos no DC33 (estado anterior na tag `pre-estudo-comparativo`) e serão refeitos na camada de experimentos. Este README é o mapa: o que cada arquivo faz, onde roda e em que ordem. Os bots têm documentação própria em [bots/README.md](bots/README.md).

## Visão geral

```
VPS (UTC)                                        Notebook
  captura.service  -> coleta_*.pcap diário         bots/ --HTTP--> Moodle (gera as sessões de bot)
  00_smoke_test.sh    (cron, qualidade diária)
  01_recorte.py       manifest -> sessoes.csv      03_qa_recorte.py   (confere os cortes)
  01_recorte.py       cut -> <login>_<prova>.pcap  04_run_cicflow.sh  (82 features por flow)
  02_recorte_bots.py  -> bot_*.pcap
      (recorte_common.py, recorte_overrides.json)
                      --- scp --->
```

**Numeração:** o primeiro dígito é a fase do [roadmap](../docs/roadmap.md) (`0` = aquisição, anterior ao estudo; a implementação final escolhida pelo estudo será `6x`, por ser produto da F6, criada só depois da grade e importando o código de [experimentos/](../experimentos/README.md), sem reimplementar). O segundo dígito é a ordem dentro da fase. Módulos importados (`recorte_common.py`) ficam sem número, porque Python não importa nome que começa com dígito. Cada script abre com uma linha de subtítulo dizendo a fase e o que faz.

**Na VPS os nomes são os antigos** (`~/scripts/smoke_test.sh` no cron, `recorte.py`, `recorte_bots.py`): a renumeração foi feita só no repo (DC35), depois do fim da coleta.

| Etapa | Arquivo | Onde roda | Entrada | Saída |
|---|---|---|---|---|
| 1 | `00_smoke_test.sh` | VPS (cron) | pcap mais recente | `~/smoke.log` + exit code |
| 2a | `01_recorte.py manifest` | VPS | logstore do Moodle | `sessoes.csv` |
| 2b | `01_recorte.py cut` | VPS | `sessoes.csv` + `recorte_overrides.json` + pcaps diários | `~/capturas/sessoes/<login>_<prova>.pcap` + `manifest_recorte.csv` |
| 2c | `02_recorte_bots.py` | VPS | `bot_sessions.jsonl` + pcaps diários | `~/capturas/sessoes/bot_*.pcap` |
| 3 | `03_qa_recorte.py` | notebook | pcaps em `data/Datasets/sessoes/` + manifesto | relatório de flags no terminal |
| 4 | `04_run_cicflow.sh` | notebook | pcaps `ok` do manifesto | `data/cicflow_output/*.csv` |
| 5 | `05_palavras_provas.py` | notebook | `Provas/*.gift` | `experimentos/resultados/05_palavras_provas/palavras.csv` |

Entre o passo 2 e o 3, os pcaps recortados vêm da VPS para `data/Datasets/sessoes/` por `scp` (comando em [docs/referencia-tecnica.md](../docs/referencia-tecnica.md)). O estado atual: 60 sessões humanas e 90 de bot já recortadas e processadas pelo CICFlowMeter. A coleta está encerrada; estes passos só rodam de novo para restaurar dado perdido.

Módulo importado (não roda sozinho): `recorte_common.py` (passo 2).

---

## `00_smoke_test.sh`: qualidade diária da captura

Conta pacotes por sentido no pcap mais recente e alerta se um lado zerar. Existe por causa do bug do filtro BPF (DC8): por dois dias só as respostas do servidor foram capturadas, e o UptimeRobot não viu nada porque o servidor seguiu no ar. Só usa `tcpdump`.

```bash
./00_smoke_test.sh                 # avalia o pcap mais recente em ~/capturas/humano
./00_smoke_test.sh caminho.pcap    # avalia um pcap específico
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

## Recorte: do pcap diário ao pcap por sessão

A captura grava um pcap por dia com o tráfego de todo mundo. Recortar é extrair um pcap por tentativa de prova, pela janela de tempo e pelo IP de quem fez. Tudo roda **na VPS** (UTC), onde estão os pcaps brutos, o `editcap` e o MariaDB, e usa só a stdlib do Python 3.

**Pré-requisitos na VPS:** `python3`, `editcap`/`mergecap`/`capinfos` (pacote `wireshark-common`), `tcpdump`, cliente `mysql`. Instalar pacote na VPS é mudança de infra: pedir aprovação antes.

### `01_recorte.py`: sessões humanas

Dois subcomandos:

```bash
# a) Manifesto a partir da logstore (read-only no banco). Aplica o Item 1 do gate (só 'finished').
python3 01_recorte.py manifest --config /var/www/html/moodle/config.php -o sessoes.csv

# b) Revisar sessoes.csv e o recorte_overrides.json. Depois:
python3 01_recorte.py cut --manifest sessoes.csv --overrides recorte_overrides.json          # DRY-RUN (default)
python3 01_recorte.py cut --manifest sessoes.csv --overrides recorte_overrides.json --run     # executa
```

**`manifest`** emite uma linha por tentativa `finished`: `login, prova, timestart, timefinish, win_start, win_end, ips`. A janela vem dos eventos da logstore (inclui o login antes da tentativa; `--pre-roll 300`/`--post-roll 60` s por padrão); `ips` separados por `;`. O `participante001` (teste) é excluído por padrão. Credenciais do banco, nesta ordem: flags `--db-name/--db-user/--db-pass` → env `MDL_DBNAME/MDL_DBUSER/MDL_DBPASS` → leitura do `config.php` (que exige `sudo`, pois é do www-data).

**`cut`** processa cada linha do manifesto:
1. Pula as tentativas listadas em `drop` no overrides.
2. Aplica a margem de ±120 s à janela (exceto bordas explícitas do overrides, que são decisões precisas e não ganham margem).
3. Acha os pcaps diários que cobrem a janela; se a sessão cruza a rotação, junta com `mergecap`.
4. `editcap -A/-B` corta o tempo; `tcpdump -r ... host <IP>` filtra pelo participante. Com mais de um IP, usa `host A or host B` e marca a tag `multi_ip_handover` (Item 4 do gate, automático).
5. Tentativas repetidas da mesma prova recebem a data no nome (ex.: `participante004_A_0610-2254.pcap`).
6. Grava `manifest_recorte.csv`: o manifesto mais `status` (`ok`, `dropped`, `exists`, `no_source`, `bad_window`, `error`), `source_pcap`, `out` e `tag`. **É esse arquivo que dirige os passos 3 e 4.**

É idempotente: pula o pcap que já existe (`--force` re-corta). Outras flags: `--margin N`, `--pcap-dir` (default `~/capturas/humano`), `--out-dir` (default `~/capturas/sessoes`), `--audit FILE`.

### `recorte_overrides.json`: decisões do gate que não saem da SQL

| Chave | Caso | Decisão |
|---|---|---|
| `drop` | 101-B, 101-C, 116-B | duração implausível (Item 2 do gate) |
| `participante011_A` | prova aberta ~13 h, dois blocos | `split` em b1/b2; o fim do b2 foi corrigido no DC12 (14:16:00) porque o IP da tarde foi reusado em B e C |
| `participante008_A` | vizinho 007 no mesmo IP 19 s antes | `win_start` explícito em 23:52:00 (gap-cut, sem margem) |
| `participante004` | dois dispositivos no dia 1, tentativas emaranhadas no dia 2 | **só nota**: o schema não expressa o caso; re-corte na VPS exige os passos manuais descritos no `_note` |

Detalhe de cada item: [docs/gate-qualidade.md](../docs/gate-qualidade.md).

### `02_recorte_bots.py`: sessões de bot

Mesmo recorte para os pcaps de bot, mas sem banco: as janelas vêm do `bot_sessions.jsonl` (`t_start`/`t_end` gravados pelo próprio bot) e o filtro é o IP fixo dos bots (`198.18.0.20`). A margem é de **5 s**, não 120, porque as sessões de bot rodaram coladas (~30 s de intervalo) do mesmo IP.

```bash
python3 02_recorte_bots.py                  # dry-run
python3 02_recorte_bots.py --run            # executa
python3 02_recorte_bots.py --force --run    # re-corta mesmo se já existir
```

Defaults: `--jsonl ~/bot_sessions.jsonl` (copiar de `data/eda/` para a VPS antes), `--pcap-dir ~/capturas/humano`, `--out-dir ~/capturas/sessoes`. Saída: `bot_<variante>_<NN>_<PROVA>.pcap`.

### `recorte_common.py` (módulo)

Funções compartilhadas pelos dois recortes: indexar os pcaps diários pelo nome `coleta_AAAAMMDD_HHMMSS.pcap`, achar quais cobrem uma janela (`pcaps_for_window`) e executar ou só imprimir (dry-run) os comandos externos.

---

## `03_qa_recorte.py`: conferência dos recortes

Roda **offline** sobre `data/Datasets/sessoes/` (só precisa de `tcpdump` e dos pcaps). Para cada linha `ok` do manifesto, extrai os IPs presentes e a janela real do pcap e cruza com o esperado.

```bash
python3 scripts/03_qa_recorte.py
```

Flags: `IP_EXTRA` (tráfego de outra sessão vazou), `IP_FALTANDO`, `FORA_JANELA`, `VAZIO`, `SEM_SERVIDOR`. Entende `split_gap` (cada bloco num IP e sub-janela) e `multi_ip_handover`. Foi como se achou a contaminação do `participante011_A_b2` (DC12).

---

## `04_run_cicflow.sh`: CICFlowMeter → CSV por sessão

Roda o `cicflowmeter` (Python 0.5.0, virtualenv `default`) em cada sessão `ok` do `manifest_recorte.csv` e grava um CSV de 82 features por flow TCP em `data/cicflow_output/`. Por ser dirigido pelo manifesto, ignora sozinho os backups (`.contaminated`, `.multidevice`) e a pasta `_dropped/`.

```bash
scripts/04_run_cicflow.sh            # processa as que faltam
FORCE=1 scripts/04_run_cicflow.sh    # reprocessa tudo
```

O script só percorre o manifesto humano. Os 90 CSVs de bot (`bot_*.csv`, DC24) saíram do mesmo `cicflowmeter` no mesmo venv, rodado à mão: `cicflowmeter -f data/Datasets/sessoes/<stem>.pcap -c data/cicflow_output/<stem>.csv`.

Nas sessões unidirecionais (janela do bug, DC8) o 1º pacote do flow é do servidor: `fwd_*` populado, `bwd_*` zerado. Nas bidirecionais (12 humanas e os 90 bots) o 1º pacote é o SYN do cliente, então `fwd` = cliente→servidor. **Qualquer extração nova tem que decidir a direção por flow pela coluna `src_ip`** (`10.0.0.59` = servidor); o `csv_struct()` antigo assumia `fwd` = servidor→cliente sempre e gravava `bytes_s2c` errado nas sessões bidirecionais.

---

## `05_palavras_provas.py`: palavras de cada prova

Conta as palavras que o aluno lê em cada prova (enunciado e alternativas, cada texto-base uma vez só) a partir dos arquivos GIFT, para o piso físico de leitura do gate (Item 2) e a Seção 3.1 da monografia. Escrito em 30/nov/2026, depois da coleta, porque a contagem original foi feita por um parser que não foi versionado. A recontagem dá 742, 1161 e 1219 palavras (A, B, C) contra 761, 1166 e 1226 da original, só pela regra de separar palavras; o piso muda no máximo 0,07 min e nenhuma decisão do gate muda (ver [gate-qualidade.md](../docs/gate-qualidade.md)).

## `bots/`: geração das sessões de bot

Bots em Python puro (`requests`, sem navegador) que fazem a prova no Moodle da VPS com três padrões de espera entre páginas: `constante` (CV≈0), `poisson` (CV≈1) e `gamma_lognormal` (CV>1, o mímico difícil). Rodam do notebook; a captura acontece sozinha pelo `captura.service`. Cada sessão é registrada em `data/eda/bot_sessions.jsonl`, que alimenta o passo 2c.

| Arquivo | Papel |
|---|---|
| `bot_base.py` | classe `MoodleBot`: login, navegação, envio das páginas, log JSONL |
| `run_bot.py` | CLI de uma sessão (variante e parâmetros de espera) |
| `run_test_bots.sh` | teste rápido: 9 sessões (3 variantes × 3 provas) |
| `run_all_bots.sh` | coleta completa: 3 variantes × 10 personalidades × 3 provas = 90 sessões |

Detalhes, parâmetros e como disparar/parar: [bots/README.md](bots/README.md) e [bots/COMO_RODAR.md](bots/COMO_RODAR.md).
