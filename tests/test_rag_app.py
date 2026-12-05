"""Fluxos da app e contagem de chamadas HTTP; sem API nem browser externo."""
import os
import json
from pathlib import Path
import unittest
from unittest.mock import Mock, patch
import requests

from streamlit.testing.v1 import AppTest

APP = Path(__file__).resolve().parents[1] / "streamlit_app/app.py"


class RagAppTest(unittest.TestCase):
    def test_navigation_filters_and_reruns_do_not_repeat_generation(self):
        response = Mock(status_code=200)
        response.json.return_value = {"choices": [{"message": {"content": "Consulta a média calculada no estudo. [C1]"}}]}
        settings = {"RAG_LLM_URL": "https://example.invalid/chat", "RAG_LLM_MODEL": "test", "RAG_LLM_API_KEY": "test-secret"}
        with patch.dict(os.environ, settings), patch("rag.llm.requests.post", return_value=response) as post:
            app = AppTest.from_file(str(APP), default_timeout=45)
            app.query_params["view"] = "assistente"
            app.run()
            self.assertFalse(app.exception)
            post.assert_not_called()
            app.chat_input[0].set_value("Top 5 jogos mais jogados").run()
            self.assertFalse(app.exception)
            self.assertEqual(post.call_count, 1)
            self.assertEqual(len(app.session_state.rag_conversation.turns), 1)
            app.run()
            app.selectbox(key="rag-basis").set_value("observados").run()
            app.date_input(key="rag-dates").set_value(("2026-11-01", "2026-11-05")).run()
            self.assertFalse(app.exception)
            self.assertEqual(post.call_count, 1)
            app.button(key="nav-store").click().run()
            self.assertFalse(app.exception)
            app.query_params["app"] = "252490"
            app.run()
            self.assertFalse(app.exception)
            app.button(key="nav-chat").click().run()
            self.assertFalse(app.exception)
            self.assertEqual(app.session_state.rag_page_context["appids"], (252490,))
            self.assertEqual(post.call_count, 1)
            self.assertEqual(len(app.session_state.rag_conversation.turns), 1)
            app.chat_input[0].set_value("Qual foi a média de Rust?").run()
            self.assertEqual(post.call_count, 2)
            app.button(key="rag-clear").click().run()
            self.assertFalse(app.exception)
            self.assertEqual(len(app.session_state.rag_conversation.turns), 0)
            self.assertEqual(post.call_count, 2)

    def test_unavailable_model_blocks_questions_without_simulated_answers(self):
        settings = {"RAG_LLM_URL": "", "RAG_LLM_MODEL": "", "RAG_LLM_API_KEY": ""}
        with patch.dict(os.environ, settings), patch("rag.llm.requests.post") as post:
            app = AppTest.from_file(str(APP), default_timeout=45)
            app.query_params["view"] = "assistente"
            app.run()
            self.assertFalse(app.exception)
            self.assertEqual(len(app.toggle), 0)
            self.assertTrue(app.chat_input[0].disabled)
            self.assertTrue(app.button(key="rag-suggestion-6").disabled)
            self.assertEqual(len(app.session_state.rag_conversation.turns), 0)
            self.assertTrue(any("sa-status bad" in h.proto.body and "não está configurado" in h.proto.body
                                for h in app.get("html")))
            post.assert_not_called()

    def test_suggestions_and_questions_always_use_the_model(self):
        def response_for(*args, **kwargs):
            evidence = json.loads(kwargs["json"]["messages"][-1]["content"])
            cite = "C1" if "calculo" in evidence else "S1"
            response = Mock(status_code=200)
            response.json.return_value = {"choices": [{"message": {"content": f"Explicação produzida pelo modelo de teste. [{cite}]"}}]}
            return response
        settings = {"RAG_LLM_URL": "https://example.invalid/chat", "RAG_LLM_MODEL": "test", "RAG_LLM_API_KEY": "test-secret"}
        with patch.dict(os.environ, settings), patch("rag.llm.requests.post", side_effect=response_for) as post:
            app = AppTest.from_file(str(APP), default_timeout=45)
            app.query_params["view"] = "assistente"
            app.run()
            app.button(key="rag-suggestion-6").click().run()
            self.assertFalse(app.exception)
            conversation = app.session_state.rag_conversation
            self.assertEqual(len(conversation.turns), 1)
            self.assertEqual(next(iter(conversation.turns.values())).mode, "com geração")
            self.assertEqual(post.call_count, 1)
            app.chat_input[0].set_value("Que jogos têm construção de bases?").run()
            self.assertFalse(app.exception)
            latest = list(app.session_state.rag_conversation.turns.values())[-1]
            self.assertEqual(latest.request.operation, "games")
            self.assertTrue(all(hit.source.kind == "game" for hit in latest.sources))
            self.assertEqual(latest.mode, "com geração")
            self.assertEqual(post.call_count, 2)
            app.chat_input[0].set_value("Quem ganhou o mundial de futebol?").run()
            self.assertFalse(app.exception)
            latest = list(app.session_state.rag_conversation.turns.values())[-1]
            self.assertEqual(latest.mode, "sem evidência/clarificação")
            self.assertEqual(post.call_count, 2)
            app.chat_input[0].set_value("Compara Rust e Project Zomboid entre 1 e 5 de nov.").run()
            self.assertFalse(app.exception)
            latest = list(app.session_state.rag_conversation.turns.values())[-1]
            self.assertTrue(latest.calculation.tables["Jogos"].horas_esperadas.eq(120).all())
            self.assertEqual(latest.mode, "com geração")
            self.assertEqual(post.call_count, 3)

    def test_connection_failure_is_an_error_not_an_offline_answer(self):
        settings = {"RAG_LLM_URL": "https://example.invalid/chat", "RAG_LLM_MODEL": "test", "RAG_LLM_API_KEY": "test-secret"}
        with patch.dict(os.environ, settings), patch("rag.llm.requests.post", side_effect=requests.ConnectionError) as post:
            app = AppTest.from_file(str(APP), default_timeout=45)
            app.query_params["view"] = "assistente"
            app.run()
            app.chat_input[0].set_value("Top 5 jogos mais jogados").run()
            self.assertFalse(app.exception)
            answer = next(iter(app.session_state.rag_conversation.turns.values()))
            self.assertEqual(answer.mode, "erro de geração")
            self.assertIsNotNone(answer.calculation)
            self.assertTrue(any("Não foi possível gerar" in error.value for error in app.error))
            app.run()
            post.assert_called_once()


if __name__ == "__main__":
    unittest.main()
