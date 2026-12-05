"""Dados da app: dataset final, resumo por jogo, pesquisa e formatação."""
from __future__ import annotations

import difflib
import re
import sys
import unicodedata
from pathlib import Path

import numpy as np
import pandas as pd
import streamlit as st

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.processing.dataset import CATEGORIES, load_dataset  # noqa: E402

CDN = "https://cdn.akamai.steamstatic.com/steam/apps/{}/header.jpg"
IMAGES = ROOT / "data" / "processed" / "imagens.csv"
STORE_URL = "https://store.steampowered.com/app/{}"
DAYS = ["Seg", "Ter", "Qua", "Qui", "Sex", "Sáb", "Dom"]
STADIUM = 65_000  # lugares do Estádio da Luz
_DATA_VERSION = None


# ---------- carregamento (uma vez por servidor) ----------

@st.cache_resource(show_spinner="A carregar 168 000 registos…")
def dataset() -> pd.DataFrame:
    df = load_dataset()
    df["hora"] = df["hora_utc"].dt.tz_localize(None)  # Plotly e sliders trabalham sem fuso
    return df.sort_values(["appid", "hora"], ignore_index=True)


@st.cache_resource
def images() -> dict[int, str]:
    if not IMAGES.exists():
        return {}
    table = pd.read_csv(IMAGES)
    return dict(zip(table["appid"].astype(int), table["url"]))


def image(appid: int) -> str:
    return images().get(int(appid), CDN.format(appid))


@st.cache_resource
def last_hour() -> pd.Timestamp:
    """Última hora com quase todos os jogos observados (a última pode estar incompleta)."""
    df = dataset()
    ok = df[df["estado_jogadores"] == "OK"].groupby("hora").size()
    return ok[ok >= 0.95 * ok.max()].index.max()


@st.cache_resource
def days() -> list[pd.Timestamp]:
    return sorted(dataset()["hora"].dt.normalize().unique())


@st.cache_resource
def coverage() -> float:
    return float((dataset()["estado_jogadores"] == "OK").mean())


@st.cache_resource
def games() -> pd.DataFrame:
    """Uma linha por jogo: ficha, valores atuais, média, pico, tendência e sparkline."""
    df = dataset()
    static = df.groupby("appid").last()  # last() ignora vazios: último valor conhecido
    players = df.pivot(index="hora", columns="appid", values="jogadores").astype(float)

    spark = players.ffill().bfill().resample("6h").mean()

    out = static[["jogo", "categoria", "editora", "produtora", "lancamento", "etiquetas_top",
                  "n_idiomas", "n_plataformas", "steam_deck", "proprietarios_estimados",
                  "popularidade", "preco_usd", "preco_original_usd", "desconto_pct",
                  "em_desconto", "gratuito", "avaliacoes_total", "avaliacoes_positivas_pct",
                  "avaliacao_loja"]].copy()
    out["media"] = players.mean()
    out["pico"] = players.max()
    out["pico_hora"] = players.idxmax()
    out["spark"] = pd.Series({a: spark[a].to_numpy() for a in spark.columns})
    out["pesquisa"] = [haystack(r.jogo, r.editora, r.produtora, r.etiquetas_top)
                       for r in out.itertuples()]
    out["nome_norm"] = out["jogo"].map(normalize)
    return out


def hero_image(appid: int) -> str:
    """Arte larga da biblioteca Steam; o CSS põe a capa por baixo caso falte."""
    return f"https://cdn.akamai.steamstatic.com/steam/apps/{appid}/library_hero.jpg"


@st.cache_resource
def by_day() -> pd.DataFrame:
    """Uma linha por jogo e dia: média, pico, preço, desconto e as 24 horas para o sparkline."""
    df = dataset().assign(dia=lambda d: d["hora"].dt.normalize())
    grouped = df.groupby(["appid", "dia"])
    out = grouped.agg(media_dia=("jogadores", "mean"), pico_dia=("jogadores", "max"),
                      preco_usd=("preco_usd", "last"), preco_original_usd=("preco_original_usd", "last"),
                      desconto_pct=("desconto_pct", "max"),
                      avaliacoes_positivas_pct=("avaliacoes_positivas_pct", "last"))
    out["em_desconto"] = df["em_desconto"].fillna(False).astype(bool).groupby([df["appid"], df["dia"]]).any()
    out["spark_dia"] = pd.Series({k: s.astype(float).to_numpy() for k, s in grouped["jogadores"]})
    out["var_dia"] = (out["media_dia"] / out.groupby(level=0)["media_dia"].shift() - 1) * 100
    return out


