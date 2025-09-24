# Configuration file for timeouts and performance settings

# API Timeouts (seconds) - Ajustados para evitar timeout de 30s
ETHERSCAN_API_TIMEOUT = 120      # Aumentado para 2 minutos para requests mais robustas
OPENAI_API_TIMEOUT = 180         # Aumentado para 3 minutos para análises complexas
FLASK_REQUEST_TIMEOUT = 300      # Aumentado para 5 minutos para requests completas

# LLM Configuration
LLM_MAX_TOKENS = 500             # Reduced to save prompt tokens
LLM_TEMPERATURE = 0.2
LLM_MODEL = "gpt-3.5-turbo"

# Data Processing Limits (Otimizados para velocidade)
MAX_TRANSACTIONS_TODAY = 10      # Reduzido para processar mais rápido
MAX_TRANSACTIONS_HISTORY = 15    # Reduzido para processar mais rápido

# Token Management (Otimizado para performance)
MAX_PROMPT_TOKENS = 8000         # Reduzido para processar mais rápido
MAX_TRANSACTIONS_PER_AGENT = 8   # Reduzido para análise mais rápida

# Server Configuration
FLASK_THREADED = True
FLASK_DEBUG = True

# Data Filtering (to reduce token usage)
KEEP_TRANSACTION_FIELDS = [
    "hash", "from", "to", "value", "timeStamp", 
    "tokenSymbol", "tokenDecimal", "isError"
]
MAX_FIELD_LENGTH = 42  # Ethereum address length