"""Página do jogo: ficha, indicadores da hora escolhida e atividade de um dia."""
from __future__ import annotations

from html import escape

import pandas as pd
import streamlit as st
import streamlit.components.v1 as components

import charts
import data

STATE_PILL = {"OK": ("ok", "OK"), "Sem dados": ("warn", "sem dados"), "Ausente": ("bad", "sem registo")}


def pct(value) -> str:
    return "s/d" if pd.isna(value) else f"{data.num(value)}%"


# ---------- ficha ----------

def hero(appid: int, g) -> None:
    tags = [t.strip() for t in str(g.etiquetas_top or "").split(";") if t.strip()]
    chips = "".join(f'<span class="sa-chip">{escape(t)}</span>' for t in tags)
    released = "s/d" if pd.isna(g.lancamento) else f"{g.lancamento:%d/%m/%Y}"
    dev = escape(str(g.produtora)) if pd.notna(g.produtora) else "s/d"
    pub = escape(str(g.editora)) if pd.notna(g.editora) else "s/d"
    by = f"<b>{dev}</b>" if dev == pub else f"Produção <b>{dev}</b> · Edição <b>{pub}</b>"
    st.html(f"""
<div class="sa-hero">
  <div class="bg" style="background-image:url('{data.image(appid)}')"></div><div class="veil"></div>
  <div class="content">
    <img class="cover" src="{data.image(appid)}" alt="">
    <div>
      <div class="kicker">{escape(g.categoria)}</div>
      <h1>{escape(g.jogo)}</h1>
      <div class="by">{by}</div>
      <div class="sa-chips">{chips}</div>
      <div class="sa-facts">
        <div><b>{released}</b>lançamento</div>
        <div><b>{data.num(g.n_idiomas)}</b>idiomas</div>
        <div><b>{data.num(g.n_plataformas)} de 3</b>plataformas</div>
        <div><b>{escape(str(g.steam_deck)) if pd.notna(g.steam_deck) else "s/d"}</b>Steam Deck</div>
        <div><b>{escape(str(g.popularidade))}</b>popularidade</div>
      </div>
      <a class="sa-store" href="{data.STORE_URL.format(appid)}" target="_blank">Abrir na Steam ↗</a>
    </div>
  </div>
</div>""")


# ---------- indicadores da hora ----------

def tiles_for(appid: int, g, rows: pd.DataFrame, moment: pd.Timestamp) -> list[tuple[str, str, str]]:
    at = rows[rows["hora"] == moment]
    r = at.iloc[0] if not at.empty else None
    players = None if r is None else r.jogadores

    if r is None or pd.isna(players):
        p_val, p_sub = "Sem registo", "a recolha falhou"
        rank_val, rank_sub = "s/d", escape(g.categoria)
    else:
        p_val = data.num(players)
        p_sub = "jogadores em simultâneo"
        if pd.notna(r.var_jogadores_1h_pct):
            v = r.var_jogadores_1h_pct
            p_sub = (f'<span class="{"up" if v >= 0 else "down"}">{"+" if v >= 0 else "−"}'
                     f'{data.num(abs(v), 1)}%</span> vs. {(moment.hour - 1) % 24:02d}h')
        rank = data.rank_at(appid, moment, g.categoria)
        rank_val = f"#{rank[0]}" if rank else "s/d"
        size = int((data.games()["categoria"] == g.categoria).sum())
        rank_sub = escape(g.categoria) if not rank else (
            f"de {rank[1]} em {escape(g.categoria)}" if rank[1] == size
            else f"de {rank[1]} com dados em {escape(g.categoria)}")

    if r is None or pd.isna(r.preco_usd):
        price_val, price_sub = "s/d", "sem dados da loja"
    elif data.flag(r.gratuito) or r.preco_usd == 0:
        price_val, price_sub = "Grátis", "gratuito"
    elif data.flag(r.em_desconto):
        price_val = f"${r.preco_usd:.2f}"
        price_sub = f'<span class="deal">-{r.desconto_pct:.0f}%</span> era ${r.preco_original_usd:.2f}'
    else:
        price_val, price_sub = f"${r.preco_usd:.2f}", "preço normal"

    if r is None or pd.isna(r.avaliacoes_positivas_pct):
        rev_val, rev_sub = "s/d", "sem dados da loja"
    else:
        rev_val = pct(r.avaliacoes_positivas_pct)
        new = "" if pd.isna(r.novas_avaliacoes_1h) else f" (+{data.num(r.novas_avaliacoes_1h)})"
        rev_sub = f"{data.num(r.avaliacoes_total)} avaliações{new}"

    return [
        ("Jogadores", p_val, p_sub),
        ("Posição", rank_val, rank_sub),
        ("Preço", price_val, price_sub),
        ("Avaliações positivas", rev_val, rev_sub),
        ("Pico do período", data.num(g.pico), f"{data.when(g.pico_hora)} UTC"),
        ("Proprietários", f"≈{data.compact(g.proprietarios_estimados)}", "estimativa SteamSpy"),
    ]


