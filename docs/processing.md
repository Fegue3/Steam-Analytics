# Processamento dos dados

Etapa **Data Processing** do enunciado, em dois passos, como na teórica de
Data Wrangling. Código em [`src/processing/`](../src/processing/):

```
branch data (data lake)        raw/*.jsonl + logs/       brutos, nunca alterados
        │  passo 1: cleaning.py   (limpeza)
        ▼
data/clean/                    uma observação por jogo e hora/dia
        │  passo 2: dataset.py    (transformação)
        ▼
data/processed/steam_dataset.csv    dataset final + load_dataset()
```

Reproduzir tudo a partir dos brutos (na raiz do repositório, sem pedidos às APIs):

```bash
git fetch origin data
python3 -m src.processing.cleaning --ref origin/data   # passo 1 -> data/clean/
python3 -m src.processing.dataset                      # passo 2 -> data/processed/steam_dataset.csv
```

## Passo 1: limpeza (`cleaning.py`)

### Consultar os dados

Começar em [`data/clean/README.md`](../data/clean/README.md). Os nomes e categorias
vêm da lista congelada em `config/games.csv`. Todas as datas são UTC e os
CSV usam UTF-8 com BOM, vírgula e ponto decimal. Para abrir no Excel em
português, usar **Dados → De Texto/CSV**, selecionando vírgula e UTF-8.

| Ficheiro | Uma linha representa |
|---|---|
| `horario/AAAA-MM-DD.csv` | Um jogo numa hora, juntando jogadores e loja |
| `metadados_diarios.csv` | Ficha de um jogo num dia |
| `steamspy_diario.csv` | Estimativas de um jogo num dia |
| `manifest.json` | Commit de origem, hashes dos inputs/código e contagens dos CSV |

São só os ficheiros de que o dataset final precisa
([`src/processing/dataset.py`](../src/processing/dataset.py)). Resumos por jogo ou por
dia calculam-se com `groupby` sobre o dataset final. As tentativas de recolha,
as falhas e os logs ficam no data lake, a branch `data`; o `manifest.json`
liga estes ficheiros ao commit exato dessa branch.

Os ficheiros horários são separados por dia para evitar um CSV enorme. O
GitHub pode limitar a pré-visualização dos CSV grandes; descarregar o ficheiro
para consultar todas as linhas.

### Regras de transformação

- A junção é por **AppID e hora UTC**, sem arrastar preços ou jogadores de
  outra hora. Para cada jogo/fonte/hora (ou dia nas fontes diárias), ganha
  `ok`, depois `no_data`, depois `error`; entre estados iguais ganha a
  tentativa mais recente. Assim um retry falhado não apaga uma resposta válida.
- As tentativas originais continuam nos brutos da branch `data`. As tabelas
  organizadas mostram o resultado escolhido.
- Um vazio significa desconhecido. `0` é um valor válido, salvo
  as duas exceções abaixo. `Ausente` significa
  que não existe registo; `Sem dados` é uma resposta da API sem dados
  ou com conteúdo implausível;
  `Erro` é uma tentativa falhada. Nunca se preenchem lacunas por interpolação.
- **Zeros falsos de jogadores:** a API respondeu 0, sem erro, em jogos com
  milhares de jogadores. Um 0 passa a `Sem dados` quando as leituras válidas
  imediatamente antes e depois (ou a única existente, nas extremidades) têm
  pelo menos 100 jogadores. Zeros consecutivos ou em jogos pequenos são
  mantidos. Numa repetição da mesma hora, uma leitura positiva prevalece
  sobre um 0. Não se estima o valor em falta.
- **SteamSpy sem informação:** 0 avaliações positivas, 0 negativas e um
  mínimo de 0 proprietários é a resposta do SteamSpy para jogos que não
  conhece; a ficha desse dia passa a `Sem dados`.
- Os brutos mantêm o estado original do coletor; a correção é feita só nas
  tabelas de `data/clean/`, e os casos contam-se com `estado_* == "Sem dados"`.
- Jogos gratuitos com resposta válida têm preço `0.00`. Outros preços em
  falta continuam vazios. A loja usa o contexto **US** do coletor atual:
  preços em **USD**, convertidos de cêntimos. SteamSpy mantém os seus preços
  em centavos USD, em colunas separadas, sem os misturar com a loja.
- Jogadores são simultâneos, não jogadores únicos, vendas nem utilizadores
  diários.
- O intervalo horário esperado é inclusivo da primeira à última hora
  observada nas fontes horárias. Dias nas extremidades podem ser parciais.
  Dentro desse intervalo, até horas totalmente ausentes ganham linhas.
  Para as fontes diárias, esperam-se todos os dias entre a primeira e a última
  recolha de qualquer fonte. Não se inventam horas antes/depois do snapshot.
- O ranking no `data/clean/README.md` usa uma única hora comum: a que tem mais
  respostas válidas de jogadores e, em empate, a mais recente.
