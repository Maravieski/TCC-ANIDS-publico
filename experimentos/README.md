# experimentos/: camada de análise do estudo comparativo

Tudo o que transforma os dados congelados (pcaps por sessão, CSVs do CICFlowMeter, `bot_sessions.jsonl`) em resultados. O porquê de cada etapa mora em [docs/protocolo-experimental.md](../docs/protocolo-experimental.md); este README é só o mapa de execução. A coleta vive em [scripts/](../scripts/README.md) e não muda.

**Convenção:** todo script abre com um subtítulo de uma linha dizendo a fase e o que faz (ex.: `20_paginas.py: dados, fronteiras de página pelo oráculo de payload`).

**Estado:** em execução; acompanhamento por fase em [docs/roadmap.md](../docs/roadmap.md). A ordem e as dependências estão em [protocolo §6](../docs/protocolo-experimental.md#6-estrutura-da-camada-de-experimentos).

| Script | Faz | Status |
|---|---|---|
| `comum.py` | protocolo em código, leitura dos pcaps, pipeline, detectores e configurações da grade | pipeline e configurações com as opções recomendadas da ficha (DC44); `PRE_REGISTRO` e `PESOS_HIBRIDOS` fixam na F5 |
| `20_paginas.py` | fronteiras de página pelo oráculo, recorte da tentativa, checagem contra os delays dos bots; saídas em `resultados/20_paginas/` | pronto (F2) |
| `21_fluxos.py` | pcap recortado na tentativa + CICFlowMeter determinístico, com e sem corte do resumo, e na janela inteira (versão com atalho), sem o tráfego de fundo (`comum.registros_de_fundo`), mais o `corte_com_fundo` (atalho 9, DC49); também sem a contagem dupla do primeiro pacote, em `<versao>_sem_dup/` (atalho 10, `--so-sem-dup`); saídas em `resultados/21_fluxos/` (pcaps fora do git) | pronto (F2) |
| `22_eda_bruta.ipynb` | EDA do dado bruto, só humanos, confrontada com a literatura (passo 0 do protocolo §4.2) | fechado (F2): P1 (DC42); P3 com P5, P4 e P7 rodadas no DC44 e lidas pelo autor no DC49; P2 e P6 pendentes declaradas |
| `23_features.py` | extração de F1 a F5 e do A2 (flows do CICFlowMeter e unidades por página), nas 102 combinações de dado, segmentação e tratamento (76 até o DC48); saídas em `resultados/23_features/` (`features.csv.gz` em formato longo, `a2.csv.gz`); com `--hibridos`, a mesma extração nos híbridos, fora do git | pronto (F2, listas fechadas no DC44); o passo 0 ainda pode acrescentar |
| `24_eda.ipynb` | EDA sem rótulo, só humanos: degeneradas, redundância, estabilidade entre provas; saída `resultados/24_eda/cortes_propostos.csv` (proposta, não aplicada) | parte sem rótulo pronta (DC44); descritiva humano vs. bot adiada até as decisões da ficha fecharem |
| `25_testes_pausa.py` | testes que decidiram a pausa como série da F1 e o fim da carga (X = 3 s); bots só como checagem de medida; saídas em `resultados/25_testes_pausa/` | pronto (F2) |
| `30_alinhamento_bh.py` | teste que decidiu o alinhamento das esperas do BH (só humanos, sem detector); saídas em `resultados/30_alinhamento_bh/` | pronto (F3) |
| `31_hibridos.py` | gerador de híbridos (HB, BH, embaralhado) e as 4 checagens; receptor do `corte` sem fundo (pcaps em `<controle>_sem_fundo`, só a série `pausa_carga`, DC49) ou, com `--receptor corte_com_fundo`, do corte com fundo (`<controle>_distancia`, versão com atalho); saídas em `resultados/31_hibridos/` (pares.csv, checagens.csv); com `--pcaps [--amostra N]`, escreve pcaps, flows sem a duplicata e páginas (fora do git) para o `23 --hibridos` | pronto (F3); fundo, pedido, receptor e pareamento decididos pelo autor (DC46), `CONTROLE` em teste no `32`; `--controle`, `--tipos` e `--series` limitam o `--pcaps` |
| `32_controle.py` | teste do controle do TCP (decisão "controle"): A de Vargha & Delaney entre os HB e BH de cada opção (conexão, fundo, cortar), coluna a coluna, e ociosidade das conexões contra os humanos limpos reais; sem detector e sem rótulo; saídas em `resultados/32_controle/` | escrito (DC46), desenho e regra fixados antes de rodar |
| `40_groupkfold.py` | sustentação do GroupKFold e diagnóstico de escala entre folds, só com humanos; saídas em `resultados/40_groupkfold/` | pronto (DC44), com o pipeline recomendado na ficha |
| `41_pipeline.py` | teste do pipeline (log, escala e NaN), só com humanos: assimetria linear vs. log, FPR em humano novo com o limiar tirado fora da amostra no treino, colunas que a opção C tiraria; saídas em `resultados/41_pipeline/` | pronto (DC45), pedido do autor na decisão "pipeline" |
| `50_grade.py` | grade de experimentos: 588 configurações, 20 seeds, 5 folds; `--sintetico` testa o caminho em dado inventado | escrito e testado em dado sintético (DC44); dado real só com `comum.PRE_REGISTRO = True` |
| `60_figuras.py` | ranking, ordem entre cenários, leitura 2×2, efeito dos atalhos e figuras, a partir do `50`; saídas em `resultados/60_figuras/` | escrito e testado com métricas inventadas (`--sintetico`, DC44) |
