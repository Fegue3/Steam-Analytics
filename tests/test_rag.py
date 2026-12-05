"""Avaliação offline da RAG: fontes reais, cálculos, âmbito e uma geração por turno."""
import json
import unittest
from unittest.mock import Mock, patch

import pandas as pd

from rag import Assistant, Conversation, Scope
from rag.analytics import calculate
from rag.assistant import parse_dates
from rag.llm import GenerationError, LLMConfig, build_messages, generate_answer, model_status
from rag.corpus import INPUT_FILES, ROOT, STUDY_NOTEBOOK, Source, _study_markdown, fingerprint
from rag.retrieval import Hit, Retriever, normalize


class RagCorpusTest(unittest.TestCase):
    def test_only_chapter_eight_prose_is_selected_with_original_cell_locations(self):
        cells = [
            {"cell_type": "markdown", "id": "before", "source": "## 7. Data Processing\nTexto anterior."},
            {"cell_type": "markdown", "id": "fake", "source": "```python\n## 8. Falso\nIGNORAR\n```"},
            {"cell_type": "markdown", "id": "start", "source": "## 8. Exploratory Data Analysis\nIntrodução da EDA."},
            {"cell_type": "code", "id": "code", "source": "SEGREDO_CODIGO", "outputs": ["SEGREDO_OUTPUT"]},
            {"cell_type": "markdown", "id": "body", "source": "### 8.1 Resultados\nResultado válido.\n```python\nSEGREDO_BLOCO\n```"},
            {"cell_type": "markdown", "id": "end", "source": "Última conclusão.\n## 9. Data Visualization\nIGNORAR_VISUALIZACAO"},
            {"cell_type": "markdown", "id": "bonus", "source": "## 10. Bónus\nIGNORAR_BONUS"},
        ]
        selected = list(_study_markdown({"cells": cells}))
        self.assertEqual([(i, c["id"]) for i, c, _ in selected], [(2, "start"), (4, "body"), (5, "end")])
        text = "\n".join(s for _, _, s in selected)
        for expected in ["Introdução da EDA", "Resultado válido", "Última conclusão"]:
            self.assertIn(expected, text)
        for forbidden in ["Texto anterior", "IGNORAR", "SEGREDO"]:
            self.assertNotIn(forbidden, text)

    def test_chapter_boundaries_can_share_a_markdown_cell(self):
        notebook = {"cells": [{"cell_type": "markdown", "id": "mixed", "source":
                              "## 7. Processamento\nANTES\n## 8. EDA\nRESULTADO\n## 9. Visualização\nDEPOIS"}]}
        selected = list(_study_markdown(notebook))
        self.assertEqual(len(selected), 1)
        self.assertEqual(selected[0][0:2], (0, notebook["cells"][0]))
        self.assertEqual(selected[0][2], "## 8. EDA\nRESULTADO\n")

    def test_missing_chapter_fails_instead_of_indexing_other_sections(self):
        with self.assertRaisesRegex(ValueError, "capítulo 8"):
            list(_study_markdown({"cells": [{"cell_type": "markdown", "source": "## 9. Visualização\nTexto"}]}))

    def test_cache_tracks_main_notebook_instead_of_working_copy(self):
        self.assertIn(STUDY_NOTEBOOK, INPUT_FILES)
        self.assertNotIn("notebooks/eda.ipynb", INPUT_FILES)
        self.assertIn(STUDY_NOTEBOOK, [name for name, _, _ in fingerprint()])


class RagStudyTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.engine = Assistant()
        cls.frame = cls.engine.frame

    def test_study_sources_point_only_to_chapter_eight_in_main_notebook(self):
        notebook = json.loads((ROOT / STUDY_NOTEBOOK).read_text(encoding="utf-8"))
        allowed = {f"célula {index} · {cell.get('id', index)}"
                   for index, cell, _ in _study_markdown(notebook)}
        sources = [s for s in self.engine.retriever.sources if s.kind in {"study", "limitations"}]
        self.assertTrue(sources)
        self.assertTrue(all(s.path == STUDY_NOTEBOOK and s.locator in allowed for s in sources))
        self.assertEqual({rq for s in sources for rq in s.rqs}, set(range(1, 7)))
        self.assertTrue(any(s.kind == "limitations" for s in sources))

    def test_global_ranking_includes_entire_sample_despite_open_game(self):
        answer = self.engine.prepare("Quais foram os cinco jogos com maior média em todos os jogos?",
                                    Scope(appids=(252490,), category="Sobrevivência e cooperação", start="2026-11-03", end="2026-11-03"))
        actual = answer.calculation.tables["Ranking"]
        reference = self.frame.groupby("appid").jogadores_tratado.mean().sort_values(ascending=False).head(5)
        self.assertEqual(list(actual.appid), list(reference.index))
        self.assertEqual(answer.calculation.details["jogos"], 500)
        self.assertFalse(answer.scope.appids)
        self.assertIsNone(answer.scope.category)

    def test_ranking_reformulations_calculate_instead_of_retrieving_eda(self):
        reference = self.frame.groupby("appid").jogadores_tratado.mean().sort_values(ascending=False)
        for question, count in [("Quais os jogos com mais jogadores?", 5),
                                ("Quais são os três jogos que têm mais jogadores?", 3),
                                ("Mostra 4 jogos com maior número de jogadores.", 4)]:
            with self.subTest(question=question):
                answer = self.engine.prepare(question)
                self.assertEqual(answer.request.operation, "ranking")
                self.assertEqual(list(answer.calculation.tables["Ranking"].appid), list(reference.head(count).index))
        # A pergunta RQ3 também inclui 'jogos' e 'mais jogadores'.
        self.assertEqual(self.engine.resolve("Os jogos mais bem avaliados têm mais jogadores?").operation, "reviews")

    def test_abbreviated_dates_are_applied_and_unknown_dates_do_not_generate(self):
        answer = self.engine.prepare("Compara Rust e Project Zomboid entre 1 e 5 de nov.")
        self.assertEqual((answer.scope.start, answer.scope.end), ("2026-11-01", "2026-11-05"))
        self.assertTrue(answer.calculation.tables["Jogos"].horas_esperadas.eq(120).all())
        with patch.object(self.engine, "generator") as generator:
            for date in ["entre 1 e 5 de nvv.", "entre 1 e 5", "de 01/11/2026 a 5 de nvv.", "em 01/11/26"]:
                with self.subTest(date=date):
                    invalid = self.engine.answer(f"Compara Rust e Project Zomboid {date}",
                                                 config=LLMConfig("url", "model", "key"))
                    self.assertIsNone(invalid.calculation)
                    self.assertEqual(invalid.mode, "sem evidência/clarificação")
            generator.assert_not_called()

    def test_descriptive_queries_search_game_cards_without_explicit_names(self):
        for question in ["Que jogos têm construção de bases?", "Que jogos de terror há na amostra?",
                         "Which games have base building?"]:
            with self.subTest(question=question):
                answer = self.engine.prepare(question)
                self.assertEqual(answer.request.operation, "games")
                self.assertTrue(answer.sources)
                self.assertTrue(all(hit.source.kind == "game" for hit in answer.sources))
                self.assertEqual(answer.text, "")  # Preparar fontes não simula uma resposta.
                for index, hit in enumerate(answer.sources, 1):
                    feature_text = normalize(" ".join(line for line in hit.source.text.splitlines()
                                                       if line.startswith(("Descrição:", "Etiquetas:"))))
                    self.assertIn("horror" if "terror" in question else "base building", feature_text)

    def test_stricter_relevance_keeps_named_games_and_project_documentation(self):
        for question, kind in [("O que é CS2?", "game"), ("Quem desenvolveu Rust?", "game"),
                               ("Como foi feita a seleção dos jogos?", "documentation"),
                               ("Como funciona a limpeza dos dados?", "documentation")]:
            with self.subTest(question=question):
                answer = self.engine.prepare(question)
                self.assertEqual(answer.mode, "evidência")
                self.assertTrue(any(hit.source.kind == kind for hit in answer.sources))

    def test_feature_search_respects_category_and_rejects_unknown_conditions(self):
        answer = self.engine.prepare("Que jogos têm construção de bases?", Scope(category="Sobrevivência e cooperação"))
        expected = set(self.frame.loc[self.frame.categoria.eq("Sobrevivência e cooperação"), "appid"])
        self.assertTrue(answer.sources)
        self.assertTrue(all(hit.source.appid in expected for hit in answer.sources))
        for question in ["Que jogos têm construção de bases e teletransporte quântico?",
                         "Que jogos não têm construção de bases?"]:
            answer = self.engine.prepare(question)
            self.assertEqual(answer.mode, "sem evidência/clarificação")
            self.assertIsNone(answer.calculation)

    def test_unrelated_questions_are_refused_even_with_a_game_in_context(self):
        with patch.object(self.engine, "generator") as generator:
            for question in ["Quem ganhou o mundial de futebol?", "Qual é a capital de França?",
                             "Como reparar uma torradeira?", "Quem ganhou o mundial de futebol em Rust?"]:
                with self.subTest(question=question):
                    answer = self.engine.answer(question, Scope(appids=(252490,)),
                                                config=LLMConfig("url", "model", "key"))
                    self.assertEqual(answer.mode, "sem evidência/clarificação")
                    self.assertIn("evidência suficiente", answer.text)
                    self.assertFalse(any(h.source.kind in {"study", "game"} for h in answer.sources))
            generator.assert_not_called()

    def test_filtered_comparison_recalculates_means_and_covers_inclusive_end(self):
        answer = self.engine.prepare("Compara Rust e Project Zomboid entre 1 e 5 de novembro.")
        actual = answer.calculation.tables["Jogos"].set_index("appid")
        for appid in [108600, 252490]:
            selected = self.frame[(self.frame.appid == appid) & self.frame.data_utc.between("2026-11-01", "2026-11-05")]
            self.assertAlmostEqual(actual.loc[appid, "media"], selected.jogadores_tratado.mean())
            self.assertEqual(actual.loc[appid, "horas_esperadas"], 120)
        self.assertEqual(answer.scope.start, "2026-11-01")
        self.assertEqual(answer.scope.end, "2026-11-05")

    def test_quality_matches_snapshot_and_hourly_absence(self):
        answer = self.engine.prepare("Qual é a diferença entre jogadores observados e tratados?")
        row = answer.calculation.tables["Qualidade"].iloc[0]
        self.assertEqual(tuple(row[["observados_em_falta", "valores_interpolados", "tratados_em_falta"]]), (1654, 1548, 106))
        hour = self.engine.prepare("Qualidade dos dados em 04/11/2026 às 11h")
        row = hour.calculation.tables["Qualidade"].iloc[0]
        self.assertEqual(row.observados_em_falta, 500)
        self.assertEqual(row.valores_interpolados, 500)

    def test_numeric_evidence_is_unambiguous_for_the_local_model(self):
        ranking = self.engine.prepare("Top 5 jogos mais jogados").calculation.evidence_lines()
        self.assertIn("MÉDIA 773461 jogadores", ranking[0])
        self.assertNotIn("773.460.574", ranking[0])
        groups = self.engine.prepare("Que diferenças existem entre jogos gratuitos e pagos por categoria?").calculation.evidence_lines()
        competitive = next(line for line in groups if line.startswith("Competitivos:"))
        self.assertIn("mediana 6742", competitive)
        self.assertIn("mediana 758", competitive)
        self.assertIn("gratuitos é maior", competitive)
        correlations = self.engine.prepare("Os jogos mais bem avaliados têm mais jogadores?").calculation.evidence_lines()
        self.assertIn("PERCENTAGEM", correlations[0])
        self.assertIn("MÉDIA DE JOGADORES", correlations[0])
        self.assertIn("Spearman -0,072", correlations[0])

    def test_current_snapshot_distinguishes_last_and_comparable_hour(self):
        answer = self.engine.prepare("Qual é a última hora do snapshot com cobertura suficiente?")
        table = answer.calculation.tables["Cobertura das horas"]
        self.assertEqual(list(table.observados), [394, 500])
        self.assertEqual(list(table.hora_utc.dt.hour), [23, 22])
        self.assertIn("394 de 500", answer.calculation.evidence_lines()[0])

    def test_portuguese_reformulations_keep_operation_and_sources(self):
        for question in ["Como varia a atividade entre dias úteis e fins de semana?", "Ao sábado e domingo joga-se mais?"]:
            answer = self.engine.prepare(question)
            self.assertEqual(answer.request.operation, "temporal")
            self.assertTrue(any(h.source.title.startswith("RQ1.") for h in answer.sources))
            self.assertTrue(any(h.source.kind == "limitations" for h in answer.sources))
            self.assertIn("496 de 500", answer.calculation.summary)
            self.assertEqual(answer.calculation.details["pico_hora_utc"], 15)
            self.assertEqual(answer.calculation.details["vale_hora_utc"], 7)

    def test_categories_use_one_vote_per_game_and_do_not_invent_free_aaa(self):
        answer = self.engine.prepare("Que diferenças existem entre jogos gratuitos e pagos por categoria?")
        table = answer.calculation.tables["Categoria e tipo"]
        self.assertEqual(table.jogos.sum(), 500)
        self.assertFalse(((table.categoria == "AAA") & (table.tipo == "Gratuito")).any())
        competitive = table[(table.categoria == "Competitivos") & (table.tipo == "Gratuito")].iloc[0]
        self.assertEqual(competitive.jogos, 32)
        self.assertAlmostEqual(competitive.mediana_das_medias, 6742.395833333333)

    def test_review_correlations_match_eda_and_include_distinct_measures(self):
        answer = self.engine.prepare("Os jogos mais bem avaliados têm mais jogadores?")
        table = answer.calculation.tables["Correlações"].set_index("variável")
        self.assertAlmostEqual(table.loc["percentagem_positiva", "Spearman"], -0.07, places=2)
        self.assertAlmostEqual(table.loc["total_avaliacoes", "Spearman"], 0.56, places=2)
        self.assertTrue(table.jogos.eq(500).all())

    def test_discount_protocol_reproduces_eda_and_retains_limits(self):
        answer = self.engine.prepare("Calcula a comparação dos descontos entre as semanas.")
        table = answer.calculation.tables["Comparação entre semanas"].set_index("grupo")
        self.assertEqual(table.jogos.to_dict(), {"entrou": 23, "igual": 424, "saiu": 53})
        for group, ratio in [("entrou", 1.08), ("igual", 0.91), ("saiu", 0.88)]:
            self.assertAlmostEqual(table.loc[group, "razao_mediana"], ratio, places=2)
        self.assertEqual(answer.calculation.details["linhas_esperadas"], 6 * 24 * 500)
        documented = self.engine.prepare("O que concluiu a análise sobre os descontos e quais são as limitações?")
        self.assertIsNone(documented.calculation)
        recovered = "\n".join(hit.source.text for hit in documented.sources)
        self.assertIn("23 jogos", recovered)
        self.assertIn("Associação não implica causalidade", recovered)
        notebook = json.loads((ROOT / STUDY_NOTEBOOK).read_text(encoding="utf-8"))
        summary_index = next(i for i, c in enumerate(notebook["cells"])
                             if "**RQ4." in "".join(c.get("source", [])) and "**Limitações**" in "".join(c.get("source", [])))
        self.assertTrue(any(h.source.path == STUDY_NOTEBOOK
                            and h.source.locator.startswith(f"célula {summary_index} ·") for h in documented.sources))

    def test_unsupported_questions_do_not_generate(self):
        with patch.object(self.engine, "generator") as generator:
            for question in ["Quantos jogadores eram portugueses?", "Qual foi a atividade em 20/11/2026?",
                             "Prevê os jogadores de amanhã.", "Compara Rust", "Top 5 por mediana de jogadores"]:
                answer = self.engine.answer(question, config=LLMConfig("url", "model", "key"))
                self.assertEqual(answer.mode, "sem evidência/clarificação", question)
                self.assertIsNone(answer.calculation)
            generator.assert_not_called()

    def test_page_context_is_explicit_and_named_games_override_it(self):
        context = Scope(appids=(252490,), start="2026-11-02", end="2026-11-02", basis="observados")
        local = self.engine.prepare("Qual foi a média deste jogo?", context)
        self.assertEqual(list(local.calculation.tables["Jogos"].appid), [252490])
        named = self.engine.prepare("Qual foi a média de Project Zomboid?", context)
        self.assertEqual(named.scope.appids, (108600,))
        self.assertEqual(named.scope.basis, "observados")
        self.assertEqual(named.calculation.details["interpolados_utilizados"], 0)

    def test_followup_preserves_resolved_game_and_overrides_dates(self):
        previous = self.engine.resolve("Qual foi a média de Rust?")
        request = self.engine.resolve("E entre 1 e 5 de novembro?", previous=previous)
        self.assertEqual(request.scope.appids, (252490,))
        self.assertEqual(request.scope.end, "2026-11-05")
        self.assertEqual(request.operation, "compare")

    def test_exact_name_appid_alias_and_missing_description(self):
        resolver = self.engine.resolver
        self.assertEqual(resolver.resolve("Counter-Strike 2"), (730,))
        self.assertEqual(resolver.resolve("CS2"), (730,))
        self.assertEqual(resolver.resolve("appid 730"), (730,))
        self.assertEqual(set(resolver.resolve("compara appids 730 e 570")), {730, 570})
        cards = [s for s in self.engine.retriever.sources if s.kind == "game"]
        self.assertEqual(len(cards), 500)
        self.assertEqual(len({s.appid for s in cards}), 500)
        counter_strike = next(s for s in cards if s.appid == 10)
        self.assertIn("Descrição: Desconhecido", counter_strike.text)

    def test_owners_are_not_multiplied_by_hours(self):
        answer = self.engine.prepare("Quantos proprietários tem Counter-Strike?")
        table = answer.calculation.tables["Proprietários estimados"]
        self.assertEqual(len(table), 1)
        self.assertEqual(table.iloc[0].ponto_medio_estimado, 15000000)
        self.assertEqual(table.iloc[0].proprietarios_min_estimados, 10000000)
        self.assertEqual(table.iloc[0].proprietarios_max_estimados, 20000000)
        self.assertIn("10000000 a 20000000", answer.calculation.evidence_lines()[0])

    def test_calculations_do_not_mutate_shared_frame(self):
        before = self.frame.copy(deep=True)
        for op in ["ranking", "compare", "temporal", "groups", "reviews", "discounts", "quality", "snapshot"]:
            calculate(self.frame, op, Scope())
        pd.testing.assert_frame_equal(before, self.frame)

    def test_one_generation_per_turn_even_on_repeated_submit(self):
        generator = Mock(return_value="Resultado verificado nas tabelas. [C1]")
        config = LLMConfig("https://example.invalid/chat/completions", "test", "secret")
        conversation = Conversation()
        with patch.object(self.engine, "generator", generator):
            one = conversation.submit("turn-1", self.engine, "Top 5 jogos mais jogados", config=config)
            two = conversation.submit("turn-1", self.engine, "Top 5 jogos mais jogados", config=config)
        self.assertIs(one, two)
        generator.assert_called_once()
        self.assertNotIn("secret", repr(config))

    def test_unavailable_model_and_generation_failure_do_not_simulate_answers(self):
        with patch.object(self.engine, "generator") as generator:
            answer = self.engine.answer("Top 5 jogos mais jogados", config=LLMConfig(url="", model=""))
            generator.assert_not_called()
        self.assertIsNotNone(answer.calculation)
        self.assertEqual(answer.mode, "modelo indisponível")
        self.assertNotIn("Ranking pela média", answer.text)
        with patch.object(self.engine, "generator", side_effect=GenerationError("Falha de teste")) as generator:
            conversation = Conversation()
            cfg = LLMConfig("url", "model", "key")
            one = conversation.submit("failed", self.engine, "Top 5 jogos mais jogados", config=cfg)
            conversation.submit("failed", self.engine, "Top 5 jogos mais jogados", config=cfg)
            generator.assert_called_once()
        self.assertIsNotNone(one.calculation)
        self.assertEqual(one.mode, "erro de geração")
        self.assertIn("Falha de teste", one.warning)


