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

def collect_transactions(urls):
        txs = []
        for url in urls:
            response = requests.get(url)
            if response.status_code == 200:
                data = response.json()
                txs.extend(data.get("result", []))
            else:
                print(f"Erro na requisição: {url}")
        return {"transactions": txs}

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