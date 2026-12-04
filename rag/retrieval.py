"""Pesquisa lexical em memória e resolução determinística dos jogos."""
from __future__ import annotations

from dataclasses import dataclass
import re
import unicodedata

import pandas as pd
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

from rag.corpus import Source


def normalize(text: str) -> str:
    text = unicodedata.normalize("NFKD", str(text)).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", " ", text).strip()


# Palavras de formulação não constituem evidência sobre um assunto.
STOP_WORDS = frozenset("""
a ao aos as o os e em na no nas nos um uma uns umas de do da dos das para por com sem
que quais qual quem como onde quando porque se ou sao ha tem ter temos tinha tinham
foi foram ser estar esta estao pode podem quero saber mostra mostrar lista listar
quanto quantos quantas feita feitas feito feitos explica explicar diferenca diferencas
indica indicar encontra encontrar procura procurar pesquisa pesquisar funciona funcionar
existe existem incluem inclui permite permitem oferecem oferece joga jogar jogos jogo
videojogos amostra estudo projeto steam analytics dados deste neste nessa nesse isso isto
mais menos muito muitos muitas todos todas todo toda algum alguns algumas apenas sobre
entre ate the a an and or to of in on for with which what who how have has games game
find list show me are is do does can please that this these those
janeiro fevereiro marco abril maio junho julho agosto setembro outubro novembro dezembro
jan fev mar abr mai jun jul ago set out nov dez appid appids
""".split())

# Vocabulário controlado: traduções de critérios, não factos acrescentados às fichas.
# As características são verificadas nas descrições/etiquetas; plataformas nos campos próprios.
CONCEPTS = (
    (("construcao de bases", "construir bases", "constroem bases", "base building"),
     ("base building", "basebuilding", "construcao de bases"), True),
    (("terror", "horror"), ("horror", "terror"), True),
    (("zombies", "zombie", "zumbis"), ("zombies", "zombie", "zumbis"), True),
    (("sobrevivencia", "survival"), ("survival", "sobrevivencia"), True),
    (("cooperacao", "cooperativos", "co op"), ("co op", "cooperative", "cooperacao"), True),
    (("estrategia", "strategy"), ("strategy", "estrategia"), True),
    (("simulacao", "simulation"), ("simulation", "simulacao"), True),
    (("mundo aberto", "open world"), ("open world", "mundo aberto"), True),
    (("por turnos", "turn based"), ("turn based", "por turnos"), True),
    (("linux",), ("linux sim",), False),
    (("windows",), ("windows sim",), False),
    (("macos", "mac"), ("macos sim", "mac sim"), False),
    (("steam deck",), ("steam deck verificado", "steam deck jogavel"), False),
    (("limpar", "limpeza"), ("limpar", "limpeza"), False),
    (("observados", "observado"), ("observados", "observado"), False),
    (("tratados", "tratado"), ("tratados", "tratado"), False),
    (("recolher", "recolhidos", "recolha"), ("recolha", "recolher", "recolhidos"), False),
    (("desenvolveu", "developer", "produtora"), ("produtora", "developer"), False),
)


def _contains(text: str, phrase: str) -> bool:
    return bool(re.search(rf"(?<!\w){re.escape(phrase)}(?!\w)", text))


def _terms(text: str) -> set[str]:
    return {word for word in normalize(text).split() if len(word) > 1 and not word.isdigit()} - STOP_WORDS


@dataclass(frozen=True)
class Hit:
    source: Source
    score: float
    excerpt: str = ""


