# Detecção de robôs em provas online pelo tráfego de rede

Trabalho de conclusão de curso em Engenharia Elétrica, ênfase em Telecomunicações, na Escola Politécnica da USP (2026). O estudo compara configurações de um detector de intrusão por anomalia baseado em tráfego de rede (A-NIDS) para separar sessões humanas de sessões automatizadas numa prova do Moodle, e mede quanto o resultado resiste a um tipo de robô ausente do treino.

- Monografia: [`Arquivos/monografia/Monografia_Eduardo_Maravieski_Morale_NUSP_13749250.pdf`](Arquivos/monografia/Monografia_Eduardo_Maravieski_Morale_NUSP_13749250.pdf)
- Vídeo didático: https://youtu.be/nqLiXzwy2Vw
- Entregas anteriores da disciplina: [`Arquivos/legado/`](Arquivos/legado/)

## Organização

| Pasta | Conteúdo |
|---|---|
| `Provas/` | as três provas usadas na coleta (formato GIFT do Moodle) |
| `scripts/` | coleta: recorte das capturas por sessão, conferência, CICFlowMeter e geração dos robôs (mapa em `scripts/README.md`) |
| `data/` | saídas do CICFlowMeter por sessão e o registro de execução dos robôs |
| `experimentos/` | estudo comparativo: páginas, medidas, sessões híbridas, grade de configurações, leitura dos resultados e figuras (mapa em `experimentos/README.md`) |
| `Arquivos/monografia/` | fonte LaTeX e PDF da monografia; `verificar.py` confere os números do texto contra as saídas dos scripts |

## Reproduzir

Os scripts usam Python 3.12 e as versões fixas do `requirements.txt`:

```
uv venv --python 3.12 .venv
uv pip install --python .venv/bin/python -r requirements.txt
```

As capturas de pacotes (pcap) dos participantes não estão aqui, porque são o tráfego bruto de pessoas reais. Por isso, as etapas que leem pcap (recorte, fronteiras de página, extração de medidas e geração dos híbridos) não rodam a partir deste repositório. Estão incluídas as saídas dessas etapas, e a partir delas rodam a leitura dos resultados e as figuras (`experimentos/60_figuras.py`, `62_leitura.py`, `64_eda_bots.py`, `65_figuras_monografia.py`) e a verificação da monografia. A grade (`50_grade.py`) também precisa das medidas das sessões híbridas, que são geradas a partir das capturas e não estão incluídas; as métricas que ela produziu estão em `experimentos/resultados/50_grade/`.

## Dados pessoais

Todo endereço IP público que aparecia nos arquivos e nas mensagens de commit foi trocado por um pseudônimo da faixa `198.18.0.0/15`, reservada para testes. A troca é a mesma em todo o histórico: cada endereço real virou sempre o mesmo pseudônimo, e dois endereços diferentes nunca viram o mesmo. O código só compara endereços entre si ou com o do servidor, que é privado (`10.0.0.59`) e não foi alterado, então os resultados não mudam. Os participantes aparecem só por identificadores genéricos (`participante002`, por exemplo).

## Histórico

Este repositório foi gerado a partir do repositório de desenvolvimento, mantendo só as pastas acima. Os commits têm as datas originais. O registro das regras do estudo antes da primeira execução sobre dado real é o commit "pré-registro: regras do estudo fixadas antes da grade (DC51)", de 16 de novembro de 2026, às 23h07. A data é a do próprio controle de versão, sem confirmação de terceiro.

Alguns textos e comentários citam documentos de `docs/` (protocolo, roteiro de fases, histórico de sessões) e entradas `DC` de um registro de sessões. Esses documentos são registros internos do desenvolvimento e não fazem parte desta versão.
