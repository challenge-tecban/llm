from flask import Flask, render_template, request, jsonify
from flask_cors import CORS
import json
from typing import Any, Dict, List, Tuple
import time
import logging

from lib.llm import LLM, ChainStep, SequentialChain
from utils.utils import load_chat_prompt_from_yaml, shrink_movimentacao_90d_today, extract_score, ultra_compact_transactions, emergency_compact_transactions
from utils.api import fetch_data_as_json
from db.blocklist import BlocklistService
from config import (
    ETHERSCAN_API_TIMEOUT, OPENAI_API_TIMEOUT, FLASK_REQUEST_TIMEOUT,
    LLM_MAX_TOKENS, LLM_TEMPERATURE, LLM_MODEL,
    MAX_TRANSACTIONS_TODAY, MAX_TRANSACTIONS_HISTORY,
    MAX_TRANSACTIONS_PER_AGENT, KEEP_TRANSACTION_FIELDS,
    FLASK_THREADED, FLASK_DEBUG
)

app = Flask(__name__)
CORS(app)  # Enable CORS for frontend integration

# Configure Flask for longer timeouts
app.config['SEND_FILE_MAX_AGE_DEFAULT'] = 300
app.config['PERMANENT_SESSION_LIFETIME'] = 1800  # 30 minutes

# Configure logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

@app.template_filter('json_pretty')
def json_pretty(value):
    import json
    return json.dumps(value, ensure_ascii=False, indent=2)

def build_chain() -> SequentialChain:
    # Optimized LLM configuration for better performance and timeout handling
    llm = LLM(
        model_name=LLM_MODEL, 
        temperature=LLM_TEMPERATURE, 
        max_tokens=LLM_MAX_TOKENS,
        request_timeout=OPENAI_API_TIMEOUT
    )

    movimentation_prompt = load_chat_prompt_from_yaml("config/movimentation.yaml")
    temporal_prompt = load_chat_prompt_from_yaml("config/temporal.yaml")
    address_prompt = load_chat_prompt_from_yaml("config/address.yaml")
    final_analysis_prompt = load_chat_prompt_from_yaml("config/final_analysis.yaml")
    tokens_prompt = load_chat_prompt_from_yaml("config/tokens.yaml")


    movimentation_chain = ChainStep(
        name="movimentation_analysis",
        prompt=movimentation_prompt,
        input_vars=["dados_movimentacao"],
        output_key="movimentation_analysis",
        preprocess=lambda ctx: {
            **ctx,
            "dados_movimentacao": adaptive_compact_transactions(ctx.get("movimentacao", {}), "movimentation")
        },
    )
    temporal_chain = ChainStep(
        name="temporal_analysis",
        prompt=temporal_prompt,
        input_vars=["dados_temporais"],
        output_key="temporal_analysis",
        preprocess=lambda ctx: {
            **ctx,
            "dados_temporais": adaptive_compact_transactions(ctx.get("temporal", {}), "temporal")
        },
    )
    address_chain = ChainStep(
        name="address_analysis",
        prompt=address_prompt,
        input_vars=["dados_endereco"],
        output_key="address_analysis",
        preprocess=lambda ctx: {
            **ctx,
            "dados_endereco": adaptive_compact_transactions(ctx.get("address", {}), "address")
        },
    )
    tokens_chain = ChainStep(
        name="tokens_analysis",
        prompt=tokens_prompt,
        input_vars=["dados_tokens"],
        output_key="tokens_analysis",
        preprocess=lambda ctx: {
            **ctx,
            "dados_tokens": adaptive_compact_transactions(ctx.get("tokens", {}), "tokens"),
            "endereco_alvo": "target",  # Ultra-simplified to save tokens
        },
    )

    final_analysis_chain = ChainStep(
        name="final_analysis",
        prompt=final_analysis_prompt,
        input_vars=["contexto_movimentacao", "contexto_temporal", "contexto_endereco", "contexto_tokens"],
        output_key="final_analysis",
        preprocess=lambda ctx: {
            **ctx,
            "contexto_movimentacao": ctx.get("movimentation_analysis", "desconhecido"),
            "contexto_temporal": ctx.get("temporal_analysis", "desconhecido"),
            "contexto_endereco": ctx.get("address_analysis", "desconhecido"),
            "contexto_tokens": ctx.get("tokens_analysis", "desconhecido"),
        },
    )

    return SequentialChain(
        llm,
        steps=[movimentation_chain, temporal_chain, address_chain, tokens_chain, final_analysis_chain],
    )