- As estimativas de proprietários SteamSpy são intervalos, não vendas
  exatas. `ccu_steamspy` conserva a métrica do SteamSpy e não substitui a
  recolha de jogadores atuais da Steam.
- As descrições conservam o texto original, normalizando espaços e quebras
  de linha para facilitar a leitura em tabelas. Os brutos mantêm o original.
- Dados inválidos, AppIDs desconhecidos/repetidos numa tentativa ou uma
  seleção diferente da lista congelada fazem a transformação falhar antes
  de publicar resultados. Uma fonte ausente aparece no resumo do README.

### Dicionário das colunas

| Coluna ou grupo | Significado |
|---|---|
| `appid`, `jogo`, `categoria` | Identificação e categoria principal congelada do jogo |
| `hora_utc`, `data_utc` | Período da observação, em UTC |
| `recolha_*_utc` | Momento real da tentativa selecionada; fontes podem diferir |
| `estado_*` | `OK`, `Sem dados`, `Erro` ou `Ausente` |
| `jogadores` | Jogadores simultâneos observados pela Steam |
| `preco_usd`, `preco_original_usd` | Preço atual/base da loja em dólares americanos |
| `desconto_pct`, `fim_desconto_utc` | Desconto e fim declarado pela loja |
| `gratuito` | `Sim`/`Não` quando conhecido, vazio quando desconhecido |
| `avaliacoes_total`, `avaliacoes_positivas_pct`, `avaliacao_loja` | Resumo da loja: quantidade, percentagem e rótulo original |
| `nome_na_loja`, `editora`, `produtora`, `lancamento`, `descricao` | Ficha da loja; texto original, sem tradução automática |
| `situacao_loja`, `tipo_loja_id` | Situação e tipo devolvidos pelo coletor |
| `etiquetas_com_peso` | Etiquetas por peso decrescente, separadas por `;`, com pesos entre parênteses |
| `*_ids` | IDs originais das funcionalidades/categorias, separados por `;` |
| `windows`, `mac`, `linux` | Compatibilidade declarada: `Sim`/`Não` ou vazio |
| `steam_deck` | Desconhecido, Não suportado, Jogável ou Verificado |
| `idiomas`, `idiomas_audio_completo` | Quantidade de línguas suportadas e com áudio completo |
| `proprietarios_*_estimados` | Limites inferior e superior do intervalo SteamSpy |
| `*_steamspy`, `*_steamspy_*` | Métricas exclusivas SteamSpy; preços em centavos USD |

### Opções

Na raiz do repositório, sem dependências adicionais:

```bash
git fetch origin data
python3 -m src.processing.cleaning --ref origin/data
python3 -m unittest discover -s tests -p test_cleaning.py -v
```

Também se pode ler uma cópia local dos brutos:

```bash
python3 -m src.processing.cleaning --raw caminho/para/raw
```

O script não faz pedidos às APIs, fetch, merge, commit ou push. Lê um snapshot
imutável, gera todos os resultados numa pasta temporária e só os publica
depois da validação. Os resultados são determinísticos: o mesmo snapshot,
lista de jogos e código geram os mesmos ficheiros, sem commits só para mudar
a data de geração. Ficheiros iguais aos existentes são mantidos; os que
mudaram são substituídos e os novos são acrescentados. CSV horários de dias
que deixaram de existir no snapshot são removidos para evitar dados antigos.

Para ler o Git de outro checkout sem copiar os dados, usar
`python3 -m src.processing.cleaning --repo caminho/para/checkout-data --ref HEAD`.

## Passo 2: transformação (`dataset.py`)

Ficheiro: [`data/processed/steam_dataset.csv`](../data/processed/steam_dataset.csv)
(UTF-8, vírgula, ponto decimal). **Uma linha por jogo e por hora UTC**:
500 jogos × 336 horas (28/10/2026 00h a 10/11/2026 23h) = 168 000 linhas.

```bash
python3 -m src.processing.dataset          # data/clean/ -> data/processed/steam_dataset.csv
```

```python
from src.processing.dataset import load_dataset
df = load_dataset()                  # DataFrame com os tipos certos
```

### Origem

O gerador [`src/processing/dataset.py`](../src/processing/dataset.py) parte das tabelas já
limpas em [`data/clean/`](../data/clean/README.md) (ver o passo 1: uma
observação por jogo/hora, zeros falsos marcados como `Sem dados`) e:

1. junta os 14 ficheiros de `data/clean/horario/` (jogadores + loja, por hora);
2. valida que a grelha jogo × hora está completa e sem repetidos;
3. trata os valores em falta dos jogadores (abaixo);
4. cria variáveis de tempo, de jogadores normalizados e de loja;
5. junta a ficha do jogo (última ficha válida em `metadados_diarios.csv`) e a
   estimativa de proprietários (última válida em `steamspy_diario.csv`). Estes
   valores praticamente não mudam em 14 dias, por isso são fixos por jogo.

