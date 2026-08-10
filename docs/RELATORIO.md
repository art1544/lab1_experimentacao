# Laboratório 01 — Características de repositórios populares

**Curso:** Engenharia de Software
**Disciplina:** Laboratório de Experimentação de Software — 6º período (noite)
**Professor:** Danilo Maia
**Integrantes:** `<preencher: nome (@login), nome (@login), nome (@login)>`
**Repositório:** `<preencher>`
**GitHub Projects:** `<preencher>`
**Data da entrega:** `<preencher>`

---

> **Como preencher as seções 3 e 4.** Rode o pipeline completo:
>
> ```bash
> python -m src.pipeline --limit 1000
> ```
>
> O arquivo `results/RESULTADOS.md` sai com todas as tabelas já formatadas e com
> o painel "hipótese × resultado" preenchido. Copie os números de lá para os
> campos marcados com `<...>` abaixo — assim o texto do relatório e os arquivos
> gerados pelos scripts nunca ficam contando histórias diferentes.

---

## 1. Introdução

Sistemas open-source populares concentram atenção desproporcional: são
referência de arquitetura, base de currículo e porta de entrada para
contribuidores novos. Este laboratório investiga o que caracteriza esses
sistemas, a partir dos **1.000 repositórios com maior número de estrelas do
GitHub**.

As sete questões de pesquisa cobrem quatro dimensões: maturidade (idade),
abertura à colaboração (pull requests aceitas), disciplina de entrega (releases
e frequência de atualização) e saúde do processo (razão de issues fechadas),
além do papel da linguagem de programação como fator explicativo.

### 1.1 Hipóteses informais

As hipóteses abaixo foram registradas **antes** da análise dos dados agregados.
Cada uma vem com um critério numérico que a torna verificável — sem esse
critério, qualquer resultado poderia ser lido como confirmação. Os critérios
também estão codificados em `src/analyze.py` (função `build_hypotheses`), o que
faz o veredito ser calculado pelo próprio script, e não escolhido depois.

| RQ | Questão | Hipótese informal | Critério de verificação |
|---|---|---|---|
| **RQ01** | Sistemas populares são maduros/antigos? | **Sim.** Popularidade no GitHub é cumulativa: estrelas só se acumulam com o tempo, e um projeto precisa de anos de exposição para chegar ao topo do ranking. Esperamos poucos projetos recentes. | Idade mediana ≥ 5 anos. |
| **RQ02** | Recebem muita contribuição externa? | **Sim.** Alta visibilidade atrai colaboradores de fora da equipe principal, e projetos desse porte costumam ter processo de contribuição documentado, o que reduz o atrito para quem chega. | Mediana de pull requests aceitas ≥ 500. |
| **RQ03** | Lançam releases com frequência? | **Sim, com ressalva.** Parte relevante dos repositórios mais estrelados é de conteúdo — listas de recursos, roteiros de estudo, coleções de exercícios — e não versiona entregas por não ser software distribuível. Esperamos uma mediana positiva, mas puxada para baixo por esse grupo. | Mediana de releases ≥ 10. |
| **RQ04** | São atualizados com frequência? | **Sim.** Um projeto no topo do ranking tende a ter comunidade ativa; mesmo sem lançamento de versão, há movimentação constante de issues, pull requests e documentação. | Mediana de dias desde a última atualização ≤ 7. |
| **RQ05** | São escritos nas linguagens mais populares? | **Sim.** Esperamos forte concentração nas linguagens do topo do Octoverse, com destaque para JavaScript, TypeScript e Python, que dominam desenvolvimento web e ecossistema de dados. | ≥ 60% dos repositórios em uma das dez linguagens da fonte de referência. |
| **RQ06** | Possuem alto percentual de issues fechadas? | **Sim.** Projetos maduros costumam ter processo de triagem estabelecido e fecham a maior parte das issues — inclusive por inatividade, via automação de *stale bot*, o que infla a razão sem necessariamente indicar resolução. | Razão mediana ≥ 0,80. |
| **RQ07** | Linguagens populares implicam mais contribuição, mais releases e atualização mais frequente? | **Sim para contribuição e atualização; expectativa fraca para releases.** Mais desenvolvedores na linguagem significa mais gente capaz de abrir um pull request. Já versionar entregas depende mais da cultura do ecossistema de pacotes (npm, PyPI, Cargo) do que da popularidade da linguagem em si. | As três medianas do grupo "linguagens populares" mais favoráveis que as do grupo "demais linguagens". |

