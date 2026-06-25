Markov-Modulated Poisson Process
Aplicação à detecção de anomalias em tráfego de rede para integridade
acadêmica em EAD
Eduardo Maravieski Morale
ApresentaçãovinculadaaoAnteprojetodeFormatura—PTC3527
9 de junho de 2026

Roteiro da apresentação
1/100

Contexto e motivação

| Contexto: |           | Anteprojeto |               | de  | Formatura        |     |            |
| --------- | --------- | ----------- | ------------- | --- | ---------------- | --- | ---------- |
|           | A-NIDS    | aplicado    | à integridade |     | acadêmica        | em  | EAD        |
|           | • Sistema |             | de detecção   | de  | intrusão baseado | em  | anomalias. |
• Objetivo: distinguir alunos legítimos de scripts/bots em provas online.
|     | • Abordagem: |            | User    | and Entity | Behavior   | Analytics | (UEBA).          |
| --- | ------------ | ---------- | ------- | ---------- | ---------- | --------- | ---------------- |
|     | • Sem        | biometria, | câmeras |            | ou áudio — | apenas    | tráfego de rede. |
• Algoritmo central: Isolation Forest sobre features extraídas.
|     | Métrica-chave |     | da análise |     |     |     |     |
| --- | ------------- | --- | ---------- | --- | --- | --- | --- |
Inter-Arrival Time (IAT) das requisições — o intervalo entre eventos sucessivos.
2/100

| Por | que o IAT é a    | métrica | certa? |     |     |
| --- | ---------------- | ------- | ------ | --- | --- |
|     | Hipótese central |         |        |     |     |
Humanos e bots produzem tráfego com estruturas temporais radicalmente diferentes.
• Humano em prova: rajadas de atividade intercaladas com pausas
|     | (leitura, raciocínio, | ação) | — comportamento | bursty. |     |
| --- | --------------------- | ----- | --------------- | ------- | --- |
• Bot rítmico: intervalos constantes (sleep fixo entre requisições).
|     | • Bot Poissoniano: | intervalos | aleatórios | mas independentes. |     |
| --- | ------------------ | ---------- | ---------- | ------------------ | --- |
?
|     |     | Qual | modelo matemático | captura essa | estrutura? |
| --- | --- | ---- | ----------------- | ------------ | ---------- |
3/100

| Visualizando | a diferença | entre os três | regimes |     |
| ------------ | ----------- | ------------- | ------- | --- |
(cid:160) Humano
|       | rajada  | pausa | rajada | pausa |
| ----- | ------- | ----- | ------ | ----- |
| ˘ Bot | rítmico |       |        |       |
| ˘ Bot | Poisson |       |        |       |
tempo→
Cada marca vertical representa uma chegada de pacote/requisição.
| Humano | apresenta clusters; | bots não. |     |     |
| ------ | ------------------- | --------- | --- | --- |
4/100

| O problema: | média | e desvio não | bastam |     |     |     |
| ----------- | ----- | ------------ | ------ | --- | --- | --- |
Métricas tradicionais resumem a distribuição Mas ignoram a estrutura temporal:
| marginal | dos IATs: |     |     | • Persistência | de regimes    |            |
| -------- | --------- | --- | --- | -------------- | ------------- | ---------- |
| • Média  |           |     |     | • Correlação   | entre eventos | sucessivos |
• Variância
|          |        |     |     | • Alternância   | entre estados |     |
| -------- | ------ | --- | --- | --------------- | ------------- | --- |
| • Desvio | padrão |     |     | comportamentais |               |     |
Necessidade
| Um modelo | probabilístico        | que codifique | a dinâmica | temporal |     |     |
| --------- | --------------------- | ------------- | ---------- | -------- | --- | --- |
| — não     | apenas a distribuição | agregada.     |            |          |     |     |
5/100

| Recapitulação: | Processo | de  |
| -------------- | -------- | --- |
Poisson

