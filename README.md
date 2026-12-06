# Steam Analytics

![Python](https://img.shields.io/badge/python-3.10%2B-blue)
![Jogos](https://img.shields.io/badge/jogos-500-informational)
![Observações](https://img.shields.io/badge/observa%C3%A7%C3%B5es-168%20000-informational)
![Testes](https://img.shields.io/badge/testes-102%20offline-brightgreen)
![Streamlit](https://img.shields.io/badge/app-Streamlit-ff4b4b)
![RAG](https://img.shields.io/badge/RAG-Qwen3%20local-purple)

Steam Analytics recolheu de hora a hora, durante 14 dias (28/10 a 10/11/2026), o número de jogadores, os preços,
os descontos e as avaliações de 500 jogos da Steam, divididos em 5 categorias de 100. Com esses dados responde a
seis perguntas de investigação sobre quando se joga, que jogos atraem mais gente e se as avaliações e os
descontos mudam alguma coisa.

Projeto de Ciência de Dados do Mestrado em Engenharia Informática da Universidade da Beira Interior (2026/27).

## Screen-cast

Vídeo de apresentação do projeto: [YouTube](https://youtu.be/s9Tz0UIyhrw) · [ficheiro no repositório](screencast/screencast.mp4)

## Funcionalidades

- Quatro fontes: Steam Web API, Steam Store, SteamSpy e o TOP 100 oficial da Steam
- Recolha agendada no GitHub Actions (de hora a hora e diária), com logs de cada execução
- Data lake imutável: brutos em JSONL e logs na branch `data`
- Dataset reprodutível a partir dos brutos, sem novos pedidos às APIs
- App Streamlit que funciona como uma loja Steam com os 500 jogos
- Assistente RAG com um LLM local (Qwen3 via Ollama), com fontes e cálculos verificáveis
- Sem dados pessoais nem chaves de API

## Perguntas de investigação

- **RQ1.** Como varia a atividade ao longo do dia e da semana?
- **RQ2.** Há diferenças entre as cinco categorias e entre jogos gratuitos e pagos?
- **RQ3.** Os jogos com melhor avaliação têm mais atividade?
- **RQ4.** Quando há descontos, o número de jogadores muda?
- **RQ5.** Que características do jogo (idiomas, plataformas, Steam Deck) acompanham uma maior atividade?
- **RQ6.** Como evolui a atividade ao longo das duas semanas, e que jogos ganham ou perdem jogadores?

As respostas, com os gráficos, estão no capítulo 8 de [`steam_analytics.ipynb`](steam_analytics.ipynb).

## Arquitetura

![Arquitetura do projeto](docs/imagem/arquitetura.jpeg)

## Instalação rápida

Python 3.10+. Nenhuma API precisa de chave.

```bash
git clone https://github.com/Fegue3/Steam-Analytics.git
cd Steam-Analytics
pip install -r requirements.txt
```

Todos os comandos correm na raiz do repositório.

## Utilização

#### Carregar o dataset (Python)

```python
from src.processing.dataset import load_dataset

df = load_dataset()   # 168 000 linhas × 37 colunas, datas em UTC
df.groupby("categoria", observed=True)["jogadores_tratado"].median()
```

#### Notebook

Abre o [`steam_analytics.ipynb`](steam_analytics.ipynb) no Jupyter ou no VS Code a partir da raiz do repositório
e executar as células por ordem.
#### App Streamlit (bónus)

```bash
streamlit run streamlit_app/app.py
```

Abre em `http://localhost:8501`. A app tem duas páginas:

- **Explorar jogos:** pesquisa, carrossel com os 10 mais jogados, filtros por categoria, preço e desconto, e uma
  página por jogo com a atividade hora a hora, heatmap dos 14 dias e comparação com outros jogos.
- **Assistente:** o assistente RAG descrito abaixo.

#### Assistente do estudo, RAG com LLM local (bónus)

O assistente responde a perguntas feitas pelo utilizador, especialmente sobre os jogos e as seis RQ. Pesquisa nas conclusões do notebook e nas fichas
dos jogos, faz os cálculos em Python sobre o dataset e usa o **Qwen3-8B**, a correr localmente no
[Ollama](https://ollama.com), para escrever a resposta. Cada resposta mostra as tabelas, os detalhes do cálculo
e as fontes usadas. Não precisa de chave paga nem de serviço cloud.

1. Instalar o Ollama e preparar o modelo (cerca de 5 GB, só na primeira vez):

```bash
sh scripts/setup_local_llm.sh          # Linux / macOS
```

```powershell
.\scripts\setup_local_llm.ps1          # Windows
```

2. Abrir a app e escolher **Assistente**:

```bash
streamlit run streamlit_app/app.py
```

3. Opcional: verificar o modelo com perguntas reais sobre as RQ:

```bash
python3 scripts/check_local_llm.py
```

Funciona melhor com uma GPU com 8 GB de VRam ou mais. Com menos memória, o Ollama passa parte do modelo para o CPU e
cada resposta pode demorar 15–25 s. Mais informações no documento [`docs/rag.md`](docs/rag.md).

#### Reproduzir o dataset a partir dos brutos

```bash
git fetch origin data
python3 -m src.processing.cleaning --ref origin/data   # passo 1: limpeza -> data/clean/
python3 -m src.processing.dataset                      # passo 2: transformação -> data/processed/
```

#### Correr os coletores

```bash
python3 -m src.acquisition.players --out data --limit 10   # jogadores (de hora a hora)
python3 -m src.acquisition.store --out data --limit 10     # loja (de hora a hora)
python3 -m src.acquisition.daily --out data --limit 10     # ficha e SteamSpy (diário)
```

`--limit 10` recolhe só os primeiros 10 jogos, para testar. A lista usada no estudo é a de
[`config/games.csv`](config/games.csv).

#### Testes

```bash
python3 -m unittest discover -s tests -v   # 102 testes
```

## Resultados principais

- O Counter-Strike 2 tem sozinho 15% dos jogadores dos 500 jogos; os 250 menores juntos têm 5%.
- A atividade tem pico às 15h UTC e vale às 7h, e ao fim de semana joga-se cerca de 30% mais, em 99% dos jogos (RQ1).
- Ser gratuito só pesa nos jogos competitivos, onde o gratuito típico tem quase 9 vezes os jogadores do pago (RQ2).
- A percentagem de avaliações positivas não acompanha a atividade (Spearman −0,07); o número de avaliações sim (0,56) (RQ3).
- Os 23 jogos que entraram em desconto ganharam 8% de jogadores de uma semana para a outra, enquanto os que não mudaram de preço perderam 9% (RQ4).
- Das características estudadas, só o número de idiomas acompanha a atividade: o jogo típico passa de cerca de 1 300 jogadores (até 9 idiomas) para 2 700 (13 ou mais) (RQ5).
- Da primeira para a segunda semana o jogo típico perdeu 9% dos jogadores, e os lançamentos com menos de um ano perderam 17% (RQ6).

## Dados

| Ficheiro | Conteúdo |
|---|---|
| [`data/processed/steam_dataset.csv`](data/processed/steam_dataset.csv) | Dataset final: uma linha por jogo e hora UTC, 168 000 × 37 |
| [`data/clean/`](data/clean/README.md) | Tabelas limpas intermédias (horária, ficha diária, SteamSpy) |
| [`config/games.csv`](config/games.csv) | Os 500 jogos estudados e a categoria de cada um |
| branch `data` | Data lake com dados brutos (JSONL) e logs de todas as recolhas |

Os dados vêm de fontes públicas e destinam-se a uso académico; continuam a aplicar-se os
[termos da Steam Web API](https://steamcommunity.com/dev/apiterms). Os proprietários são estimativas do
SteamSpy e não valores oficiais da Steam.

## Estrutura

```
Steam-Analytics/
├── steam_analytics.ipynb   notebook final da entrega
├── config/                 lista dos 500 jogos, categorias e exclusões
├── src/acquisition/        seleção dos jogos e coletores (APIs, JSONL, logs)
├── src/processing/         limpeza e dataset final
├── data/                   dados limpos e dataset final
├── notebooks/              notebook de trabalho da EDA
├── streamlit_app/          app interativa
├── rag/                    assistente: fontes, pesquisa, cálculos e LLM
├── scripts/                preparação e verificação do LLM local
├── tests/                  testes offline
├── docs/                   documentação de cada etapa
├── screencast/             vídeo de apresentação do projeto
└── .github/workflows/      agendamento da recolha
```

## Documentação

- [`docs/acquisition.md`](docs/acquisition.md): fontes, seleção dos jogos, limites das APIs e agendamento
- [`docs/processing.md`](docs/processing.md): limpeza, valores em falta e dicionário das colunas
- [`docs/rag.md`](docs/rag.md): assistente, LLM local, avaliação e limitações
- [`docs/timeline.md`](docs/timeline.md): o que foi feito, por quem e quantas horas

## Autores

| Nome | Número | GitHub |
|---|---|---|
| Francisco Pereira | M16138 | [@Fegue3](https://github.com/Fegue3) |
| Daniel Cardoso | M16845 | [@imdtcode](https://github.com/imdtcode) |
| Hugo Serra | M16951 | [@Hug00x](https://github.com/Hug00x) |