def games_on(day: pd.Timestamp | None) -> pd.DataFrame:
    """Tabela da loja. Sem dia: média dos 14 dias. Com dia: média, curva e preço desse dia."""
    out = games().copy()
    if day is None:
        out["jogadores_ref"] = out["media"]
        out["var_ref"] = np.nan
        return out
    daily = by_day().xs(day, level="dia")
    for column in ("preco_usd", "preco_original_usd", "desconto_pct", "em_desconto",
                   "avaliacoes_positivas_pct"):
        out[column] = daily[column]
    out["jogadores_ref"] = daily["media_dia"]
    out["var_ref"] = daily["var_dia"]
    out["spark"] = daily["spark_dia"]
    return out


@st.cache_resource
def hourly_mean() -> pd.DataFrame:
    """Média de jogadores por jogo e hora do dia, nos 14 dias."""
    return dataset().groupby(["appid", "hora_dia_utc"])["jogadores"].mean().unstack()


@st.cache_resource
def category_median() -> pd.DataFrame:
    return (dataset().groupby(["categoria", "hora"], observed=True)["jogadores"]
            .median().unstack(0))


@st.cache_resource(max_entries=64)
def game_rows(appid: int) -> pd.DataFrame:
    df = dataset()
    return df[df["appid"] == appid]


@st.cache_resource
def ranks() -> pd.DataFrame:
    """Posição de cada jogo na sua categoria, em cada hora (1 = mais jogadores)."""
    df = dataset()[["appid", "hora", "categoria", "jogadores"]].dropna(subset=["jogadores"])
    group = df.groupby(["hora", "categoria"], observed=True)["jogadores"]
    out = df.assign(pos=group.rank(ascending=False, method="min").astype(int), total=group.transform("size"))
    return out.set_index(["appid", "hora"])[["pos", "total"]]


def rank_at(appid: int, hour: pd.Timestamp, category: str) -> tuple[int, int] | None:
    try:
        pos, total = ranks().loc[(appid, hour)]
    except KeyError:
        return None
    return int(pos), int(total)


# ---------- pesquisa ----------

def normalize(text: object) -> str:
    text = unicodedata.normalize("NFKD", "" if pd.isna(text) else str(text))
    text = text.encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", " ", text).strip()


def acronym(name: str) -> str:
    """'counter strike 2' -> 'cs2', para pesquisas como 'cs2' ou 'pubg'."""
    return "".join(w if w.isdigit() else w[0] for w in name.split())


def haystack(name, *others) -> str:
    n = normalize(name)
    return " ".join([n, n.replace(" ", ""), acronym(n), *(normalize(o) for o in others)])


def search(table: pd.DataFrame, query: str) -> pd.DataFrame:
    """Todas as palavras têm de aparecer. Nome a começar pelo termo vem primeiro."""
    q = normalize(query)
    if not q:
        return table
    tokens = q.split()
    hit = np.ones(len(table), dtype=bool)
    for token in tokens:
        hit &= table["pesquisa"].str.contains(token, regex=False).to_numpy()
    found = table[hit].copy()
    names = found["nome_norm"]
    found["_score"] = np.select(
        [names == q, names.str.startswith(q), names.str.contains(rf"\b{re.escape(tokens[0])}"),
         names.str.contains(q, regex=False)],
        [0, 1, 2, 3], default=4)
    return found.sort_values(["_score", "media"], ascending=[True, False]).drop(columns="_score")


def suggestions(table: pd.DataFrame, query: str, n: int = 3) -> list[int]:
    q = normalize(query)
    names = dict(zip(table["nome_norm"], table.index))
    close = difflib.get_close_matches(q, names, n=n, cutoff=0.5)
    if not close:  # tenta palavra a palavra, ex.: 'witchr' -> 'the witcher 3'
        words = {w: k for k in names for w in k.split() if len(w) > 2}
        close = [words[w] for t in q.split() for w in difflib.get_close_matches(t, words, n=n, cutoff=0.7)]
    return list(dict.fromkeys(names[c] for c in close))[:n]