## 2. Metodologia

### 2.1 Seleção da amostra

A amostra é composta pelos 1.000 repositórios públicos com maior número de
estrelas do GitHub, obtidos pela API GraphQL (v4) com a expressão de busca:

```
stars:>1000 sort:stars-desc
```

O corte por estrelas apenas reduz o espaço de busca; a ordenação decrescente
garante que os 1.000 primeiros resultados sejam exatamente os 1.000 mais
populares. O tamanho da amostra não é arbitrário: **a API de busca do GitHub
devolve no máximo 1.000 resultados por expressão de busca**, então esse é
também o teto do que uma consulta única consegue alcançar.

### 2.2 Coleta

A coleta é feita por script próprio do grupo, conforme exige o enunciado:
**nenhuma biblioteca de terceiros que consulte a API do GitHub foi utilizada**.
O cliente (`src/github_client.py`) é escrito sobre a biblioteca padrão do
Python (`urllib.request`) e cuida de autenticação por token, envio do documento
GraphQL e tratamento de falhas. `pandas`, `matplotlib` e `numpy` aparecem
apenas na etapa de análise, sobre dados já coletados.

Uma única consulta traz todas as métricas das sete questões, evitando o
descasamento temporal que apareceria se cada métrica fosse buscada em um
momento diferente. O mapeamento entre campo e questão está documentado no
cabeçalho de `src/queries.py`:

| Questão | Campo GraphQL |
|---|---|
| RQ01 | `createdAt` |
| RQ02 | `pullRequests(states: MERGED) { totalCount }` |
| RQ03 | `releases { totalCount }` |
| RQ04 | `updatedAt` (principal) e `pushedAt` (robustez) |
| RQ05 e RQ07 | `primaryLanguage { name }` |
| RQ06 | `issues { totalCount }` e `issues(states: CLOSED) { totalCount }` |

Três decisões de engenharia merecem registro:

1. **Paginação por cursor, 25 repositórios por requisição.** A API aceita até
   100, mas consultas com muitos campos aninhados estouram o tempo limite do
   servidor nesse volume. Quando ainda assim ocorre falha, o script reduz o
   tamanho da página pela metade e tenta de novo.
2. **Gravação incremental com checkpoint.** Cada página é escrita em disco
   assim que chega, junto do cursor atual. Uma coleta interrompida continua de
   onde parou (`--resume`), sem repetir requisições já consumidas do orçamento.
3. **Nova tentativa com espera exponencial** para erros 5xx, tempo limite e
   limite secundário de requisições, respeitando o cabeçalho `Retry-After`
   quando o servidor o envia.

### 2.3 Métricas derivadas

| Métrica | Cálculo |
|---|---|
| Idade (RQ01) | `(instante da coleta − createdAt)`, em anos de 365,25 dias |
| Dias desde a atualização (RQ04) | `(instante da coleta − updatedAt)`, em dias |
| Razão de issues fechadas (RQ06) | `issues fechadas ÷ total de issues` |
| Releases por ano | `total de releases ÷ idade em anos` |
| Pull requests aceitas por ano | `pull requests aceitas ÷ idade em anos` |

As duas últimas não são exigidas pelo enunciado. Elas entram porque o total
absoluto confunde intensidade com longevidade: um projeto de 15 anos com 150
releases não é mais disciplinado que um de 2 anos com 40 — normalizar pelo
tempo de vida separa "muito" de "há muito tempo".

### 2.4 Tratamento de valores ausentes

