| Anomaly-Based | Network        | Intrusion  | Detection    | System (A-NIDS) |     |     |
| ------------- | -------------- | ---------- | ------------ | --------------- | --- | --- |
| Aplicado      | `a Integridade | Acadˆemica | em Ambientes | de              | EAD |     |
|               | Eduardo        | Maravieski | Morale       |                 |     |     |
PTC3527-EngenhariadeTelecomunicac¸˜oes
|                 | Orientadora: | Profa. Dra. TerezaCristinaM.B.Carvalho |      |     |            |     |
| --------------- | ------------ | -------------------------------------- | ---- | --- | ---------- | --- |
|                 |              | Maio de                                | 2026 |     |            |     |
| EduardoM.Morale |              | A-NIDSemEAD                            |      |     | Maiode2026 | 1/1 |

| A Problem´atica |     |         | e   | a Solu¸c˜ao    |     | A-NIDS       |     |     |     |
| --------------- | --- | ------- | --- | -------------- | --- | ------------ | --- | --- | --- |
| O Problema:     |     | Scripts |     | de Automa¸c˜ao |     | Autenticados |     |     |     |
O aluno realiza avaliac¸˜oes logado legitimamente, mas utiliza scripts locais para
|     | automatizar |     | respostas. |     |     |     |     |     |     |
| --- | ----------- | --- | ---------- | --- | --- | --- | --- | --- | --- |
Trata-se de uma Ameac¸a Interna (Insider Threat) indetect´avel por assinaturas de
|              | seguran¸ca | tradicionais. |     |     |              |     |                  |     |     |
| ------------ | ---------- | ------------- | --- | --- | ------------ | --- | ---------------- | --- | --- |
| A Solu¸c˜ao: |            | Monitoramento |     |     | de Anomalias |     | de Rede (A-NIDS) |     |     |
Sistema que utiliza m´etricas de rede (como Inter-Arrival Time) para determinar
|     | anomalias | e   | identificar |     | o aluno | infrator. |     |     |     |
| --- | --------- | --- | ----------- | --- | ------- | --------- | --- | --- | --- |
Estabelece uma linha de base comportamental para detectar desvios entre tr´afego
|     | humano | e padr˜oes |     | mecanizados. |     |     |     |     |     |
| --- | ------ | ---------- | --- | ------------ | --- | --- | --- | --- | --- |
Diferencial: Protege a integridade acadˆemica sem biometria invasiva, cˆameras ou
|     | instala¸c˜ao    | de  | softwares |     | no cliente. |     |             |            |     |
| --- | --------------- | --- | --------- | --- | ----------- | --- | ----------- | ---------- | --- |
|     | EduardoM.Morale |     |           |     |             |     | A-NIDSemEAD | Maiode2026 | 2/1 |

| Arquitetura | e Validac¸˜ao | de Dados      |            |          |          |     |
| ----------- | ------------- | ------------- | ---------- | -------- | -------- | --- |
| Captura     | de            | Extra¸c˜ao de | Isolation  | Score de | Alerta / |     |
| Tr´afego    |               | M´etricas     | Forest     | Risco    | Decis˜ao |     |
| Logsderede  |               | IAT,bytes,    | Detec¸c˜ao | UEBA     | Flagging |     |
(FDE/datasets) tamanhodepacote n˜ao-supervisionada porsess˜ao doaluno
Dados: Plano A — Logs reais da FDE | Plano B — CIC-IDS2017 e UNSW-NB15
| EduardoM.Morale |     |     | A-NIDSemEAD |     | Maiode2026 | 3/1 |
| --------------- | --- | --- | ----------- | --- | ---------- | --- |

| Cronograma | de Execuc¸˜ao |     |     |     |     |
| ---------- | ------------- | --- | --- | --- | --- |
”
| 1 Semestre: | Engenharia | de Redes | e Dados |     |     |
| ----------- | ---------- | -------- | ------- | --- | --- |
Maio/Junho: Defini¸c˜ao da infraestrutura e extrac¸˜ao de m´etricas estat´ısticas (ex: c´alculo
| de intervalos | de pacotes). |     |     |     |     |
| ------------- | ------------ | --- | --- | --- | --- |
Julho: An´alise Explorat´oria (EDA) e validac¸˜ao das m´etricas.
”
| 2 Semestre: | Inteligˆencia | Artificial |     |     |     |
| ----------- | ------------- | ---------- | --- | --- | --- |
Agosto/Setembro: Design e treinamento do modelo Isolation Forest.
Outubro/Novembro: Calibra¸c˜ao do Score de Risco, validac¸˜ao de m´etricas e entrega
final.
| EduardoM.Morale |     |     | A-NIDSemEAD | Maiode2026 | 4/1 |
| --------------- | --- | --- | ----------- | ---------- | --- |

| Extens˜ao: |     | Question´ario | para | Servidores | da FDE |     |     |
| ---------- | --- | ------------- | ---- | ---------- | ------ | --- | --- |
Objetivo: Validar a viabilidade e o impacto da soluc¸˜ao na rede pu´blica.
1 Impacto na Gest˜ao: ”Como um sistema que detecta scripts de fraude auxiliaria nos
|     | problemas | reais de gest˜ao | escolar | hoje?” |     |     |     |
| --- | --------- | ---------------- | ------- | ------ | --- | --- | --- |
2 Inclus˜ao Digital: ”Como vocˆe avalia a acessibilidade de uma solu¸c˜ao que dispensa o uso
|     | de cˆameras, | microfones | ou softwares | no aluno?” |     |     |     |
| --- | ------------ | ---------- | ------------ | ---------- | --- | --- | --- |
3 Sustentabilidade (ODS 4 E 10): ”Uma solu¸c˜ao server-side, que dispensa webcam e
softwares no aluno, contribui para reduzir desigualdades no EAD da rede pu´blica? Quais
|     | trade-offs | vocˆe enxerga?” |     |     |     |     |     |
| --- | ---------- | --------------- | --- | --- | --- | --- | --- |
E´tica e Transparˆencia: ”Quais os principais riscos de falsos positivos em alunos r´apidos
4
|     | e como garantir | um  | processo | justo?”     |     |            |     |
| --- | --------------- | --- | -------- | ----------- | --- | ---------- | --- |
|     | EduardoM.Morale |     |          | A-NIDSemEAD |     | Maiode2026 | 5/1 |

| Base Bibliogr´afica        | Principal |     |            |      |     |     |     |
| -------------------------- | --------- | --- | ---------- | ---- | --- | --- | --- |
| Redes e Telecomunicac¸˜oes |           |     | Detecc¸˜ao | e IA |     |     |     |
Hofstede (2014): Abandono de t´ecnicas de Myers (2006): Base te´orica que caracteriza o
inspec¸˜ao profunda de pacote em favor da aluno com scripts em sess˜ao autenticada como
| capta¸c˜ao baseada | em fluxos | de rede. | Insider | Threat. |     |     |     |
| ------------------ | --------- | -------- | ------- | ------- | --- | --- | --- |
Sharafaldin (2018): Extra¸c˜ao de mais de 80 Vacariu (2026): Convers˜ao de logs brutos do
parˆametros de tr´afego de rede para cria¸c˜ao do Moodle em sequˆencias temporais para an´alise
| dataset CIC-IDS2017. |     |     | de ML. |     |     |     |     |
| -------------------- | --- | --- | ------ | --- | --- | --- | --- |
Anderson & McGrew (2016): Base Chua (2024): Aplica¸c˜ao do algoritmo
matem´atica para identificac¸˜ao de tr´afego Isolation Forest em weblogs.
| automatizado | em tu´neis criptografados |     |          |         |             |        |     |
| ------------ | ------------------------- | --- | -------- | ------- | ----------- | ------ | --- |
|              |                           |     | Schummer | (2024): | “Esqueleto” | A-NIDS |     |
(TLS/HTTPS).
|                 |     |             | com             | metodologias | de avaliac¸˜ao | de acur´acia | e   |
| --------------- | --- | ----------- | --------------- | ------------ | -------------- | ------------ | --- |
|                 |     |             | explicabilidade |              | (SHAP).        |              |     |
| EduardoM.Morale |     | A-NIDSemEAD |                 |              |                | Maiode2026   | 6/1 |

Obrigado!
|     | Eduardo | Maravieski | Morale |     |     |
| --- | ------- | ---------- | ------ | --- | --- |
Eduardo.Maravieski@usp.br
| EduardoM.Morale |     | A-NIDSemEAD |     | Maiode2026 | 7/1 |
| --------------- | --- | ----------- | --- | ---------- | --- |