class Retriever:
    def __init__(self, sources: list[Source]):
        self.sources = sources
        self.vectorizer = TfidfVectorizer(preprocessor=normalize, stop_words=sorted(STOP_WORDS),
                                          ngram_range=(1, 2), sublinear_tf=True)
        self.matrix = self.vectorizer.fit_transform([f"{s.title}\n{s.text}" for s in sources])
        self.normalized = [normalize(f"{s.title}\n{s.text}") for s in sources]
        self.tokens = [set(text.split()) for text in self.normalized]
        self.features = [normalize("\n".join(line for line in s.text.splitlines()
                                            if line.startswith(("Descrição:", "Etiquetas:"))))
                         for s in sources]

    def search(self, question: str, *, rq: int | None = None,
               appids: tuple[int, ...] = (), study: bool = True, k: int = 5,
               eligible_appids: tuple[int, ...] = (), entity_terms: frozenset[str] = frozenset()) -> list[Hit]:
        normalized_question = normalize(question)
        criteria = _terms(question) - entity_terms
        if appids:
            criteria -= set().union(*(_terms(s.title) for s in self.sources if s.appid in appids))
        concepts = [(set().union(*(_terms(a) for a in aliases if _contains(normalized_question, a))) & criteria,
                     targets, feature)
                    for aliases, targets, feature in CONCEPTS
                    if any(_contains(normalized_question, a) for a in aliases)]
        concepts = [concept for concept in concepts if concept[0]]
        query = question + " " + " ".join(target for _, targets, _ in concepts for target in targets)
        scores = cosine_similarity(self.vectorizer.transform([query]), self.matrix).ravel()
        candidates = [i for i, s in enumerate(self.sources)
                      if (s.kind != "game" if study else s.kind == "game")
                      and (study or not appids or s.appid in appids)
                      and (study or not eligible_appids or s.appid in eligible_appids)
                      and (not rq or rq in s.rqs or s.kind == "limitations")]

        def supported(index):
            if not criteria:
                return not study and bool(appids)
            matched = criteria & self.tokens[index]
            for covered, targets, feature in concepts:
                evidence = self.features[index] if feature and not study else self.normalized[index]
                if not any(_contains(evidence, target) for target in targets):
                    return False
                matched |= covered
            # Nas fichas não se ignoram condições desconhecidas. Na documentação,
            # a maioria dos termos significativos tem de aparecer no excerto.
            return matched == criteria if not study else len(matched) / len(criteria) >= 2 / 3

        ordered = sorted(candidates, key=lambda i: (-scores[i], self.sources[i].id))
        selected: list[int] = []
        if rq:
            summary = next((i for i in candidates if self.sources[i].title.startswith(f"RQ{rq}.")), None)
            if summary is not None:
                selected.append(summary)
            limits = next((i for i in candidates if self.sources[i].kind == "limitations"), None)
            if limits is not None:
                selected.append(limits)
        for i in ordered:
            exact = not study and self.sources[i].appid in appids
            if i not in selected and supported(i) and (exact or scores[i] >= (0.02 if concepts else 0.08)):
                selected.append(i)
            if len(selected) >= k:
                break
        def excerpt(index):
            source = self.sources[index]
            if source.kind != "game":
                return ""
            lines = []
            for line in source.text.splitlines():
                if line.startswith("Etiquetas:"):
                    tags = line.removeprefix("Etiquetas:").split(";")
                    matching = [tag.strip() for tag in tags if any(_contains(normalize(tag), target)
                                for _, targets, _ in concepts for target in targets)]
                    line = "Etiquetas: " + "; ".join(re.sub(r"\s*\(\d+\)$", "", tag)
                                                     for tag in (matching or [tag.strip() for tag in tags[:5]]))
                if concepts and line.startswith("SteamSpy"):
                    continue
                lines.append(line)
            return "\n".join(lines)

        return [Hit(self.sources[i], float(scores[i]), excerpt(i)) for i in selected[:k]]


class EntityResolver:
    def __init__(self, frame: pd.DataFrame):
        table = frame[["appid", "jogo"]].drop_duplicates().set_index("appid")
        self.names = table["jogo"].to_dict()
        self.aliases: dict[str, set[int]] = {}
        for appid, name in self.names.items():
            self.aliases.setdefault(normalize(name), set()).add(int(appid))
        for alias, appid in {"cs2": 730, "csgo": 730, "pubg": 578080,
                             "zomboid": 108600, "tf2": 440}.items():
            if appid in self.names:
                self.aliases.setdefault(alias, set()).add(appid)

    def terms(self, appids: tuple[int, ...]) -> frozenset[str]:
        return frozenset(word for alias, ids in self.aliases.items() if ids & set(appids)
                         for word in alias.split())

    def resolve(self, question: str) -> tuple[int, ...]:
        query = normalize(question)
        found, occupied = [], []
        for alias in sorted(self.aliases, key=len, reverse=True):
            for match in re.finditer(rf"(?<!\w){re.escape(alias)}(?!\w)", query):
                if any(match.start() < end and start < match.end() for start, end in occupied):
                    continue
                ids = self.aliases[alias]
                if len(ids) != 1:
                    raise ValueError("Nome ambíguo. Indica o AppID: " + ", ".join(map(str, sorted(ids))))
                found.append((match.start(), next(iter(ids))))
                occupied.append(match.span())
        for match in re.finditer(r"\b\d+\b", query):
            appid = int(match.group())
            explicit = bool(re.search(r"appids?\s*$", query[:match.start()])) or query == match.group()
            listed = bool(re.search(r"\bappids?\b", query))
            if appid in self.names and (explicit or listed or len(match.group()) >= 5):
                found.append((match.start(), appid))
            elif explicit:
                raise ValueError(f"O AppID {appid} não pertence à amostra congelada.")
        return tuple(dict.fromkeys(appid for _, appid in sorted(found)))
