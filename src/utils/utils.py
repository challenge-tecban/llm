import os
import yaml
import requests
import datetime as dt
import re
import json
from pathlib import Path
from langchain.prompts import ChatPromptTemplate
from typing import Any, Dict, List
from collections import Counter

def load_chat_prompt_from_yaml(file_path: str) -> ChatPromptTemplate:
    """
    Loads a ChatPromptTemplate from a YAML file.
    The file should contain a list of messages with 'role' and 'content'.
    """
    # Resolve path robustly: try as-is (CWD), then relative to the src directory
    attempted = []
    resolved: Path
    p = Path(file_path)
    if p.is_file():
        resolved = p
    else:
        attempted.append(str(p.resolve()))
        src_dir = Path(__file__).resolve().parent.parent  # .../src
        candidate = src_dir / file_path
        if candidate.is_file():
            resolved = candidate
        else:
            attempted.append(str(candidate))
            # Also try CWD/src/<file_path>
            candidate2 = Path.cwd() / "src" / file_path
            if candidate2.is_file():
                resolved = candidate2
            else:
                attempted.append(str(candidate2))
                raise FileNotFoundError(f"Could not find YAML file '{file_path}'. Tried: {attempted}")

    with open(resolved, 'r', encoding='utf-8') as f:
        cfg = yaml.safe_load(f)
    
    def escape_literal_braces(text: str) -> str:
        """Escape all literal braces except LangChain variables like {var}.
        We temporarily replace {identifier} with sentinels, escape the rest, then restore.
        """
        # Find placeholders {identifier}
        pattern = re.compile(r"\{[a-zA-Z_][a-zA-Z0-9_]*\}")
        placeholders = pattern.findall(text)
        sentinel_map = {}
        protected = text
        for i, ph in enumerate(placeholders):
            key = f"<<VAR_{i}>>"
            sentinel_map[key] = ph
            protected = protected.replace(ph, key)
        # Escape remaining braces
        protected = protected.replace("{", "{{").replace("}", "}}")
        # Restore placeholders
        for key, ph in sentinel_map.items():
            protected = protected.replace(key, ph)
        return protected

    messages = []
    for m in cfg["config"]:
        role = m["role"]
        content = m["content"]
        # Ensure all non-variable braces are escaped
        content = escape_literal_braces(content)
        messages.append((role, content))

    return ChatPromptTemplate.from_messages(messages)

def collect_transactions(urls, timeout=60):
    """
    Collect transactions from multiple URLs with timeout handling
    """
    txs = []
    for url in urls:
        try:
            response = requests.get(url, timeout=timeout)
            if response.status_code == 200:
                data = response.json()
                result = data.get("result", [])
                if isinstance(result, list):
                    txs.extend(result)
                else:
                    print(f"Unexpected result format from: {url}")
            else:
                print(f"HTTP {response.status_code} error for: {url}")
        except requests.exceptions.Timeout:
            print(f"Timeout ({timeout}s) reached for: {url}")
        except requests.exceptions.RequestException as e:
            print(f"Request error for {url}: {str(e)}")
        except Exception as e:
            print(f"Unexpected error for {url}: {str(e)}")
    
    return {"transactions": txs}

