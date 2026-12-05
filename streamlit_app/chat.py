"""Interface da conversa. Pesquisa, validação e cálculos pertencem a rag/."""
from __future__ import annotations

from dataclasses import replace
from html import escape
import time
from uuid import uuid4

import pandas as pd
import streamlit as st
import streamlit.components.v1 as components

import data
from rag import Conversation, Scope
from rag.llm import LLMConfig
from rag import llm

SUGGESTIONS = {
    "RQ1 · Ritmos": "Como varia a atividade entre dias úteis e fins de semana?",
    "RQ2 · Categorias": "Que diferenças existem entre jogos gratuitos e pagos por categoria?",
    "RQ3 · Avaliações": "Os jogos mais bem avaliados têm mais jogadores?",
    "RQ4 · Descontos": "O que concluiu a análise sobre os descontos e quais são as limitações?",
    "RQ5 · Características": "Que características do jogo, como idiomas, plataformas e Steam Deck, acompanham uma maior atividade?",
    "RQ6 · Evolução": "Como evoluiu a atividade ao longo das duas semanas e que jogos ganharam ou perderam jogadores?",
    "Top 5 global": "Quais foram os cinco jogos com maior média de jogadores em todos os jogos?",
    "Comparar jogos": "Compara Rust e Project Zomboid entre 1 e 5 de novembro de 2026.",
    "Dados estimados": "Qual é a diferença entre jogadores observados e tratados?",
    "Última hora": "Qual é a última hora do snapshot com cobertura suficiente?",
}
LABELS = {"appid": "AppID", "jogo": "Jogo", "categoria": "Categoria", "media": "Média de jogadores",
          "pico": "Pico", "horas_validas": "Horas válidas", "horas_esperadas": "Horas esperadas",
          "interpolados": "Horas estimadas", "tipo": "Tipo", "jogos": "Jogos"}


def configuration() -> LLMConfig:
    config = LLMConfig.from_env()
    try:
        settings = st.secrets.get("rag", {})
    except FileNotFoundError:
        settings = {}
    return replace(config, url=settings.get("url", config.url), model=settings.get("model", config.model),
                   api_key=settings.get("api_key", config.api_key))


@st.cache_data(ttl=10, show_spinner=False)
def model_status(config: LLMConfig):
    return llm.model_status(config)


def scope_label(scope: Scope) -> str:
    table = data.games()
    names = [str(table.at[a, "jogo"]) for a in scope.appids if a in table.index]
    universe = ", ".join(names) if names else "Todos os jogos"
    if scope.category:
        universe += f" · {scope.category}"
    days = data.days()
    start = scope.start or str(pd.Timestamp(days[0]).date())
    end = scope.end or str(pd.Timestamp(days[-1]).date())
    hour = f" · {scope.hour:02d}h" if scope.hour is not None else ""
    return f"{universe} · {start} a {end}{hour} UTC · jogadores {scope.basis}"


def _typewriter(text: str):
    """Revela a resposta palavra a palavra (~1,5 s no total), como num chat."""
    words = text.split(" ")
    delay = min(0.035, 1.5 / max(len(words), 1))
    for index, word in enumerate(words):
        yield word + (" " if index < len(words) - 1 else "")
        time.sleep(delay)


def _render_answer(answer, animate: bool = False) -> None:
    with st.chat_message("user"):
        st.markdown(answer.question)
    with st.chat_message("assistant"):
        st.caption(scope_label(answer.scope))
        if answer.mode in {"erro de geração", "modelo indisponível", "erro"}:
            st.error(answer.text)
        elif animate:
            st.write_stream(_typewriter(answer.text))
        else:
            st.markdown(answer.text)
        if answer.warning:
            st.info(answer.warning)
        if answer.calculation:
            for name, table in answer.calculation.tables.items():
                st.markdown(f"**{name} · [C1]**")
                st.dataframe(table.rename(columns=LABELS), hide_index=True)
            with st.expander("Detalhes do cálculo"):
                st.json(answer.calculation.details)
        if answer.sources:
            with st.expander(f"Fontes ({len(answer.sources)})"):
                for index, hit in enumerate(answer.sources, 1):
                    source = hit.source
                    st.markdown(f"**[S{index}] {source.title}**")
                    st.caption(f"{source.path} · {source.locator} · versão {source.version[:12]}")
                    st.markdown(source.text)
        if answer.mode == "com geração":
            st.caption(f"Resposta gerada por {answer.model}. As tabelas são calculadas diretamente nos dados do estudo.")


def _short_date(value) -> str:
    return pd.Timestamp(value).strftime("%d/%m")


THINKING = ('<div class="sa-thinking"><span class="dots"><i></i><i></i><i></i></span>'
            'A consultar os dados e a escrever a resposta…</div>')


def _queue(text: str | None) -> None:
    """Callback: guarda a pergunta antes do desenho, para a conversa aparecer logo no primeiro frame."""
    text = (text or "").strip()
    if text and not st.session_state.get("rag_pending"):
        st.session_state.rag_pending = text
        st.session_state._rag_scroll = st.session_state.get("_rag_scroll", 0) + 1


def _queue_typed() -> None:
    _queue(st.session_state.get("rag-question"))


def _scroll_to_latest() -> None:
    """Leva a vista para a pergunta mais recente, por baixo da barra fixa."""
    nonce = st.session_state.get("_rag_scroll", 0)
    if not nonce:
        return
    with st.container(key="rag-scroll"):
        components.html(
            f"<script>/*{nonce}*/const d=window.parent.document;"
            "requestAnimationFrame(()=>{const a=d.querySelectorAll('.sa-anchor');"
            "a.length&&a[a.length-1].scrollIntoView({behavior:'smooth',block:'start'});});</script>", height=0)