### Valores em falta

| Coluna | Em falta | Tratamento |
|---|---:|---|
| `jogadores` | 1 654 | Mantido como observado (vazio = desconhecido) |
| `jogadores_tratado` | 106 | Interpolação linear por jogo, **só em lacunas de até 2 horas seguidas entre duas leituras válidas**. As 2 horas sem recolha (04/11 11h, 09/11 18h) e os zeros falsos isolados ficam preenchidos (1 548 linhas, `jogadores_interpolado = True`). Os 106 que restam são `Sem dados` na última hora (10/11 23h), sem leitura depois, e por isso não se interpolam |
| Loja (`preco_usd`, `desconto_pct`, avaliações…) | 1 000 | As 2 horas sem recolha. Não se interpolam (preços e descontos mudam por degraus) |
| `preco_usd` | +4 286 | Jogos pagos sem preço na loja nesse momento (p.ex. não estão à venda) |
| `proprietarios_estimados` | 20 jogos | SteamSpy não conhece o jogo |
| `lancamento`, `idade_anos` | 2 jogos | Sem data na loja |

Os valores observados nunca são alterados: as colunas tratadas são colunas novas.

### Colunas

| Coluna | Tipo | Descrição |
|---|---|---|
| `hora_utc` | datetime UTC | Hora da observação |
| `data_utc` | data | Dia UTC |
| `appid`, `jogo` | int, texto | Identificador Steam e nome (lista congelada) |
| `categoria` | categoria | Competitivos, AAA, Independentes, Estratégia e simulação, Sobrevivência e cooperação |
| `hora_dia_utc` | 0–23 | Hora do dia UTC |
| `dia_semana`, `fim_de_semana` | categoria, bool | Dia da semana (UTC) e se é sábado/domingo |
| `jogadores` | int | Jogadores simultâneos observados (`GetNumberOfCurrentPlayers`) |
| `estado_jogadores` | categoria | OK, Sem dados, Ausente |
| `jogadores_tratado` | int | `jogadores` com lacunas curtas interpoladas |
| `jogadores_interpolado` | bool | Valor de `jogadores_tratado` foi interpolado |
| `log_jogadores` | float | `log(1 + jogadores_tratado)`; reduz a assimetria (CS2 tem ~1 milhão, a mediana ~2 000) |
| `jogadores_media_jogo` | float | Média de `jogadores_tratado` do jogo no período |
| `jogadores_rel_media` | float | `jogadores_tratado / jogadores_media_jogo`; 1 = hora típica do jogo. Permite comparar jogos de tamanhos diferentes |
| `jogadores_z` | float | z-score dentro do jogo; útil para outliers (picos e quedas) |
| `var_jogadores_1h_pct` | float | Variação % face à hora anterior do mesmo jogo |
| `popularidade` | categoria | Quartil de `jogadores_media_jogo` entre os 500 jogos: Baixa, Média-baixa, Média-alta, Alta |
| `estado_loja` | categoria | OK ou Ausente |
| `preco_usd`, `preco_original_usd` | float | Preço atual e sem desconto (loja US, USD) |
| `desconto_pct` | float | Desconto em % |
| `em_desconto` | bool | `desconto_pct > 0` |
| `gratuito` | bool | Jogo gratuito |
| `avaliacoes_total` | int | Número de avaliações na loja |
| `novas_avaliacoes_1h` | int | Diferença de `avaliacoes_total` face à hora anterior. Pode ser negativa ou ter saltos quando a Steam recalcula as contagens |
| `avaliacoes_positivas_pct` | float | % de avaliações positivas |
| `avaliacao_loja` | categoria ordenada | Classificação da Steam (Mostly Negative … Overwhelmingly Positive) |
| `editora`, `produtora` | texto | Publisher e developer |
| `lancamento`, `idade_anos` | data, float | Data de lançamento e idade do jogo em anos no início da recolha |
| `etiquetas_top` | texto | As 3 etiquetas mais votadas, separadas por `; ` |
| `n_idiomas` | int | Idiomas suportados |
| `n_plataformas` | int | Windows + macOS + Linux (1–3) |
| `steam_deck` | categoria | Verificado, Jogável, Não suportado, Desconhecido |
| `proprietarios_estimados` | float | Ponto médio do intervalo de proprietários do SteamSpy (estimativa grosseira) |

### Notas

- Horas em UTC: o padrão diário mistura jogadores de vários fusos.
- `popularidade` e `jogadores_media_jogo` usam o período inteiro; não devem ser
  usadas como variáveis de entrada para prever o futuro dentro do mesmo período.
- O ficheiro tem ~57 MB (abaixo do limite de 100 MB do GitHub), porque os
  atributos fixos de cada jogo se repetem nas 336 horas, para o dataset ficar
  num único CSV.