| Situação | Tratamento | Justificativa |
|---|---|---|
| Repositório sem nenhuma issue | Excluído do cálculo da RQ06 | A razão não está definida. Imputar 0 empurraria a mediana artificialmente para baixo e inventaria um dado que não existe. |
| Repositório sem linguagem primária declarada | Mantido, com o rótulo `Não informada` | É informação real (repositórios só de Markdown ou só de dados). Removê-los esconderia um grupo relevante da RQ05. |
| Repositório sem releases | Mantido com valor 0 | Zero release é um resultado legítimo, não um dado faltante. |

### 2.5 Escolha das medidas estatísticas

A **mediana** é a medida central principal em todas as questões. As
distribuições envolvidas são fortemente assimétricas à direita — alguns poucos
repositórios acumulam dezenas de milhares de pull requests —, e nesse cenário a
média é puxada pelos extremos e deixa de representar o repositório típico. A
média aparece nas tabelas apenas como contraste: a distância entre média e
mediana é, ela própria, uma medida de quão concentrada está a distribuição.

Na RQ07, a comparação entre grupos usa o **teste de Mann-Whitney** (não
paramétrico, sem pressuposto de normalidade) acompanhado do **delta de Cliff**
como tamanho de efeito. O valor-p indica se a diferença é distinguível de
acaso; o delta indica se ela é grande o suficiente para importar. Com amostras
de centenas de repositórios, diferenças minúsculas alcançam significância
estatística sem ter significância prática — por isso as duas medidas andam
juntas. Ambos os cálculos estão em `src/nonparametric.py`.

### 2.6 Fonte de "linguagens mais populares"

Referência adotada para as RQ05 e RQ07, mantida a mesma em todo o laboratório:

> **GitHub Octoverse 2024 — The state of open source and rise of AI in 2024.**
> <https://github.blog/news-insights/octoverse/octoverse-2024/>
> Critério: top 10 linguagens por número de contribuidores em repositórios do
> GitHub. Consultado em `<preencher a data de consulta do grupo>`.

**Top 10 de referência:** Python, JavaScript, TypeScript, Java, C#, C++, PHP,
Shell, C, Go.

O Octoverse foi escolhido em vez do TIOBE porque mede uso **dentro da própria
plataforma de onde a amostra é extraída**. O TIOBE estima popularidade por
volume de buscas na web, uma população diferente da que produz repositórios no
GitHub; usá-lo compararia coisas que não se correspondem. A lista está em
`data/reference/linguagens_populares.json` — trocar a fonte é trocar esse
arquivo e rodar a análise de novo.

### 2.7 Validação dos dados

Antes de integrar a coleta, cada integrante validou os campos da sua parte em
uma amostra de 5 a 10 repositórios (`python -m src.validate_sample`),
conferindo os valores contra a página do repositório no GitHub. O script também
verifica invariantes que precisam valer sempre:

- pull requests aceitas nunca superam o total de pull requests;
- issues fechadas mais abertas igualam o total de issues;
- a razão de issues fechadas fica entre 0 e 1;
- a data de atualização nunca é anterior à de criação;
- todas as datas são anteriores ao instante da coleta.

### 2.8 Limitações

1. **Estrelas são uma métrica imperfeita de popularidade.** Medem visibilidade
   acumulada, não uso, qualidade ou importância técnica. Repositórios de
   conteúdo educacional aparecem no topo ao lado de infraestrutura crítica.
2. **`updatedAt` é sensível a eventos de metadados.** Um comentário em issue ou
   uma mudança de descrição atualiza o campo sem que haja alteração de código.
   Por isso `pushedAt` é reportado junto, como verificação de robustez.
3. **A razão de issues fechadas não distingue resolução de abandono.** Muitos
   projetos usam automação que fecha issues inativas, o que infla a métrica.
4. **Corte transversal, não série temporal.** Os dados são uma fotografia do
   instante da coleta e não permitem afirmar tendência.
5. **Viés de sobrevivência.** A amostra só contém projetos que deram certo o
   suficiente para chegar ao topo. Nada aqui pode ser lido como "o que faz um
   projeto ter sucesso" — não há grupo de comparação de projetos que fracassaram.

## 3. Resultados

**Repositórios analisados:** `<preencher>` · **Data da coleta:** `<preencher>`