def adaptive_compact_transactions(data: Dict[str, Any], agent_name: str = "") -> Dict[str, Any]:
    """
    Adaptively choose compaction level based on data size to prevent token overflow.
    Returns structured data that preserves analysis capability.
    """
    try:
        txs = data.get("transactions", []) if isinstance(data, dict) else []
        tx_count = len(txs)
        
        # Choose compaction level based on transaction count
        if tx_count == 0:
            return {
                "transactions": [],
                "summary": {"total": 0, "message": f"No data available for {agent_name} analysis"}
            }
        elif tx_count <= 50:
            # Small dataset - use standard compact with good detail
            return ultra_compact_transactions(data, limit=MAX_TRANSACTIONS_PER_AGENT)
        elif tx_count <= 200:
            # Medium dataset - use smaller limit but keep structure
            return ultra_compact_transactions(data, limit=max(5, MAX_TRANSACTIONS_PER_AGENT // 2))
        else:
            # Large dataset - use emergency compact but preserve analysis capability
            return emergency_compact_transactions(data, limit=max(3, MAX_TRANSACTIONS_PER_AGENT // 3))
            
    except Exception as e:
        return {
            "transactions": [],
            "summary": {"total": 0, "error": f"Adaptive compaction failed for {agent_name}: {str(e)[:100]}"}
        }

def try_parse_json(value: Any) -> Any:
    if isinstance(value, (dict, list)):
        return value
    if not isinstance(value, str):
        return value
    try:
        return json.loads(value)
    except Exception:
        return value

def create_objective_summary(result: Dict[str, Any], address: str, is_blocked: bool) -> Dict[str, Any]:
    """
    Cria um resumo objetivo e direto da análise, focando nos pontos mais importantes.
    """
    try:
        # Parse das análises
        mov = try_parse_json(result.get("movimentation_analysis"))
        temp = try_parse_json(result.get("temporal_analysis"))
        addr_analysis = try_parse_json(result.get("address_analysis"))
        tokens = try_parse_json(result.get("tokens_analysis"))
        final = try_parse_json(result.get("final_analysis"))
        
        # Determinar classificação final
        final_classification = None
        final_score = None
        if isinstance(final, dict):
            final_classification = final.get("classificacao")
            final_score = final.get("score_risco")
        
        # Coletar todos os indicadores de risco
        risk_indicators = []
        high_risk_count = 0
        
        # Análise de movimentação
        if isinstance(mov, dict):
            classification = mov.get("classificacao", "").upper()
            if classification == "ALTO":
                high_risk_count += 1
                indicators = mov.get("indicadores_acionados", [])
                risk_indicators.extend([f"movimentação: {ind}" for ind in indicators])
        
        # Análise temporal
        if isinstance(temp, dict):
            classification = temp.get("classificacao", "").upper()
            if classification == "ALTO":
                high_risk_count += 1
                indicators = temp.get("indicadores_acionados", [])
                risk_indicators.extend([f"temporal: {ind}" for ind in indicators])
        
        # Análise de endereço
        if isinstance(addr_analysis, dict):
            classification = addr_analysis.get("classificacao", "").upper()
            if classification == "ALTO":
                high_risk_count += 1
                indicators = addr_analysis.get("indicadores_acionados", [])
                risk_indicators.extend([f"endereço: {ind}" for ind in indicators])
        
        # Análise de tokens
        if isinstance(tokens, dict):
            classification = tokens.get("classificacao", "").upper()
            if classification == "ALTO":
                high_risk_count += 1
                indicators = tokens.get("indicadores_acionados", [])
                risk_indicators.extend([f"tokens: {ind}" for ind in indicators])
        
        # Determinar nível de risco geral
        risk_level = "BAIXO"
        if high_risk_count >= 3:
            risk_level = "CRÍTICO"
        elif high_risk_count >= 2:
            risk_level = "ALTO" 
        elif high_risk_count >= 1:
            risk_level = "MÉDIO"
        
        # Criar resumo dos principais problemas com explicações detalhadas
        main_issues = []
        detailed_problems = []
        
        if is_blocked:
            main_issues.append("Endereço está na BLOCKLIST")
            detailed_problems.append({
                "problema": "Endereço na Blocklist",
                "severidade": "CRÍTICA",
                "explicacao": "O endereço está listado na blocklist de endereços maliciosos ou suspeitos",
                "impacto": "Qualquer transação com este endereço representa risco máximo",
                "categoria": "Blocklist"
            })
        
        # Verificar indicadores específicos críticos com explicações
        critical_indicators_with_explanations = [
            ("interacao_blacklist", "Comunicação com endereços da blocklist", "CRÍTICA", 
             "O endereço se comunicou com endereços conhecidos por atividades maliciosas", 
             "Indica possível envolvimento em esquemas fraudulentos ou lavagem de dinheiro"),
            ("blacklist_match", "Correspondência com blocklist", "CRÍTICA",
             "O endereço foi encontrado em bases de dados de endereços suspeitos",
             "Confirma que o endereço é conhecido por atividades ilícitas"),
            ("burst_detectado", "Rajada de transações detectada", "ALTA",
             "Múltiplas transações realizadas em curto período de tempo",
             "Padrão típico de bots ou automação maliciosa para evitar detecção"),
            ("fail_rate_alto", "Alta taxa de falhas nas transações", "ALTA",
             "Muitas transações falharam, indicando possível teste de exploits",
             "Sugere tentativas de ataques ou exploração de vulnerabilidades"),
            ("operacao_repetida", "Operações repetitivas suspeitas", "MÉDIA",
             "Padrão de transações idênticas ou muito similares",
             "Pode indicar automação maliciosa ou tentativas de ofuscação"),
            ("criou_contrato", "Criação de contratos", "MÉDIA",
             "O endereço criou contratos inteligentes",
             "Contratos podem ser usados para esquemas complexos de fraude"),
            ("alta_frequencia", "Alta frequência de transações", "MÉDIA",
             "Volume anormalmente alto de transações",
             "Pode indicar atividade automatizada ou lavagem de dinheiro"),
            ("valor_alto", "Transações de alto valor", "MÉDIA",
             "Transações envolvendo quantias significativas",
             "Valores altos aumentam o potencial de dano financeiro"),
            ("apenas_envio", "Apenas operações de envio", "BAIXA",
             "O endereço apenas envia fundos, nunca recebe",
             "Padrão suspeito que pode indicar carteira de distribuição maliciosa"),
            ("transacoes_consecutivas", "Transações consecutivas suspeitas", "BAIXA",
             "Sequência de transações com padrão suspeito",
             "Pode indicar tentativa de ofuscação de trilha de fundos")
        ]
        
        for indicator in risk_indicators:
            for critical_key, critical_desc, severity, explanation, impact in critical_indicators_with_explanations:
                if critical_key in indicator.lower():
                    main_issues.append(critical_desc)
                    detailed_problems.append({
                        "problema": critical_desc,
                        "severidade": severity,
                        "explicacao": explanation,
                        "impacto": impact,
                        "categoria": indicator.split(":")[0] if ":" in indicator else "Geral"
                    })
                    break
        
        # Obter transações suspeitas
        suspicious_transactions = []
        if isinstance(final, dict):
            susp_txs = final.get("transacoes_suspeitas", [])
            suspicious_transactions = susp_txs[:5]  # Primeiras 5
        
        # Valores financeiros
        financial_info = {}
        if isinstance(mov, dict) and isinstance(mov.get("evidencias"), dict):
            evidencias = mov["evidencias"]
            financial_info = {
                "total_transacoes": evidencias.get("total_transacoes", 0),
                "valor_maximo": evidencias.get("valor_maximo", "0"),
                "valor_medio": evidencias.get("valor_medio", "0"),
                "destinatarios_unicos": evidencias.get("destinatarios_unicos", 0)
            }
        
        return {
            "resultado": final_classification or risk_level,
            "score": final_score or (high_risk_count * 25),
            "risco": risk_level,
            "na_blocklist": is_blocked,
            "problemas": main_issues[:3],  # Top 3 problemas mais críticos
            "acao_recomendada": "BLOQUEAR" if risk_level in ["CRÍTICO", "ALTO"] or is_blocked else "MONITORAR" if risk_level == "MÉDIO" else "APROVAR_COM_CAUTELA",
            "justificativa": f"{high_risk_count} de 4 agentes detectaram alto risco com {len(risk_indicators)} indicadores acionados",
            "resumo_problemas": detailed_problems[:5],  # Top 5 problemas com explicações detalhadas
            "detalhes": {
                "agentes_alto_risco": high_risk_count,
                "total_indicadores": len(risk_indicators),
                "informacoes_financeiras": financial_info,
                "transacoes_suspeitas": suspicious_transactions[:3] if suspicious_transactions else [],
                "analise_severidade": {
                    "criticos": len([p for p in detailed_problems if p["severidade"] == "CRÍTICA"]),
                    "altos": len([p for p in detailed_problems if p["severidade"] == "ALTA"]),
                    "medios": len([p for p in detailed_problems if p["severidade"] == "MÉDIA"]),
                    "baixos": len([p for p in detailed_problems if p["severidade"] == "BAIXA"])
                }
            }
        }
        
    except Exception as e:
        return {
            "erro": f"Erro ao criar resumo objetivo: {str(e)}",
            "resumo_executivo": {
                "endereco": address,
                "classificacao_final": "ERRO",
                "esta_na_blocklist": is_blocked
            }
        }

def analyze_blocklist_communications(transactions: List[Dict], target_address: str) -> Dict[str, Any]:
    """
    Analisa comunicações entre o endereço alvo e endereços da blocklist.
    Retorna análise probabilística dos relacionamentos.
    """
    try:
        # Obter todos os endereços da blocklist
        blocklist_entries = BlocklistService.get_all_addresses()
        blocked_addresses = set(entry['address'].lower() if isinstance(entry, dict) else entry.lower() 
                              for entry in blocklist_entries)
        target_lower = target_address.lower()
        
        # Analisar transações
        communications = []
        total_value_in = 0.0
        total_value_out = 0.0
        total_transactions = len(transactions)
        blocklist_transactions = 0
        
        for tx in transactions:
            tx_from = tx.get('from', '').lower()
            tx_to = tx.get('to', '').lower()
            
            # Converter valor de Wei para ETH (1 ETH = 10^18 Wei)
            tx_value_wei = int(tx.get('value', 0)) if tx.get('value') else 0
            tx_value_eth = tx_value_wei / (10 ** 18) if tx_value_wei > 0 else 0.0
            
            tx_hash = tx.get('hash', '')
            timestamp = tx.get('timeStamp', '')
            
            # Verificar se há comunicação com blocklist
            blocklist_address = None
            blocklist_address_original = None  # Manter endereço original (com maiúsculas)
            direction = None
            
            if tx_from == target_lower and tx_to in blocked_addresses:
                # Enviando para blocklist
                blocklist_address = tx_to
                blocklist_description = None
                # Encontrar o endereço original da blocklist e sua descrição
                for entry in blocklist_entries:
                    addr = entry['address'] if isinstance(entry, dict) else entry
                    if addr.lower() == tx_to:
                        blocklist_address_original = addr
                        if isinstance(entry, dict):
                            blocklist_description = entry.get('description', '')
                        break
                direction = 'outgoing'
                total_value_out += tx_value_eth
                blocklist_transactions += 1
            elif tx_to == target_lower and tx_from in blocked_addresses:
                # Recebendo de blocklist
                blocklist_address = tx_from
                blocklist_description = None
                # Encontrar o endereço original da blocklist e sua descrição
                for entry in blocklist_entries:
                    addr = entry['address'] if isinstance(entry, dict) else entry
                    if addr.lower() == tx_from:
                        blocklist_address_original = addr
                        if isinstance(entry, dict):
                            blocklist_description = entry.get('description', '')
                        break
                direction = 'incoming'
                total_value_in += tx_value_eth
                blocklist_transactions += 1
            
            if blocklist_address:
                communications.append({
                    'blocklist_address': blocklist_address_original or blocklist_address,  # Usar endereço original se disponível
                    'blocklist_address_lower': blocklist_address,  # Manter versão lowercase para comparações
                    'blocklist_description': blocklist_description or 'Sem descrição',  # Descrição do endereço da blocklist
                    'direction': direction,
                    'direction_text': 'Enviado para' if direction == 'outgoing' else 'Recebido de',
                    'value_wei': tx_value_wei,
                    'value_eth': tx_value_eth,
                    'hash': tx_hash,
                    'hash_full': tx_hash,  # Hash completo
                    'timestamp': timestamp,
                    'from_address': tx.get('from', ''),  # Endereço de origem completo
                    'to_address': tx.get('to', ''),      # Endereço de destino completo
                    'gas_used': tx.get('gasUsed', 0),
                    'gas_price': tx.get('gasPrice', 0),
                    'block_number': tx.get('blockNumber', ''),
                    'transaction_index': tx.get('transactionIndex', ''),
                    'is_high_value': tx_value_eth > 1.0  # Marcar transações de alto valor
                })
        
        # Calcular probabilidades e métricas
        if total_transactions > 0:
            blocklist_ratio = blocklist_transactions / total_transactions
            # Probabilidade baseada na frequência de comunicações
            frequency_probability = min(blocklist_ratio * 100, 95)  # Max 95%
        else:
            blocklist_ratio = 0
            frequency_probability = 0
        
        # Análise de valor
        total_blocklist_value = total_value_in + total_value_out
        value_risk_score = 0
        if total_blocklist_value > 0:
            # Maior valor = maior risco
            if total_blocklist_value > 10:  # > 10 ETH
                value_risk_score = 85
            elif total_blocklist_value > 1:  # > 1 ETH
                value_risk_score = 65
            elif total_blocklist_value > 0.1:  # > 0.1 ETH
                value_risk_score = 45
            else:
                value_risk_score = 25
        
        # Probabilidade combinada (nunca 100%)
        combined_probability = min(
            (frequency_probability * 0.6 + value_risk_score * 0.4),
            92  # Máximo 92% de certeza
        )
        
        # Agrupar por endereço da blocklist
        address_summary = {}
        for comm in communications:
            addr = comm['blocklist_address']  # Usar endereço original (com maiúsculas)
            addr_key = comm['blocklist_address_lower']  # Usar lowercase como chave
            
            if addr_key not in address_summary:
                address_summary[addr_key] = {
                    'address': addr,  # Endereço original completo
                    'address_lowercase': addr_key,  # Versão lowercase
                    'description': comm.get('blocklist_description', 'Sem descrição'),  # Descrição do endereço
                    'transaction_count': 0,
                    'total_value_in_eth': 0.0,
                    'total_value_out_eth': 0.0,
                    'total_value_in_wei': 0,
                    'total_value_out_wei': 0,
                    'first_interaction': None,
                    'last_interaction': None,
                    'recent_transactions': []  # Últimas transações com este endereço
                }
            
            summary = address_summary[addr_key]
            summary['transaction_count'] += 1
            
            if comm['direction'] == 'incoming':
                summary['total_value_in_eth'] += comm['value_eth']
                summary['total_value_in_wei'] += comm['value_wei']
            else:
                summary['total_value_out_eth'] += comm['value_eth']
                summary['total_value_out_wei'] += comm['value_wei']
            
            # Atualizar timestamps
            if summary['first_interaction'] is None or comm['timestamp'] < summary['first_interaction']:
                summary['first_interaction'] = comm['timestamp']
            if summary['last_interaction'] is None or comm['timestamp'] > summary['last_interaction']:
                summary['last_interaction'] = comm['timestamp']
            
            # Adicionar às transações recentes (máximo 5 por endereço)
            summary['recent_transactions'].append({
                'hash': comm['hash_full'],
                'direction': comm['direction'],
                'value_eth': comm['value_eth'],
                'timestamp': comm['timestamp']
            })
            # Manter apenas as 5 mais recentes
            summary['recent_transactions'] = sorted(
                summary['recent_transactions'], 
                key=lambda x: x['timestamp'], 
                reverse=True
            )[:5]
        
        # Criar resumo dos endereços específicos da blocklist
        blocklist_summary = []
        for summary in address_summary.values():
            blocklist_summary.append({
                'address': summary['address'],
                'description': summary['description'],
                'total_interactions': summary['transaction_count'],
                'value_received_eth': round(summary['total_value_in_eth'], 8),
                'value_sent_eth': round(summary['total_value_out_eth'], 8),
                'net_flow_eth': round(summary['total_value_in_eth'] - summary['total_value_out_eth'], 8),
                'first_interaction': summary['first_interaction'],
                'last_interaction': summary['last_interaction'],
                'risk_level': 'high' if summary['transaction_count'] > 5 or (summary['total_value_in_eth'] + summary['total_value_out_eth']) > 1 else 'medium'
            })
        
        return {
            'has_blocklist_communications': len(communications) > 0,
            'total_transactions': total_transactions,
            'blocklist_transactions': blocklist_transactions,
            'blocklist_ratio': round(blocklist_ratio, 4),
            'probability_analysis': {
                'frequency_based': round(frequency_probability, 1),
                'value_based': round(value_risk_score, 1),
                'combined_probability': round(combined_probability, 1),
                'confidence_level': 'moderate' if combined_probability < 70 else 'high'
            },
            'financial_summary': {
                'total_value_received_from_blocklist_eth': round(total_value_in, 8),
                'total_value_sent_to_blocklist_eth': round(total_value_out, 8),
                'net_flow_eth': round(total_value_in - total_value_out, 8),
                'total_volume_eth': round(total_value_in + total_value_out, 8)
            },
            'blocklist_addresses_involved': list(address_summary.values()),
            'blocklist_addresses_summary': blocklist_summary,  # Resumo mais limpo
            'detailed_transactions': communications,  # Todas as transações com informações completas
            'risk_assessment': {
                'level': 'high' if combined_probability > 70 else 'medium' if combined_probability > 30 else 'low',
                'reasoning': f"Based on {blocklist_transactions} transactions with blocklist addresses out of {total_transactions} total transactions",
                'specific_addresses': [summary['address'] for summary in address_summary.values()],
                'primary_risk_address': blocklist_summary[0]['address'] if blocklist_summary else None
            },
            'summary_message': f"🚨 Encontradas {blocklist_transactions} transações com {len(address_summary)} endereços da blocklist. Endereços envolvidos: {', '.join([f'{s['address']} ({s['description']})' for s in blocklist_summary])}" if blocklist_summary else "✅ Nenhuma comunicação com endereços da blocklist detectada",
            'detailed_summary': {
                'addresses_details': [
                    {
                        'address': s['address'],
                        'description': s['description'],
                        'interaction_summary': f"{s['total_interactions']} transações, {s['value_received_eth']:.6f} ETH recebidos, {s['value_sent_eth']:.6f} ETH enviados"
                    } for s in blocklist_summary
                ] if blocklist_summary else []
            }
        }
        
    except Exception as e:
        return {
            'error': f"Error analyzing blocklist communications: {str(e)}",
            'has_blocklist_communications': False,
            'probability_analysis': {'combined_probability': 0}
        }


@app.get("/")
def index():
    """Redirect to blocklist interface"""
    return render_template("blocklist.html")

@app.get("/blocklist")
def blocklist_interface():
    """Blocklist management interface"""
    return render_template("blocklist.html")

@app.get("/old-dashboard")
def old_index():
    return render_template(
        "index.html",
        address="",
        error=None,
        movimentation=None,
        temporal=None,
        address_analysis=None,
        final_analysis=None,
        tx_summary={},
        chart_top_labels=[],
        chart_top_values=[],
        chart_time_labels=[],
        chart_time_values=[],
        verdict=None,
        verdict_label=None,
        verdict_score=None,
        suspected_transactions=[],
        tokens_analysis=None,
    )


@app.get("/dashboard")

def dashboard():
    address = request.args.get("address", "0x4e83362442b8d1bec281594cea3050c8eb01311c")
    error = None
    result: Dict[str, Any] = {}
    tx_summary: Dict[str, Any] = {}
    chart_top_labels = []
    chart_top_values = []
    chart_time_labels = []
    chart_time_values = []
    try:
        mov, temp, addr, toks = fetch_data_as_json(address)
        ctx = {
            "movimentacao": mov,
            "temporal": temp,
            "address": addr,
            "tokens": toks,
        }
        chain = build_chain()
        result = chain.invoke(ctx)

        # Build lightweight metrics for charts without LLM (strictly last 90 days)
        import datetime as _dt
        from collections import Counter
        txs = (mov or {}).get("transactions", [])

        def _ts_secs(val):
            try:
                ti = int(val)
                if ti > 1_000_000_000_000:
                    ti = ti // 1000
                return ti
            except Exception:
                return None

        cutoff_ts = int((_dt.datetime.now(_dt.timezone.utc) - _dt.timedelta(days=90)).timestamp())
        txs_90d = []
        for t in txs:
            ts_int = _ts_secs(t.get("timeStamp")) if t.get("timeStamp") is not None else None
            if ts_int is not None and ts_int >= cutoff_ts:
                txs_90d.append(t)

        if not txs_90d and txs:
            norm = [_ts_secs(t.get("timeStamp")) for t in txs if t.get("timeStamp") is not None]
            norm = [n for n in norm if n is not None]
            max_ts = max(norm) if norm else None
            if max_ts:
                cutoff_ts = max_ts - int(_dt.timedelta(days=90).total_seconds())
                txs_90d = [t for t in txs if (lambda s=_ts_secs(t.get("timeStamp")): (s is not None and cutoff_ts <= s <= max_ts))()]

        c = Counter()
        by_day: Dict[str, int] = {}
        for t in txs_90d[:2000]:
            to = t.get("to") or "desconhecido"
            c.update([to])
            ts_day = _ts_secs(t.get("timeStamp"))
            if ts_day is not None:
                try:
                    day = _dt.datetime.fromtimestamp(ts_day, _dt.timezone.utc).strftime("%Y-%m-%d")
                except Exception:
                    day = "desconhecido"
            else:
                day = "desconhecido"
            by_day[day] = by_day.get(day, 0) + 1

        top = c.most_common(10)
        chart_top_labels = [k for k, _ in top]
        chart_top_values = [v for _, v in top]
        chart_time_labels = sorted([d for d in by_day.keys() if d != "desconhecido"])[:90]
        chart_time_values = [by_day[d] for d in chart_time_labels]

        tx_summary = {
            "total": len(txs_90d),
            "unique_recipients": len(c.keys()),
        }
    except Exception as e:
        error = str(e)

    # Parse nested JSON strings (LLM outputs) if possible
    mov = try_parse_json(result.get("movimentation_analysis"))
    tmp = try_parse_json(result.get("temporal_analysis"))
    addr = try_parse_json(result.get("address_analysis"))
    toks = try_parse_json(result.get("tokens_analysis"))
    final = try_parse_json(result.get("final_analysis"))


    scores = [extract_score(x) for x in (mov, tmp, addr, toks) if extract_score(x) is not None]
    score_risco_analises = round(sum(scores) / len(scores), 1) if scores else None

    # Derive final verdict
    final_class = None
    final_score = None
    if isinstance(final, dict):
        final_class = final.get("classificacao")
        final_score = final.get("score_risco")
    if not final_class:
        # fallback: combine movement + temporal basic labels
        labels = []
        for part in (mov, tmp, addr):
            if isinstance(part, dict) and isinstance(part.get("classificacao"), str):
                labels.append(part["classificacao"])
        if labels:
            # simple priority
            for cand in ("FRAUDE_CONFIRMADA", "ALTO", "ALTA", "SUSPEITA_ALTA", "MEDIO", "MEDIA", "BAIXA", "SEM_INDICIOS"):
                if cand in labels:
                    final_class = cand
                    break

    verdict = None
    if isinstance(final_class, str):
        # Map to a simple verdict text
        fraud_labels = {"FRAUDE_CONFIRMADA", "SUSPEITA_ALTA", "ALTA"}
        no_fraud = {"SEM_INDICIOS", "BAIXA", "BAIXISSIMA"}
        if final_class in fraud_labels:
            verdict = "Fraude detectada ou suspeita alta"
        elif final_class in no_fraud:
            verdict = "Sem indícios relevantes"
        else:
            verdict = "Inconclusivo"

    # Suspected transactions: prefer final output; fallback to movimentation evidences
    suspected_transactions = []
    try:
        if isinstance(final, dict):
            txs = final.get("transacoes_suspeitas")
            if isinstance(txs, list):
                suspected_transactions = [t for t in txs if isinstance(t, str)]
        if not suspected_transactions:
            # fallback from movimentation if label indicates high
            mov_label = None
            if isinstance(mov, dict):
                mov_label = mov.get("classificacao")
                evid = mov.get("evidencias") or {}
                cand = evid.get("hashes_suspeitas_hoje") or []
                if isinstance(cand, list) and mov_label in ("ALTA", "FRAUDE_CONFIRMADA"):
                    suspected_transactions = [t for t in cand if isinstance(t, str)]
    except Exception:
        suspected_transactions = []

    return render_template(
        "index.html",
        address=address,
        error=error,
        movimentation=mov,
        temporal=tmp,
        address_analysis=addr,
        final_analysis=final,
        tx_summary=tx_summary,
        chart_top_labels=chart_top_labels,
        chart_top_values=chart_top_values,
        chart_time_labels=chart_time_labels,
        chart_time_values=chart_time_values,
        verdict=verdict,
        verdict_label=final_class,
        verdict_score=final_score,
        score_risco_analises=score_risco_analises,
        suspected_transactions=suspected_transactions,
        tokens_analysis=toks,
    )


# ===== API ENDPOINTS FOR FRONTEND INTEGRATION =====

@app.route("/api/blocklist", methods=["GET"])
def api_get_blocklist():
    """Get all addresses in the blocklist"""
    try:
        addresses = BlocklistService.get_all_addresses()
        return jsonify({
            "success": True,
            "data": addresses,
            "count": len(addresses)
        })
    except Exception as e:
        return jsonify({
            "success": False,
            "message": f"Error fetching blocklist: {str(e)}"
        }), 500

@app.route("/api/analyze", methods=["POST"])
def api_analyze_wallet():
    """
    Analyze a wallet address using AI agents
    
    Request body:
    {
        "address": "0x...",
        "include_detailed": false  // opcional - se true, inclui análise detalhada
    }
    
    Response (simplified by default):
    {
        "success": true,
        "address": "0x...",
        "resumo": {
            "resultado": "FRAUDE_CONFIRMADA",
            "score": 85,
            "risco": "CRÍTICO", 
            "acao_recomendada": "BLOQUEAR",
            "problemas": ["🚨 Comunicação com blocklist", "⚡ Rajada de transações"]
        }
    }
    """
    import time
    import logging
    
    # Configure logging for debugging
    logging.basicConfig(level=logging.INFO)
    logger = logging.getLogger(__name__)
    
    start_time = time.time()
    
    try:
        data = request.get_json()
        if not data or 'address' not in data:
            return jsonify({
                "success": False,
                "message": "Address is required"
            }), 400
        
        address = data['address'].strip()
        if not address:
            return jsonify({
                "success": False,
                "message": "Address cannot be empty"
            }), 400
        
        # Basic Ethereum address validation
        if not address.startswith('0x') or len(address) != 42:
            return jsonify({
                "success": False,
                "message": "Invalid Ethereum address format"
            }), 400
        
        logger.info(f"🔍 Starting analysis for address: {address}")
        
        # Check if address is in blocklist
        logger.info("📋 Checking blocklist...")
        blocklist_start = time.time()
        is_blocked = BlocklistService.is_address_blocked(address)
        logger.info(f"✅ Blocklist check completed in {time.time() - blocklist_start:.2f}s")
        
        # Fetch blockchain data with timeout handling
        logger.info("🌐 Fetching blockchain data from Etherscan...")
        fetch_start = time.time()
        try:
            mov, temp, addr_data, toks = fetch_data_as_json(address)
            fetch_time = time.time() - fetch_start
            logger.info(f"✅ Blockchain data fetched in {fetch_time:.2f}s")
            
            # Log data sizes for monitoring
            mov_txs = len(mov.get("transactions", [])) if isinstance(mov, dict) else 0
            temp_txs = len(temp.get("transactions", [])) if isinstance(temp, dict) else 0
            addr_txs = len(addr_data.get("transactions", [])) if isinstance(addr_data, dict) else 0
            toks_txs = len(toks.get("transactions", [])) if isinstance(toks, dict) else 0
            logger.info(f"📊 Data sizes - Mov:{mov_txs}, Temp:{temp_txs}, Addr:{addr_txs}, Tokens:{toks_txs}")
            
        except Exception as e:
            logger.error(f"❌ Error fetching blockchain data: {str(e)}")
            return jsonify({
                "success": False,
                "message": f"Error fetching blockchain data: {str(e)}"
            }), 500
        
        # Compact data early for faster processing
        logger.info("🗜️  Compacting transaction data...")
        compact_start = time.time()
        
        mov_compact = adaptive_compact_transactions(mov, "mov")
        temp_compact = adaptive_compact_transactions(temp, "temp") 
        addr_compact = adaptive_compact_transactions(addr_data, "addr")
        toks_compact = adaptive_compact_transactions(toks, "toks")
        
        compact_time = time.time() - compact_start
        logger.info(f"✅ Data compaction completed in {compact_time:.2f}s")
        
        ctx = {
            "movimentacao": mov_compact,
            "temporal": temp_compact,
            "address": addr_compact,
            "tokens": toks_compact,
        }
        
        # Log compacted sizes
        mov_size = len(json.dumps(mov_compact, separators=(',', ':')))
        temp_size = len(json.dumps(temp_compact, separators=(',', ':')))
        addr_size = len(json.dumps(addr_compact, separators=(',', ':')))
        toks_size = len(json.dumps(toks_compact, separators=(',', ':')))
        total_chars = mov_size + temp_size + addr_size + toks_size
        
        logger.info(f"📏 Compacted sizes - Mov:{mov_size}c, Temp:{temp_size}c, Addr:{addr_size}c, Tokens:{toks_size}c")
        logger.info(f"📊 Total input: {total_chars} chars (~{total_chars//4} tokens)")
        
        # Run AI analysis with progress logging
        logger.info("🤖 Starting AI agents analysis...")
        analysis_start = time.time()
        try:
            chain = build_chain()
            result = chain.invoke(ctx)
            analysis_time = time.time() - analysis_start
            logger.info(f"✅ AI analysis completed in {analysis_time:.2f}s")
        except Exception as e:
            error_msg = str(e)
            logger.error(f"❌ Error during AI analysis: {error_msg}")
            
            # Check for specific error types
            if "context_length_exceeded" in error_msg or "maximum context length" in error_msg:
                return jsonify({
                    "success": False,
                    "message": f"Analysis failed due to data size. Total chars: {total_chars}. Try analyzing a wallet with fewer transactions.",
                    "error_type": "token_limit_exceeded"
                }), 400
            elif "timeout" in error_msg.lower() or "timed out" in error_msg.lower():
                return jsonify({
                    "success": False,
                    "message": "Analysis timed out. This wallet may have too much activity to analyze quickly.",
                    "error_type": "timeout"
                }), 408
            else:
                return jsonify({
                    "success": False,
                    "message": f"Error during AI analysis: {error_msg}. This may be due to timeout or API limits."
                }), 500
        
        # Parse nested JSON strings (LLM outputs) if possible
        mov_analysis = try_parse_json(result.get("movimentation_analysis"))
        temporal_analysis = try_parse_json(result.get("temporal_analysis"))
        address_analysis = try_parse_json(result.get("address_analysis"))
        tokens_analysis = try_parse_json(result.get("tokens_analysis"))
        final_analysis = try_parse_json(result.get("final_analysis"))
        
        # Calculate aggregated risk score
        scores = [extract_score(x) for x in (mov_analysis, temporal_analysis, address_analysis, tokens_analysis) if extract_score(x) is not None]
        score_risco_analises = round(sum(scores) / len(scores), 1) if scores else None
        
        # Extract final verdict
        final_class = None
        final_score = None
        if isinstance(final_analysis, dict):
            final_class = final_analysis.get("classificacao")
            final_score = final_analysis.get("score_risco")
        
        # Map classification to verdict
        verdict = None
        if isinstance(final_class, str):
            fraud_labels = {"FRAUDE_CONFIRMADA", "SUSPEITA_ALTA", "ALTA"}
            no_fraud = {"SEM_INDICIOS", "BAIXA", "BAIXISSIMA"}
            if final_class in fraud_labels:
                verdict = "Fraude detectada ou suspeita alta"
            elif final_class in no_fraud:
                verdict = "Sem indícios relevantes"
            else:
                verdict = "Inconclusivo"
        
        # Extract suspected transactions
        suspected_transactions = []
        if isinstance(final_analysis, dict):
            txs = final_analysis.get("transacoes_suspeitas")
            if isinstance(txs, list):
                suspected_transactions = [t for t in txs if isinstance(t, str)]
        
        # Criar resumo objetivo
        logger.info("📋 Creating objective summary...")
        summary_start = time.time()
        objective_summary = create_objective_summary(result, address, is_blocked)
        summary_time = time.time() - summary_start
        logger.info(f"✅ Summary created in {summary_time:.2f}s")
        
        total_time = time.time() - start_time
        logger.info(f"🎉 Total analysis completed in {total_time:.2f}s")
        
        # Verificar se deve incluir análise detalhada (parâmetro opcional)
        include_detailed = data.get('include_detailed', False)
        
        response = {
            "success": True,
            "address": address,
            "resumo": objective_summary,  # RESUMO PRINCIPAL - PRIMEIRO
            "timestamp": time.time()
        }
        
        # Incluir análise detalhada apenas se solicitado
        if include_detailed:
            response["analise_detalhada"] = {
                "movimentation": mov_analysis,
                "temporal": temporal_analysis,
                "address": address_analysis,
                "tokens": tokens_analysis,
                "final": final_analysis
            }
            response["summary_tradicional"] = {
                "verdict": verdict,
                "classification": final_class,
                "final_score": final_score,
                "aggregated_score": score_risco_analises,
                "suspected_transactions": suspected_transactions
            }
        
        return jsonify(response)
        
    except Exception as e:
        return jsonify({
            "success": False,
            "message": f"Error analyzing wallet: {str(e)}"
        }), 500


@app.route("/api/blocklist", methods=["POST"])
def api_add_to_blocklist():
    """Add an address to the blocklist"""
    try:
        data = request.get_json()
        if not data or 'address' not in data:
            return jsonify({
                "success": False,
                "message": "Address is required"
            }), 400
        
        address = data['address'].strip()
        description = data.get('description', '').strip()
        
        if not address:
            return jsonify({
                "success": False,
                "message": "Address cannot be empty"
            }), 400
        
        # Basic validation
        if not address.startswith('0x') or len(address) != 42:
            return jsonify({
                "success": False,
                "message": "Invalid Ethereum address format"
            }), 400
        
        # Add to blocklist
        BlocklistService.add_address(address, description)
        
        return jsonify({
            "success": True,
            "message": "Address added to blocklist successfully",
            "address": address
        })
        
    except Exception as e:
        return jsonify({
            "success": False,
            "message": f"Error adding address to blocklist: {str(e)}"
        }), 500

@app.route("/api/analyze-blocklist-communications", methods=["POST"])
def api_analyze_blocklist_communications():
    """Analyze communications between an address and blocklist addresses with probability analysis"""
    try:
        data = request.get_json()
        if not data or 'address' not in data:
            return jsonify({
                "success": False,
                "message": "Address is required"
            }), 400
        
        address = data['address'].strip()
        if not address:
            return jsonify({
                "success": False,
                "message": "Address cannot be empty"
            }), 400
        
        # Basic Ethereum address validation
        if not address.startswith('0x') or len(address) != 42:
            return jsonify({
                "success": False,
                "message": "Invalid Ethereum address format"
            }), 400
        
        # Fetch blockchain data
        try:
            mov, temp, addr_data, toks = fetch_data_as_json(address)
        except Exception as e:
            return jsonify({
                "success": False,
                "message": f"Error fetching blockchain data: {str(e)}"
            }), 500
        
        # Combine all transactions from different data sources
        all_transactions = []
        
        # Add transactions from movement data
        if isinstance(mov, dict) and 'transactions' in mov:
            all_transactions.extend(mov['transactions'])
        
        # Add transactions from temporal data (avoid duplicates)
        if isinstance(temp, dict) and 'transactions' in temp:
            existing_hashes = {tx.get('hash') for tx in all_transactions if tx.get('hash')}
            for tx in temp['transactions']:
                if tx.get('hash') not in existing_hashes:
                    all_transactions.append(tx)
        
        # Add transactions from address data (avoid duplicates)
        if isinstance(addr_data, dict) and 'transactions' in addr_data:
            existing_hashes = {tx.get('hash') for tx in all_transactions if tx.get('hash')}
            for tx in addr_data['transactions']:
                if tx.get('hash') not in existing_hashes:
                    all_transactions.append(tx)
        
        # Analyze blocklist communications
        analysis = analyze_blocklist_communications(all_transactions, address)
        
        return jsonify({
            "success": True,
            "address": address,
            "analysis": analysis,
            "timestamp": time.time()
        })
        
    except Exception as e:
        return jsonify({
            "success": False,
            "message": f"Error analyzing blocklist communications: {str(e)}"
        }), 500


@app.route("/api/analyze-simple", methods=["POST"])
def api_analyze_wallet_simple():
    """
    Versão simplificada da análise - retorna apenas o resumo objetivo.
    Ideal para integrações que precisam de resposta rápida e direta.
    """
    try:
        data = request.get_json()
        if not data or 'address' not in data:
            return jsonify({
                "success": False,
                "message": "Address is required"
            }), 400
        
        address = data['address'].strip()
        if not address:
            return jsonify({
                "success": False,
                "message": "Address cannot be empty"
            }), 400
        
        # Basic Ethereum address validation
        if not address.startswith('0x') or len(address) != 42:
            return jsonify({
                "success": False,
                "message": "Invalid Ethereum address format"
            }), 400
        
        logger.info(f"Starting simple analysis for address: {address}")
        
        # Check if address is in blocklist
        is_blocked = BlocklistService.is_address_blocked(address)
        
        # Fetch and analyze data (same as full analysis)  
        try:
            mov, temp, addr_data, toks = fetch_data_as_json(address)
        except Exception as e:
            logger.error(f"Error fetching blockchain data: {str(e)}")
            return jsonify({
                "success": False,
                "message": f"Error fetching blockchain data: {str(e)}"
            }), 500
        
        # Analyze blocklist communications first
        logger.info("Checking for blocklist communications...")
        
        # Combine all transactions from different data sources
        all_transactions = []
        
        # Add transactions from movement data
        if isinstance(mov, dict) and 'transactions' in mov:
            all_transactions.extend(mov['transactions'])
        
        # Add transactions from temporal data (avoid duplicates)
        if isinstance(temp, dict) and 'transactions' in temp:
            existing_hashes = {tx.get('hash') for tx in all_transactions if tx.get('hash')}
            for tx in temp['transactions']:
                if tx.get('hash') not in existing_hashes:
                    all_transactions.append(tx)
        
        # Add transactions from address data (avoid duplicates) 
        if isinstance(addr_data, dict) and 'transactions' in addr_data:
            existing_hashes = {tx.get('hash') for tx in all_transactions if tx.get('hash')}
            for tx in addr_data['transactions']:
                if tx.get('hash') not in existing_hashes:
                    all_transactions.append(tx)
        
        # Analyze blocklist communications
        blocklist_analysis = analyze_blocklist_communications(all_transactions, address)
        
        # Run AI analysis
        ctx = {
            "movimentacao": adaptive_compact_transactions(mov, "mov"),
            "temporal": adaptive_compact_transactions(temp, "temp"),
            "address": adaptive_compact_transactions(addr_data, "addr"),
            "tokens": adaptive_compact_transactions(toks, "toks"),
        }
        
        try:
            chain = build_chain()
            result = chain.invoke(ctx)
        except Exception as e:
            logger.error(f"Error during AI analysis: {str(e)}")
            return jsonify({
                "success": False,
                "message": f"Analysis failed: {str(e)}"
            }), 500
        
        # Create objective summary with blocklist info
        objective_summary = create_objective_summary(result, address, is_blocked)
        
        # Add blocklist detection results
        if blocklist_analysis.get('has_blocklist_communications'):
            objective_summary['blocklist_detectada'] = {
                'encontrada': True,
                'enderecos_detectados': [addr['address'] for addr in blocklist_analysis.get('blocklist_addresses_involved', [])],
                'total_transacoes_blocklist': blocklist_analysis.get('blocklist_transactions', 0),
                'detalhes': blocklist_analysis.get('summary_message', ''),
                'probabilidade': blocklist_analysis.get('probability_analysis', {}).get('combined_probability', 0)
            }
        else:
            objective_summary['blocklist_detectada'] = {
                'encontrada': False,
                'mensagem': 'Não foi identificada nenhuma comunicação com endereços da blocklist'
            }
        
        return jsonify({
            "success": True,
            "address": address,
            "resumo": objective_summary,
            "timestamp": time.time()
        })
        
    except Exception as e:
        return jsonify({
            "success": False,
            "message": f"Error in simple analysis: {str(e)}"
        }), 500


@app.get("/health")
def health():
    return {
        "status": "ok",
        "config": {
            "flask_timeout": FLASK_REQUEST_TIMEOUT,
            "openai_timeout": OPENAI_API_TIMEOUT,
            "etherscan_timeout": ETHERSCAN_API_TIMEOUT,
            "llm_model": LLM_MODEL,
            "max_tokens": LLM_MAX_TOKENS
        },
        "message": "Blockchain Fraud Detection API is running with optimized timeout settings"
    }

@app.get("/api/status")
def api_status():
    """Quick status check for API responsiveness"""
    return jsonify({
        "success": True,
        "status": "online",
        "timestamp": time.time(),
        "message": "API is responsive and ready for analysis"
    })


if __name__ == "__main__":
    # Run for local dev: python src/app.py
    # Configure server with extended timeout
    from werkzeug.serving import WSGIRequestHandler
    WSGIRequestHandler.timeout = FLASK_REQUEST_TIMEOUT
    
    print(f"🚀 Starting Blockchain Fraud Detection API...")
    print(f"⏱️  Configured timeouts:")
    print(f"   - Flask Request: {FLASK_REQUEST_TIMEOUT}s")
    print(f"   - OpenAI API: {OPENAI_API_TIMEOUT}s") 
    print(f"   - Etherscan API: {ETHERSCAN_API_TIMEOUT}s")
    print(f"🤖 LLM Model: {LLM_MODEL} (max_tokens: {LLM_MAX_TOKENS})")
    
    app.run(
        host="127.0.0.1", 
        port=5000, 
        debug=FLASK_DEBUG,
        threaded=FLASK_THREADED,
        request_handler=WSGIRequestHandler
    )
