# experimentos/: camada de análise do estudo comparativo

Tudo o que transforma os dados congelados (pcaps por sessão, CSVs do CICFlowMeter, `bot_sessions.jsonl`) em resultados. O porquê de cada etapa mora em [docs/protocolo-experimental.md](../docs/protocolo-experimental.md); este README é só o mapa de execução. A coleta vive em [scripts/](../scripts/README.md) e não muda.

**Convenção:** todo script abre com um subtítulo de uma linha dizendo a fase e o que faz (ex.: `20_paginas.py: dados, fronteiras de página pelo oráculo de payload`).

**Estado:** a implementar; acompanhamento por fase em [docs/roadmap.md](../docs/roadmap.md). A ordem e as dependências estão em [protocolo §6](../docs/protocolo-experimental.md#6-estrutura-da-camada-de-experimentos).

| Script | Faz | Status |
|---|---|---|
| `comum.py` | protocolo em código, leitura dos pcaps | primeira versão (F1); configurações da grade entram na F5 |
| `20_paginas.py` | fronteiras de página pelo oráculo, recorte da tentativa, checagem contra os delays dos bots; saídas em `resultados/20_paginas/` | pronto (F2) |
| `21_fluxos.py` | pcap recortado na tentativa + CICFlowMeter determinístico, com e sem corte do resumo, e na janela inteira (versão com atalho); também sem a contagem dupla do primeiro pacote, em `<versao>_sem_dup/` (atalho 10, `--so-sem-dup`); saídas em `resultados/21_fluxos/` (pcaps fora do git) | pronto (F2) |
| `22_eda_bruta.ipynb` | EDA do dado bruto, só humanos, confrontada com a literatura (passo 0 do protocolo §4.2) | em curso (F2): P1 feita (DC42), P2 a P7 a fazer |
| `23_features.py` | extração de F1 a F5 e do A2 (flows do CICFlowMeter e unidades por página), nas 76 combinações de dado, segmentação e tratamento; saídas em `resultados/23_features/` (`features.csv.gz` em formato longo, `a2.csv.gz`) | pronto (F2, DC43), com listas à espera da ficha de decisões |
| `24_eda.ipynb` | EDA sem rótulo + descritiva | a implementar |
| `25_testes_pausa.py` | testes que decidiram a pausa como série da F1 e o fim da carga (X = 3 s); bots só como checagem de medida; saídas em `resultados/25_testes_pausa/` | pronto (F2) |
| `30_alinhamento_bh.py` | teste que decidiu o alinhamento das esperas do BH (só humanos, sem detector); saídas em `resultados/30_alinhamento_bh/` | pronto (F3) |
| `31_hibridos.py` | gerador de híbridos (HB, BH, embaralhado) e as 3 checagens; saídas em `resultados/31_hibridos/` (pares.csv, checagens.csv); com `--pcaps`, escreve os pcaps e roda o CICFlowMeter (fora do git) | pronto (F3), com parâmetros à espera da ficha de decisões |
| `40_groupkfold.py` | sustentação do GroupKFold | a implementar |
| `50_grade.py` | grade de experimentos | a implementar (só após o commit de pré-registro) |
| `60_figuras.py` | figuras e tabelas | a implementar |
