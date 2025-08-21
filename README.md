# Dashboard de Análise de Transações em Blockchain

Pipeline de agentes (LangChain + OpenAI) com um dashboard Flask para analisar a movimentação de uma carteira, comparando HOJE vs últimos 90 dias, e consolidar um veredito final com score de risco e transações suspeitas.

## Recursos

- Agentes especializados (prompts em YAML):
  - movimentação (fan-in/fan-out, picos, valores atípicos)
  - temporal (consecutivas, simultâneas, cluster)
  - endereço (comportamento/blacklist/oper. repetida)
  - tokens (tokens “estranhos” e baixa liquidez)
  - agente final (consenso, score conservador, transações suspeitas)
- Dashboard Flask com:
  - Resumo e gráficos (Chart.js) dos últimos 90 dias
  - Veredito final e links de transações suspeitas (Etherscan)
  - Score médio das análises (média simples dos scores dos agentes)
  - Exibição de JSON com acentuação correta (filtro `json_pretty`)

## Estrutura

```
requirements.txt
src/
  app.py                 # Servidor Flask do dashboard
  main.py                # Execução CLI (opcional)
  config/
    address.yaml
    final_analysis.yaml
    movimentation.yaml
    temporal.yaml
    tokens.yaml
  lib/
    llm.py               # Wrapper LLM + ChainStep + SequentialChain
  utils/
    api.py               # fetch_data_as_json (Etherscan → dicts com transactions)
    utils.py             # YAML loader, helpers 90d+hoje, etc.
  templates/
    index.html           # Dashboard (Bootstrap + Chart.js)
```

## Pré‑requisitos

- Python 3.11+
- Chaves:
  - OPENAI_API_KEY (obrigatório)
  - ETHERSCAN_API_KEY (ou explorer compatível)
  - API_URL (ex.: `https://api.etherscan.io/api?`)

Crie um `.env` na raiz:

```
OPENAI_API_KEY=sk-...
API_URL=https://api.etherscan.io/api?
ETHERSCAN_API_KEY=XXXXXXXXXX
```

## Instalação (Windows PowerShell)

```powershell
python -m venv venv
venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

## Executando

Servidor do dashboard:

```powershell
python .\src\app.py
```

Abra http://127.0.0.1:5000/dashboard e informe o address (0x...).

CLI (opcional):

```powershell
python .\src\main.py
```

## Como funciona

- `utils/api.py:fetch_data_as_json(address)` retorna quatro dicionários:
  - movimentacao, temporal, address, tokens — todos no formato `{ "transactions": [...] }`.
- Cada ChainStep em `app.py` recebe SOMENTE seu pedaço de dados via `preprocess` e envia ao prompt correspondente:
  - movimentação ← `dados_movimentacao`
  - temporal ← `dados_temporais`
  - endereço ← `dados_endereco`
  - tokens ← `dados_tokens`
- Os helpers reduzem o volume: `shrink_movimentacao_90d_today(...)` monta um pacote HOJE vs 90 dias.
- O agente final recebe `contexto_movimentacao|temporal|endereco|tokens` e produz:
  - `classificacao`, `score_risco`, `transacoes_suspeitas`, `indicadores_encontrados`, etc.
- O dashboard calcula também `score_risco_analises` (média dos scores individuais quando disponíveis).

## Ajustes úteis

- Modelo/temperatura: em `app.py` (instância `LLM(model_name=..., temperature=...)`).
- Filtro `json_pretty`: já incluso para exibir JSON com acentos (`ensure_ascii=False`).
- Datas: timezone-aware para evitar DeprecationWarnings.

## Troubleshooting

- Missing variables no prompt final
  - Garanta que os passos anteriores rodem e que o `preprocess` do final preencha `contexto_*`.
- 'list' object has no attribute 'get'
  - Use `fetch_data_as_json` (já consolida em `{ "transactions": [...] }`).
- Palavras com `\u00e7` etc.
  - Isso é exibição; o dashboard usa `json_pretty` com `ensure_ascii=False`.
- Score final alto com agentes SEM_INDICIOS
  - Veja `final_analysis.yaml`: há guardrails para exigir consenso de agentes fortes.

## Extensões

- Score agregado ponderado por agente
- Persistência de resultados por endereço
- Suporte a múltiplas chains/explorers