def kpis(appid: int, tiles: list[tuple[str, str, str]]) -> None:
    """Só os valores que mudaram desde a última hora vista ganham a animação."""
    key = f"_kpi_{appid}"
    before = st.session_state.get(key, {})
    st.session_state[key] = {label: value for label, value, _ in tiles}
    html = "".join(
        f'<div class="sa-kpi{" changed" if before and before.get(label) != value else ""}">'
        f'<span>{label}</span><b>{value}</b><small>{sub}</small></div>'
        for label, value, sub in tiles)
    st.html(f'<div class="sa-kpis">{html}</div>')


# ---------- seleção ----------

MONTHS = ["", "Janeiro", "Fevereiro", "Março", "Abril", "Maio", "Junho", "Julho", "Agosto",
          "Setembro", "Outubro", "Novembro", "Dezembro"]


CHART_CONFIG = {"displayModeBar": False, "scrollZoom": False, "doubleClick": False}


def short_day(day: pd.Timestamp) -> str:
    return f"{data.DAYS[day.weekday()]} {day.day}"


def month_marks(days: list[pd.Timestamp]) -> str:
    """Nome do mês por cima do primeiro dia de cada mês, e um separador antes do dia 1."""
    rules = []
    for i, day in enumerate(days, 1):
        if i == 1 or day.day == 1:
            pill = f".st-key-days button:nth-of-type({i})"
            rules.append(f'{pill}::before {{ content: "{MONTHS[day.month]}"; }}')
            if i > 1:
                rules.append(f"{pill} {{ margin-left: 1.3rem; }} {pill}::after {{ content: ''; }}")
    return "<style>" + "\n".join(rules) + "</style>"


def apply_click(appid: int, day_key: str, hour_key: str) -> None:
    """Um clique novo no gráfico muda a hora; cliques antigos ficam ignorados."""
    event = st.session_state.get(f"chart_{appid}")
    points = event["selection"]["points"] if event else []
    if not points or points[0].get("x") is None:
        return
    mark = (st.session_state[day_key], int(round(float(points[0]["x"]))))
    if st.session_state.get(f"_seen_{appid}") == mark:
        return
    st.session_state[f"_seen_{appid}"] = mark
    st.session_state[hour_key] = mark[1]