| Por | que partir   | de    | Poisson | — e por         | que | ele falha |
| --- | ------------ | ----- | ------- | --------------- | --- | --------- |
|     | Poisson como | ponto | de      | partida natural |     |           |
Poisson é o modelo nulo padrão para chegadas pontuais: a hipótese mais simples quando não
há informação adicional sobre o processo. Toda teoria de processos pontuais começa por ele.
Sua assinatura matemática: IATs Exponencial(λ), ⇒ CV =σ/µ=1 sempre.
|     | Tráfego real,    | no entanto, |          | apresenta:         |            |             |
| --- | ---------------- | ----------- | -------- | ------------------ | ---------- | ----------- |
|     | • CV >1          | (humano     | em       | prova: tipicamente |            | CV ∈[2,5]). |
|     | • Autocorrelação |             | positiva | entre IATs         | sucessivos | (rajadas).  |
|     | • Estrutura      | de regimes  |          | alternados.        |            |             |
Conclusão
Poisson puro é cego para o que diferencia humano de bot — precisamos de algo mais.
6/100

| Cadeia de | Markov | em Tempo |
| --------- | ------ | -------- |
Contínuo

| CTMC | — elementos |     | relevantes | para | o MMPP |     |     |     |     |
| ---- | ----------- | --- | ---------- | ---- | ------ | --- | --- | --- | --- |
Processo {J(t), t ≥0} com valores em S ={1,...,n} e propriedade de Markov:
| P(J(t+h)=j |     | |J(s), | s ≤t)=P(J(t+h)=j |     | |J(t)). |     |     |     |     |
| ---------- | --- | ------ | ---------------- | --- | ------- | --- | --- | --- | --- |
Consequência: tempo de permanência em cada estado i é Exponencial(σ), com média 1/σ.
i i
Matriz geradora Q (caso 2 estados): Distribuição estacionária: πQ =0
|     |     |     | !     |     |        |          | σ   |          | σ             |
| --- | --- | --- | ----- | --- | ------ | -------- | --- | -------- | ------------- |
|     |     |     |       |     |        | π        | =   | 2 , π    | = 1           |
|     |     | −σ  | 1 σ 1 |     |        | 1        |     |          | 2             |
|     |     | Q = |       |     |        |          | σ + | σ        | σ + σ         |
|     |     |     | σ −σ  |     |        |          | 1   | 2        | 1 2           |
|     |     |     | 2 2   |     |        |          |     |          |               |
|     |     |     |       |     | Fração | de tempo |     | de longo | prazo em cada |
estado.
| • σ: | taxa | de saída | de i. |     |     |     |     |     |     |
| ---- | ---- | -------- | ----- | --- | --- | --- | --- | --- | --- |
i
| • Linhas | somam | zero. |     |     |     |     |     |     |     |
| -------- | ----- | ----- | --- | --- | --- | --- | --- | --- | --- |
7/100

Markov-Modulated Poisson
Process

| Definição do | MMPP |     |     |     |     |
| ------------ | ---- | --- | --- | --- | --- |
Ideia central
Um processo de Poisson cuja taxa λ não é fixa — ela varia segundo uma cadeia de Markov
oculta J(t).
| Enquanto | J(t)=i, | eventos | chegam | segundo | um Poisson(λ). |
| -------- | ------- | ------- | ------ | ------- | -------------- |
i
| Parâmetros: | (Q,Λ) | com Λ=diag(λ |     | ,...,λ | ).  |
| ----------- | ----- | ------------ | --- | ------ | --- |
|             |       |              |     | 1 n    |     |
Caso canônico: MMPP-2 (dois estados) — quatro parâmetros: σ ,σ ,λ ,λ .
1 2 1 2
| (O número | indica | a cardinalidade | do  | espaço de estados | ocultos.) |
| --------- | ------ | --------------- | --- | ----------------- | --------- |
8/100

| Visualização: | MMPP-2 |     |     |     |
| ------------- | ------ | --- | --- | --- |
σ 1
|     |     | λ   |     | λ   |
| --- | --- | --- | --- | --- |
|     |     | 1   |     | 2   |
σ
2
Estado 1 — “leitura / raciocínio” Estado 2 — “ação intensiva”
λ baixo: poucas requisições por segundo λ 2 alto: rajada de eventos
1
| • Alternância | estocástica com | tempos médios | 1/σ e | 1/σ . |
| ------------- | --------------- | ------------- | ----- | ----- |
|               |                 |               | 1     | 2     |
• Resultado agregado: tráfego bursty — exatamente o comportamento humano real.
9/100