def ultra_compact_transactions(data: Dict[str, Any], limit: int = 15) -> Dict[str, Any]:
    """
    Ultra-compact transaction data that preserves essential analysis fields.
    Returns structured data that agents can analyze while minimizing token usage.
    """
    try:
        txs = []
        if isinstance(data, dict):
            txs = data.get("transactions", []) or []
        
        if not txs:
            return {
                "transactions": [],
                "summary": {"total": 0, "message": "No transaction data available"}
            }
        
        # Take only the most recent transactions but preserve essential fields
        recent_txs = txs[:limit]
        
        # Extract key data while preserving analysis capability
        compact_txs = []
        values = []
        recipients = set()
        timestamps = []
        errors = 0
        
        for tx in recent_txs:
            # Keep essential fields for analysis - NO TRUNCATION
            compact_tx = {
                "hash": tx.get("hash", ""),  # Hash completo
                "from": tx.get("from", ""),  # Endereço completo
                "to": tx.get("to", ""),      # Endereço completo
                "value": tx.get("value", "0"),
                "timeStamp": tx.get("timeStamp", ""),
                "isError": tx.get("isError", "0")
            }
            
            # Additional fields if available
            if tx.get("tokenSymbol"):
                compact_tx["tokenSymbol"] = tx.get("tokenSymbol")
            if tx.get("blockNumber"):
                compact_tx["blockNumber"] = tx.get("blockNumber")
            
            compact_txs.append(compact_tx)
            
            # Collect statistics
            if tx.get("value"):
                try:
                    val = int(tx["value"]) if tx["value"] else 0
                    values.append(val)
                except:
                    pass
            
            if tx.get("to"):
                recipients.add(tx["to"])
            
            if tx.get("timeStamp"):
                timestamps.append(tx["timeStamp"])
                
            if tx.get("isError") == "1":
                errors += 1
        
        # Create summary for additional context
        summary = {
            "total_available": len(txs),
            "analyzed_sample": len(recent_txs),
            "unique_recipients": len(recipients),
            "value_stats": {
                "max": max(values) if values else 0,
                "min": min(values) if values else 0,
                "avg": sum(values) // len(values) if values else 0
            },
            "error_count": errors,
            "time_range": {
                "latest": max(timestamps) if timestamps else "",
                "oldest": min(timestamps) if timestamps else ""
            }
        }
        
        return {
            "transactions": compact_txs,
            "summary": summary
        }
        
    except Exception as e:
        return {
            "transactions": [],
            "summary": {"total": 0, "error": f"Processing failed: {str(e)[:100]}"}
        }

def emergency_compact_transactions(data: Dict[str, Any], limit: int = 5) -> Dict[str, Any]:
    """
    Emergency compact transaction data that still provides analysis capability.
    Extreme token conservation while preserving minimal analysis data.
    """
    try:
        txs = []
        if isinstance(data, dict):
            txs = data.get("transactions", []) or []
        
        if not txs:
            return {
                "transactions": [],
                "summary": {"total": 0, "message": "No data for emergency analysis"}
            }
        
        # Only analyze first few transactions but keep essential structure
        sample = txs[:limit]
        
        # Keep minimal but analyzable transaction data
        minimal_txs = []
        recipients = set()
        values = []
        timestamps = []
        
        for tx in sample:
            minimal_tx = {
                "hash": tx.get("hash", ""),      # Hash completo
                "from": tx.get("from", ""),      # Endereço completo
                "to": tx.get("to", ""),          # Endereço completo
                "value": tx.get("value", "0"),
                "timeStamp": tx.get("timeStamp", "")
            }
            minimal_txs.append(minimal_tx)
            
            if tx.get("to"):
                recipients.add(tx["to"])
            if tx.get("value"):
                try:
                    values.append(int(tx["value"]))
                except:
                    pass
            if tx.get("timeStamp"):
                timestamps.append(tx["timeStamp"])
        
        # Pattern detection for analysis
        pattern = "normal"
        if len(txs) > 100:
            pattern = "high_volume"
        elif len(recipients) == 1:
            pattern = "single_recipient"
        elif len(recipients) > len(sample) * 0.8:
            pattern = "scattered"
        
        summary = {
            "total_available": len(txs),
            "emergency_sample": len(sample),
            "pattern": pattern,
            "unique_recipients": len(recipients),
            "max_value": max(values) if values else 0,
            "activity_detected": len(timestamps) > 0
        }
        
        return {
            "transactions": minimal_txs,
            "summary": summary
        }
        
    except Exception:
        return {
            "transactions": [],
            "summary": {"total": 0, "error": "emergency_processing_failed"}
        }