def render() -> None:
    st.session_state.setdefault("rag_conversation", Conversation())
    conversation = st.session_state.rag_conversation
    pending = st.session_state.get("rag_pending")
    empty = not conversation.turns and not pending
    preferences = st.session_state.setdefault("rag_preferences", {})
    if "rag-basis" not in st.session_state:
        st.session_state["rag-basis"] = preferences.get("rag-basis", "tratados")
    config = configuration()
    ready, status = model_status(config)

    days = data.days()
    first, last = pd.Timestamp(days[0]).date(), pd.Timestamp(days[-1]).date()
    if "rag-dates" not in st.session_state:
        st.session_state["rag-dates"] = preferences.get("rag-dates", (first, last))

    if empty:
        st.html('<header class="sa-masthead"><div class="sa-wordmark">ASSISTENTE <span>DO ESTUDO</span></div>'
                '<div class="sa-rule"></div>'
                '<p>Pergunta sobre os 500 jogos e as análises de 28/10 a 10/11/2026. Cada resposta mostra os cálculos e as fontes.</p>'
                '</header>')

    # Conversa primeiro: respostas anteriores e, se houver, a pergunta em curso com o indicador.
    with st.container(key="rag-history"):
        fresh = st.session_state.pop("_rag_fresh", None)
        items = list(conversation.turns.items())
        for index, (turn_id, answer) in enumerate(items):
            if index == len(items) - 1 and not pending:
                st.html('<div class="sa-anchor"></div>')
            _render_answer(answer, animate=turn_id == fresh)
        if pending:
            st.html('<div class="sa-anchor"></div>')
            with st.chat_message("user"):
                st.markdown(pending)
            with st.chat_message("assistant"):
                thinking = st.empty()
                thinking.html(THINKING)

    # Com conversa, o input fica preso ao fundo do ecrã, como nas apps de chat.
    with st.container(key="rag-composer" if empty else "rag-composer-docked"):
        st.chat_input("A gerar a resposta…" if pending else "Pergunta sobre o estudo…",
                      key="rag-question", max_chars=2000, disabled=not ready or bool(pending), on_submit=_queue_typed)
        with st.container(key="rag-toolbar", horizontal=True, vertical_alignment="center"):
            dates_now = st.session_state.get("rag-dates")
            span = (f"{_short_date(dates_now[0])} – {_short_date(dates_now[1])}"
                    if isinstance(dates_now, (tuple, list)) and len(dates_now) == 2 else "datas por definir")
            with st.popover(f"{span} · {st.session_state['rag-basis']}", icon=":material/tune:"):
                st.html('<div class="sa-pop-title">Período e dados</div>')
                dates = st.date_input("Período (UTC)", min_value=first, max_value=last,
                                      key="rag-dates", format="DD/MM/YYYY")
                basis = st.selectbox("Base de jogadores", ["tratados", "observados"], key="rag-basis",
                                     format_func=lambda b: "Estudo · tratados" if b == "tratados" else "Observados · como na app")
                st.caption("Jogos e datas escritos na pergunta prevalecem sobre isto.")
            state = "ok" if ready else "bad"
            st.html(f'<div class="sa-status {state}" title="{escape(status)}"><span class="dot"></span>'
                    f'{escape(status if not ready else "Modelo pronto")}</div>')
            if not ready and st.button("Verificar de novo", icon=":material/refresh:", key="rag-check-model",
                                       type="tertiary"):
                model_status.clear()
                st.rerun()
            if conversation.turns and not pending and st.button("Nova conversa", icon=":material/add_comment:",
                                                                key="rag-clear", type="tertiary"):
                st.session_state.rag_conversation = Conversation()
                st.session_state._rag_scroll = 0
                st.rerun()

    scope = Scope()
    valid_dates = isinstance(dates, (tuple, list)) and len(dates) == 2
    if valid_dates:
        scope = replace(scope, start=dates[0].isoformat(), end=dates[1].isoformat(), basis=basis)
    else:
        st.caption("Seleciona o início e o fim do período.")
    preferences.update({"rag-basis": basis, "rag-dates": dates})
    can_ask = valid_dates and ready

    if empty:
        items = list(enumerate(SUGGESTIONS.items()))
        groups = [("Perguntas de investigação", [x for x in items if x[1][0].startswith("RQ")]),
                  ("Outras perguntas", [x for x in items if not x[1][0].startswith("RQ")])]
        with st.container(key="rag-suggestions", horizontal=True):
            for title, entries in groups:
                with st.container(key=f"rag-group-{title[:5].lower()}"):
                    st.html(f'<div class="sa-suggest-title">{title}</div>')
                    for index, (label, text) in entries:
                        tag = label.split(" · ")[0] if label.startswith("RQ") else None
                        st.button(f"**{tag}** {text}" if tag else text, key=f"rag-suggestion-{index}",
                                  disabled=not can_ask, type="tertiary", on_click=_queue, args=(text,))

    else:
        # O Streamlit só retira os elementos antigos no fim da execução: ocupa já o lugar das sugestões.
        st.empty()

    _scroll_to_latest()
    if pending:
        if can_ask:
            turn_id = uuid4().hex
            conversation.submit(turn_id, data.rag_engine(), pending, scope, config=config)
            st.session_state._rag_fresh = turn_id
        else:
            thinking.empty()
            st.toast("Não foi possível enviar: verifica o modelo e o período.", icon=":material/error:")
        st.session_state.rag_pending = None
        st.rerun()
