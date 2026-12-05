"""Coordenação limitada a pesquisa e operações analíticas previamente definidas."""
from __future__ import annotations

from dataclasses import asdict, dataclass, field, replace
from pathlib import Path
import json
import re
import unicodedata
from typing import Callable

import pandas as pd

from src.processing.dataset import load_dataset
from rag.analytics import Calculation, Scope, calculate, owners, select
from rag.corpus import ROOT, Source, build_corpus, digest
from rag.llm import GenerationError, LLMConfig, build_messages, generate_answer
from rag.retrieval import EntityResolver, Hit, Retriever, normalize

MONTHS = {name: index for index, name in enumerate(
    ["janeiro", "fevereiro", "marco", "abril", "maio", "junho", "julho", "agosto",
     "setembro", "outubro", "novembro", "dezembro"], 1)}
MONTHS.update({name: index for index, name in enumerate(
    ["jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov", "dez"], 1)})


@dataclass(frozen=True)
class Request:
    operation: str
    scope: Scope
    rq: int | None = None
    top: int = 5
    documented: bool = False
    note: str = ""


@dataclass
class Answer:
    question: str
    text: str
    scope: Scope
    sources: list[Hit] = field(default_factory=list)
    calculation: Calculation | None = None
    request: Request | None = None
    mode: str = "evidência"
    warning: str = ""
    generation_attempted: bool = False
    model: str = ""


def parse_dates(question: str, year: int) -> tuple[str | None, str | None]:
    text = unicodedata.normalize("NFKD", question).encode("ascii", "ignore").decode().lower()
    months = "|".join(sorted(MONTHS, key=len, reverse=True))
    month = rf"({months})\b\.?"
    explicit_year = r"(?:\s+(?:de\s+)?(\d{4}))?"
    dates, consumed = [], []

    def remaining():
        chars = list(text)
        for start, end in consumed:
            chars[start:end] = " " * (end - start)
        return "".join(chars)

    try:
        shared = rf"\b(?:entre|de)\s+(\d{{1,2}})\s+(?:e|a|ate)\s+(\d{{1,2}})\s+(?:de\s+)?{month}{explicit_year}"
        for match in re.finditer(shared, text):
            one, two, name, y = match.groups()
            dates.extend((match.start(group), pd.Timestamp(year=int(y or year), month=MONTHS[name], day=int(day)))
                         for group, day in [(1, one), (2, two)])
            consumed.append(match.span())
        numeric = r"(?<![\w/-])(?:(\d{4})-(\d{2})-(\d{2})|(\d{1,2})/(\d{1,2})(?:/(\d{4}))?)(?![\w/-])"
        for match in re.finditer(numeric, remaining()):
            y, m, d, d2, m2, y2 = match.groups()
            dates.append((match.start(), pd.Timestamp(year=int(y or y2 or year), month=int(m or m2), day=int(d or d2))))
            consumed.append(match.span())
        for match in re.finditer(rf"\b(\d{{1,2}})\s+(?:de\s+)?{month}{explicit_year}", remaining()):
            day, name, y = match.groups()
            dates.append((match.start(), pd.Timestamp(year=int(y or year), month=MONTHS[name], day=int(day))))
            consumed.append(match.span())
        if len(dates) > 2:
            raise ValueError("Usa uma data ou um único intervalo de duas datas.")
        # Qualquer fragmento temporal não consumido impede o cálculo. Não se aplica
        # silenciosamente um dia reconhecido a um intervalo parcialmente inválido.
        leftover = remaining()
        full_months = "|".join(name for name in MONTHS if len(name) > 3)
        date_cues = (rf"\b(?:{full_months})\b", r"\b\d{1,4}[-/]\d{1,2}", r"\b(?:19|20)\d{2}\b",
                     r"\b\d{1,2}\s+de\s+[a-z]", r"\b(?:entre|de)\s+\d{1,2}\s+(?:e|a|ate)\b")
        if any(re.search(pattern, leftover) for pattern in date_cues) or (dates and re.search(r"\b(?:a|ate|e)\s+\d{1,2}\b", leftover)):
            raise ValueError("Ficou uma data ou um intervalo por reconhecer.")
        dates.sort(key=lambda item: item[0])
        return (dates[0][1].date().isoformat(), dates[-1][1].date().isoformat()) if dates else (None, None)
    except (ValueError, OverflowError) as exc:
        raise ValueError("Data inválida ou formato não suportado. Usa DD/MM/AAAA, AAAA-MM-DD "
                         "ou 'entre 1 e 5 de novembro de 2026'.") from exc


