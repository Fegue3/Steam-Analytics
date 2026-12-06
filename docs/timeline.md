# Timeline do projeto

Registo do que foi feito e por quem, para a secção "Contribution" do notebook final.

Elementos do grupo: Francisco Pereira (@Fegue3), Daniel Cardoso (@imdtcode), Hugo Serra (@Hug00x).

## Contribuição

| Elemento | Horas | Contribuição |
|---|---|---|
| Francisco Pereira | 21 | 35,6% |
| Daniel Cardoso | 21 | 35,6% |
| Hugo Serra | 17 | 28,8% |

Horas estimadas, com uso de LLM no código. Nas tarefas em conjunto, cada elemento conta a sessão inteira. Percentagens calculadas sobre o total de horas do projeto (59 horas).

## 1. Ideia do projeto

**Responsáveis:** Francisco, Daniel, Hugo · **Horas:** 2 cada, em conjunto

Definição do tema, das cinco categorias de jogos e das questões de investigação.

## 2. Documento da proposta

**Responsáveis:** Francisco, Daniel · **Horas:** 2 cada, em conjunto

Redação e revisão da proposta segundo o template do enunciado.

## 3. Seleção dos jogos: primeira versão

**Responsável:** Hugo · **Commit:** `54e3017` (18/10/2026) · **Horas:** 2

Seletor de 100 jogos por categoria a partir das etiquetas e géneros do SteamSpy.

## 4. Seleção dos jogos: nova versão

**Responsável:** Francisco · **Commit:** `2081dd5` (18/10/2026) · **Horas:** 1

Uma categoria por jogo pela etiqueta dominante, ranking por jogadores atuais e TOP 100 da Steam como fonte extra.

## 5. Coletores de dados

**Responsável:** Daniel · **Commits:** `1e1d253`, `3608ad3` (PR #1, 19/10/2026) · **Horas:** 3

Recolha horária (jogadores, loja) e diária (SteamSpy) com GitHub Actions, gravada na branch `data`.

## 6. Agendamento e correção da recolha diária

**Responsável:** Francisco · **Commits:** `ec45408`, `a9d5bcd`, `9484794`, `17d1376`, `f37096a`, `7032b6c` (19/10 a 27/10/2026) · **Horas:** 1

Disparo da recolha pelo cron-job.org e correção da recolha diária. Recolha final de 28/10/2026 a 11/11/2026.

## 7. Organização dos dados para revisão

**Responsável:** Hugo · **Commits:** `8e2e1e3`, `5ad986c`, `982ef32`, `0783097` (PR #2, 19/11/2026) · **Horas:** 3

Transformação dos dados brutos em tabelas limpas na pasta `review/` (hoje `data/clean/`, passo 1 do processamento).

## 8. Dataset final de análise

**Responsável:** Daniel · **Commit:** `a9ee506` (PR #4, 26/11/2026) · **Horas:** 1

Dataset único com uma linha por jogo e por hora, e `load_dataset()` para o notebook e a app.

## 9. Notebook da análise exploratória (EDA)

**Responsável:** Francisco · **Commits:** `12c4cd4`, `3720c85` (PR #7, 01/12 a 03/12/2026) · **Horas:** 6

Análise exploratória do dataset final em `notebooks/eda.ipynb` (estatística descritiva, análises univariada, bivariada e multivariada) e síntese com a resposta a cada questão de investigação (RQ1 a RQ6). Atualização do README com os principais resultados.

## 10. App Streamlit (bónus)

**Responsável:** Francisco · **Commits:** `668dde2`, `1ba81bf`, `f2dad30`, `4980d7e` (PR #8, 04/12/2026) · **Horas:** 1

App interativa em `streamlit_app/`: loja com os 500 jogos, pesquisa, carrossel, filtros e página de cada jogo com a atividade por dia e por hora. Script que verifica as capas no CDN da Steam e grava `data/processed/imagens.csv`.

## 11. RAG e notebook do bónus

**Responsável:** Hugo · **Commits:** `2180ebf`, `41dcea7` (PR #9, 04/12/2026) · **Horas:** 4

Assistente RAG em `rag/` com LLM local, integrado na app Streamlit como chat, e respetivos testes. Notebook da secção de bónus, mais tarde integrado no capítulo 10 de `steam_analytics.ipynb`.

## 12. Notebook final

**Responsável:** Daniel · **Commit:** `bc92bb3` (04/12/2026) · **Horas:** 6

Implementação de grande parte do notebook final (`steam_analytics.ipynb`), juntando as várias etapas do projeto segundo a estrutura do enunciado.

## 13. Notebook final: Ethical Considerations e Data Processing

**Responsável:** Francisco · **Data:** 05/12/2026 · **Horas:** 5

Secções 6 (Ethical Considerations) e 7 (Data Processing) do notebook final (`steam_analytics.ipynb`): considerações éticas no acesso, na obtenção e na disponibilização dos dados, e apresentação passo a passo da limpeza e da transformação dos dados até ao dataset final, com a função de carregamento.

## 14. Notebook final: Data Visualization e Bónus (RAG)

**Responsável:** Hugo · **Data:** 05/12/2026 · **Horas:** 5

Redação e organização dos capítulos 9 (Data Visualization) e 10 (Bónus), com ajustes aos gráficos e à apresentação dos exemplos do assistente. Adaptação do corpus da RAG para consultar a análise exploratória do notebook principal e verificação dos testes dos cálculos e da interface. Integração dos dois capítulos em `steam_analytics.ipynb`. Atualização da introdução da arquitetura e das tabelas de etapas, bibliotecas e software no capítulo 4.

## 15. Screen-cast: gravação do áudio

**Responsáveis:** Francisco, Daniel, Hugo · **Data:** 06/12/2026 · **Horas:** 1 cada, em conjunto

Gravação da narração do screen-cast (secção 11 do notebook), com uma parte do guião para cada elemento.

## 16. Screen-cast: edição do vídeo

**Responsável:** Francisco · **Data:** 06/12/2026 · **Horas:** 2

Edição do vídeo do screen-cast com animações dos dados, gravações da app e do GitHub e a narração do grupo. Vídeo em `screencast/screencast.mp4`.
