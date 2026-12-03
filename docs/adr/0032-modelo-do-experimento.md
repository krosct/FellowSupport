# ADR 0032 · Modelo e parâmetros do experimento de comparação

- **Status**: Aceito (complementa os ADRs 0021, 0026, 0027 e 0042)
- **Data**: 2026-11-23

## Contexto

O experimento compara as versões `v1` a `v4` do prompt em cenários distintos. O ADR 0021 exige o mesmo modelo e os
mesmos parâmetros em todas as versões comparadas. O ADR 0026 e o ADR 0027 mediram o modelo padrão
(`baidu/ernie-5.5-flash-preview:free`): raciocínio obrigatório, de 20 a 40 s por geração, até 8000 tokens de saída e
cortes por `max_tokens` em dois de quatro tipos de conteúdo. O ADR 0027 também mediu o
`nvidia/nemotron-3.5-super-vl:free` com `LLM_REASONING=off`, mas em apenas 11 gerações.

Medição do experimento com `deepseek/deepseek-v4.1-flash-1017` (OpenRouter), `temperature` 0,1, `max_tokens` 12000,
`structured_mode` `json_schema` e `reasoning` `high`: 35 chamadas reais em 2026-11-23, cobrindo as quatro versões e os
quatro tipos de conteúdo (10 diagnósticos, 10 passos a passo, 9 conjuntos de perguntas e 6 fluxos).

- **Válidas**: 32 de 35 (91%), todas de primeira (`attempts: 1`), sem reparo.
- **Cortadas**: 3 de 35 (9%), com `finish_reason=length` aos 2400 tokens, apesar de `max_tokens` ser 12000
  (execuções `ae999e929e67`, `f7c10478132e` e `f259d6ff7b8e`, com 1780 a 2400 tokens gastos em raciocínio). O ADR 0042
  explica a causa provável: o OpenRouter roteia o mesmo modelo entre vários provedores e um deles pode impor um teto
  menor que o configurado.
- **Latência das válidas**: de 7,7 s a 36,5 s, mediana 16,9 s.
- **Tokens por geração válida** (mediana, mínimo e máximo): 1194 de entrada (917 a 2268), 2868 de saída (1664 a 7016) e
  1809 de raciocínio (1004 a 5383).

## Opções consideradas

### DeepSeek `deepseek/deepseek-v4.1-flash-1017` com `reasoning: high` e 12000 tokens, só no experimento (por variável de ambiente)

- **Prós**: Medido em 35 chamadas que cobrem as quatro versões e os quatro tipos de conteúdo com uma única
  configuração, o que satisfaz o ADR 0021; 32 de 35 válidas de primeira; mediana de 16,9 s, abaixo da faixa de 20 a
  40 s do modelo padrão; o orçamento de 12000 tokens comporta os até 5383 tokens de raciocínio observados.
- **Contras**: 3 de 35 chamadas cortadas por um teto do provedor roteado, que `max_tokens` não controla, e cada corte
  perde uma amostra; o raciocínio alto consome em mediana mais da metade dos tokens de saída; o roteamento entre
  provedores impede garantir o mesmo backend em todas as chamadas (o provedor só é gravado a partir do ADR 0042).
- **Custo**: Tokens medidos acima. O id do modelo não tem o sufixo `:free` e as execuções não registram o valor
  cobrado: confira o preço na conta do OpenRouter antes de repetir o experimento.
- **Risco**: Médio: o resultado vale para este modelo com raciocínio alto; mitigado por gravar `model_used` e `params`
  em cada execução e por recusar comparações com modelos ou parâmetros diferentes (ADR 0021).

### Nemotron `nvidia/nemotron-3.5-super-vl:free` com `LLM_REASONING=off` e 4000 tokens

- **Prós**: Medido no ADR 0027: 11 de 11 válidas de primeira, mediana de 5,4 s, até 1420 tokens de saída e sem
  tokens de raciocínio.
- **Contras**: A amostra tem 11 gerações em três cenários, sem repetição, e não cobre as quatro versões; com o
  raciocínio desligado o resultado representa menos o modo de operação dos modelos de raciocínio.
- **Custo**: Zero em dinheiro; baixo em cota.
- **Risco**: Médio: generalizar uma amostra pequena.

### Manter o modelo padrão (`baidu/ernie-5.5-flash-preview:free`, 8000 tokens)

- **Prós**: É o padrão documentado, então o experimento reproduz o uso comum do projeto.
- **Contras**: Medido nos ADRs 0026 e 0027: de 20 a 40 s por geração e cortes por limite de tokens em dois de quatro
  tipos; um corte sem JSON gasta uma chamada do orçamento sem produzir amostra.
- **Custo**: Alto em latência e em cota de tokens gratuitos.
- **Risco**: Alto: cortes tornam a amostra incompleta e enviesam a comparação para os cenários simples.

### Trocar o padrão do projeto para o DeepSeek

- **Prós**: O experimento e o uso diário passariam a usar a mesma configuração.
- **Contras**: A evidência é de uma única configuração e uma execução por célula, sem repetição para medir variância;
  o ADR 0027 já exigiu medições maiores antes de trocar o padrão.
- **Custo**: Baixo em código, mas invalida o cache e os documentos que citam o padrão atual.
- **Risco**: Médio: generalizar uma amostra pequena.

## Decisão

O experimento de comparação usa `deepseek/deepseek-v4.1-flash-1017` com `temperature` 0,1, `LLM_MAX_TOKENS=12000`,
`LLM_STRUCTURED_MODE=json_schema` e `LLM_REASONING=high`, definidos no `.env` ou no ambiente do comando que chama o
modelo. O modelo padrão do projeto (`config.py`) não muda.

## Por que vence

- **O que ganha e o que perde**: Ganha uma configuração única, com cobertura das quatro versões e dos quatro tipos e
  91% de gerações válidas. Perde a representatividade do modelo padrão e aceita cortes ocasionais do provedor.
- **Por que compensa**: A pergunta do experimento é relativa (qual versão do prompt serve melhor no mesmo modelo); o
  que importa é a configuração ser idêntica em todas as execuções, e os cortes ficam registrados e fora das
  comparações (o ADR 0021 só aceita execuções válidas).

## Consequências

- Todas as execuções em `var/runs/` carregam `model_used` e `params`; a CLI e o cache seguem os valores recebidos.
- Os resultados não se estendem ao modelo padrão nem a outro modelo sem repetir o experimento.
- Mudar o modelo, o raciocínio ou o limite de tokens muda a chave de cache (ADR 0028).
- Cada célula tem uma única execução; diferenças de 1 ponto cabem no ruído (ver `PROMPT_ENGINEERING_NOTES.md`).

## Como verificar

`.venv/bin/python -m app.adapters.cli.main history generation --version v3` lista as execuções dessa versão e
`.venv/bin/python -m app.adapters.cli.main show <run_id> --json` exibe `model_used` e `params`. Os testes usam o
provedor `fake` e não chamam a rede.