> Tabelas completas em `results/tables/`, figuras em `results/figures/` e a
> versão já formatada de tudo em `results/RESULTADOS.md`.

### 3.1 Visão geral

| RQ | Métrica | n | Ausentes | 1º quartil | **Mediana** | 3º quartil | Média |
|---|---|---:|---:|---:|---:|---:|---:|
| RQ01 | Idade (anos) | | | | | | |
| RQ02 | Pull requests aceitas | | | | | | |
| RQ03 | Total de releases | | | | | | |
| RQ04 | Dias desde a atualização | | | | | | |
| RQ06 | Razão de issues fechadas | | | | | | |

### 3.2 RQ01 — Idade dos repositórios

`<preencher: idade mediana, percentual com 5 anos ou mais, distribuição por faixa>`

![Distribuição da idade](../results/figures/rq01_idade.png)

### 3.3 RQ02 — Pull requests aceitas

`<preencher: mediana, média, máximo, mediana por ano de vida>`

![Pull requests aceitas](../results/figures/rq02_pull_requests.png)

### 3.4 RQ03 — Total de releases

`<preencher: mediana, percentual sem nenhuma release, mediana de releases por ano>`

![Releases](../results/figures/rq03_releases.png)

### 3.5 RQ04 — Tempo até a última atualização

`<preencher: mediana em dias, percentual atualizado na última semana e no último mês, e o mesmo por pushedAt>`

![Atualização](../results/figures/rq04_atualizacao.png)

### 3.6 RQ05 — Linguagem primária

`<preencher: percentual em linguagens do top 10, linguagens mais frequentes, percentual sem linguagem declarada>`

![Linguagens](../results/figures/rq05_linguagens.png)

### 3.7 RQ06 — Razão de issues fechadas

`<preencher: razão mediana, percentual acima de 0,80 e de 0,90, quantos repositórios ficaram de fora>`

![Issues fechadas](../results/figures/rq06_issues.png)

### 3.8 RQ07 — Efeito da linguagem

`<preencher: tabela comparativa entre linguagens do top 10 e demais, com mediana por grupo, valor-p e delta de Cliff>`

![RQ07 por linguagem](../results/figures/rq07_por_linguagem.png)

![RQ07 populares × demais](../results/figures/rq07_populares_vs_demais.png)

## 4. Discussão — hipótese × resultado

> Preencha a coluna de veredito a partir do painel gerado em
> `results/RESULTADOS.md`. **Hipótese refutada não é erro de execução**: o que
> vale nota é a explicação de por que a expectativa não se sustentou.

| RQ | Hipótese | Observado | Veredito |
|---|---|---|---|
| RQ01 | Idade mediana ≥ 5 anos | | |
| RQ02 | ≥ 500 pull requests aceitas | | |
| RQ03 | ≥ 10 releases | | |
| RQ04 | ≤ 7 dias desde a atualização | | |
| RQ05 | ≥ 60% em linguagens do top 10 | | |
| RQ06 | Razão ≥ 0,80 | | |
| RQ07 | Populares melhores nas três métricas | | |

### 4.1 Análise por questão

**RQ01.** `<preencher>`

**RQ02.** `<preencher>`

**RQ03.** `<preencher>` — pontos que vale investigar ao escrever: qual a
participação de repositórios de conteúdo (listas, roteiros de estudo) entre os
que não têm nenhuma release, e se a normalização por ano de vida muda a leitura.

**RQ04.** `<preencher>` — comparar o resultado por `updatedAt` com o obtido por
`pushedAt`: se os dois divergirem bastante, boa parte da "atualização" observada
é movimentação de metadados, não de código.

**RQ05.** `<preencher>` — vale comentar as linguagens que aparecem com força na
amostra mas estão fora do top 10 da referência, e o que isso diz sobre a
diferença entre "linguagem popular entre desenvolvedores" e "linguagem de
projetos populares".

**RQ06.** `<preencher>` — considerar o efeito da automação de fechamento por
inatividade sobre a métrica.