# ---------- formatação (pt-PT) ----------

NBSP = " "


def num(value: float | None, decimals: int = 0) -> str:
    if value is None or pd.isna(value):
        return "s/d"
    text = f"{value:,.{decimals}f}".replace(",", "X").replace(".", ",").replace("X", NBSP)
    return text


def compact(value: float | None) -> str:
    if value is None or pd.isna(value):
        return "s/d"
    for size, unit in ((1e9, "mM"), (1e6, "M"), (1e3, "mil")):
        if abs(value) >= size:
            return f"{num(value / size, 1 if abs(value) < 10 * size else 0)}{NBSP}{unit}"
    return num(value)


def flag(value) -> bool:
    """Booleano com falta (pd.NA) conta como falso."""
    return bool(value) if pd.notna(value) else False


def price(row) -> str:
    if flag(row.gratuito) or (row.preco_usd == 0):
        return "Grátis"
    return "s/d" if pd.isna(row.preco_usd) else f"${row.preco_usd:.2f}"


def when(hour: pd.Timestamp) -> str:
    return f"{DAYS[hour.weekday()]} {hour:%d/%m} {hour:%H}h"


def day_label(day: pd.Timestamp) -> str:
    return f"{DAYS[day.weekday()]} {day:%d/%m}"


def review_tone(pct: float | None) -> str:
    if pct is None or pd.isna(pct):
        return "none"
    return "pos" if pct >= 70 else "mix" if pct >= 40 else "neg"


REVIEW_PT = {
    "Overwhelmingly Positive": "Extremamente positivas", "Very Positive": "Muito positivas",
    "Positive": "Positivas", "Mostly Positive": "Maioritariamente positivas", "Mixed": "Variadas",
    "Mostly Negative": "Maioritariamente negativas", "Negative": "Negativas",
    "Very Negative": "Muito negativas", "Overwhelmingly Negative": "Extremamente negativas",
}




@st.cache_resource
def warm_up() -> None:
    """Calcula em segundo plano o que a página do jogo e o filtro por dia vão pedir."""
    import threading
    jobs = (by_day, ranks, hourly_mean, category_median)
    threading.Thread(target=lambda: [job() for job in jobs], daemon=True).start()


def refresh_if_changed() -> None:
    """Invalida apenas recursos da app quando o CSV do snapshot é substituído."""
    global _DATA_VERSION
    path = ROOT / "data/processed/steam_dataset.csv"
    version = (path.stat().st_mtime_ns, path.stat().st_size)
    if _DATA_VERSION is not None and version != _DATA_VERSION:
        for cached in (dataset, last_hour, days, coverage, games, by_day, hourly_mean,
                       category_median, game_rows, ranks, warm_up):
            cached.clear()
    _DATA_VERSION = version


@st.cache_resource(show_spinner=False)  # o assistente já mostra o seu indicador
def _rag_engine(version, _frame):
    from rag import Assistant
    return Assistant(frame=_frame, root=ROOT)


def rag_engine():
    from rag.corpus import fingerprint
    return _rag_engine(fingerprint(ROOT), dataset())


# ---------- navegação (sem recarregar a página) ----------

def _navigated() -> None:
    st.session_state._scroll_top = True
    st.session_state._nav = st.session_state.get("_nav", 0) + 1


def open_game(appid: int) -> None:
    st.query_params.pop("view", None)
    st.query_params["app"] = str(appid)
    _navigated()


def open_store() -> None:
    st.query_params.pop("view", None)
    st.query_params.pop("app", None)
    _navigated()


def open_chat() -> None:
    """Captura o estado atual, incluindo alterações feitas pelo fragmento do jogo."""
    ss = st.session_state
    app = st.query_params.get("app", "")
    appid = int(app) if app.isdigit() and int(app) in games().index else None
    day = ss.get(f"day_{appid}") if appid else ss.get("day")
    selected_day = day.date().isoformat() if isinstance(day, pd.Timestamp) else None
    category = None if appid else ss.get("cat")
    ss.rag_page_context = {"appids": (appid,) if appid else (),
                           "category": category if category in CATEGORIES else None,
                           "start": selected_day, "end": selected_day}
    st.query_params["view"] = "assistente"
    _navigated()
