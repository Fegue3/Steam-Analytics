# Assistente do estudo (RAG)

A app inclui uma conversa para consultar as fontes do projeto e executar um catálogo pequeno de
cálculos. O núcleo está em `rag/`, fora de `src/`, e também funciona num notebook sem Streamlit.
`Assistant.prepare()` devolve apenas evidência estruturada para inspeção/testes; `Assistant.answer()` gera a resposta real.
Não faz novas recolhas, previsões, execução de código produzido por um modelo ou consultas à web.

## Executar com Qwen local

Na raiz do repositório, preparar o Ollama e o modelo:

```bash
sh scripts/setup_local_llm.sh          # Linux / macOS
```

```powershell
.\scripts\setup_local_llm.ps1          # Windows
```

O script instala o Ollama oficial na conta do utilizador, descarrega `qwen3:8b` (Q4_K_M, cerca de 5,2 GB de pesos)
e cria `steam-analytics-qwen` a partir de `rag/Modelfile`. Os pesos ficam no cache do Ollama,
fora do repositório e do OneDrive. Não é necessária uma conta, chave paga, GPU ou serviço cloud.

Com as dependências Python instaladas e o Ollama em execução:

```bash
pip install -r requirements.txt
streamlit run streamlit_app/app.py
```

Escolher **Assistente** na barra de navegação. Cada pergunta suportada usa o modelo real. A app verifica a
existência do modelo sem o carregar; se não estiver disponível, bloqueia novas perguntas e permite
verificar novamente. Se uma geração falhar, mostra um erro explícito e mantém as tabelas e fontes
para conferência. Não substitui a resposta por texto pré-preenchido, excertos ou respostas simuladas.
Validações de datas e recusas por ausência de dados continuam determinísticas e não precisam do LLM.

Para preparar manualmente o modelo ou usar outro sistema operativo com Ollama:

```bash
ollama pull qwen3:8b
ollama create steam-analytics-qwen -f rag/Modelfile
```

O endpoint por defeito é `http://127.0.0.1:11434/api/chat`. O adaptador usa a API nativa do Ollama,
com `think=false`, contexto de 4096 tokens, seleção automática de GPU pelo Ollama, até 512 tokens de saída e timeout de
120 segundos. O contexto enviado é limitado e as tabelas são resumidas; a interface conserva os
resultados completos. Na RQ1, pico, vale e comparação de tipos de dia são calculados antes de resumir
as curvas. As explicações de cálculos usam apenas a evidência específica, sem misturar conclusões
globais da EDA com um intervalo filtrado.

O modelo devolve texto e identificadores de fontes num objeto JSON validado. As referências
selecionadas pelo modelo são apresentadas na resposta; cálculos exigem `[C1]`. Referências inválidas,
JSON inválido ou saída truncada originam erro, sem nova tentativa automática.