class Assistant:
    def __init__(self, frame: pd.DataFrame | None = None, root: Path = ROOT,
                 generator: Callable = generate_answer):
        self.root = Path(root)
        self.frame = frame if frame is not None else load_dataset(self.root / "data/processed/steam_dataset.csv")
        self.resolver = EntityResolver(self.frame)
        self.retriever = Retriever(build_corpus(self.root))
        self.generator = generator
        self.dataset_source = Source("dataset", "data/processed/steam_dataset.csv", "Dataset final",
                                     f"Snapshot UTC de {self.frame.hora_utc.min()} a {self.frame.hora_utc.max()}. "
                                     "Uma linha por AppID e hora UTC; métricas e cobertura nos detalhes do cálculo. "
                                     "Colunas disponíveis: " + ", ".join(self.frame.columns),
                                     "chave: appid + hora_utc", "data", version=digest(self.root / "data/processed/steam_dataset.csv"))
        self.source_commit = json.loads((self.root / "data/clean/manifest.json").read_text(encoding="utf-8"))["source_commit"]

    def resolve(self, question: str, context: Scope | None = None, previous: Request | None = None) -> Request:
        query = normalize(question)
        if not query:
            raise ValueError("Escreve uma pergunta sobre o estudo.")
        if len(question) > 2000:
            raise ValueError("Limita a pergunta a 2 000 caracteres.")
        if re.search(r"\b(preve|prever|previsao|prediz|amanha|futuro|hoje|ontem|semana passada)\b", query):
            raise ValueError("Esta versão consulta apenas o snapshot de 28/10 a 10/11/2026 e não faz previsões ou recolhas em tempo real.")
        if re.search(r"\b(portugueses|nacionalidade|paises|pais|sexo|genero dos jogadores|receita|receitas|vendas|utilizadores unicos|jogadores unicos)\b", query):
            raise ValueError("O dataset não contém país, dados pessoais, utilizadores únicos, receitas ou vendas. "
                             "Contém jogadores em simultâneo e estimativas SteamSpy de proprietários.")
        scope = context or Scope()
        followup = bool(previous and re.match(r"^(e |e no |e na |nesse |nesse intervalo)", query))
        if followup:
            scope = replace(previous.scope, basis=scope.basis)
        global_request = bool(re.search(r"\b(global|todos os jogos|toda a amostra|no conjunto dos jogos)\b", query))
        if global_request:
            scope = Scope(basis=scope.basis)
        ids = self.resolver.resolve(question)
        if ids:
            scope = replace(scope, appids=ids, category=None)
        elif re.search(r"\b(neste jogo|deste jogo|jogo aberto)\b", query) and not scope.appids:
            raise ValueError("Seleciona 'Usar contexto da página' com um jogo aberto, ou indica o nome/AppID.")
        for category in self.frame.categoria.astype(str).unique():
            if re.search(rf"(?<!\w){re.escape(normalize(category))}(?!\w)", query):
                scope = replace(scope, category=str(category))
                break
        start, end = parse_dates(question, self.frame.hora_utc.min().year)
        if start:
            scope = replace(scope, start=start, end=end, hour=None)
        hour_matches = list(re.finditer(r"\b(\d{1,2})(?:h\b|:00\b)", question.lower()))
        if len(hour_matches) > 1 or re.search(r"\b\d{1,2}(?:h\d|:(?!00)\d{2})", question.lower()):
            raise ValueError("Esta versão aceita uma única hora inteira, em UTC, por pergunta.")
        hour = hour_matches[0] if hour_matches else None
        if hour:
            if int(hour.group(1)) > 23:
                raise ValueError("A hora UTC deve estar entre 0 e 23.")
            scope = replace(scope, hour=int(hour.group(1)))
        if "observad" in query and "tratad" not in query or "valor do grafico" in query:
            scope = replace(scope, basis="observados")
        elif "tratad" in query and "observad" not in query:
            scope = replace(scope, basis="tratados")
        documented = bool(re.search(r"\b(concluiu|conclusao|conclusoes|limitacoes|segundo a eda|resultado do estudo)\b", query))
        rq_match = re.search(r"\brq\s*([1-6])\b", query)
        rq = int(rq_match.group(1)) if rq_match else None
        op = "search"
        if re.search(r"interpola|observados e tratados|observados dos tratados|observados ou tratados|falta|qualidade", query):
            op = "quality"
        elif re.search(r"proprietar|steamspy", query):
            op = "owners"
        elif re.search(r"compara|comparar", query) and (len(ids) >= 2 or not rq and scope.appids):
            if len(scope.appids) < 2:
                raise ValueError("Para comparar jogos, indica pelo menos dois nomes ou AppIDs.")
            op = "compare"
        elif (re.search(r"\b(top|ranking|mais jogados|maior media|maiores medias|maior media de jogadores)\b", query)
              or (re.search(r"\b(?:quais|que|mostra|lista|indica)\b.*\bjogos\b.*\b(?:mais|maior numero de) jogadores\b", query)
                  and not re.search(r"avalia|correlac|relacao", query))):
            op = "ranking"
        elif re.search(r"\b(atual|atuais|agora|ultima hora|preco|custa|custam)\b", query) or scope.hour is not None:
            op = "snapshot"
        elif ids and re.search(r"\b(qual|quanto|quantas)\b.*(?:desconto|avaliacoes)", query) and not re.search(r"atividade|jogadores|relacao|mud", query):
            op = "snapshot"
        elif rq == 4 or re.search(r"desconto|promoc", query):
            op, rq = "discounts", 4
        elif rq == 3 or re.search(r"avalia|correlac", query):
            op, rq = "reviews", 3
        elif rq == 2 or re.search(r"gratuit|pagos|categorias|entre categorias", query):
            op, rq = "groups", 2
        # RQ5 e RQ6 não têm operação de cálculo: respondem com a conclusão documentada da EDA.
        elif rq == 5 or (re.search(r"idioma|plataforma|steam deck|caracteristicas do jogo", query)
                         and not re.search(r"\b(?:que|quais)\s+jogos\b", query)):
            op, rq, documented = "search", 5, True
        elif rq == 6 or re.search(r"duas semanas|ao longo do periodo|evolu\w*.*atividade|atividade.*evolu|ganh\w* ou perd", query):
            op, rq, documented = "search", 6, True
        elif rq == 1 or re.search(r"fim de semana|fins de semana|dias uteis|sabado|domingo|ao longo do dia|hora do dia|atividade.*semana", query):
            op, rq = "temporal", 1
        elif re.search(r"\b(?:que|quais|lista|mostra|procura|pesquisa|encontra|indica|which|find|list)\b.*\b(?:jogos|games)\b|\b(?:jogos|games) (?:de|com|sobre|with)\b", query):
            op = "games"
        elif scope.appids:
            op = "compare" if re.search(r"media|pico|jogadores|atividade", query) else "game"
        if followup and op in {"game", "search"}:
            op, rq, documented = previous.operation, previous.rq, previous.documented
        if op == "owners" and not scope.appids:
            raise ValueError("Indica o jogo ou os jogos para consultar os intervalos SteamSpy.")
        if op == "games" and re.search(r"\b(nao|sem|exceto|exclui|without|not)\b", query):
            raise ValueError("A pesquisa por características suporta condições positivas. "
                             "Indica as características pretendidas; exclusões e negações ainda não são suportadas.")
        # Rejeita métricas que o catálogo não sabe calcular em vez de responder à pergunta errada.
        if op in {"ranking", "compare"} and re.search(r"\b(mediana|percentil|receita|preco|precos|pico)\b", query):
            if op == "ranking" or "pico" not in query:
                raise ValueError("O ranking disponível é pela média de jogadores; a comparação mostra média e pico. "
                                 "Essa métrica não é suportada nesta operação.")
        select(self.frame, scope)  # valida inclusões e limites antes de pesquisar/gerar
        top_match = re.search(r"\b(?:top\s*|(?:os|as|quais|mostra|lista|indica)\s+(?:os\s+)?)(\d{1,2})\b", query)
        top = int(top_match.group(1)) if top_match else next(
            (number for number, word in enumerate(["um", "dois", "tres", "quatro", "cinco", "seis", "sete",
                                                  "oito", "nove", "dez", "onze", "doze", "treze", "catorze",
                                                  "quinze", "dezasseis", "dezassete", "dezoito", "dezanove", "vinte"], 1)
             if word in query.split()), 5)
        if not 1 <= top <= 20:
            raise ValueError("Escolhe um top entre 1 e 20 jogos.")
        note = ""
        if documented and rq:
            note = "Conclusão documentada da EDA: snapshot completo e jogadores tratados; os filtros não alteram o texto original."
        return Request(op, scope, rq, top, documented, note)

    def prepare(self, question: str, context: Scope | None = None, *, previous: Request | None = None) -> Answer:
        """Prepara evidência verificável. Não produz uma resposta de conversa nem chama o LLM."""
        try:
            request = self.resolve(question, context, previous)
            calculation = None
            if request.operation not in {"game", "games", "search"} and not (request.documented and request.rq):
                calculation = (owners(self.frame, request.scope, self.root) if request.operation == "owners"
                               else calculate(self.frame, request.operation, request.scope, request.top))
            game_question = request.operation in {"game", "games", "owners"}
            eligible = tuple(select(self.frame, request.scope).appid.unique()) if game_question else ()
            sources = self.retriever.search(question, rq=request.rq, appids=request.scope.appids,
                                             study=not game_question, k=3 if calculation else 5,
                                             eligible_appids=eligible,
                                             entity_terms=self.resolver.terms(request.scope.appids))
            if calculation:
                calculation.details.update(snapshot_sha256=self.dataset_source.version,
                                           commit_dados_limpos=self.source_commit)
                sources.insert(0, Hit(self.dataset_source, 1.0))
                if request.operation == "owners":
                    sources.insert(1, Hit(Source("spy", "data/clean/steamspy_diario.csv", "Intervalos SteamSpy",
                                                 "Última linha válida por AppID, sem somar repetições.", kind="data",
                                                 version=digest(self.root / "data/clean/steamspy_diario.csv")), 1.0))
            if not sources:
                raise ValueError("Não encontrei evidência suficiente. Experimenta uma pergunta sobre as RQ1–RQ6, "
                                 "um jogo pelo nome/AppID ou um ranking pela média de jogadores.")
            answer = Answer(question, "", request.scope, sources, calculation, request)
            if request.note:
                answer.warning = request.note
            return answer
        except ValueError as exc:
            return Answer(question, str(exc) + " [S1]", context or Scope(),
                          sources=[Hit(self.dataset_source, 1.0)], mode="sem evidência/clarificação")

    def answer(self, question: str, context: Scope | None = None, *, previous: Request | None = None,
               config: LLMConfig | None = None) -> Answer:
        answer = self.prepare(question, context, previous=previous)
        if answer.request is None:
            return answer  # Validações e recusas não precisam de um modelo.
        cfg = config or LLMConfig.from_env()
        answer.model = cfg.model
        if not cfg.enabled:
            answer.mode = "modelo indisponível"
            answer.text = "O modelo não está configurado. Não foi gerada uma resposta."
            return answer
        try:
            messages = build_messages(question, asdict(answer.scope), answer.sources, answer.calculation, cfg)
            answer.generation_attempted = True
            answer.text = self.generator(cfg, messages)
            answer.mode = "com geração"
            if answer.request.rq in {3, 4}:
                answer.warning = (answer.warning + " Associação observada não demonstra causalidade.").strip()
        except GenerationError as exc:
            answer.mode = "erro de geração"
            answer.text = "Não foi possível gerar a resposta com o modelo. Podes conferir os cálculos e as fontes abaixo."
            answer.warning = f"{answer.warning} {exc} Não houve nova tentativa automática.".strip()
        return answer


@dataclass
class Conversation:
    """Estado exclusivo de uma sessão; um ID de submissão nunca volta a gerar."""
    turns: dict[str, Answer] = field(default_factory=dict)
    signatures: dict[str, tuple] = field(default_factory=dict)

    def submit(self, turn_id: str, assistant: Assistant, question: str, context: Scope | None = None,
               *, config: LLMConfig | None = None) -> Answer:
        signature = (question, context)
        if turn_id in self.signatures:
            if self.signatures[turn_id] != signature:
                raise ValueError("O identificador já pertence a outra submissão.")
            return self.turns[turn_id]
        previous = next((a.request for a in reversed(list(self.turns.values())) if a.request), None)
        self.signatures[turn_id] = signature
        # Marca antes da execução. Uma falha inesperada não reenvia o pedido num rerun.
        self.turns[turn_id] = Answer(question, "O pedido não foi concluído. Submete novamente se quiseres tentar.", context or Scope(), mode="erro")
        answer = assistant.answer(question, context, previous=previous, config=config)
        self.turns[turn_id] = answer
        return answer
