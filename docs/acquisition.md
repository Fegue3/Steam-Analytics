# Recolha dos dados

Etapa **Data** do enunciado. Código em [`src/acquisition/`](../src/acquisition/):

| Ficheiro | O quê |
|---|---|
| `api.py` | Clientes HTTP partilhados: cache, retentativas, rate limit e logging |
| `classification.py` | Regras que atribuem uma categoria a cada jogo |
| `selection.py` | Seletor dos 500 jogos: gera `config/games.csv` (correu uma vez, antes da recolha) |
| `common.py` | Utilitários dos coletores: lista de jogos, JSONL, logs e anti-duplicados |
| `players.py` | Recolha horária de jogadores |
| `store.py` | Recolha horária da loja: preço, desconto e resumo das avaliações |
| `daily.py` | Recolha diária da ficha da loja e do SteamSpy |

Os brutos (JSONL) e os logs ficam na branch `data`, o data lake do projeto.

## Seleção dos jogos

Todos os comandos correm **na raiz do repositório**.

```bash
python3 -m unittest discover -s tests -v   # testes offline (sem internet)
python3 -m src.acquisition.selection                # gera config/games.csv
```

O resultado é **`config/games.csv`**, a lista que as recolhas usam:

```
appid,name,category,selection_date_utc
730,Counter-Strike 2,competitive,2026-10-18T18:52:31+00:00
570,Dota 2,competitive,2026-10-18T18:52:31+00:00
```

O seletor só grava se a lista estiver completa (100 jogos por categoria, sem AppIDs repetidos, todos com nome) e se nenhuma fonte tiver falhado. Caso contrário termina com código 2 e **não toca** na lista anterior. O resumo de cada execução (elegíveis por categoria, jogadores mínimo e mediano, rejeições por motivo) fica em `logs/selection.log`.

Demora **~1,5 min sem cache** e **~15 s com cache** (`data/cache/`: 24 h para listas e loja, 1 h para jogadores).

**A lista é uma fotografia da hora em que corre** (`selection_date_utc`): o ranking usa os jogadores desse momento. A versão oficial gera-se logo antes da recolha e o commit dessa versão fica como referência.

## Como funciona

| Passo | Fonte | O quê |
|---|---|---|
| 1. Descoberta | SteamSpy `tag`/`genre` (~42 listas) + Steam `ISteamChartsService/GetMostPlayedGames` | União (OU) das listas das categorias. O TOP 100 oficial cobre jogos que faltam no SteamSpy (p.ex. Dota 2) |
| 2. Pool | — | Remove exclusões manuais, DLC/demos/OST pelo nome e jogos com CCU de ontem < 50 |
| 3. Detalhes | Steam `IStoreBrowseService/GetItems` (lotes de 200) + `IStoreService/GetTagList` | Etiquetas **com peso**, funcionalidades declaradas (Online PvP, Online Co-op…), editora, preço, tipo (jogo/software) e nome atual |
| 4. Classificação | `src/acquisition/classification.py` | **Uma** categoria principal por jogo (regras abaixo). Remove software/companheiros de ecrã e jogos com CCU de ontem < 100 |
| 5. Jogadores | Steam `ISteamUserStats/GetNumberOfCurrentPlayers` (6 em paralelo) | Jogadores **agora** para todos os elegíveis, com a **mesma fonte que a recolha horária vai usar**. Jogos sem resposta (p.ex. Deadlock, 404) ficam de fora, porque não seria possível recolhê-los |
| 6. Escolha | — | **TOP 100 por jogadores atuais** em cada categoria |

### Regras de classificação (`config/categories.json`)

As categorias combinam etiquetas com **OU**: basta uma (p.ex. Strategy **ou** Simulation **ou** City Builder). Mas ter a etiqueta não chega, porque qualquer jogo pode ter uma etiqueta com 3 votos. Ela tem de estar entre as **5 mais votadas** do jogo. Etiquetas genéricas (Strategy, Simulation, Co-op, Online Co-Op, Survival, Automobile Sim) só contam no **top 4**.

1. **Etiquetas dominantes**:
   - `competitive`: PvP, Competitive, eSports, MOBA, Battle Royale, Hero/Arena/Extraction Shooter, Fighting. Tem **prioridade**: PUBG tem "Survival" como 1.ª etiqueta mas é competitivo. FPS sozinho não conta (Half-Life não é competitivo).
   - `strategy_sim` e `survival_coop`: ganha a etiqueta mais bem posicionada. Jogos de desporto (1.ª etiqueta "Sports") não contam como simulação.
