# Steam Analytics

**Projeto de Ciência de Dados (UBI, MEI 2026/27).** Monitorização da atividade e da popularidade de 500 jogos da Steam: jogadores de hora a hora, preços, descontos e avaliações, em 5 categorias de 100 jogos, de 28/10 a 10/11/2026.

**Estado atual:** recolha e processamento concluídos; o dataset final está em
`data/processed/steam_dataset.csv`. O notebook (EDA e visualização) e os bónus
estão em desenvolvimento.

## Estrutura

O repositório segue as etapas do enunciado:

```
Steam-Analytics/
├── config/                   lista dos 500 jogos, regras das categorias e exclusões
├── src/
│   ├── acquisition/          Data: seleção dos jogos e recolha (APIs, JSONL, logs)
│   └── processing/           Data Processing: limpeza (passo 1) e dataset final (passo 2)
├── data/
│   ├── clean/                saída do passo 1: uma observação por jogo e hora/dia
│   └── processed/            steam_dataset.csv, o dataset final
├── tests/                    testes offline, um ficheiro por etapa
├── docs/                     documentação de cada etapa e timeline do grupo
└── .github/workflows/        agendamento da recolha horária e diária
```

Os dados brutos (JSONL) e os logs das recolhas estão na branch `data`, o data
lake do projeto, que nunca é alterada à mão.

## Instalação

Python 3.10+ com `requests`, `pandas` e `numpy` (e `matplotlib` e `seaborn` para os notebooks). Nenhuma API precisa de chave e
não é preciso instalar o projeto. Todos os comandos correm **na raiz do
repositório**.

```bash
pip install -r requirements.txt
python3 -m unittest discover -s tests -v   # testes offline (sem internet)
```

## 1. Recolha (Data)

A seleção correu uma vez, antes da recolha, e gerou `config/games.csv`. A
recolha correu no GitHub Actions de hora a hora (jogadores e loja) e uma vez
por dia (ficha da loja e SteamSpy), e gravou tudo na branch `data`.

```bash
python3 -m src.acquisition.selection                  # gera config/games.csv (ver nota abaixo)
python3 -m src.acquisition.players --out data --limit 10
python3 -m src.acquisition.store --out data --limit 10
python3 -m src.acquisition.daily --out data --limit 10
```

O seletor usa os jogadores do momento em que corre, por isso voltar a corrê-lo
dá uma lista diferente. A lista usada no estudo é a de `config/games.csv` neste
repositório, e a limpeza falha se os brutos não corresponderem a ela.

Fontes, critérios de seleção, utilização responsável das APIs e agendamento:
[`docs/acquisition.md`](docs/acquisition.md).

## 2. Processamento (Data Processing)

Reproduz o dataset final a partir dos brutos, sem pedidos às APIs:

```bash
git fetch origin data
python3 -m src.processing.cleaning --ref origin/data   # passo 1: limpeza -> data/clean/
python3 -m src.processing.dataset                      # passo 2: transformação -> data/processed/
```

Carregar o dataset final (notebook, app):

```python
from src.processing.dataset import load_dataset
df = load_dataset()
```

Regras de limpeza, valores em falta e dicionário das colunas:
[`docs/processing.md`](docs/processing.md).

## 3. Análise (notebooks)

O notebook final da entrega é [`steam_analytics.ipynb`](steam_analytics.ipynb), na raiz. Os notebooks de
trabalho de cada secção estão em [`notebooks/`](notebooks/) e passam para o final no fim:

- [`notebooks/eda.ipynb`](notebooks/eda.ipynb): análise exploratória (estrutura da aula 7).

Abrem-se com o Jupyter ou o VS Code a partir da raiz do repositório.

## Contribuições

O que foi feito e por quem: [`docs/timeline.md`](docs/timeline.md).