def shrink_movimentacao_for_prompt(data: Dict[str, Any], limit: int = 120) -> str:
    """Return a compact JSON string summarizing the movimentacao.
    - Keeps at most `limit` transactions
    - Preserves only a few keys per tx to keep token count low
    - Adds a small summary (counts and top recipients)
    """
    try:
        txs = []
        if isinstance(data, dict):
            txs = data.get("transactions", []) or []

        simple: List[Dict[str, Any]] = []
        to_counter: Counter[str] = Counter()
        for tx in txs[: max(0, int(limit))]:
            s = {
                "hash": tx.get("hash"),
                "from": tx.get("from"),
                "to": tx.get("to"),
                "value": tx.get("value"),
                "tokenSymbol": tx.get("tokenSymbol"),
                "tokenDecimal": tx.get("tokenDecimal"),
                "timeStamp": tx.get("timeStamp"),
            }
            if s.get("to"):
                to_counter.update([s["to"]])
            simple.append(s)

        summary = {
            "total_transactions": len(txs),
            "sampled_transactions": len(simple),
            "unique_recipients_in_sample": len([a for a in to_counter if a]),
            "top_recipients": [[addr, cnt] for addr, cnt in to_counter.most_common(10)],
        }

        compact = {"summary": summary, "transactions": simple}
        return json.dumps(compact, ensure_ascii=False, separators=(",", ":"))
    except Exception as e:
        # In case of unexpected shape, fall back to a tiny placeholder
        return json.dumps({"summary": {"error": str(e)}}, ensure_ascii=False)


def shrink_movimentacao_90d_today(data: Dict[str, Any], limit_today: int = 80, limit_history: int = 200) -> str:
    """Produce a compact JSON string with two sections: today and last 90 days history.
    Uses UTC date from timeStamp. Keeps small samples to control tokens.
    """
    try:
        txs = []
        if isinstance(data, dict):
            txs = data.get("transactions", []) or []

        # Determine 'today' UTC date
        today_date = dt.datetime.utcnow().date()
        cutoff = today_date - dt.timedelta(days=90)

        def to_date(ts):
            try:
                return dt.datetime.utcfromtimestamp(int(ts)).date()
            except Exception:
                return None

        # Separate
        txs_90d = [t for t in txs if (d := to_date(t.get("timeStamp"))) and d >= cutoff]
        txs_today = [t for t in txs_90d if to_date(t.get("timeStamp")) == today_date]

        # Helper to simplify txs
        def simplify(items, limit):
            simple = []
            for tx in items[: max(0, int(limit))]:
                simple.append({
                    "hash": tx.get("hash"),
                    "from": tx.get("from"),
                    "to": tx.get("to"),
                    "value": tx.get("value"),
                    "tokenSymbol": tx.get("tokenSymbol"),
                    "tokenDecimal": tx.get("tokenDecimal"),
                    "timeStamp": tx.get("timeStamp"),
                })
            return simple

        # Stats
        to_counter_today: Counter[str] = Counter([ (t.get("to") or "") for t in txs_today if t.get("to") ])
        to_counter_hist: Counter[str] = Counter([ (t.get("to") or "") for t in txs_90d if t.get("to") ])

        out = {
            "window_days": 90,
            "today": {
                "date": today_date.isoformat(),
                "count": len(txs_today),
                "unique_recipients": len(list(to_counter_today.keys())),
                "top_recipients": [[a, c] for a, c in to_counter_today.most_common(10)],
                "transactions": simplify(txs_today, limit_today),
            },
            "history_90d": {
                "count": len(txs_90d),
                "unique_recipients": len(list(to_counter_hist.keys())),
                "top_recipients": [[a, c] for a, c in to_counter_hist.most_common(10)],
                "sample_transactions": simplify(txs_90d, limit_history),
            },
        }
        return json.dumps(out, ensure_ascii=False, separators=(",", ":"))
    except Exception as e:
        return json.dumps({"summary": {"error": str(e)}}, ensure_ascii=False)
    
# Aggregate risk score from all analyses
def extract_score(obj):
    if isinstance(obj, dict):
        v = obj.get("score_risco")
        try:
            return float(v)
        except Exception:
            return None
    return None