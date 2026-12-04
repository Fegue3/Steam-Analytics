"""Interface da conversa. Pesquisa, validação e cálculos pertencem a rag/."""
from __future__ import annotations

from dataclasses import replace
from uuid import uuid4

import pandas as pd
import streamlit as st

import data
from rag import Conversation, Scope
from rag.llm import LLMConfig
from rag import llm

SUGGESTIONS = {
    "RQ1 · Ritmos": "Como varia a atividade entre dias úteis e fins de semana?",
    "RQ2 · Categorias": "Que diferenças existem entre jogos gratuitos e pagos por categoria?",
    "RQ3 · Avaliações": "Os jogos mais bem avaliados têm mais jogadores?",
    "RQ4 · Descontos": "O que concluiu a análise sobre os descontos e quais são as limitações?",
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


def _render_answer(answer) -> None:
    with st.chat_message("user"):
        st.markdown(answer.question)
    with st.chat_message("assistant"):
        st.caption(scope_label(answer.scope))
        if answer.mode in {"erro de geração", "modelo indisponível", "erro"}:
            st.error(answer.text)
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


def render() -> None:
    st.html('<header class="sa-masthead"><div class="sa-wordmark">ASSISTENTE <span>DO ESTUDO</span></div>'
            '<div class="sa-rule"></div><p>Pergunta sobre os jogos e as análises de 28/10 a 10/11/2026.</p></header>')
    st.session_state.setdefault("rag_conversation", Conversation())
    preferences = st.session_state.setdefault("rag_preferences", {})
    for key in ("rag-scope", "rag-basis"):
        if key not in st.session_state and key in preferences:
            st.session_state[key] = preferences[key]
    config = configuration()
    ready, status = model_status(config)
    if ready:
        st.caption(status)
    else:
        st.error(status)
        if st.button("Voltar a verificar o modelo", key="rag-check-model"):
            model_status.clear()
            st.rerun()

    with st.container(key="rag-controls"):
        available = st.session_state.get("rag_page_context", {})
        choice = st.radio("Âmbito", ["Todo o estudo", "Usar contexto da página"], horizontal=True, key="rag-scope")
        scope = Scope(**available) if choice == "Usar contexto da página" else Scope()
        if choice == "Usar contexto da página" and not available:
            st.caption("Abre o assistente a partir de um jogo ou de uma categoria para adotar esse contexto.")
        stamp = (choice, tuple(sorted((k, str(v)) for k, v in available.items())))
        days = data.days()
        first, last = pd.Timestamp(days[0]).date(), pd.Timestamp(days[-1]).date()
        if st.session_state.get("_rag_scope_stamp") != stamp or "rag-dates" not in st.session_state:
            default_dates = (pd.Timestamp(scope.start).date() if scope.start else first,
                             pd.Timestamp(scope.end).date() if scope.end else last)
            st.session_state["rag-dates"] = (preferences.get("rag-dates", default_dates)
                                              if st.session_state.get("_rag_scope_stamp") == stamp else default_dates)
            st.session_state._rag_scope_stamp = stamp
        dates_col, basis_col = st.columns([1.5, 1])
        dates = dates_col.date_input("Período (UTC)", min_value=first, max_value=last,
                                     key="rag-dates", format="DD/MM/YYYY")
        basis = basis_col.selectbox("Base de jogadores", ["tratados", "observados"], key="rag-basis",
                                    format_func=lambda b: "Estudo · tratados" if b == "tratados" else "Observados · como na app")
        valid_dates = isinstance(dates, (tuple, list)) and len(dates) == 2
        if valid_dates:
            scope = replace(scope, start=dates[0].isoformat(), end=dates[1].isoformat(), basis=basis)
        else:
            st.caption("Seleciona o início e o fim do intervalo.")
        st.caption("Contexto da próxima pergunta: " + scope_label(scope))
        st.caption("Jogos, datas e âmbito explícitos na pergunta prevalecem. Uma pergunta global usa todo o snapshot.")
        preferences.update({"rag-scope": choice, "rag-basis": basis, "rag-dates": dates})

    suggested = None
    with st.expander("Perguntas para começar", expanded=not st.session_state.rag_conversation.turns):
        columns = st.columns(2)
        for index, (label, question) in enumerate(SUGGESTIONS.items()):
            if columns[index % 2].button(label, key=f"rag-suggestion-{index}", disabled=not (valid_dates and ready)):
                suggested = question
    if st.session_state.rag_conversation.turns:
        if st.button("Limpar conversa", key="rag-clear"):
            st.session_state.rag_conversation = Conversation()
    question = st.chat_input("Pergunta em português sobre o estudo…", key="rag-question",
                             max_chars=2000, disabled=not (valid_dates and ready))
    if question or suggested:
        with st.spinner("A consultar os dados e a gerar a resposta…"):
            st.session_state.rag_conversation.submit(uuid4().hex, data.rag_engine(), question or suggested,
                                                      scope, config=config)
    for answer in st.session_state.rag_conversation.turns.values():
        _render_answer(answer)