@st.fragment
def explorer(appid: int) -> None:
    table = data.games()
    g = table.loc[appid]
    rows = data.game_rows(appid)
    days = data.days()
    now = data.last_hour()  # hora mostrada ao abrir: a última hora completa
    ss = st.session_state
    day_key, hour_key = f"day_{appid}", f"hour_{appid}"
    ss.setdefault(day_key, now.normalize())
    ss.setdefault(hour_key, now.hour)
    if ss[day_key] is None:  # clicar no dia ativo desmarca; mantém o anterior
        ss[day_key] = ss.get(f"_last_day_{appid}", now.normalize())
    ss[f"_last_day_{appid}"] = ss[day_key]
    apply_click(appid, day_key, hour_key)

    st.html('<div class="sa-section">Atividade por dia <small>escolhe um dia e clica numa hora do gráfico</small></div>')
    st.html(month_marks(days))
    with st.container(key="days"):
        st.pills("Dia", days, key=day_key, format_func=short_day, label_visibility="collapsed")
    # no telemóvel os dias fazem scroll lateral: mostra o dia escolhido sem mexer na página
    with st.container(key="daysscroll"):
        components.html(
            f"<script>/*{ss[day_key]}*/function go(){{const d=window.parent.document;"
            "const g=d.querySelector('.st-key-days [data-testid=\"stButtonGroup\"]');"
            "const b=g&&g.querySelector('[aria-checked=\"true\"]');"
            "if(b&&g.scrollWidth>g.clientWidth)g.scrollLeft+=b.getBoundingClientRect().left"
            "-g.getBoundingClientRect().left-(g.clientWidth-b.offsetWidth)/2;}"
            "[0,300,1000].forEach(t=>setTimeout(go,t));</script>",
            height=0)

    day, hour = ss[day_key], ss[hour_key]
    moment = day + pd.Timedelta(hours=hour)
    at = rows[rows["hora"] == moment]
    pills = ""
    if not at.empty:
        for label, column in (("jogadores", "estado_jogadores"), ("loja", "estado_loja")):
            cls, txt = STATE_PILL.get(str(at.iloc[0][column]), ("warn", str(at.iloc[0][column])))
            pills += f'<span class="sa-pill {cls}">{label}: {txt}</span>'
    st.html(f'<div class="sa-moment-head"><span class="when">{data.day_label(day)} · {hour:02d}h UTC</span>'
            f'{pills}</div>')
    kpis(appid, tiles_for(appid, g, rows, moment))

    players = None if at.empty else at.iloc[0].jogadores
    if players is not None and pd.notna(players) and players >= data.STADIUM:
        st.html(f'<p class="sa-fun">Às {hour:02d}h havia gente suficiente para encher o Estádio da Luz '
                f'<b>{data.num(players / data.STADIUM, 1)}</b> vezes.</p>')

    # --- gráfico do dia ---
    st.html("<div style=\"height:0.6rem\"></div>")
    c1, c2, c3 = st.columns([5, 1.7, 1.2], vertical_alignment="center")
    others_ids = c1.multiselect(
        "Comparar com", [a for a in table.sort_values("media", ascending=False).index if a != appid],
        max_selections=3, format_func=lambda a: table.at[a, "jogo"], key=f"cmp_{appid}",
        placeholder="Comparar com outros jogos (até 3)", label_visibility="collapsed")
    show_median = c2.toggle("Mediana da categoria", key=f"med_{appid}")
    log = c3.toggle("Escala log", key=f"log_{appid}")

    today = rows[rows["hora"].dt.normalize() == day]

    def by_hour(df: pd.DataFrame) -> pd.Series:
        part = df[df["hora"].dt.normalize() == day]
        return pd.Series(part["jogadores"].astype(float).to_numpy(), index=part["hora"].dt.hour)

    others = {table.at[a, "jogo"]: by_hour(data.game_rows(a)) for a in others_ids}
    median = None
    if show_median:
        m = data.category_median()[g.categoria]
        m = m[m.index.normalize() == day]
        median = pd.Series(m.to_numpy(), index=m.index.hour)
    fig = charts.day_activity(today, g.jogo, hour, data.hourly_mean().loc[appid], others, median, log)
    st.plotly_chart(fig, key=f"chart_{appid}", on_select="rerun", selection_mode="points",
                    config=CHART_CONFIG)
    st.select_slider("Hora (UTC)", list(range(24)), key=hour_key, format_func=lambda h: f"{h:02d}h")
    st.html('<p class="sa-note">Linha pontilhada: média deste jogo a cada hora nos 14 dias. '
            'Faixa verde em baixo: horas em desconto. Falhas na linha: horas sem registo.</p>')

    with st.expander("Ver as linhas do dataset para este dia"):
        st.dataframe(today.drop(columns=["hora"]), hide_index=True, height=320)


# ---------- página ----------

def render(appid: int) -> None:
    g = data.games().loc[appid]
    rows = data.game_rows(appid)

    back, crumb = st.columns([1, 8], vertical_alignment="center")
    back.button("Loja", icon=":material/arrow_back:", type="tertiary", on_click=data.open_store, key="back")
    crumb.html(f'<div class="sa-crumb">Steam <span>Analytics</span> / {escape(g.categoria)} / '
               f'<b>{escape(g.jogo)}</b></div>')

    hero(appid, g)
    explorer(appid)

    st.html('<div class="sa-section">Padrões nos 14 dias <small>horas em UTC</small></div>')
    h1, h2 = st.columns([1.35, 1], gap="medium")
    with h1:
        st.html('<div class="sa-chart-title">Cada dia, hora a hora'
                '<small>Uma linha representa um dia. Quanto mais claro, mais jogadores.</small></div>')
        st.plotly_chart(charts.heatmap(rows), config=CHART_CONFIG, key=f"heat_{appid}")
    with h2:
        st.html(f'<div class="sa-chart-title">Um dia típico<small>{typical_day(appid, rows)}</small></div>')
        st.plotly_chart(charts.daily_profile(rows), config=CHART_CONFIG, key=f"prof_{appid}")


def typical_day(appid: int, rows: pd.DataFrame) -> str:
    """Resume o gráfico do dia típico numa frase: diferença do fim de semana, pico e vale."""
    weekend = rows["fim_de_semana"].fillna(False).astype(bool)
    weekday_mean = rows.loc[~weekend, "jogadores"].astype(float).mean()
    weekend_mean = rows.loc[weekend, "jogadores"].astype(float).mean()
    hourly = data.hourly_mean().loc[appid]
    text = "Média de cada hora, a separar dias úteis e fim de semana."
    if pd.notna(weekday_mean) and weekday_mean > 0 and pd.notna(weekend_mean):
        diff = (weekend_mean / weekday_mean - 1) * 100
        more = "mais" if diff >= 0 else "menos"
        text += f" Ao fim de semana há {data.num(abs(diff))}% {more} jogadores."
    if hourly.notna().any():
        text += f" Pico às {int(hourly.idxmax()):02d}h, mínimo às {int(hourly.idxmin()):02d}h."
    return text
