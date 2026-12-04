"""Página da loja: cabeçalho, pesquisa, carrossel dos mais jogados e grelha de jogos."""
from __future__ import annotations

from html import escape
from pathlib import Path

import pandas as pd
import streamlit as st
import streamlit.components.v1 as components

import data
from charts import sparkline

PAGE = 24
SLIDE_SECONDS = 6
ALL = "Todas"
PERIOD = "periodo"
CAROUSEL = (Path(__file__).parent / "carousel.html").read_text(encoding="utf-8")
SORTS = {
    "Mais jogados": ("jogadores_ref", False),
    "Melhor avaliados": ("avaliacoes_positivas_pct", False),
    "Maior desconto": ("desconto_pct", False),
    "Mais recentes": ("lancamento", False),
    "Nome (A a Z)": ("jogo", True),
}
SORT_DEFAULT = next(iter(SORTS))
RELEVANCE = "Relevância"


# ---------- peças de HTML ----------

def price_tag(row) -> str:
    if data.flag(row.em_desconto) and row.desconto_pct > 0:
        return (f'<span class="sa-price deal"><span class="cut">-{row.desconto_pct:.0f}%</span>'
                f'<span class="stack"><span class="orig">${row.preco_original_usd:.2f}</span>'
                f'<span class="final">${row.preco_usd:.2f}</span></span></span>')
    label = data.price(row)
    return "" if label == "s/d" else f'<span class="sa-price"><span class="final">{label}</span></span>'


def trend(value: float, versus: str) -> str:
    if pd.isna(value) or abs(value) < 0.5:
        return ""
    arrow, tone = ("▲", "up") if value > 0 else ("▼", "down")
    return f'<span class="sa-trend {tone}" title="{versus}">{arrow} {data.num(abs(value))}%</span>'


def card(appid: int, row, i: int, by_day: bool) -> str:
    name = escape(row.jogo)
    tone = data.review_tone(row.avaliacoes_positivas_pct)
    reviews = "sem avaliações" if tone == "none" else f"{row.avaliacoes_positivas_pct:.0f}% positivas"
    live = f"{data.compact(row.jogadores_ref)} em média"
    versus = "face ao dia anterior"
    return f"""
<div class="sa-card" style="--i:{min(i, 12)}">
  <div class="sa-thumb"><span class="ph">{name}</span><img src="{data.image(appid)}" loading="lazy" alt=""></div>
  <div class="sa-body">
    <div class="sa-name">{name}</div>
    <div class="sa-meta"><span>{escape(row.categoria)}</span><span class="sa-rev {tone}">{reviews}</span></div>
    {sparkline(row.spark)}
    <div class="sa-row"><span class="sa-live">{live} {trend(row.var_ref, versus) if by_day else ""}</span>{price_tag(row)}</div>
  </div>
</div>"""


def masthead() -> None:
    st.html("""
<header class="sa-masthead">
  <div class="sa-wordmark">STEAM <span>ANALYTICS</span></div>
  <div class="sa-rule"></div>
  <p>Demonstração dos 500 jogos selecionados na Steam, de hora a hora, entre 28/10 e 10/11/2026</p>
</header>""")


# ---------- carrossel ----------

def slide(appid: int, row, i: int) -> str:
    tone = data.review_tone(row.avaliacoes_positivas_pct)
    reviews = "" if tone == "none" else f'<span class="rev {tone}">{row.avaliacoes_positivas_pct:.0f}% positivas</span>'
    label = data.price(row)
    if data.flag(row.em_desconto) and row.desconto_pct > 0:
        price = f'<span class="price"><span class="cut">-{row.desconto_pct:.0f}%</span><span>{label}</span></span>'
    else:
        price = "" if label == "s/d" else f'<span class="price"><span>{label}</span></span>'
    return f"""
<div class="slide" data-app="{appid}">
  <img class="art" alt="" data-src="{data.hero_image(appid)}" data-fallback="{data.image(appid)}">
  <div class="veil"></div>
  <div class="copy">
    <div class="kicker">#{i + 1} mais jogado · 28/10 a 10/11</div>
    <h2>{escape(row.jogo)}</h2>
    <div class="live"><b>{data.num(row.media)}</b> jogadores em média · pico de {data.num(row.pico)}</div>
    <div class="meta"><span>{escape(row.categoria)}</span>{reviews}{price}</div>
    <div class="cta">Ver jogo</div>
  </div>
</div>"""


def carousel() -> None:
    """O carrossel corre no browser; os botões escondidos fazem a navegação no Streamlit."""
    top = data.games().nlargest(10, "media")
    with st.container(key="herolinks"):
        for appid in top.index:
            st.button(str(appid), key=f"heroopen-{appid}", on_click=data.open_game, args=(appid,))
    slides = "".join(slide(appid, row, i) for i, (appid, row) in enumerate(top.iterrows()))
    dots = "".join(f'<button class="dot" aria-label="Slide {i + 1}"></button>' for i in range(len(top)))
    html = (CAROUSEL.replace("__SLIDES__", slides).replace("__DOTS__", dots)
            .replace("__SECONDS__", str(SLIDE_SECONDS)))
    with st.container(key="hero"):
        components.html(html, height=400)