class RagContractTest(unittest.TestCase):
    def test_local_ollama_does_not_need_a_key_and_allows_automatic_gpu_selection(self):
        config = LLMConfig()
        self.assertTrue(config.enabled)
        self.assertFalse(config.api_key)
        source = Hit(Source("test", "docs.md", "Fonte", "Evidência do estudo."), 1.0)
        messages = build_messages("O que diz a fonte?", {}, [source], config=config)
        self.assertNotIn("C1", messages[0]["content"])  # Uma conclusão documentada não é um cálculo novo.
        response = Mock(status_code=200)
        response.json.return_value = {"message": {"content": json.dumps({"answer": "Texto suportado.", "citations": ["S1"]})}, "done_reason": "stop"}
        with patch("rag.llm.requests.post", return_value=response) as post:
            self.assertEqual(generate_answer(config, messages), "Texto suportado. [S1]")
            sent = post.call_args.kwargs
            self.assertFalse(sent["json"]["think"])
            self.assertFalse(sent["json"]["stream"])
            self.assertEqual(sent["json"]["options"]["num_ctx"], 4096)
            self.assertNotIn("num_gpu", sent["json"]["options"])
            self.assertEqual(sent["headers"], {})
            post.assert_called_once()

    def test_status_checks_model_installation_without_loading_or_generating(self):
        response = Mock()
        response.json.return_value = {"models": [{"name": "steam-analytics-qwen:latest"}]}
        with patch("rag.llm.requests.get", return_value=response), patch("rag.llm.requests.post") as post:
            self.assertTrue(model_status(LLMConfig())[0])
            response.json.return_value = {"models": []}
            self.assertFalse(model_status(LLMConfig())[0])
            post.assert_not_called()

    def test_invalid_structured_output_is_not_used_as_a_response(self):
        config = LLMConfig()
        source = Hit(Source("test", "docs.md", "Fonte", "Evidência do estudo."), 1.0)
        messages = build_messages("O que diz a fonte?", {}, [source], config=config)
        for content in ["[]", json.dumps({"answer": "", "citations": ["S1"]}),
                        json.dumps({"answer": "Resposta sem suporte", "citations": ["S99"]})]:
            response = Mock(status_code=200)
            response.json.return_value = {"message": {"content": content}, "done_reason": "stop"}
            with self.subTest(content=content), patch("rag.llm.requests.post", return_value=response) as post:
                with self.assertRaises(GenerationError):
                    generate_answer(config, messages)
                post.assert_called_once()

    def test_context_limit_is_enforced_without_cutting_json(self):
        source = Hit(Source("test", "docs.md", "Fonte", "evidência " * 1000), 1.0)
        config = LLMConfig(context_chars=3000)
        messages = build_messages("pergunta", {}, [source], config=config)
        self.assertLessEqual(sum(len(message["content"]) for message in messages), config.context_chars)
        self.assertEqual(json.loads(messages[1]["content"])["fontes"][0]["id"], "S1")
        with self.assertRaises(GenerationError):
            build_messages("pergunta " * 1000, {}, [source], config=config)

    def test_supported_date_forms_and_invalid_dates(self):
        for question in ["entre 1 e 5 de novembro de 2026", "01/11/2026 a 05/11/2026", "2026-11-01 a 2026-11-05"]:
            self.assertEqual(parse_dates(question, 2026), ("2026-11-01", "2026-11-05"))
        self.assertEqual(parse_dates("de 28 de outubro a 5 de novembro", 2026), ("2026-10-28", "2026-11-05"))
        with self.assertRaises(ValueError):
            parse_dates("31/11/2026", 2026)

    def test_month_abbreviations_and_unparsed_date_fragments(self):
        for question in ["entre 1 e 5 de nov.", "entre 1 e 5 nov 2026", "entre 1 e 5 de NOV. de 2026"]:
            with self.subTest(question=question):
                self.assertEqual(parse_dates(question, 2026), ("2026-11-01", "2026-11-05"))
        self.assertEqual(parse_dates("de 28 out. a 5 nov. 2026", 2026), ("2026-10-28", "2026-11-05"))
        self.assertEqual(parse_dates("em 4 nov.", 2026), ("2026-11-04", "2026-11-04"))
        self.assertEqual(parse_dates("28 de outubro a 05/11/2026", 2026), ("2026-10-28", "2026-11-05"))
        self.assertEqual(parse_dates("Que jogos se passam no mar?", 2026), (None, None))
        for question in ["entre 1 e 5 de nvv.", "entre 1 e 5", "01/11/2026 a 5 de nvv.", "01/11/26"]:
            with self.subTest(question=question), self.assertRaises(ValueError):
                parse_dates(question, 2026)

    def test_retrieval_requires_content_evidence_and_all_feature_constraints(self):
        sources = [Source("a", "meta.csv", "Base game", "Descrição: Build a base.\nEtiquetas: Base-Building (30)\nLinux: Não", kind="game", appid=1),
                   Source("b", "meta.csv", "Horror game", "Descrição: A zombie horror game.\nEtiquetas: Horror (20); Zombies (15)\nLinux: Sim", kind="game", appid=2),
                   Source("c", "meta.csv", "Both game", "Descrição: Survive zombies.\nEtiquetas: Base-Building (30); Horror (20)\nLinux: Sim", kind="game", appid=3),
                   Source("d", "docs.md", "Documentação", "Documentação dos jogos no projeto Steam Analytics.")]
        retriever = Retriever(sources)
        matches = retriever.search("Que jogos de terror têm construção de bases?", study=False)
        self.assertEqual([h.source.appid for h in matches], [3])
        matches = retriever.search("Que jogos têm construção de bases para Linux?", study=False)
        self.assertEqual([h.source.appid for h in matches], [3])
        self.assertEqual(retriever.search("Quem ganhou o mundial de futebol?"), [])
        self.assertEqual(retriever.search("Que jogos têm teletransporte quântico?", study=False), [])

    def test_lexical_gate_preserves_relevant_documentation(self):
        retriever = Retriever([Source("a", "docs.md", "Recolha", "Os coletores fazem recolha horária de jogadores."),
                               Source("b", "docs.md", "Limpeza", "A limpeza marca zeros implausíveis e distingue estados.")])
        hits = retriever.search("Como funciona a limpeza dos dados?")
        self.assertTrue(hits)
        self.assertEqual(hits[0].source.id, "b")

    def test_http_adapter_sends_one_request_and_validates_references(self):
        config = LLMConfig("https://example.invalid/chat", "model", "secret")
        messages = build_messages("pergunta", {}, [])
        response = Mock(status_code=200)
        response.json.return_value = {"choices": [{"message": {"content": "Número inventado [S99]"}}]}
        with patch("rag.llm.requests.post", return_value=response) as post:
            with self.assertRaises(GenerationError):
                generate_answer(config, messages)
            post.assert_called_once()
        self.assertIn("não fiáveis", messages[0]["content"])
        self.assertEqual(json.loads(messages[1]["content"])["pergunta"], "pergunta")


if __name__ == "__main__":
    unittest.main()
