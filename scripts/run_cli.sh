#!/usr/bin/env bash
# Atalho para a CLI do FellowSupport: dispensa digitar ".venv/bin/python -m app.adapters.cli.main" a cada comando.
#
# Uso:    ./scripts/run_cli.sh                       (abre o menu; digite os comandos sem o prefixo)
#         ./scripts/run_cli.sh customer list         (executa um comando direto e sai)
# Dica:   LLM_PROVIDER=fake ./scripts/run_cli.sh     (respostas simuladas, sem gastar cota do OpenRouter)

set -uo pipefail

# Vai para a raiz do projeto (a pasta acima de scripts/), de onde o script for chamado.
cd "$(dirname "${BASH_SOURCE[0]}")/.."

# Confere o ambiente Python; se faltar, mostra como criar.
if [ ! -x .venv/bin/python ]; then
  echo "Ambiente Python não encontrado. Crie com:"
  echo "  uv venv .venv --python 3.12 && uv pip install --python .venv/bin/python -r requirements-dev.txt"
  exit 1
fi

# O prefixo que este script poupa de digitar.
cli() {
  .venv/bin/python -m app.adapters.cli.main "$@"
}

# Com argumentos, executa o comando direto e sai com o código dele.
if [ $# -gt 0 ]; then
  cli "$@"
  exit $?
fi

# Comandos reais da CLI com todas as flags e subcomandos. Sem colchetes = obrigatório; [ ] = opcional.
show_menu() {
  cat <<'EOF'

=== FellowSupport · comandos da CLI ===
  meta [--json]

  customer list   [--id ID] [--json]
  customer create --name NOME --tech-level leigo|intermediário|avançado
                  --comm-style direto|detalhado|didático --channel chat|e-mail|telefone [--json]
  customer update ID [--name NOME] [--tech-level T] [--comm-style E] [--channel C] [--json]
  customer delete ID [--yes] [--json]

  ticket list   [--id ID] [--json]
  ticket create --title TÍTULO --text TEXTO [--json]
  ticket update ID [--title TÍTULO] [--text TEXTO] [--json]
  ticket delete ID [--yes] [--json]

  prompt list   [--id VERSÃO] [--details] [--json]
  prompt create --based-on VERSÃO --description TEXTO [--changes ARQ_OU_JSON]
                [--what TEXTO] [--why TEXTO] [--expected-effect TEXTO]
                [--file NOME=CAMINHO] [--set NOME=TEXTO] [--files-dir PASTA] [--remove-file NOME] [--json]
  prompt delete VERSÃO [--yes] [--json]

  generate --customer ID --ticket ID [--type diagnosis|resolution_steps|clarifying_questions|flow_summary|all]
           [--version VERSÃO] [--no-cache] [--confirm-replace] [--json]

  history generation [--customer ID] [--ticket ID] [--type TIPO] [--version VERSÃO]
                     [--status ok|error] [--cache-key CHAVE] [--page N] [--limit N] [--json]
  history comparison [list] [--page N] [--limit N] [--json]
  history comparison show ID [--json]

  show ID [--json]
  compare ID ID [ID ...] [--load | --new] [--evaluations ARQ.json] [--conclusion TEXTO] [--json]

  menu   mostra esta lista        sair   encerra        <comando> --help   ajuda detalhada
EOF
}

show_menu

# Guarda o que foi digitado para voltar com a seta para cima.
set -o history

# Laço: lê uma linha, executa como comando da CLI e volta a pedir outra.
while true; do
  echo
  read -e -r -p "fellowsupport> " line || break   # Ctrl+D também sai
  case "$line" in
    "")     continue ;;
    sair|exit|quit) break ;;
    menu)   show_menu; continue ;;
  esac
  history -s "$line"
  # eval permite aspas na linha (ex.: --title "Meu ticket"); a entrada é só a sua, no seu terminal.
  # O "|| true" evita que um erro do comando feche o menu.
  eval "cli $line" || true
done
