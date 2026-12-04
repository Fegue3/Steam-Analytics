"""Figuras Plotly com o tema da app."""
from __future__ import annotations

from base64 import b64encode

import numpy as np
import pandas as pd
import plotly.graph_objects as go

from data import DAYS, NBSP, day_label, num

ACCENT = "#5dade2"
STRONG = "#2e7bbf"
MUTED = "#8fa3b8"
GRID = "rgba(148,180,214,0.10)"
COMPARE = ["#f2b866", "#b79cf0", "#7fd6b0"]
FONT = dict(family="system-ui, -apple-system, Segoe UI, sans-serif", color="#c9d6e3", size=12)


def base(fig: go.Figure, height: int) -> go.Figure:
    fig.update_layout(
        height=height, margin=dict(l=8, r=8, t=12, b=8), font=FONT,
        paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
        hoverlabel=dict(bgcolor="#1a2a3d", bordercolor=STRONG, font=dict(color="#e6edf5")),
        legend=dict(orientation="h", y=1.08, x=0, bgcolor="rgba(0,0,0,0)"),
        separators=f",{NBSP}", dragmode=False,
    )
    # eixos fixos: arrastar ou fazer pinch no telemóvel não tira os dados do ecrã
    fig.update_xaxes(gridcolor=GRID, zeroline=False, showline=False, fixedrange=True)
    fig.update_yaxes(gridcolor=GRID, zeroline=False, showline=False, fixedrange=True)
    return fig


def day_activity(rows: pd.DataFrame, name: str, hour: int, typical: pd.Series,
                 others: dict[str, pd.Series], median: pd.Series | None, log: bool) -> go.Figure:
    """Jogadores nas 24 horas de um dia. x = hora do dia, para o clique devolver a hora."""
    hours = rows["hora"].dt.hour.to_numpy()
    players = rows["jogadores"].astype(float).to_numpy()
    fig = go.Figure()

    deal = rows["em_desconto"].fillna(False).astype(bool).to_numpy()
    for h in hours[deal]:
        fig.add_vrect(x0=h - 0.5, x1=h + 0.5, y0=0, y1=0.03, fillcolor="#a4d007", opacity=0.85,
                      line_width=0, layer="above")

    fig.add_scatter(x=typical.index, y=typical.values, name="Média habitual a esta hora", mode="lines",
                    line=dict(color=MUTED, width=1.4, dash="dot", shape="spline", smoothing=0.5),
                    hoverinfo="skip")
    if median is not None:
        fig.add_scatter(x=median.index, y=median.values, name="Mediana da categoria", mode="lines",
                        line=dict(color="#c8a96a", width=1.3, dash="dash"), hoverinfo="skip")
    for (other, values), color in zip(others.items(), COMPARE):
        fig.add_scatter(x=values.index, y=values.values, name=other, mode="lines+markers",
                        line=dict(color=color, width=1.8, shape="spline", smoothing=0.5),
                        marker=dict(size=4, color=color), connectgaps=False, hoverinfo="skip")

    sizes = [15 if h == hour else 7 for h in hours]
    fig.add_scatter(
        x=hours, y=players, name=name, mode="lines+markers", connectgaps=False,
        line=dict(color=ACCENT, width=2.6, shape="spline", smoothing=0.5),
        fill="tozeroy" if not others and not log else None, fillcolor="rgba(93,173,226,0.12)",
        marker=dict(size=sizes, color=ACCENT, line=dict(color="#0d151f", width=[3 if h == hour else 1.5 for h in hours])),
        customdata=[[f"{h:02d}h", typical.get(h, float("nan"))] for h in hours],
        hovertemplate="%{customdata[0]} UTC · <b>%{y:,.0f} jogadores</b>"
                      "<br>média habitual %{customdata[1]:,.0f}<extra></extra>",
    )
    fig.add_vline(x=hour, line=dict(color="rgba(230,237,245,0.45)", width=1, dash="dot"))

    base(fig, 360)
    # "x": qualquer ponto da coluna de uma hora escolhe essa hora (alvo grande, fácil de acertar)
    fig.update_layout(hovermode="x",
                      legend=dict(orientation="h", y=1.12, x=0))
    fig.update_xaxes(range=[-0.5, 23.5], tickvals=list(range(0, 24, 2)),
                     ticktext=[f"{h:02d}h" for h in range(0, 24, 2)], showgrid=False)
    fig.update_yaxes(type="log" if log else "linear", rangemode="tozero", tickformat="~s")
    return fig