| Taxa efetiva | e propriedades |     | fundamentais |            |     |     |
| ------------ | -------------- | --- | ------------ | ---------- | --- | --- |
| Taxa média   | de chegada     |     |              |            |     |     |
|              |                |     |              | λ¯ =π λ +π | λ   |     |
|              |                |     |              | 1 1        | 2 2 |     |
Média ponderada pelas frações estacionárias de tempo em cada estado.
| Propriedades-chave |           | (Fischer&Meier-Hellstern,1993): |                    |              |           |     |
| ------------------ | --------- | ------------------------------- | ------------------ | ------------ | --------- | --- |
| • Coeficiente      | de        | variação                        | dos IATs:          | CV >1 sempre | que λ ̸=λ | .   |
|                    |           |                                 |                    |              | 1         | 2   |
| • Autocorrelação   |           | dos IATs:                       | positiva.          |              |           |     |
| • Reduz            | a Poisson | puro                            | no caso degenerado | λ 1          | =λ 2 .    |     |
Implicação
| MMPP | captura naturalmente |     | a burstiness | ausente | em Poisson. |     |
| ---- | -------------------- | --- | ------------ | ------- | ----------- | --- |
10/100

| Estimação | de parâmetros |     |     |     |
| --------- | ------------- | --- | --- | --- |
Como J(t) é oculto, parâmetros são estimados via algoritmo Expectation-Maximization (EM):
• E-step: com (Q,Λ) atuais, inferir a distribuição posterior dos estados ocultos J(t).
| • M-step:    | atualizar         | (Q,Λ) maximizando    | a likelihood | esperada. |
| ------------ | ----------------- | -------------------- | ------------ | --------- |
| • Iterar     | até convergência. |                      |              |           |
| Garantia     | e conexão         |                      |              |           |
| Convergência | para máximo       | local da likelihood. |              |           |
É a generalização para tempo contínuo do algoritmo Baum-Welch dos HMMs.
(cid:212) Implementações prontas disponíveis em R (pacote mmpp) e Python.
11/100

Aplicação ao Anteprojeto

| Frente | 1: MMPP | como | modelo gerador | do tráfego | legítimo |
| ------ | ------- | ---- | -------------- | ---------- | -------- |
Procedimento:
1. Coletar tráfego humano legítimo (CIC-IDS2017,UNSW-NB15oulogsFDE).
| 2.  | Ajustar MMPP-2 | populacional | via EM ⇒ | obter θˆ | =(Qˆ,Λˆ). |
| --- | -------------- | ------------ | -------- | -------- | --------- |
humano
| 3.  | Para uma sessão | suspeita, | calcular a log-likelihood: |                  |          |
| --- | --------------- | --------- | -------------------------- | ---------------- | -------- |
|     |                 |           | (cid:16)                   |                  | (cid:17) |
|     |                 |           | ℓ θˆ                       | |IATs observados |          |
humano
4. Log-likelihood baixa ⇒ sessão improvável sob o modelo ⇒ anomalia.
| Em  | uma frase |     |     |     |     |
| --- | --------- | --- | --- | --- | --- |
O MMPP serve como modelo de referência probabilístico contra o qual sessões individuais
são testadas.
12/100

| Cartão | de identidade: | Humano   | vs Bots       |                |                 |     |
| ------ | -------------- | -------- | ------------- | -------------- | --------------- | --- |
|        |                |          | Humano        | Bot rítmico    | Bot Poissoniano |     |
|        | Estrutura      | dos IATs | bursty        | constantes     | exponenciais    | iid |
|        | CV             |          | >1            | ≈0             | ≈1              |     |
|        | Autocorrelação | lag-1    | >0            | ≈0             | ≈0              |     |
|        | λˆ vs λˆ       |          | bem distintos | cadeia colapsa | cadeia colapsa  |     |
1 2
|     | Log-likelihood | (MMPP humano) | alta | baixíssima | baixa |     |
| --- | -------------- | ------------- | ---- | ---------- | ----- | --- |
Síntese
O MMPP fornece um quadro unificado para caracterizar e distinguir as três classes através de
| assinaturas | estatísticas | mensuráveis. |     |     |     |     |
| ----------- | ------------ | ------------ | --- | --- | --- | --- |
13/100

