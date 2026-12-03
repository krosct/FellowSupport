#!/usr/bin/env bash
# Inicia o FellowSupport no modo web (API + site) em http://localhost:9713.
#
# Uso:    ./scripts/run_web.sh
# Opções: PORT=8000 ./scripts/run_web.sh          (outra porta)
#         LLM_PROVIDER=fake ./scripts/run_web.sh  (respostas simuladas, sem gastar cota do OpenRouter)

set -euo pipefail

# Vai para a raiz do projeto (a pasta acima de scripts/), de onde o script for chamado.
cd "$(dirname "${BASH_SOURCE[0]}")/.."

PORT="${PORT:-9713}"

# Confere o ambiente Python antes de subir; se faltar, mostra como criar.
if [ ! -x .venv/bin/uvicorn ]; then
  echo "Ambiente Python não encontrado. Crie com:"
  echo "  uv venv .venv --python 3.12 && uv pip install --python .venv/bin/python -r requirements-dev.txt"
  exit 1
fi

# O site é servido pela própria API a partir de frontend/dist; se ainda não foi gerado, gera agora.
if [ ! -d frontend/dist ]; then
  echo "Site ainda não compilado. Compilando..."
  (cd frontend && npm install && npm run build)
fi

# Sobe a API (e o site) numa única instância; --workers 1 é exigido pelo limite de requisições por IP.
echo "FellowSupport em http://localhost:${PORT}  (Ctrl+C para parar)"
exec .venv/bin/uvicorn app.adapters.api.main:app --port "$PORT" --workers 1
