# Configuração do processo — GitHub Projects (v2)

> Documento da Parte 2 do Laboratório 01. Descreve como o quadro do grupo está
> configurado e quais regras o time se compromete a seguir até o final do
> semestre. É a fonte que a seção "Configuração do processo" do relatório final
> resume.

**Repositório:** `<preencher: https://github.com/DONO/REPOSITORIO>`
**GitHub Projects:** `<preencher: https://github.com/users/DONO/projects/NUMERO>`
**Integrantes:** `<preencher: nome (@login), nome (@login), nome (@login)>`

---

## 1. Colunas do quadro

O campo `Status` do Project define as colunas. São seis, uma a mais que o
mínimo exigido, porque separamos "pronto para começar" de "aguardando decisão":

| # | Coluna | O que significa | Critério para sair da coluna |
|---|---|---|---|
| 1 | **Backlog** | Tarefa identificada, ainda não priorizada para a sprint corrente. | Foi escolhida no planejamento da sprint. |
| 2 | **To Do** | Priorizada para a sprint, com responsável definido e escopo entendido. | Alguém começou a trabalhar nela. |
| 3 | **Doing** | Em desenvolvimento agora. **Sujeita ao limite de WIP.** | Existe código/texto pronto e enviado ao repositório. |
| 4 | **Review** | Aguardando conferência de outro integrante (revisão de código ou de texto). | Um integrante que não é o autor aprovou. |
| 5 | **Done** | Concluída, revisada e integrada à branch principal. | — (estado final) |
| 6 | **Blocked** | Impedida por algo externo (indisponibilidade da API, dependência de outra tarefa, dúvida com o professor). | O impedimento foi resolvido; volta para `Doing`. |

`Blocked` existe para não poluir a leitura do limite de WIP: uma tarefa parada
por causa de um bloqueio externo não está consumindo a capacidade de trabalho
do time e não deveria ocupar uma vaga em `Doing`.

## 2. Limite de trabalho em andamento (WIP)

**Limite adotado: 3 cartões simultâneos na coluna `Doing`.**

### Justificativa

O grupo é um trio e as sprints são semanais, com desenvolvimento individual
entre os encontros. Três é o número que equilibra as duas falhas possíveis:

- **Acima de 3** (por exemplo, 5 ou sem limite): permitiria que um integrante
  começasse uma segunda tarefa antes de terminar a primeira. É exatamente o
  comportamento que o Kanban tenta impedir — trabalho parcialmente feito não
  entrega valor, atrasa a revisão dos colegas e esconde impedimentos, porque a
  pessoa "segue trabalhando em outra coisa" em vez de resolver o bloqueio.
- **Abaixo de 3** (por exemplo, 2): com três pessoas trabalhando em paralelo,
  alguém ficaria sem cartão disponível e ocioso. O laboratório já divide as RQs
  em três frentes independentes (ver seção 4), então há trabalho paralelo real
  a ser feito.

Ou seja: **um cartão em andamento por integrante**. A regra é fácil de checar
visualmente e alinha o limite à capacidade real do time.

### Como o limite é aplicado e verificado

1. **Configuração no GitHub:** o Project v2 aceita limite de WIP nativo na
   visão *Board* — abra a visão, clique nos três pontos da coluna `Doing`,
   escolha *Set limit* e informe `3`. Ao ultrapassar, a coluna fica destacada.
2. **Regra de time:** quem quiser puxar um novo cartão com `Doing` cheio deve
   primeiro ajudar a destravar um cartão que já está lá (revisar, parear ou
   assumir), em vez de abrir mais uma frente.
3. **Verificação automática:** o script de snapshot confere o limite a cada
   execução e avisa quando ele é estourado:

   ```bash
   python -m src.project_snapshot --owner DONO --number NUMERO --sprint Lab01S02
   ```

   O valor de referência está em `WIP_LIMIT`, no arquivo `src/project_snapshot.py`.
   Se o grupo mudar a política, mude também essa constante para que a
   verificação continue coerente com o quadro.

## 3. Regras de uso do quadro

Estas regras vêm direto dos critérios de avaliação do enunciado:

1. **Todo cartão é uma Issue de verdade.** Rascunhos (*draft issues*) não são
   rastreáveis pela API e, portanto, não contam. O script de snapshot marca
   qualquer rascunho encontrado como ponto de atenção.
2. **Toda Issue tem responsável** preenchido no campo *Assignee*.
3. **Todo commit referencia a Issue** correspondente pelo número, no início da
   mensagem:

   ```
   git commit -m "#12 implementa paginacao da consulta GraphQL"
   ```

   A correção do professor parte do quadro: commit sem essa referência não é
   considerado, mesmo estando no repositório.
4. **Os cartões se movem conforme o trabalho acontece**, não no fim da sprint.
   Mover tudo para `Done` na véspera da entrega descaracteriza o histórico e é
   penalizado explicitamente.
5. **Snapshot ao fim de cada sprint**, antes da entrega, com o rótulo da sprint:

   ```bash
   python -m src.project_snapshot --owner DONO --number NUMERO --sprint Lab01S01
   ```

   Os arquivos ficam em `data/snapshots/` e são versionados — eles são a base
   de dados dos Laboratórios 04 e 05.

## 4. Divisão do trabalho no trio

O enunciado sugere dividir as questões de pesquisa em três frentes, uma por
integrante, para viabilizar desenvolvimento individual semanal:

| Integrante | Questões de pesquisa | Campos da consulta sob sua responsabilidade |
|---|---|---|
| **A** — `<login>` | RQ01 e RQ02 | `createdAt`, `pullRequests(states: MERGED)` |
| **B** — `<login>` | RQ03 e RQ04 | `releases`, `updatedAt`, `pushedAt` |
| **C** — `<login>` | RQ05, RQ06 e RQ07 | `primaryLanguage`, `issues` (total e fechadas), segmentação por linguagem |

Cada integrante, em Issue própria:

- implementa a extração dos seus campos;
- valida numa amostra de 5 a 10 repositórios com
  `python -m src.validate_sample --tamanho 8`;
- escreve a hipótese informal das suas RQs (entra na seção 1 do relatório);
- só então integra ao script único do grupo.

Tarefas mecânicas e compartilhadas (paginação, montagem do CSV, configuração do
quadro) podem ficar com qualquer integrante, desde que também virem Issue com
responsável.

## 5. Anexo obrigatório do relatório

O relatório final precisa incluir um **print do quadro** ao final do
laboratório, mostrando o fluxo completo do Lab01 e o limite de WIP em uso.
Salve a imagem em `docs/imagens/board-lab01.png` e referencie-a na seção
"Configuração do processo" do `docs/RELATORIO.md`.

Uma captura útil mostra, ao mesmo tempo: as seis colunas, o indicador de limite
na coluna `Doing`, cartões distribuídos entre colunas diferentes (e não todos em
`Done`) e os avatares dos responsáveis nos cartões.