| Robustez: | detecção | independe          | da implementação |     | do bot |
| --------- | -------- | ------------------ | ---------------- | --- | ------ |
| Variantes | de bots  | e suas assinaturas | estatísticas:    |     |        |
Implementaçãodosleep DistribuiçãoIAT CVtípico Sinaldedetecção
sleep(constante) Dirac(degenerada) ≈0 CVanômalo,semvariabilidade
np.random.exponential Exponencial ≈1 Semautocorrelaçãopositiva
| np.random.uniform |     |     | Uniforme | <1  | Formadadistribuiçãonão-MMPP |
| ----------------- | --- | --- | -------- | --- | --------------------------- |
np.random.normal Normal variável Formaerrada,valoresnegativos
np.random.gamma/lognormal Caudapesada >1 MMPPcolapsa: semregimesalternados
| Insight | central |     |     |     |     |
| ------- | ------- | --- | --- | --- | --- |
Nenhuma distribuição paramétrica isolada gera regimes ocultos alternados.
Essa estrutura é propriedade exclusiva do comportamento humano que o MMPP captura — e
o teste de log-likelihood detecta sua ausência, independentemente da implementação específica
do bot.
14/100

| Frente | 2: Features | para o Isolation | Forest |     |
| ------ | ----------- | ---------------- | ------ | --- |
Cada sessão é resumida em um vetor de features extraídas via MMPP:
|     | Feature |          | Interpretação |                     |
| --- | ------- | -------- | ------------- | ------------------- |
|     | λˆ      | , λˆ     | Intensidade   | dos regimes         |
|     |         | 1 2      |               |                     |
|     | σˆ      | 1 , σˆ 2 | Persistência  | em cada regime      |
|     | 1/σˆ    | , 1/σˆ   | Duração média | de rajadas e pausas |
1 2
|     | CV             | dos IATs | Burstiness         | relativa   |
| --- | -------------- | -------- | ------------------ | ---------- |
|     | Autocorrelação | lag-1    | Estrutura temporal | local      |
|     | πˆ             | 1 , πˆ 2 | Distribuição       | de regimes |
Log-likelihood populacional Conformidade global ao perfil humano
Espaço de features rico ⇒ Isolation Forest com maior poder discriminativo.
15/100

Considerações finais

| Limitações |             | e próximos    | passos |              |     |
| ---------- | ----------- | ------------- | ------ | ------------ | --- |
|            | Limitações  | reconhecidas: |        |              |     |
|            | • Suposição | de holding    | times  | exponenciais |     |
(relaxávelviaMarkov-ModulatedRenewalProcess).
|     | • Escolha | do número | de estados | (AIC/BIC). |     |
| --- | --------- | --------- | ---------- | ---------- | --- |
• Bots adversariais podem, em princípio, mimetizar MMPP humano.
|     | Próximos | passos no | Anteprojeto: |     |     |
| --- | -------- | --------- | ------------ | --- | --- |
• Implementação do pipeline de ajuste MMPP-2 sobre os datasets selecionados.
|     | • Integração | das features |     | ao Isolation | Forest. |
| --- | ------------ | ------------ | --- | ------------ | ------- |
• Avaliação comparativa: features clássicas vs features MMPP.
• Análise de interpretabilidade via SHAP (SHapley Additive exPlanations).
16/100

Referências principais
| Fischer,             | W.; Meier-Hellstern, |     |         | K. (1993).     |     |           |
| -------------------- | -------------------- | --- | ------- | -------------- | --- | --------- |
| The Markov-modulated |                      |     | Poisson | process (MMPP) |     | cookbook. |
| Performance          | Evaluation,          |     | 18(2),  | 149–171.       |     |           |
| Heffes,              | H.; Lucantoni,       |     | D. M.   | (1986).        |     |           |
A Markov modulated characterization of packetized voice and data traffic.
IEEE Journal on Selected Areas in Communications, 4(6), 856–868.
| Sharafaldin, | I.;        | Lashkari, | A.        | H.; Ghorbani, | A.       | A. (2018). |
| ------------ | ---------- | --------- | --------- | ------------- | -------- | ---------- |
| Toward       | generating | a new     | intrusion | detection     | dataset. | ICISSP.    |
| Chua, S.     | et al.     | (2024).   |           |               |          |            |
Web Traffic Anomaly Detection Using Isolation Forest. MDPI Future Internet, 11(4), 83.
| Hofstede, | R.  | et al. (2014). |     |     |     |     |
| --------- | --- | -------------- | --- | --- | --- | --- |
Flow Monitoring Explained. IEEE Communications Surveys & Tutorials.
17/100

Obrigado!
17/100