2. **Sem etiqueta dominante**, por esta ordem:
   1. `competitive`: declara Online PvP/PvP na loja **e** tem, no top 5, uma etiqueta de tiro/combate **e** uma de multijogador (THE FINALS, Call of Duty/Warzone, Battlefield 6, Destiny 2).
   2. `aaa`: editora da lista + jogo pago + sem "Indie" no top 5. **É um proxy**, não uma classe oficial.
   3. `indie`: género Indie (lista `genre:Indie` do SteamSpy, declarado pelo programador) ou etiqueta Indie no top 5, e editora fora da lista de grandes editoras.
   4. `survival_coop`: declara Online Co-op **e** tem etiqueta de co-op no top 10 (Warframe).
3. Jogos que não encaixam em nenhuma (Path of Exile 2, AION 2, Garry's Mod, ...) ficam de fora.

**Consequência a declarar no relatório:** `aaa` e `indie` não incluem jogos de estratégia, sobrevivência ou competitivos (Valheim conta como `survival_coop`, Civilization como `strategy_sim`, Battlefield 6 como `competitive`).

### Revisão manual

Para retirar um jogo, acrescenta-se `appid,reason` a `config/exclusions.csv` e volta-se a correr (com cache, é rápido). As exclusões atuais (VRChat, treinadores de pontaria, …) estão lá com o motivo.

## Utilização responsável e limites

- Cache em disco; ≥1,1 s entre pedidos SteamSpy; ≥0,5 s entre lotes da loja; no máximo 6 pedidos simultâneos de jogadores (~1700 por seleção, muito abaixo da quota diária de 100 000).
- Retentativas só para 429/5xx, respeitando `Retry-After`; os 4xx não são repetidos.
- Sem scraping de HTML, sem proxies, sem contornar bloqueios.
- A amostra é intencional (TOP 100 por jogadores de cada categoria) e não representa o catálogo da Steam.

Fontes: [SteamSpy API](https://steamspy.com/api.php), [Steam Web API — ISteamUserStats](https://partner.steamgames.com/doc/webapi/ISteamUserStats), [IStoreBrowseService](https://steamapi.xpaw.me/#IStoreBrowseService), [ISteamChartsService](https://steamapi.xpaw.me/#ISteamChartsService).

## Recolha automática

Os coletores leem a lista congelada em `config/games.csv` e escrevem uma
linha JSONL por execução em `data/raw/`, com logs em `data/logs/`:

```bash
python3 -m src.acquisition.players --out data --limit 10
python3 -m src.acquisition.store --out data --limit 10
python3 -m src.acquisition.daily --out data --limit 10
```

`players` e `store` são horários; `store` guarda também
o número de reviews e a percentagem positiva que a Steam mostra.
`daily` recolhe diariamente a ficha de cada jogo na loja (nome,
publisher, developer, tags, lançamento, plataformas, línguas) e as
estimativas do SteamSpy. Os coletores
distinguem respostas válidas com zero, respostas sem dados e erros
persistentes. Não guardam textos, autores ou identificadores de utilizadores
de reviews.

Os workflows em `.github/workflows/` correm a partir da `main`, fazem checkout
do código e da branch órfã `data`, e publicam apenas os JSONL e logs na
branch `data`. O desenvolvimento deve ser feito numa branch normal, como
`feature/data-collection`; a `data` não deve ser editada manualmente.

O período de recolha dos crons é definido pelas variáveis do repositório
`COLLECT_START` e `COLLECT_END` (Settings > Secrets and variables > Actions >
Variables), em UTC no formato `2026-10-20T00:00:00Z`; o início é incluído e o
fim excluído. Fora desse período os runs agendados terminam sem recolher. Os
runs manuais (`workflow_dispatch` sem `scheduled`) ignoram o período, e os runs
agendados só recolhem no repositório `Fegue3/Steam-Analytics`.

Como o cron do GitHub atrasa ou salta execuções, os workflows são disparados
pelo cron-job.org através da API do GitHub. Os crons do GitHub (cinco tentativas
por hora e três por dia) ficam como reserva; só a primeira execução recolhe, as
restantes terminam sem duplicar dados. Ver a secção seguinte.

## Agendamento

O `schedule` do GitHub Actions funciona em regime de "melhor esforço": as
execuções podem atrasar horas ou nem chegar a correr. Por isso os workflows
são disparados pelo [cron-job.org](https://cron-job.org), que chama a API do
GitHub à hora exata (ver abaixo). Os crons do GitHub ficam ativos como reserva.

### Histórico

- **19/10/2026:** um cron por hora. As recolhas das 01:17 e 02:17 UTC de 20/10
  nunca foram lançadas e a diária das 18:40 UTC arrancou às 22:37 UTC.
- **20/10/2026:** cinco crons por hora e três por dia. Mesmo assim, o GitHub
  não lançou nenhum run em 12 das 20 horas entre as 00h e as 19h UTC (01, 02,
  04 a 07, 10 a 13, 16 e 17) e as diárias das 05:40 e 12:40 UTC arrancaram às
  10:23 e 17:31 UTC. Mais crons do GitHub não resolvem o problema.
- **20/10/2026, 20:30 UTC:** o disparo passou a ser feito pelo cron-job.org. Os
  dados de 20/10, incompletos, foram removidos da branch `data` e o teste de 48
  horas foi reiniciado para 21/10/2026 00:00 UTC a 23/10/2026 00:00 UTC.

### Crons do GitHub (reserva)

Há várias tentativas por hora e por dia, e só a primeira que chega recolhe:

| Workflow | Crons do GitHub (UTC) |
|---|---|
| `collect_hourly.yml` | minutos 7, 17, 29, 41 e 53 de cada hora |
| `collect_daily.yml` | 05:40, 12:40 e 18:40 |

Não há dados duplicados: a recolha horária não recolhe se já existir uma
recolha com dados nessa hora UTC (`collected_this_hour`), e a diária só recolhe
as fontes sem recolha completa nesse dia. A hora exata de cada recolha varia
consoante a tentativa que corre primeiro, mas fica sempre registada em
`collected_at_utc` e `hour_utc`. O período de recolha é definido pelas
variáveis `COLLECT_START` e `COLLECT_END`, que se aplicam a todos os runs
agendados.

### Disparo pelo cron-job.org

O cron-job.org chama a API do GitHub (`workflow_dispatch` com `scheduled=true`)
ao minuto 17 de cada hora (recolha horária) e às 05:40 UTC (recolha diária).
Este disparo aplica o período de recolha e a mesma regra contra duplicados, por
isso pode coincidir com os crons do GitHub sem duplicar dados.

Configuração (já feita; os passos ficam para referência ou para refazer):

### 1. Criar o token do GitHub

O token tem de ser criado por alguém com permissão de escrita no repositório
`Fegue3/Steam-Analytics`.

1. GitHub > Settings (da conta) > Developer settings > Personal access tokens >
   **Fine-grained tokens** > Generate new token.
2. Token name: `cron-job-steam-analytics`. Expiration: pelo menos até ao fim da
   recolha (p.ex. 60 dias).
3. Resource owner: `Fegue3`. Repository access: **Only select repositories** >
   `Steam-Analytics`.
4. Permissions > Repository permissions > **Actions: Read and write**. Mais
   nenhuma permissão é necessária (Metadata: Read-only é automática).
5. Generate token e copiar o valor (`github_pat_...`). Não voltar a mostrá-lo
   nem fazer commit dele.

### 2. Criar os jobs no cron-job.org

Criar conta em <https://console.cron-job.org/signup> e, em Settings, pôr o
fuso horário em **UTC**. Depois criar dois jobs (Create cronjob):

#### Job "Recolha horaria"

- **URL:** `https://api.github.com/repos/Fegue3/Steam-Analytics/actions/workflows/collect_hourly.yml/dispatches`
- **Execution schedule:** Custom, `17 * * * *` (minuto 17 de todas as horas).
- Separador **Advanced**:
  - Request method: `POST`
  - Headers:
    - `Accept: application/vnd.github+json`
    - `Authorization: Bearer github_pat_...` (o token do passo 1)
    - `X-GitHub-Api-Version: 2022-11-28`
    - `Content-Type: application/json`
  - Request body: `{"ref":"main","inputs":{"scheduled":"true"}}`
- Ativar notificações de falha (Notifications > on failure).

#### Job "Recolha diaria"

Igual ao anterior, com:

- **URL:** `https://api.github.com/repos/Fegue3/Steam-Analytics/actions/workflows/collect_daily.yml/dispatches`
- **Execution schedule:** Custom, `40 5 * * *` (05:40 UTC).

### 3. Testar

No cron-job.org, usar **Test run** em cada job. A resposta esperada é
`HTTP 204 No Content`. Na aba Actions do repositório aparece uma execução nova
com o evento `workflow_dispatch`.

- Se o teste for feito dentro do período de recolha, a execução recolhe (ou
  salta, se essa hora/dia já estiver recolhido).
- Fora do período, o job `gate` mostra `recolher: false` e termina.
- `401`/`403`: token errado, expirado ou sem a permissão Actions: Read and write.
- `404`: URL errado (nome do workflow ou do repositório).
- `422`: body errado, ou o workflow na `main` ainda não tem o input `scheduled`.

### 4. Mudar de período

Para passar do teste de 48 horas aos 14 dias basta alterar `COLLECT_START` e
`COLLECT_END` nas variáveis do repositório. Os jobs do cron-job.org podem ficar
sempre ativos; fora do período não recolhem. No fim da recolha, desativar os
jobs e apagar o token.
