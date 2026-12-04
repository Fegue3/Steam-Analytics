# Steam Analytics

![Python](https://img.shields.io/badge/python-3.10%2B-blue)
![Jogos](https://img.shields.io/badge/jogos-500-informational)
![Observações](https://img.shields.io/badge/observa%C3%A7%C3%B5es-168%20000-informational)
![Testes](https://img.shields.io/badge/testes-61%20offline-brightgreen)

Durante 14 dias, de 28/10 a 10/11/2026, recolhemos de hora a hora o número de jogadores, o preço, os
descontos e as avaliações de 500 jogos da Steam, divididos em 5 categorias de 100. O objetivo é perceber
quando se joga, que jogos atraem mais gente e se as avaliações e os descontos mudam alguma coisa.

Projeto de Ciência de Dados do Mestrado em Engenharia Informática da Universidade da Beira Interior (2026/27).

## O que os dados mostram

- O Counter-Strike 2 tem sozinho 15% dos jogadores dos 500 jogos; os 250 menores
  juntos têm 5%.
- A atividade tem pico às 15h UTC e vale às 7h. Ao fim de semana há cerca de 30% mais jogadores,
  e isto repete-se em 99% dos jogos.
- Ser gratuito só pesa nos jogos competitivos: um competitivo gratuito típico tem quase 9 vezes os jogadores de um
  pago. Nas outras categorias a diferença desaparece.
- A % de avaliações positivas não se relaciona com a atividade
  (Spearman −0,07); o número de avaliações sim (0,56).
- Os 23 jogos que entraram em desconto ganharam 8% de jogadores de uma semana para a outra, enquanto os
  que não mudaram perderam 9%: cerca de 17 pontos de diferença. Em alguns, como o Brotato, a atividade mais
  do que duplicou.

A análise completa, com os gráficos, está em [`notebooks/eda.ipynb`](notebooks/eda.ipynb).

## Características

- **Quatro fontes:** Steam Web API (jogadores), Steam Store (preços, descontos, avaliações e ficha do jogo),
  SteamSpy (proprietários estimados) e o TOP 100 oficial da Steam na seleção dos jogos.
- **Recolha agendada** no GitHub Actions, disparada à hora certa pelo cron-job.org, com logs de cada
  execução e proteção contra recolhas duplicadas.
- **Data lake imutável:** os brutos em JSONL e os logs vivem na branch `data` e nunca são editados à mão.
- **Reprodutível:** o dataset final gera-se a partir dos brutos sem nenhum pedido às APIs, e o
  `manifest.json` liga cada ficheiro ao commit exato dos dados.
- **Zero falso ≠ zero real:** os coletores distinguem um jogo com 0 jogadores de um pedido falhado, e a
  limpeza marca os zeros que a API devolve por engano.
- **Sem dados pessoais:** só estatísticas agregadas e públicas, sem chaves de API.

## Os dados

| Ficheiro | Conteúdo |
|---|---|
| [`data/processed/steam_dataset.csv`](data/processed/steam_dataset.csv) | Dataset final: uma linha por jogo e hora UTC, 168 000 × 37 |
| [`data/clean/`](data/clean/README.md) | Tabelas limpas intermédias (horária, ficha diária, SteamSpy) |
| [`config/games.csv`](config/games.csv) | Os 500 jogos estudados, com a categoria de cada um |
| branch `data` | Brutos (JSONL) e logs de todas as recolhas |

Categorias: Competitivos, AAA, Independentes, Estratégia e simulação, Sobrevivência e cooperação. Os jogos
de cada uma são os 100 mais jogados no dia da seleção, por isso a amostra não representa o catálogo inteiro
da Steam.

## Instalação

Python 3.10+. Nenhuma API precisa de chave.

```bash
git clone https://github.com/Fegue3/Steam-Analytics.git
cd Steam-Analytics
pip install -r requirements.txt
```

Todos os comandos correm na raiz do repositório.

## Utilização

### Carregar o dataset

```python
from src.processing.dataset import load_dataset

df = load_dataset()   # DataFrame com datas em UTC, categorias ordenadas e inteiros com falta
df.groupby("categoria", observed=True)["jogadores_tratado"].median()
```

### Abrir a análise

Os notebooks abrem-se no Jupyter ou no VS Code a partir da raiz do repositório. O notebook final da entrega é [`steam_analytics.ipynb`](steam_analytics.ipynb); os notebooks de trabalho de
cada secção estão em [`notebooks/`](notebooks/).

### Abrir a app Streamlit

```bash
streamlit run streamlit_app/app.py
```

Funciona como uma loja Steam com os 500 jogos: pesquisa, um carrossel com os 10 mais jogados, filtros por
categoria, preço e desconto, e a opção de ver a loja num dia concreto. Na página de cada jogo escolhes um dia e
clicas numa hora do gráfico: os indicadores de cima (jogadores, posição na categoria, preço e avaliações)
passam a mostrar os valores dessa hora. Por baixo, um heatmap mostra cada um dos 14 dias hora a hora e outro
gráfico compara um dia útil típico com o fim de semana. Os gráficos têm os eixos fixos, para não saírem do
sítio ao arrastar ou fazer zoom no telemóvel, e no telemóvel os dias ficam numa fila com scroll lateral. A app lê só `data/processed/steam_dataset.csv`. As capas vêm do CDN
da Steam pelo `appid`; os 14 jogos que usam outro caminho estão em `data/processed/imagens.csv` (gerado com
`python3 streamlit_app/images.py`).

### Reproduzir o dataset a partir dos brutos

```bash
git fetch origin data
python3 -m src.processing.cleaning --ref origin/data   # passo 1: limpeza -> data/clean/
python3 -m src.processing.dataset                      # passo 2: transformação -> data/processed/
```

### Correr os coletores

```bash
python3 -m src.acquisition.players --out data --limit 10   # jogadores (horário)
python3 -m src.acquisition.store --out data --limit 10     # loja (horário)
python3 -m src.acquisition.daily --out data --limit 10     # ficha e SteamSpy (diário)
```

`--limit 10` recolhe só os primeiros 10 jogos, para testar. O seletor
(`python3 -m src.acquisition.selection`) usa os jogadores do momento em que corre, por isso gera hoje uma
lista diferente da usada no estudo; a lista oficial é a de `config/games.csv`.

### Testes

```bash
python3 -m unittest discover -s tests -v   # 61 testes, sem internet
```

## Estrutura

```
Steam-Analytics/
├── config/              lista dos 500 jogos, regras das categorias e exclusões
├── src/
│   ├── acquisition/     seleção dos jogos e coletores (APIs, JSONL, logs)
│   └── processing/      limpeza (passo 1) e dataset final (passo 2)
├── data/
│   ├── clean/           uma observação por jogo e hora/dia
│   └── processed/       steam_dataset.csv
├── notebooks/           notebooks de trabalho (EDA, ...)
├── streamlit_app/       app interativa (loja com os 500 jogos)
├── tests/               testes offline, um ficheiro por etapa
├── docs/                documentação de cada etapa
└── .github/workflows/   agendamento da recolha horária e diária
```

## Documentação

- [`docs/acquisition.md`](docs/acquisition.md): fontes, critérios de seleção, limites das APIs e agendamento.
- [`docs/processing.md`](docs/processing.md): regras de limpeza, valores em falta e dicionário das colunas.
- [`docs/timeline.md`](docs/timeline.md): o que foi feito, por quem e quantas horas.

## Estado

Recolha, processamento e análise exploratória concluídos. A visualização final e o bónus (app Streamlit e RAG)
estão em desenvolvimento.

## Autores

| Nome | Número | GitHub |
|---|---|---|
| Francisco Pereira | M16138 | [@Fegue3](https://github.com/Fegue3) |
| Daniel Cardoso | M16845 | [@imdtcode](https://github.com/imdtcode) |
| Hugo Serra | M16951 | [@Hug00x](https://github.com/Hug00x) |

Unidade curricular de Ciência de Dados, Universidade da Beira Interior, 2026/27.