**RQ07.** `<preencher>` — separar dois níveis de leitura: a diferença é
estatisticamente distinguível de acaso (valor-p) e a diferença é grande o
bastante para importar (delta de Cliff)? Com centenas de repositórios por grupo,
as duas respostas podem não coincidir.

### 4.2 Síntese

`<preencher: 2 a 3 parágrafos amarrando as sete questões — que retrato do
repositório popular típico emerge do conjunto e quais expectativas do grupo o
dado não sustentou>`

## 5. Configuração do processo

Documentação completa em [`PROCESSO_KANBAN.md`](PROCESSO_KANBAN.md).

**Repositório:** `<preencher>`
**GitHub Projects:** `<preencher>`

### 5.1 Colunas do quadro

O campo `Status` do Project define seis colunas:

`Backlog → To Do → Doing → Review → Done → Blocked`

`Blocked` foi acrescentada ao mínimo exigido para separar trabalho impedido de
trabalho em andamento: uma tarefa parada por dependência externa não consome
capacidade do time e não deve ocupar vaga em `Doing`.

### 5.2 Política de WIP

**Limite: 3 cartões simultâneos em `Doing`** — um por integrante.

Acima de 3, alguém começaria uma segunda tarefa antes de terminar a primeira,
que é o comportamento que o Kanban existe para impedir: trabalho pela metade não
entrega valor, atrasa a revisão dos colegas e mascara impedimentos. Abaixo de 3,
um integrante ficaria ocioso — o laboratório divide as questões de pesquisa em
três frentes independentes, então há trabalho paralelo real disponível.

O limite está configurado nativamente na coluna `Doing` do Project e é
verificado a cada fechamento de sprint pelo script de snapshot, que emite alerta
quando o número de cartões o ultrapassa.

### 5.3 Rastreabilidade

- Todo cartão é uma Issue de verdade — nenhum rascunho, para que tudo seja
  rastreável pela API.
- Toda Issue tem responsável no campo *Assignee*.
- Todo commit referencia o número da Issue: `#12 implementa consulta GraphQL`.
- Os cartões se movem conforme o trabalho acontece, não retroativamente.

### 5.4 Snapshots de sprint

Ao fim de cada sprint, `python -m src.project_snapshot` exporta os itens do
Project e seu status atual para CSV. Como o GitHub Projects não guarda histórico
de mudança de coluna consultável pela API, a série acumulada desses arquivos faz
esse papel e será a base de dados dos Laboratórios 04 e 05.

| Sprint | Arquivo | Data |
|---|---|---|
| Lab01S01 | `<preencher>` | `<preencher>` |
| Lab01S02 | `<preencher>` | `<preencher>` |
| Lab01S03 | `<preencher>` | `<preencher>` |

### 5.5 Quadro ao final do laboratório

`<inserir o print em docs/imagens/board-lab01.png e referenciar aqui>`

![Quadro do grupo ao final do Lab01](imagens/board-lab01.png)

## 6. Reprodutibilidade

```bash
# 1. Ambiente
python -m venv .venv
.venv\Scripts\activate          # Windows
pip install -r requirements.txt

# 2. Credencial
copy .env.example .env          # e preencher com o token pessoal

# 3. Validação em amostra pequena
python -m src.validate_sample --tamanho 8

# 4. Pipeline completo
python -m src.pipeline --limit 1000

# 5. Snapshot do quadro
python -m src.project_snapshot --owner DONO --number NUMERO --sprint Lab01S03
```

## 7. Referências

- GitHub. *GraphQL API — Reference.* <https://docs.github.com/en/graphql>
- GitHub. *Octoverse 2024 — The state of open source and rise of AI in 2024.*
  <https://github.blog/news-insights/octoverse/octoverse-2024/>
- MANN, H. B.; WHITNEY, D. R. On a test of whether one of two random variables
  is stochastically larger than the other. *Annals of Mathematical Statistics*,
  v. 18, n. 1, p. 50–60, 1947.
- ROMANO, J. et al. Appropriate statistics for ordinal level data. *Annual
  Meeting of the Florida Association of Institutional Research*, 2006.