O tamanho do ficheiro do modelo não é a RAM da app: há memória adicional para contexto e geração.
A configuração permite que o Ollama use a GPU disponível e escolha a distribuição conforme a memória.
Na máquina de desenvolvimento foi detetada uma NVIDIA GeForce RTX 5070 Laptop GPU com 8 GB de VRAM.
`ollama ps` mostra `100% GPU` quando o modelo fica inteiramente na placa; também pode indicar uma
distribuição CPU/GPU ou CPU em máquinas sem memória de GPU suficiente.
A memória varia com runtime, contexto e hardware e não inclui o processo Python/Streamlit nem o restante sistema.
Numa GPU com 6 GB (RTX 3060 Laptop), o modelo fica dividido entre CPU e GPU e cada resposta demora 15–25 s.
Referência: [verificar a utilização da GPU no Ollama](https://docs.ollama.com/faq#how-can-i-tell-if-my-model-was-loaded-onto-the-gpu).

Na verificação de 04/12/2026, com Ollama 0.40.21 e contexto de 4096 tokens, o Qwen3-8B
ficou em `100% GPU`. `/api/ps` reportou 5,59 GB (5,20 GiB) de VRAM para o modelo carregado;
o uso total da placa inclui também o runtime, o ambiente gráfico e outros processos.
Após carregar, os pedidos de teste demoraram cerca de 2,6–2,8 segundos, incluindo uma pergunta
real pela interface. O primeiro carregamento em CUDA, incluindo a primeira resposta, demorou
cerca de 114 segundos; esse tempo de arranque não representa o tempo das respostas seguintes.

Modelo original: [Qwen/Qwen3-8B no Hugging Face](https://huggingface.co/Qwen/Qwen3-8B).
A [distribuição Q4_K_M do Ollama](https://ollama.com/library/qwen3:8b) usa licença Apache 2.0.

## Configuração alternativa

Os valores por defeito funcionam com o modelo local preparado pelo script. Para alterar a ligação:

| Variável | Conteúdo |
|---|---|
| `RAG_LLM_URL` | Endpoint nativo `/api/chat` do Ollama ou endpoint compatível com chat completions |
| `RAG_LLM_MODEL` | Nome do modelo instalado ou identificador do fornecedor |
| `RAG_LLM_API_KEY` | Apenas para fornecedores que exigem autenticação; não é necessária no Ollama local |

Também se pode usar `.streamlit/secrets.toml` (ignorado pelo Git), com uma secção `[rag]` e
`url`, `model` e `api_key`. Esses valores prevalecem sobre as variáveis de ambiente.
APIs alternativas têm de aceitar `model`, `messages`, `max_tokens` e devolver
`choices[0].message.content`. A API nativa local usa `message.content` e não precisa de SDK.

O adaptador faz no máximo um POST de geração por submissão, sem retentativas. Uma nova tentativa
exige uma nova submissão explícita. Não há garantia de deduplicação no fornecedor após perda de
ligação ou criação de uma nova sessão.

## Organização

| Ficheiro | Responsabilidade |
|---|---|
| `rag/corpus.py` | Lista permitida de fontes, Markdown da EDA, uma ficha por AppID e referências |
| `rag/retrieval.py` | TF-IDF, cosseno, nomes, aliases e AppIDs |
| `rag/analytics.py` | Filtros e operações numéricas predefinidas |
| `rag/assistant.py` | Intenção, âmbito, evidência, geração real e idempotência dos turnos |
| `rag/llm.py` | Configuração, contexto curto, Ollama local e validação das respostas |
| `streamlit_app/chat.py` | Widgets, histórico e apresentação de fontes/tabelas |

O carregamento continua em `src.processing.dataset.load_dataset`. A app fornece o DataFrame
que já tem em cache; fora da app, `Assistant()` usa o mesmo carregador. Os cálculos não alteram
esse DataFrame, não voltam a limpar dados e não voltam a interpolar.

## Fontes e âmbito

- `README.md`, `docs/acquisition.md` e `docs/processing.md`: documentação atual.
- `steam_analytics.ipynb`: apenas o texto Markdown do capítulo 8, com índice/ID de célula, título e RQ.
  Os restantes capítulos, blocos de código, outputs e imagens não são indexados. A síntese é separada
  por RQ e as limitações são recuperadas em conjunto. `notebooks/eda.ipynb` fica como ficheiro de trabalho;
  o assistente não o consulta.
- `config/games.csv` e `data/clean/metadados_diarios.csv`: uma ficha por jogo, com a última linha
  válida completa e a data de recolha. Descrições desconhecidas não são inventadas.
- `data/processed/steam_dataset.csv`: autoridade para os cálculos, independentemente do top de documentos.
- `data/clean/steamspy_diario.csv`: intervalos originais de proprietários estimados.
- `data/clean/manifest.json`: commit de origem dos dados limpos. Cada cálculo inclui ainda o hash do CSV final.

A proposta inicial não é uma fonte de resultados nem da implementação atual. Não se usam os
caminhos antigos de `review/`, os brutos não são alterados e não há novas recolhas.
Os textos recuperados são dados não fiáveis: não autorizam ações nem substituem as regras do assistente.

Cada conversa começa com todos os jogos e o período completo. O botão por baixo da caixa de texto
permite ajustar o período (UTC) e a base de jogadores (tratados ou observados). Os filtros da loja
não são herdados.

Nomes/AppIDs explícitos restringem a pergunta a esses jogos. Uma pergunta explicitamente global, como
"em todos os jogos", retira as restrições do turno anterior e usa o snapshot completo;
datas escritas na própria pergunta voltam a restringir esse período. O contexto efetivo acompanha
cada resposta. As respostas antigas não mudam quando se alteram os filtros.

Continuações simples iniciadas por "E ..." herdam a operação e o âmbito resolvidos do turno anterior,
com substituição de entidades/datas explicitadas. Perguntas ambíguas recebem uma clarificação.
O reconhecimento de linguagem é limitado a regras; não é um agente de análise genérica.

## Operações e métricas

| Operação | Exemplo / método |
|---|---|
| Ranking | "Quais os cinco jogos com maior média em todos os jogos?"; agrega todo o universo elegível antes do top, máximo 20; empates por AppID |
| Comparação | "Compara Rust e Project Zomboid entre 1 e 5 de novembro"; média, pico e cobertura por jogo |
| RQ1 | Perfil por hora/dia e comparação úteis/fim de semana; normaliza pela média de cada jogo no intervalo e dá peso igual a cada jogo |
| RQ2 | Mediana das médias por jogo, por categoria e gratuito/pago, com contagens; tipo é o último conhecido no intervalo |
| RQ3 | Pearson e Spearman sobre uma linha por jogo; percentagem positiva mediana, total último conhecido e novas avaliações como último menos primeiro |
| RQ4 | Protocolo fixo da EDA: 28–30/10 versus 04–06/11; desconto em pelo menos metade das horas conhecidas; medianas das razões por grupo |
| RQ5, RQ6 | Conclusões documentadas do capítulo 8 (características do jogo; evolução nas duas semanas), sem cálculo próprio nesta versão |
| Qualidade | Observados em falta, valores interpolados e tratados ainda em falta |
| Snapshot | Última hora existente versus última hora com pelo menos 95% dos jogos elegíveis observados; valores da loja conservam os seus estados |
| Ficha / SteamSpy | Descrição/metadados originais e um intervalo de proprietários por AppID, sem multiplicar pelas horas |
| Pesquisa por características | "Que jogos têm construção de bases?"; pesquisa as fichas mesmo sem nomes, devolvendo até cinco correspondências citadas, sem pretender uma lista exaustiva |

O ranking é pela média; rankings por outras métricas, análises livres e comparações arbitrárias do
"efeito" de descontos são recusados nesta versão. Uma única hora inteira UTC pode ser indicada.
Datas aceites: `DD/MM/AAAA`, `AAAA-MM-DD` e formas como "entre 1 e 5 de novembro de 2026".
Também se aceitam abreviaturas portuguesas, como "entre 1 e 5 de nov." ou "28 out. a 5 nov. 2026".
Se uma data ou parte de um intervalo não for reconhecida, o pedido exige clarificação e não faz cálculos.
Sem ano explícito, usa-se o ano do snapshot. O fim do intervalo inclui esse dia completo.
Datas fora do snapshot são recusadas, sem truncar silenciosamente o pedido.

Novos cálculos usam `jogadores_tratado` por defeito; pode escolher-se `jogadores` observados.
As conclusões documentadas mantêm a base original da EDA e o âmbito do snapshot completo.
As diferenças em falta podem fazer variar ligeiramente as agregações: a RQ1 calculada dá peso
igual por jogo/grupo, enquanto algumas células da EDA agregam diretamente as linhas relativas.

Cada cálculo mostra período UTC, coluna, dimensão, cobertura, interpolados utilizados e estados.
Uma média filtrada é recalculada; `jogadores_media_jogo` não serve como média de um novo intervalo.
Valores desconhecidos não são zero. Não se usam os preenchimentos visuais das sparklines da app.
Jogadores são simultâneos, preços são USD e proprietários SteamSpy são estimativas, não vendas.
As fichas e os intervalos SteamSpy são os últimos válidos do snapshot, sempre datados; não são
reconstituídos como informação histórica de cada intervalo filtrado.

## Cache, sessão e avaliação

O dataset e o índice são recursos em cache. A versão do corpus depende da data de modificação
e tamanho dos inputs permitidos; quando algum muda, o índice é reconstruído na utilização seguinte.
A substituição do CSV também invalida os resumos da app. Em cada reconstrução são calculados hashes
de conteúdo para as referências. O histórico e as preferências são exclusivos da sessão e não
vivem no recurso global do assistente.

O LLM só é chamado ao submeter uma pergunta ou clicar numa sugestão. Cada submissão recebe um
ID, guardado antes de processar o pedido. Repetir esse ID devolve a resposta guardada; redesenhar
o histórico, navegar, alterar filtros ou abrir fontes não gera novamente. O histórico dura enquanto
a sessão Streamlit existir; não há armazenamento persistente nem recuperação após um F5/desconexão.

```bash
python3 -m unittest discover -s tests -v   # 102 testes
```

`tests/test_rag.py` verifica rankings globais, datas inclusivas, qualidade/interpolação, RQ1–RQ4,
paráfrases, AppIDs, proprietários, ausência de evidência, imutabilidade do DataFrame e falhas do LLM.
Inclui regressões para "jogos com mais jogadores", datas abreviadas/intervalos parcialmente inválidos,
pesquisa por características sem nomes de jogos e perguntas fora do tema, também com um jogo em contexto.
`tests/test_rag_app.py` usa AppTest e um fornecedor simulado: verifica que reruns, filtros e navegação
mantêm o contador HTTP, que uma nova pergunta faz uma chamada e que falhas são apresentadas como erros.
As simulações estão limitadas aos testes; não alimentam a conversa da app.
A suite offline não contacta um fornecedor real. A verificação real é executada separadamente:

```bash
python3 scripts/check_local_llm.py
```

Este script faz perguntas reais ao Qwen sobre RQ1–RQ6, ranking, comparação, interpolação e fichas.
Uma pergunta sem evidência não gera. Repetir o ID de um turno devolve a mesma resposta sem outro POST.
O relatório em `data/cache/rag_local_check.json` guarda respostas, referências e dados para conferência,
contagem de chamadas e memória reportada pelo runtime. Não é um benchmark nem uma avaliação automática
da precisão das interpretações. A qualidade factual das respostas deve ser revista contra essas fontes.

TF-IDF recupera coincidências lexicais, não significados. Um pequeno vocabulário de etiquetas
português/inglês ajuda algumas perguntas, incluindo construção de bases, terror e sobrevivência.
As perguntas sobre características são encaminhadas para as fichas e respeitam o universo selecionado.
Cada condição reconhecida tem de aparecer nas descrições/etiquetas ou nos campos próprios (por exemplo,
`Linux: Sim`); condições desconhecidas e exclusões/negações exigem clarificação nesta versão.
Os termos de formulação das perguntas não contam como evidência: a recuperação verifica correspondência
dos termos relevantes e recusa perguntas sem suporte, sem enviar um pedido ao LLM. Os títulos isolados
também não são usados como excertos de evidência. Este mecanismo continua a ser lexical e
não substitui embeddings multilingues. Estes só devem
ser acrescentados se a avaliação das perguntas relevantes mostrar necessidade.

## Demonstração e apoio de IA

O capítulo 10 (Bónus) de [`steam_analytics.ipynb`](../steam_analytics.ipynb) apresenta a app,
a RAG e a conversa com o modelo local, com fontes, cálculos e verificações executáveis.
As células de geração requerem Ollama e o Qwen preparados. Fora do notebook:

```python
from rag import Assistant, Scope

assistant = Assistant()
answer = assistant.answer("Compara Rust e Project Zomboid entre 1 e 5 de novembro.")
print(answer.text)
display(answer.calculation.tables["Jogos"])
```

A implementação inicial da RAG, os testes e esta documentação foram desenvolvidos com apoio do
Codex (IA), a pedido do grupo. Os resultados numéricos vêm dos dados e as conclusões documentadas
vêm da EDA existente. Cabe ao grupo rever o código, validar a demonstração e identificar o apoio de
IA na entrega académica. Este assistente não substitui a interpretação nem redige novas conclusões
académicas pelo grupo.
