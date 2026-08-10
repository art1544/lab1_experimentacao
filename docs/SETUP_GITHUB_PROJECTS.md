# Passo a passo — criação do quadro e das Issues

Roteiro para deixar a Parte 2 do laboratório funcionando do zero. Ao final você
terá: repositório do grupo, Project v2 com as colunas e o limite de WIP, as
Issues do Lab01 criadas com responsáveis e o primeiro snapshot exportado.

As decisões de processo (por que essas colunas, por que WIP 3) estão em
[`PROCESSO_KANBAN.md`](PROCESSO_KANBAN.md). Aqui é só a operação.

---

## 1. Token de acesso

1. Acesse <https://github.com/settings/tokens> e gere um **token clássico**.
2. Marque os escopos:
   - `public_repo` — leitura dos repositórios públicos (Parte 1);
   - `read:project` — leitura do Projects (snapshots);
   - `project` — escrita no Projects (apenas se for usar `src.bootstrap_issues`).
3. Na raiz do projeto, copie `.env.example` para `.env` e cole o token:

   ```
   GITHUB_TOKEN=ghp_xxxxxxxxxxxxxxxxxxxx
   ```

`.env` já está no `.gitignore`. **Nunca faça commit do token.** Se ele vazar,
revogue imediatamente na mesma página e gere outro.

## 2. Repositório do grupo

Crie um repositório público (por exemplo `lab-les-2026-1`) e suba este projeto.
Um único repositório atende todos os laboratórios do semestre; cada laboratório
vira uma pasta ou uma tag.

## 3. Criar o Project (v2)

1. No perfil do dono do repositório, vá em **Projects → New project**.
2. Escolha o template **Board** e dê um nome (ex.: `LES 2026/1 — Laboratórios`).
3. Em **Settings → Manage access**, adicione os outros dois integrantes como
   *Admin* ou *Write*.
4. Em **Settings**, vincule o repositório do grupo ao Project.
5. Anote o número do Project — é o último trecho da URL:
   `https://github.com/users/DONO/projects/3` → o número é `3`.

## 4. Configurar as colunas

O campo `Status` já vem com `Todo / In Progress / Done`. Ajuste para as seis
colunas do grupo:

1. Abra a visão *Board*, clique em qualquer cartão e depois no campo `Status`.
2. Em **Edit field**, renomeie e acrescente as opções, nesta ordem:

   ```
   Backlog → To Do → Doing → Review → Done → Blocked
   ```

3. Salve. As colunas do quadro passam a refletir exatamente essa ordem.

## 5. Configurar o limite de WIP

Na visão *Board*, clique nos três pontos do cabeçalho da coluna **Doing** →
**Set limit** → `3` → salvar. A coluna passa a indicar visualmente quando o
limite é ultrapassado.

O número escolhido e sua justificativa estão em
[`PROCESSO_KANBAN.md`](PROCESSO_KANBAN.md#2-limite-de-trabalho-em-andamento-wip).

## 6. Criar as Issues do Lab01

### Opção A — pelo script (recomendada)

O backlog do laboratório já está pronto em
[`backlog_lab01.json`](backlog_lab01.json), com as tarefas divididas entre os
três integrantes.

1. Abra o arquivo e substitua os marcadores `integrante-a`, `integrante-b` e
   `integrante-c` pelos logins reais do GitHub.
2. Garanta que os três sejam colaboradores do repositório (só assim podem
   receber atribuição).
3. Simule primeiro — o script não escreve nada sem `--aplicar`:

   ```bash
   python -m src.bootstrap_issues --repo DONO/REPOSITORIO --project NUMERO
   ```

   Ele confere se os logins existem, se as colunas do backlog batem com as do
   Project, se os rótulos existem e se há Issue duplicada.

4. Resolvidos os avisos, crie de verdade:

   ```bash
   python -m src.bootstrap_issues --repo DONO/REPOSITORIO --project NUMERO --aplicar
   ```

Cada tarefa vira uma Issue com responsável, é adicionada ao Project e já
posicionada na coluna indicada no backlog.

> Os rótulos usados no backlog (`lab01`, `sprint-1`, `sprint-2`, `sprint-3`,
> `coleta`, `analise`, `documentacao`, `processo`) precisam existir no
> repositório. Crie-os em **Issues → Labels**; os que faltarem são apenas
> ignorados, sem interromper a criação.

### Opção B — manualmente

Crie cada Issue pela interface (**Issues → New issue**), preencha o *Assignee*,
e em **Projects** no painel lateral adicione ao Project do grupo. Use o
`backlog_lab01.json` como lista de referência dos títulos e descrições.

## 7. Trabalhar durante a sprint

- Puxe um cartão de `To Do` para `Doing` **quando começar**, respeitando o
  limite de 3.
- Faça commits referenciando o número da Issue:

  ```bash
  git commit -m "#7 adiciona paginacao a consulta GraphQL"
  ```

  O GitHub vincula o commit à Issue automaticamente.
- Ao terminar, mova para `Review` e peça a conferência de outro integrante.
- Depois de aprovado, mova para `Done`.

## 8. Fechar a sprint com um snapshot

No último dia da sprint, antes da entrega:

```bash
python -m src.project_snapshot --owner DONO --number NUMERO --sprint Lab01S01
```

Isso gera:

- `data/snapshots/AAAA-MM-DD_lab01s01.csv` — a fotografia daquela sprint;
- `data/snapshots/historico_snapshots.csv` — o acumulado de todas as sprints;
- `data/snapshots/AAAA-MM-DD_diagnostico.json` — verificação de rascunhos,
  Issues sem responsável e limite de WIP.

O script também imprime a distribuição por coluna no terminal. Faça commit dos
arquivos gerados: eles são a base de dados dos Laboratórios 04 e 05, e o GitHub
não guarda esse histórico de forma consultável pela API.

## 9. Print do quadro

Ao final do laboratório, tire uma captura da visão *Board* mostrando as colunas,
o indicador de limite em `Doing`, os cartões distribuídos e os responsáveis.
Salve em `docs/imagens/board-lab01.png` e referencie no relatório.

---

## Problemas comuns

| Sintoma | Causa provável | Solução |
|---|---|---|
| `HTTP 401: token invalido ou expirado` | Token errado, expirado ou revogado | Gere outro em <https://github.com/settings/tokens> e atualize o `.env` |
| `Project numero N nao encontrado` | Número errado, ou token sem escopo de Projects | Confira o número na URL e marque `read:project` (e `project`, para escrita) |
| `login 'X' nao pode receber atribuicao` | A pessoa não é colaboradora do repositório | **Settings → Collaborators → Add people** |
| `HTTP 403` na coleta | Limite de requisições atingido | Aguarde a renovação da janela; o horário aparece no campo `renova_em` do log |
| Coleta interrompida no meio | Rede instável ou timeout | Rode de novo com `--resume`: ela continua do último checkpoint |
