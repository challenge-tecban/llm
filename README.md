# Blockchain Fraud Detection with AI Agents

Sistema de detecção de fraudes em blockchain usando pipeline de agentes de IA (LangChain + OpenAI) com interface web para gerenciar blocklist e analisar carteiras Ethereum.

## 🚀 Novos Recursos

### Sistema de Blocklist
- **Interface Web**: Gerenciar carteiras suspeitas em uma blocklist
- **Banco MySQL**: Persistência de dados com SQLAlchemy
- **API REST**: Endpoints para integração com frontend
- **Validação**: Verificação automática de endereços Ethereum

### APIs REST para Frontend
- `GET /api/blocklist` - Listar endereços na blocklist (consulta do banco)
- `POST /api/analyze` - Analisar carteira com agentes de IA (funcionalidade principal)

### Agentes de IA Especializados
- **Movimentação**: fan-in/fan-out, picos, valores atípicos
- **Temporal**: transações consecutivas, simultâneas, clusters
- **Endereço**: comportamento suspeito, blacklist, operações repetidas
- **Tokens**: tokens "estranhos" e baixa liquidez
- **Agente Final**: consenso, score de risco, transações suspeitasálise de Transações em Blockchain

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

## 📁 Estrutura do Projeto

```
requirements.txt
.env.example              # Configurações de exemplo
src/
  app.py                 # Servidor Flask com APIs REST
  main.py                # Execução CLI (opcional)
  db/
    __init__.py
    database.py          # Configuração SQLAlchemy + modelo Blocklist
    blocklist.py         # Serviços da blocklist
  config/
    address.yaml         # Prompt do agente de endereços
    final_analysis.yaml  # Prompt do agente final
    movimentation.yaml   # Prompt do agente de movimentação
    temporal.yaml        # Prompt do agente temporal
    tokens.yaml          # Prompt do agente de tokens
  lib/
    llm.py              # Wrapper LLM + ChainStep + SequentialChain
  utils/
    api.py              # fetch_data_as_json (Etherscan → dados)
    utils.py            # YAML loader, helpers, etc.
  templates/
    index.html          # Dashboard original (Chart.js)
    blocklist.html      # Interface de blocklist e análise
```

## 📋 Pré-requisitos

- **Python 3.11+**
- **MySQL** (para blocklist)
- **Chaves de API**:
  - OPENAI_API_KEY (obrigatório)
  - ETHERSCAN_API_KEY (ou explorer compatível)

### Configuração do Banco de Dados

1. Instale MySQL e crie um banco:
```sql
CREATE DATABASE blockchain_fraud;
```

2. Copie `.env.example` para `.env` e configure:
```bash
# OpenAI Configuration
OPENAI_API_KEY=sk-your-openai-api-key-here

# Etherscan API Configuration  
API_URL=https://api.etherscan.io/api?
ETHERSCAN_API_KEY=your-etherscan-api-key-here

# MySQL Database Configuration
MYSQL_HOST=localhost
MYSQL_PORT=3306
MYSQL_USER=root
MYSQL_PASSWORD=your-mysql-password
MYSQL_DATABASE=blockchain_fraud
```

## 🛠️ Instalação (Windows PowerShell)

```powershell
# 1. Criar ambiente virtual
python -m venv venv
venv\Scripts\Activate.ps1

# 2. Instalar dependências
pip install -r requirements.txt

# 3. Configurar ambiente
cp .env.example .env
# Edite .env com suas chaves de API e configurações do MySQL
```

## 🚀 Executando o Sistema

### Servidor Principal
```powershell
python .\src\app.py
```

### Interfaces Disponíveis

1. **Interface Principal (Blocklist + Análise)**: http://127.0.0.1:5000/
   - Gerenciar blocklist de carteiras suspeitas
   - Executar análises com agentes de IA
   - Interface moderna e responsiva

2. **Dashboard Original**: http://127.0.0.1:5000/old-dashboard
   - Dashboard original com gráficos Chart.js
   - Análise por parâmetro GET

3. **API REST**: Endpoints para integração frontend
   - Documentação das APIs abaixo

### CLI (Opcional)
```powershell
python .\src\main.py
```

## 🔍 Como Funciona

### Pipeline de Análise
1. **Coleta de Dados**: `fetch_data_as_json(address)` busca dados da Etherscan
   - movimentacao, temporal, address, tokens
2. **Agentes Especializados**: Cada agente analisa aspectos específicos
   - Movimentação → padrões de transações
   - Temporal → timing suspeito
   - Endereço → comportamento da carteira
   - Tokens → tokens suspeitos
3. **Agente Final**: Consolida todas as análises em veredito único
4. **Blocklist**: Verifica se endereço está em lista de bloqueio

### Fluxo Frontend → Backend
1. **Frontend** consulta blocklist com `GET /api/blocklist` (opcional)
2. **Frontend** envia POST para `/api/analyze` com endereço da carteira
3. **Backend** executa pipeline de agentes de IA
4. **Backend** verifica se carteira está na blocklist (consulta interna)
5. **Retorna JSON** com análise completa:
   - Status da blocklist (is_blocked: true/false)
   - Análises individuais de cada agente
   - Veredito final consolidado
   - Score de risco agregado
   - Transações suspeitas identificadas

### APIs REST Disponíveis

#### Consulta da Blocklist
```bash
# Listar todos os endereços na blocklist (leitura do banco)
GET /api/blocklist
```

#### Análise de Carteiras
```bash
# Analisar carteira com agentes de IA
POST /api/analyze
Content-Type: application/json
{"address": "0x..."}

# Retorna análise completa + status se está na blocklist
```

