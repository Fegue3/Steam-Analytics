"""Corpus local permitido: documentação, Markdown da EDA e uma ficha por jogo."""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
import re

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
TEXT_FILES = ("README.md", "docs/acquisition.md", "docs/processing.md")
STUDY_NOTEBOOK = "steam_analytics.ipynb"
INPUT_FILES = (*TEXT_FILES, STUDY_NOTEBOOK, "config/games.csv",
               "data/processed/steam_dataset.csv", "data/clean/metadados_diarios.csv",
               "data/clean/steamspy_diario.csv", "data/clean/manifest.json")


@dataclass(frozen=True)
class Source:
    id: str
    path: str
    title: str
    text: str
    locator: str = ""
    kind: str = "study"
    rqs: tuple[int, ...] = ()
    appid: int | None = None
    version: str = ""


def fingerprint(root: Path = ROOT) -> tuple:
    """Chave barata para invalidar a cache quando muda algum input local."""
    return tuple((name, (root / name).stat().st_mtime_ns, (root / name).stat().st_size)
                 for name in INPUT_FILES)


def digest(path: Path) -> str:
    result = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            result.update(block)
    return result.hexdigest()


def latest_valid(table: pd.DataFrame, state: str) -> pd.DataFrame:
    """Seleciona uma linha completa; não mistura campos de datas diferentes."""
    return (table.loc[table[state].eq("OK")].sort_values("data_utc", kind="stable")
            .groupby("appid", sort=False).tail(1).set_index("appid"))


def _parts(text: str, max_words: int = 300):
    paragraphs = re.split(r"\n\s*\n", text.strip())
    current: list[str] = []
    size = 0
    for paragraph in paragraphs:
        words = paragraph.split()
        if current and size + len(words) > max_words:
            yield "\n\n".join(current)
            current, size = [], 0
        if len(words) > max_words:
            for start in range(0, len(words), max_words):
                yield " ".join(words[start:start + max_words])
        else:
            current.append(paragraph)
            size += len(words)
    if current:
        yield "\n\n".join(current)


def _sections(text: str):
    return re.split(r"(?m)(?=^#{1,4} |^\*\*RQ[1-6]\. |^\*\*Limitações\*\*)", text)


def _study_markdown(notebook: dict):
    """Texto do capítulo 8, com os índices/IDs originais; ignora código e outputs."""
    inside = False
    for index, cell in enumerate(notebook["cells"]):
        if cell["cell_type"] != "markdown":
            continue
        lines = []
        fence = None
        for line in "".join(cell.get("source", [])).splitlines(keepends=True):
            marker = re.match(r"^[ \t]*(`{3,}|~{3,})", line)
            if marker:
                delimiter = marker.group(1)
                if fence is None:
                    fence = delimiter
                elif delimiter[0] == fence[0] and len(delimiter) >= len(fence):
                    fence = None
                continue
            if fence is not None:
                continue
            heading = re.match(r"^##[ \t]+(.+?)\s*$", line)
            if heading:
                if inside:
                    if lines:
                        yield index, cell, "".join(lines)
                    return
                if re.match(r"8\.[ \t]+", heading.group(1)):
                    inside = True
            if inside:
                lines.append(line)
        if lines:
            yield index, cell, "".join(lines)
    if not inside:
        raise ValueError(f"Não encontrei o capítulo 8 em {STUDY_NOTEBOOK}.")


def build_corpus(root: Path = ROOT) -> list[Source]:
    documents: list[Source] = []

    def add(path, title, text, locator="", kind="study", rqs=(), appid=None, version=""):
        for index, part in enumerate(_parts(text)):
            if not part.strip():
                continue
            if not any(line.strip() and not re.match(r"^\s*#{1,6}\s", line) for line in part.splitlines()):
                continue  # Um título isolado não sustenta uma resposta.
            identity = f"{path}|{locator}|{title}|{index}"
            documents.append(Source(hashlib.sha256(identity.encode()).hexdigest()[:16],
                                    path, title, part, locator, kind, tuple(rqs), appid, version))

    for name in TEXT_FILES:
        path = root / name
        title = name
        for section in _sections(path.read_text(encoding="utf-8")):
            if not section.strip():
                continue
            if section.startswith("#"):
                title = section.splitlines()[0].lstrip("# ")
            add(name, title, section, kind="documentation", version=digest(path))

    name = STUDY_NOTEBOOK
    path = root / name
    notebook = json.loads(path.read_text(encoding="utf-8"))
    title, active_rqs = "EDA", ()
    version = digest(path)
    for index, cell, text in _study_markdown(notebook):
        for section in _sections(text):
            if not section.strip():
                continue
            first = section.strip().splitlines()[0]
            if first.startswith("#") or first.startswith("**RQ"):
                title = first.lstrip("# ").strip("*")
                active_rqs = tuple(int(n) for n in re.findall(r"RQ([1-6])", title))
            kind = "study"
            if first.startswith("**Limitações"):
                title, kind, active_rqs = "Limitações do estudo", "limitations", ()
            add(name, title, section, f"célula {index} · {cell.get('id', index)}",
                kind, active_rqs, version=version)

    metadata = pd.read_csv(root / "data/clean/metadados_diarios.csv", encoding="utf-8-sig")
    meta = latest_valid(metadata, "estado_metadados")
    spy = latest_valid(pd.read_csv(root / "data/clean/steamspy_diario.csv", encoding="utf-8-sig"),
                       "estado_steamspy")
    games = pd.read_csv(root / "config/games.csv")
    version = digest(root / "data/clean/metadados_diarios.csv")

    def value(row, key):
        item = row.get(key)
        return str(item) if pd.notna(item) and str(item).strip() else "Desconhecido"

    for game in games.itertuples(index=False):
        row = meta.loc[game.appid] if game.appid in meta.index else pd.Series(dtype=object)
        lines = [f"{game.name} · AppID {game.appid}",
                 f"Categoria da amostra: {value(row, 'categoria')}",
                 f"Ficha de {value(row, 'data_utc')} UTC; estado: {value(row, 'estado_metadados')}"]
        for label, key in [("Descrição", "descricao"), ("Editora", "editora"),
                           ("Produtora", "produtora"), ("Lançamento", "lancamento"),
                           ("Etiquetas", "etiquetas_com_peso"), ("Idiomas (quantidade)", "idiomas"),
                           ("Windows", "windows"), ("macOS", "mac"), ("Linux", "linux"),
                           ("Steam Deck", "steam_deck")]:
            lines.append(f"{label}: {value(row, key)}")
        if game.appid in spy.index:
            owner = spy.loc[game.appid]
            lines.append(f"SteamSpy ({value(owner, 'data_utc')} UTC): intervalo estimado "
                         f"{value(owner, 'proprietarios_min_estimados')} a "
                         f"{value(owner, 'proprietarios_max_estimados')} proprietários; não são vendas.")
        else:
            lines.append("SteamSpy: sem estimativa válida de proprietários.")
        # A ficha constitui um documento único, mesmo quando tem muitas etiquetas.
        documents.append(Source(f"game-{game.appid}", "data/clean/metadados_diarios.csv",
                                game.name, "\n".join(lines),
                                f"appid={game.appid}; data_utc={value(row, 'data_utc')}; "
                                f"recolha={value(row, 'recolha_metadados_utc')}",
                                "game", (), int(game.appid), version))
    return documents