def heatmap(rows: pd.DataFrame) -> go.Figure:
    table = rows.assign(dia=rows["hora"].dt.normalize()).pivot_table(
        index="dia", columns="hora_dia_utc", values="jogadores", aggfunc="mean")
    labels = [day_label(d) for d in table.index]
    fig = go.Figure(go.Heatmap(
        z=table.values, x=[f"{h:02d}h" for h in table.columns], y=labels,
        colorscale=[[0, "#13202f"], [0.5, STRONG], [1, "#bfe3fb"]], xgap=2, ygap=2,
        hovertemplate="%{y} %{x} UTC<br><b>%{z:,.0f} jogadores</b><extra></extra>",
        colorbar=dict(thickness=10, outlinewidth=0, tickformat="~s"),
    ))
    base(fig, 360)
    fig.update_yaxes(autorange="reversed", showgrid=False)
    fig.update_xaxes(showgrid=False, dtick=3)
    return fig


def daily_profile(rows: pd.DataFrame) -> go.Figure:
    fig = go.Figure()
    for weekend, label, color in ((False, "Dias úteis", "#7f95ad"), (True, "Fim de semana", ACCENT)):
        part = rows[rows["fim_de_semana"] == weekend]
        mean = part.groupby("hora_dia_utc")["jogadores"].mean()
        fig.add_scatter(x=mean.index, y=mean.values, name=label, mode="lines",
                        line=dict(color=color, width=2.4, shape="spline", smoothing=0.5),
                        hovertemplate=f"{label} %{{x}}h UTC<br><b>%{{y:,.0f}}</b><extra></extra>")
    base(fig, 360)
    fig.update_xaxes(tickvals=list(range(0, 24, 3)), ticktext=[f"{h:02d}h" for h in range(0, 24, 3)])
    fig.update_yaxes(rangemode="tozero", tickformat="~s")
    return fig


def sparkline(values: np.ndarray, width: int = 240, height: int = 34) -> str:
    v = np.asarray(values, dtype=float)
    if v.size < 2 or np.all(np.isnan(v)):
        return ""
    lo, hi = np.nanmin(v), np.nanmax(v)
    span = hi - lo or 1
    xs = np.linspace(0, width, v.size)
    ys = height - 3 - (v - lo) / span * (height - 6)
    pts = " ".join(f"{x:.1f},{y:.1f}" for x, y in zip(xs, ys))
    area = f"0,{height} {pts} {width},{height}"
    rising = v[-4:].mean() >= v[:4].mean()
    color = ACCENT if rising else "#7f95ad"
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" preserveAspectRatio="none">'
           f'<polygon points="{area}" fill="{color}" opacity="0.12"/>'
           f'<polyline points="{pts}" fill="none" stroke="{color}" stroke-width="1.6" '
           f'stroke-linejoin="round" vector-effect="non-scaling-stroke"/></svg>')
    # st.html remove <svg> inline; como imagem passa
    return f'<img class="sa-spark" alt="" src="data:image/svg+xml;base64,{b64encode(svg.encode()).decode()}">'



def fmt_hour(h: pd.Timestamp) -> str:
    return f"{DAYS[h.weekday()]} {h:%d/%m %H}h"


__all__ = ["day_activity", "heatmap", "daily_profile", "sparkline", "num", "fmt_hour"]