# ---------- filtros ----------

def init_from_url() -> None:
    p, ss = st.query_params, st.session_state
    ss.setdefault("cat", p.get("cat") if p.get("cat") in data.CATEGORIES else ALL)
    ss.setdefault("free", p.get("free") == "1")
    ss.setdefault("deal", p.get("deal") == "1")
    day = pd.Timestamp(p["dia"]) if p.get("dia") else None
    ss.setdefault("day", day if day in data.days() else PERIOD)
    if p.get("sort") in SORTS:
        ss.setdefault("sort", p.get("sort"))
    if ss.get("cat") is None:  # clicar na categoria ativa desmarca; volta a "Todas"
        ss.cat = ALL


def sync_params(query, category, sort, free, deal, day) -> None:
    wanted = {"q": query, "cat": "" if category == ALL else category,
              "sort": "" if sort in (SORT_DEFAULT, RELEVANCE) else sort,
              "free": "1" if free else "", "deal": "1" if deal else "",
              "dia": "" if day is None else f"{day:%Y-%m-%d}"}
    for key, value in wanted.items():
        if value and st.query_params.get(key) != value:
            st.query_params[key] = value
        elif not value and key in st.query_params:
            del st.query_params[key]


def set_query(text: str) -> None:
    st.session_state.q = text


def filters(query: str):
    ss = st.session_state
    options = ([RELEVANCE] if query else []) + list(SORTS)
    new_query = ss.get("_lastq") != query
    ss._lastq = query
    if ss.get("sort") not in options or (query and new_query and ss.sort == SORT_DEFAULT):
        ss.sort = options[0]

    with st.container(key="filters"):
        category = st.pills("Categoria", [ALL, *data.CATEGORIES], key="cat", label_visibility="collapsed")
        c_day, c_sort, c_free, c_deal, c_count = st.columns([1.5, 1.5, 0.8, 1, 1.1], vertical_alignment="bottom")
        day = c_day.selectbox("Ver por dia", [PERIOD, *data.days()], key="day",
                              format_func=lambda d: "Os 14 dias (28/10 a 10/11)" if isinstance(d, str)
                              else data.day_label(d))
        day = None if isinstance(day, str) else day
        sort = c_sort.selectbox("Ordenar por", options, key="sort")
        free = c_free.toggle("Grátis", key="free")
        deal = c_deal.toggle("Em desconto", key="deal")
        count = c_count.empty()
    sync_params(query, category, sort, free, deal, day)
    return category or ALL, sort, free, deal, day, count


# ---------- página ----------

def render() -> None:
    init_from_url()
    masthead()
    with st.container(key="search"):
        st.text_input("Pesquisar", key="q", label_visibility="collapsed", icon=":material/search:",
                      placeholder="Pesquisar entre 500 jogos por nome, editora ou etiqueta")
    query = st.session_state.get("q", "").strip()

    if not query:
        st.html('<div class="sa-section">Mais jogados <small>média de jogadores em simultâneo nos 14 dias</small></div>')
        carousel()

    st.html('<div class="sa-section">Explorar</div>' if not query else
            f'<div class="sa-section">Resultados para “{escape(query)}”</div>')
    category, sort, free, deal, day, count = filters(query)

    table = data.games_on(day)
    shown = data.search(table, query)
    if category != ALL:
        shown = shown[shown["categoria"] == category]
    if free:
        shown = shown[shown["gratuito"].fillna(False).astype(bool)]
    if deal:
        shown = shown[shown["em_desconto"].fillna(False).astype(bool)]
    if sort != RELEVANCE:
        column, ascending = SORTS[sort]
        shown = shown.sort_values(column, ascending=ascending, na_position="last")
    count.html(f'<div class="sa-count"><b>{len(shown)}</b> jogos</div>')

    if shown.empty:
        st.html('<p class="sa-empty">Nenhum jogo corresponde a esta pesquisa e filtros.</p>')
        ideas = data.suggestions(table, query) if query else []
        if ideas:
            st.caption("Querias dizer:")
            cols = st.columns(len(ideas) + 3)
            for col, appid in zip(cols, ideas):
                col.button(table.at[appid, "jogo"], key=f"sug_{appid}", on_click=set_query,
                           args=(table.at[appid, "jogo"],))
        return

    signature = (query, category, sort, free, deal, day)
    if st.session_state.get("_sig") != signature:
        st.session_state._sig, st.session_state.limit = signature, PAGE
    limit = st.session_state.limit

    with st.container(key="grid"):
        for i, (appid, row) in enumerate(shown.head(limit).iterrows()):
            with st.container(key=f"card-{appid}"):
                st.html(card(appid, row, i, day is not None))
                st.button(row.jogo, key=f"open-{appid}", on_click=data.open_game, args=(appid,))
    if len(shown) > limit:
        _, mid, _ = st.columns([2, 1, 2])
        if mid.button(f"Mostrar mais ({len(shown) - limit})", width="stretch", key="more"):
            st.session_state.limit += PAGE
            st.rerun()