## 🔧 Gerenciamento do Banco de Dados

Use o script `db_manager.py` para gerenciar o banco:

```powershell
# Verificar conexão com MySQL
python db_manager.py check

# Criar tabelas do banco
python db_manager.py create

# Reset completo do banco (cuidado!)
python db_manager.py reset

# Adicionar dados de exemplo
python db_manager.py sample

# Listar endereços na blocklist
python db_manager.py list
```

## 🎯 Casos de Uso

### 1. Compliance e Due Diligence
- Verificar carteiras antes de transações importantes
- Manter lista de endereços suspeitos conhecidos
- Análise automatizada de risco

### 2. Investigação e Forense
- Análise detalhada de padrões suspeitos
- Correlação entre diferentes tipos de atividade
- Identificação de transações específicas

### 3. Monitoramento Contínuo
- API REST para integração com sistemas existentes
- Interface web para equipes de compliance
- Histórico de análises realizadas

## ⚙️ Configurações Avançadas

### Ajuste de Modelos de IA
- Modelo/temperatura: em `app.py` → `LLM(model_name="gpt-4o", temperature=0.2)`
- Prompts personalizados: arquivos YAML em `src/config/`

### Personalização da Interface
- Templates Bootstrap: `src/templates/`
- APIs REST: adicionar novos endpoints em `app.py`
- Styling: CSS customizado nos templates

## 🐛 Troubleshooting

### Problemas de Banco de Dados
```bash
# Verificar conexão
python db_manager.py check

# Recriar tabelas se necessário
python db_manager.py reset
```

### Problemas de Timeout
```bash
# Verificar configurações de timeout
curl http://127.0.0.1:5000/health

# Configurações atuais (src/config.py):
# - Flask Request: 300s (5 minutos)
# - OpenAI API: 120s (2 minutos) 
# - Etherscan API: 60s (1 minuto)
```

**Soluções para timeout:**
- Configurations em `src/config.py` - ajuste os valores conforme necessário
- Para análises muito lentas: aumente `OPENAI_API_TIMEOUT`
- Para muitas transações: reduza `MAX_TRANSACTIONS_TODAY` e `MAX_TRANSACTIONS_HISTORY`
- Use modelo mais rápido: mude `LLM_MODEL` para `gpt-3.5-turbo`

### Problemas de API
- Verificar chaves no arquivo `.env`
- Testar conectividade: `curl http://127.0.0.1:5000/health`
- Verificar logs detalhados no console Flask

### Problemas dos Agentes de IA

#### Token Limit Exceeded (GPT-3.5-turbo)
```bash
# Testar uso de tokens antes da análise
python token_tester.py 0x...

# Se exceder limite, ajustar em src/config.py:
MAX_TRANSACTIONS_PER_AGENT = 5  # Reduzir drasticamente
LLM_MAX_TOKENS = 300            # Reduzir resposta
```

**Soluções implementadas:**
- ✅ Compactação adaptativa baseada no volume de transações
- ✅ Versão de emergência para carteiras com muitas transações
- ✅ Logging detalhado do uso de tokens
- ✅ Fallback automático para modo ultra-compacto

#### Outros Problemas
- Missing variables no prompt final: verificar `preprocess` em cada agente
- Score final inconsistente: revisar `final_analysis.yaml`
- Timeout: ajustar configurações em `src/config.py`

## � Exemplos de Integração Frontend

### JavaScript/Fetch API
```javascript
// 1. Consultar blocklist existente (opcional)
const getBlocklist = async () => {
  const response = await fetch('/api/blocklist');
  const data = await response.json();
  
  if (data.success) {
    console.log(`Blocklist tem ${data.count} endereços:`, data.data);
  }
};

// 2. Analisar carteira (funcionalidade principal)
const analyzeWallet = async (address) => {
  const response = await fetch('/api/analyze', {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({address})
  });
  
  const result = await response.json();
  
  if (result.success) {
    const {is_blocked, summary, analysis} = result.data;
    
    console.log('Endereço:', address);
    console.log('Na blocklist?', is_blocked ? '🚫 SIM' : '✅ NÃO');
    console.log('Veredito:', summary.verdict);
    console.log('Classificação:', summary.classification);
    console.log('Score Final:', summary.final_score);
    console.log('Score Agregado:', summary.aggregated_score);
    
    if (summary.suspected_transactions.length > 0) {
      console.log('Transações Suspeitas:', summary.suspected_transactions);
    }
  }
};

// Exemplo de uso
analyzeWallet('0x4e83362442b8d1bec281594cea3050c8eb01311c');
```

### Exemplo de Resposta da API
```json
{
  "success": true,
  "data": {
    "address": "0x4e83362442b8d1bec281594cea3050c8eb01311c",
    "is_blocked": false,
    "analysis": {
      "movimentation": {
        "classificacao": "SEM_INDICIOS",
        "score_risco": 0,
        "indicadores": {...}
      },
      "final": {
        "classificacao": "SEM_INDICIOS",
        "score_risco": 0,
        "transacoes_suspeitas": []
      }
    },
    "summary": {
      "verdict": "Sem indícios relevantes",
      "classification": "SEM_INDICIOS", 
      "final_score": 0,
      "aggregated_score": 12.5,
      "suspected_transactions": []
    }
  }
}
```

## �🚀 Próximas Funcionalidades

- [ ] Dashboard com métricas históricas
- [ ] Sistema de alertas por email
- [ ] Suporte a múltiplas blockchains
- [ ] Cache Redis para análises recentes
- [ ] Sistema de usuários e permissões
- [ ] Webhooks para notificações
- [ ] Exportação de relatórios PDF