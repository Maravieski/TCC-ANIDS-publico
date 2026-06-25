”
|     | 1   | Relato´rio |     |     | Parcial |     | -   | Anteprojeto |     | de  |
| --- | --- | ---------- | --- | --- | ------- | --- | --- | ----------- | --- | --- |
Formatura
|     | PTC3527       |     |     | - Engenharia |     |            | de      | Telecomunica¸co˜es |     |     |
| --- | ------------- | --- | --- | ------------ | --- | ---------- | ------- | ------------------ | --- | --- |
|     |               |     |     | Eduardo      |     | Maravieski |         | Morale             |     |     |
|     |               |     |     |              |     | Maio       | de 2026 |                    |     |     |
| 1   | Informa¸c˜oes |     |     | Gerais       |     |            |         |                    |     |     |
T´ıtulo do Projeto: Anomaly-Based Network Intrusion Detection System (A-NIDS)
Aplicado `a Integridade Acadˆemica em Ambientes de Ensino a Distaˆncia (EAD).
Orientadora: Profa. Dra. Tereza Cristina Melo de Brito Carvalho.
| Integrante: |        | Eduardo | Maravieski  |     | Morale. |     |         |     |     |     |
| ----------- | ------ | ------- | ----------- | --- | ------- | --- | ------- | --- | --- | --- |
| 2           | Resumo |         | e Objetivos |     |         | do  | Projeto |     |     |     |
Este projeto propo˜e o desenvolvimento de um sistema de detec¸ca˜o de intrus˜ao baseado em
anomalias (A-NIDS) visando preservar a integridade acadˆemica em plataformas EAD. A
pesquisa concentra-se na extra¸ca˜o de m´etricas comportamentais de tra´fego de rede (como
Inter-Arrival Time e tamanhos de pacotes) para diferenciar o uso leg´ıtimo de automa¸co˜es
| e scripts | autoˆnomos |     | por | usua´rios | autenticados. |     |     |     |     |     |
| --------- | ---------- | --- | --- | --------- | ------------- | --- | --- | --- | --- | --- |
A proposta trata o aluno que frauda como uma Amea¸ca Interna (Insider Threat),
utilizando o conceito de User and Entity Behavior Analytics (UEBA) para gerar um
Score de Risco sem comprometer a privacidade do usu´ario (dispensando uso de biometria
f´ısica, caˆmeras ou escuta). Para testar o sistema em um cena´rio real, o projeto busca
utilizar logs anonimizados da Funda¸c˜ao para o Desenvolvimento da Educa¸ca˜o (FDE).
Como plano de contingˆencia para garantir a execu¸ca˜o pra´tica, utilizaremos os dataset
| pu´blicos | CIC-IDS2017 |     | e   | UNSW-NB15. |     |     |              |     |         |     |
| --------- | ----------- | --- | --- | ---------- | --- | --- | ------------ | --- | ------- | --- |
| 3         | Atividades  |     |     | Realizadas |     |     | e Resultados |     | Obtidos |     |
Nesta primeira fase de defini¸ca˜o do projeto, as seguintes atividades foram conclu´ıdas:
(cid:136)
Revisa˜o e refinamento bibliogra´fico focados em A-NIDS, Insider Threats e Ana´lise
Temporal.
(cid:136) Sele¸ca˜o de datasets pu´blicos (CIC-IDS2017 e UNSW-NB15) como garantia de con-
|     | tingˆencia | para | os testes |     | da Inteligˆencia |     | Artificial. |     |     |     |
| --- | ---------- | ---- | --------- | --- | ---------------- | --- | ----------- | --- | --- | --- |
1

| 4   | Cronograma |     | de  | Atividades |     |     |     |     |     |
| --- | ---------- | --- | --- | ---------- | --- | --- | --- | --- | --- |
”
| 4.1 | Previs˜ao | para | o 1 | Semestre |     | (Foco | em  | Redes | e Dados) |
| --- | --------- | ---- | --- | -------- | --- | ----- | --- | ----- | -------- |
(cid:136)
Maio: Defini¸ca˜o da infraestrutura de captac¸˜ao e formalizac¸˜ao da base de dados
|     | (FDE ou | alternativas | pu´blicas). |     |     |     |     |     |     |
| --- | ------- | ------------ | ----------- | --- | --- | --- | --- | --- | --- |
(cid:136)
Junho: Extra¸ca˜o de m´etricas estat´ısticas a partir do tra´fego bruto (como o c´alculo
matema´tico do tempo entre chegada de pacotes e a contagem de bytes por conexa˜o
HTTP), transformando os logs brutos nas varia´veis que alimentara˜o o modelo pre-
ditivo.
(cid:136) Julho: Ana´lise Explorato´ria de Dados (EDA) do tra´fego mapeado, validac¸˜ao do
|     | baseline | estat´ıstico | e entrega | do  | 2 ” relato´rio | de  | andamento. |     |     |
| --- | -------- | ------------ | --------- | --- | -------------- | --- | ---------- | --- | --- |
”
| 4.2 | Atividades |     | Previstas |     | para | o 2 Semestre |     | (Foco | em Machine |
| --- | ---------- | --- | --------- | --- | ---- | ------------ | --- | ----- | ---------- |
Learning)
(cid:136) Agosto: Configura¸ca˜o e design da arquitetura de IA (Isolation Forest).
(cid:136)
Setembro: Treinamento computacional do modelo A-NIDS utilizando a massa de
|     | dados processada. |     |     |     |     |     |     |     |     |
| --- | ----------------- | --- | --- | --- | --- | --- | --- | --- | --- |
(cid:136)
Outubro: Valida¸c˜ao de m´etricas, calibra¸ca˜o do Score de Risco e avalia¸c˜oes de
|     | interpretabilidade |     | dos alertas. |     |     |     |     |     |     |
| --- | ------------------ | --- | ------------ | --- | --- | --- | --- | --- | --- |
(cid:136)
Novembro/Dezembro: Reda¸ca˜o da monografia, consolida¸ca˜o dos resultados, en-
|     | trega do           | documento | final | e defesa | perante    | a banca. |               |     |     |
| --- | ------------------ | --------- | ----- | -------- | ---------- | -------- | ------------- | --- | --- |
| 5   | Curriculariza¸c˜ao |           |       | da       | Extens˜ao: |          | Question´ario |     |     |
Para engajamento com os preceitos de impacto social e curricularizac¸˜ao da extensa˜o,
formulou-se um questiona´rio que sera´ aplicado a servidores da FDE visando balizar os
impactos da solu¸ca˜o na rede estadual pu´blica. O formula´rio aborda as exigˆencias institu-
| cionais | de forma | explorato´ria: |     |     |     |     |     |     |     |
| ------- | -------- | -------------- | --- | --- | --- | --- | --- | --- | --- |
(cid:136)
Benef´ıcio Social: ”Pensando no dia a dia do EAD na rede pu´blica, como vocˆe vˆe
o impacto de um sistema que detecta scripts de fraude nas provas? Na pr´atica, de
que forma isso ajudaria (ou atrapalharia) a lidar com os problemas reais de gest˜ao
|     | escolar que | vocˆes | enfrentam | hoje?” |     |     |     |     |     |
| --- | ----------- | ------ | --------- | ------ | --- | --- | --- | --- | --- |
(cid:136) Acessibilidade: ”Nossa solu¸c˜ao roda direto no servidor, ou seja, o aluno n˜ao pre-
cisa ter webcam, microfone ou instalar programas pesados na m´aquina dele. Pen-
sando na realidade e na infraestrutura dos alunos, como vocˆe avalia esse formato
|     | do ponto | de vista | de inclus˜ao | e   | acessibilidade?” |     |     |     |     |
| --- | -------- | -------- | ------------ | --- | ---------------- | --- | --- | --- | --- |
(cid:136)
Sustentabilidade: ”Sistemas de monitoramento tradicionais gravam v´ıdeo e ´audio
do aluno, o que exige banda larga e equipamentos que muitas vezes n˜ao existem na
realidade da rede pu´blica. Nossa proposta ´e mais leve: analisa apenas registros de
tr´afego no pr´oprio servidor. Pensando nos ODS da ONU — em especial o ODS 4
2

(Educa¸c˜ao de Qualidade) e o ODS 10 (Redu¸c˜ao das Desigualdades) — como vocˆe
compara a viabilidade dessas duas abordagens para o setor pu´blico?”
(cid:136) Desdobramentos E´ticos: ”O sistema vai gerar uma ”nota de risco”de fraude
analisando a velocidade com que o aluno carrega as p´aginas e envia as respostas no
sistema. O perigo ´e a inteligˆencia artificial acabar suspeitando de um aluno leg´ıtimo
que apenas tem muita facilidade de leitura e responde r´apido. Na sua vis˜ao, quais
s˜ao os maiores riscos ´eticos disso e o que dever´ıamos fazer para evitar injusti¸cas?”
| 6 Lista |     | e Resumo |     | das | Principais |     | Referˆencias | Bibli- |
| ------- | --- | -------- | --- | --- | ---------- | --- | ------------ | ------ |
ogr´aficas
Abaixo consta a literatura metodolo´gica basilar escolhida para este est´agio da pesquisa,
acompanhada de seus respectivos resumos de aplicac¸˜ao no escopo do projeto:
(cid:136)
HOFSTEDE, R. et al. Flow Monitoring Explained: From Packet Capture
to Data Analysis With NetFlow and IPFIX. IEEE Communications Surveys &
| Tutorials, | 2014. |     |     |     |     |     |     |     |
| ---------- | ----- | --- | --- | --- | --- | --- | --- | --- |
Resumo: Fundamenta t´ecnica e teoricamente o abandono de t´ecnicas invasivas de
inspe¸ca˜o profunda de pacote (DPI) em favor da captac¸˜ao agregada baseada em fluxos
| de rede, | norteando |     | a arquitetura |     | de coleta | do projeto. |     |     |
| -------- | --------- | --- | ------------- | --- | --------- | ----------- | --- | --- |
(cid:136) SHARAFALDIN, I.; LASHKARI, A. H.; GHORBANI, A. A. Toward Generating
a New Intrusion Detection Dataset and Intrusion Traffic Characterization.
| ICISSP, | 2018. |     |     |     |     |     |     |     |
| ------- | ----- | --- | --- | --- | --- | --- | --- | --- |
Resumo: Apresenta a metodologia de extra¸ca˜o de mais de 80 paraˆmetros bidirecio-
nais puramente de tr´afego de rede, m´etricas estas que servira˜o de insumo base para o
| treinamento | do  | modelo | preditivo |     | deste | anteprojeto. |     |     |
| ----------- | --- | ------ | --------- | --- | ----- | ------------ | --- | --- |
(cid:136)
MYERS, J. et al. Towards Insider Threat Detection using Web Server Logs.
2006.
Resumo: Fornece a base te´orica de seguran¸ca da informa¸ca˜o que caracteriza o aluno
leg´ıtimo, utilizando automa¸co˜es em sua pr´opria sess˜ao autenticada, como uma Amea¸ca
| Interna | (Insider | Threat), | definindo |     | o perfil | do invasor. |     |     |
| ------- | -------- | -------- | --------- | --- | -------- | ----------- | --- | --- |
(cid:136)
ANDERSON, B.; MCGREW, D. Identifying Encrypted Malware Traffic with
Contextual Flow Data. ACM Workshop on Artificial Intelligence and Security,
2016.
Resumo: Estrutura a base matema´tica necess´aria para viabilizar a identifica¸ca˜o de
tra´fego automatizado oculto dentro de tu´neis criptografados (TLS/HTTPS), a partir
| da an´alise | do  | ritmo | temporal | e sequencial |     | de envio dos | bytes. |     |
| ----------- | --- | ----- | -------- | ------------ | --- | ------------ | ------ | --- |
(cid:136) VACARIU, L. et al. Proactive Proctoring: A Critical Analysis of Machine
Learning Architectures and Custom Temporal Data Sets for Moodle Fraud
| Detection. | 2026. |     |     |     |     |     |     |     |
| ---------- | ----- | --- | --- | --- | --- | --- | --- | --- |
Resumo: Aborda especificamente a formata¸ca˜o e extra¸c˜ao metodol´ogica das janelas de
tempo advindas de registros do ambiente Moodle, estruturando como os dados brutos
| alimentara˜o | a   | camada | de IA. |     |     |     |     |     |
| ------------ | --- | ------ | ------ | --- | --- | --- | --- | --- |
3

(cid:136)
CHUA, S. et al. Web Traffic Anomaly Detection Using Isolation Forest. MDPI
| Future Internet, | v. 11, | n. 4, p. 83, 2024. |
| ---------------- | ------ | ------------------ |
Resumo: Apresenta a utiliza¸ca˜o aplicada do algoritmo de floresta de isolamento (Iso-
lation Forest) em weblogs, desenhando o pipeline lo´gico de detec¸c˜ao na˜o-supervisionada
| almejado | para a solu¸ca˜o | de software. |
| -------- | ---------------- | ------------ |
(cid:136)
SCHUMMER, T. et al. Machine Learning-Based Network Anomaly Detection:
Design, Implementation, and Evaluation. MDPI AI, v. 5, p. 143, 2024.
Resumo: Oferece a planta arquitetoˆnica consolidada para o sistema A-NIDS desenvol-
vido, incluindo metodologias de avaliac¸˜ao de acur´acia de modelos com dados de tra´fego
| e aplica¸ca˜o | de explicabilidade | t´ecnica (SHAP). |
| ------------- | ------------------ | ---------------- |
4
