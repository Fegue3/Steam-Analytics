"""Demonstração de integração real. Não faz parte dos testes offline nem simula o LLM."""
from __future__ import annotations

import argparse
from dataclasses import asdict
import json
from pathlib import Path
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import requests
from rag import Assistant, Conversation
from rag.llm import LLMConfig, generate_answer, model_status

CASES = {
    "rq1": "Como varia a atividade entre dias úteis e fins de semana?",
    "rq2": "Que diferenças existem entre jogos gratuitos e pagos por categoria?",
    "rq3": "Os jogos mais bem avaliados têm mais jogadores?",
    "rq4": "O que concluiu a análise sobre os descontos e quais são as limitações?",
    "rq5": "Que características do jogo, como idiomas, plataformas e Steam Deck, acompanham uma maior atividade?",
    "rq6": "Como evoluiu a atividade ao longo das duas semanas e que jogos ganharam ou perderam jogadores?",
    "ranking": "Quais foram os cinco jogos com maior média em todos os jogos?",
    "compare": "Compara Rust e Project Zomboid entre 1 e 5 de novembro.",
    "quality": "Qual é a diferença entre jogadores observados e tratados?",
    "features": "Que jogos têm construção de bases?",
    "no_evidence": "Quantos jogadores eram portugueses?",
}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", action="append", choices=list(CASES), help="Sem esta opção, verifica todos os casos.")
    args = parser.parse_args()
    config = LLMConfig.from_env()
    ready, status = model_status(config)
    if not ready:
        raise SystemExit(status)
    calls = []

    def counted(cfg, messages):
        calls.append({"context_chars": sum(len(m["content"]) for m in messages)})
        return generate_answer(cfg, messages)

    assistant = Assistant(generator=counted)
    conversation = Conversation()
    results = []
    for case in args.case or CASES:
        before = len(calls)
        start = time.perf_counter()
        answer = conversation.submit(case, assistant, CASES[case], config=config)
        elapsed = time.perf_counter() - start
        repeated = conversation.submit(case, assistant, CASES[case], config=config)
        expected = 0 if case == "no_evidence" else 1
        ok = (answer is repeated and len(calls) - before == expected and
              answer.mode == ("sem evidência/clarificação" if not expected else "com geração"))
        result = {"case": case, "question": CASES[case], "contract_ok": ok, "mode": answer.mode,
                  "http_generation_calls": len(calls) - before, "seconds": round(elapsed, 2),
                  "answer": answer.text, "warning": answer.warning, "scope": asdict(answer.scope),
                  "sources": [{"id": f"S{i}", "path": h.source.path, "locator": h.source.locator}
                              for i, h in enumerate(answer.sources, 1)]}
        if answer.calculation:
            result["calculation"] = {"details": answer.calculation.details,
                                     "tables": {name: json.loads(table.to_json(orient="records", date_format="iso"))
                                                for name, table in answer.calculation.tables.items()}}
        results.append(result)
        print(json.dumps({key: result[key] for key in ["case", "contract_ok", "seconds", "answer", "warning"]},
                         ensure_ascii=False), flush=True)
    runtime = requests.get(config.url.rsplit("/api/chat", 1)[0] + "/api/ps", timeout=5).json() if config.ollama else {}
    report = {"model": config.model, "generation_calls": len(calls), "cases": results, "runtime": runtime,
              "note": "Verificação real de integração e citações. Não é uma medição de precisão académica nem um benchmark de desempenho."}
    path = ROOT / "data/cache/rag_local_check.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Relatório local: {path}", flush=True)
    return 0 if all(result["contract_ok"] for result in results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
