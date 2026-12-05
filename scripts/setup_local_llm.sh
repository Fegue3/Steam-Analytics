#!/bin/sh
# Instala o runtime oficial e prepara o Qwen local; não altera os datasets.
# Equivalente Linux/macOS de setup_local_llm.ps1. Correr na raiz: sh scripts/setup_local_llm.sh
set -eu

root=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
api="http://127.0.0.1:11434/api/version"

fail() { echo "Erro: $1" >&2; exit 1; }

if ! command -v ollama >/dev/null 2>&1; then
    echo "A instalar o Ollama…"
    case "$(uname -s)" in
        Linux)  curl -fsSL https://ollama.com/install.sh | sh || fail "Não foi possível instalar o Ollama." ;;
        Darwin) command -v brew >/dev/null 2>&1 || fail "Instala o Ollama em https://ollama.com/download e volta a executar."
                brew install ollama || fail "Não foi possível instalar o Ollama." ;;
        *)      fail "Sistema não suportado; no Windows usa scripts/setup_local_llm.ps1." ;;
    esac
fi

if ! curl -fsS --max-time 3 "$api" >/dev/null 2>&1; then
    echo "A arrancar o servidor do Ollama…"
    OLLAMA_HOST=127.0.0.1:11434 OLLAMA_NUM_PARALLEL=1 OLLAMA_MAX_LOADED_MODELS=1 \
        nohup ollama serve >/dev/null 2>&1 &
    ready=0
    for _ in $(seq 15); do
        if curl -fsS --max-time 1 "$api" >/dev/null 2>&1; then ready=1; break; fi
        sleep 1
    done
    [ "$ready" -eq 1 ] || fail "O Ollama não respondeu. Corre 'ollama serve' e volta a executar este script."
fi

ollama pull qwen3:8b || fail "Falhou o download do Qwen."
ollama create steam-analytics-qwen -f "$root/rag/Modelfile" || fail "Falhou a preparação do modelo local."
echo "Qwen preparado. Executa: python3 -m streamlit run streamlit_app/app.py"
