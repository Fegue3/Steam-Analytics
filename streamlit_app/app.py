"""Steam Analytics: loja para explorar os 500 jogos recolhidos.

Correr na raiz do repositório:  streamlit run streamlit_app/app.py
"""
from __future__ import annotations

from pathlib import Path

import streamlit as st
import streamlit.components.v1 as components

st.set_page_config(page_title="Steam Analytics", page_icon=":material/sports_esports:",
                   layout="wide", initial_sidebar_state="collapsed")

import data  # noqa: E402
import game  # noqa: E402
import store  # noqa: E402

st.html(f"<style>{(Path(__file__).parent / 'theme.css').read_text(encoding='utf-8')}</style>")

params = st.query_params
if "q" not in st.session_state:  # a pesquisa vive no URL para sobreviver a um F5
    st.session_state.q = params.get("q", "")

# Ao mudar de página o Streamlit mantém o scroll; volta ao topo uma vez por navegação.
if st.session_state.pop("_scroll_top", False):
    with st.container(key="scrolltop"):
        components.html(
            f"<script>/*{st.session_state.get('_nav', 0)}*/"
            "const d=window.parent.document;"
            "[d.querySelector('[data-testid=\"stMain\"]'),d.scrollingElement]"
            ".forEach(e=>e&&e.scrollTo({top:0,behavior:'instant'}));</script>", height=0)

data.refresh_if_changed()
table = data.games()
data.warm_up()
with st.container(key="navigation"):
    nav_store, nav_chat = st.columns([1, 1])
    nav_store.button("Explorar jogos", icon=":material/sports_esports:",
                     on_click=data.open_store, key="nav-store")
    nav_chat.button("Assistente do estudo", icon=":material/chat:",
                    on_click=data.open_chat, key="nav-chat")
appid = params.get("app")
if params.get("view") == "assistente":
    import chat
    chat.render()
elif appid and appid.isdigit() and int(appid) in table.index:
    game.render(int(appid))
else:
    store.render()
