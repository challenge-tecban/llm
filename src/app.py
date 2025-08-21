from flask import Flask, render_template, request
import json
from typing import Any, Dict

from lib.llm import LLM, ChainStep, SequentialChain
from utils.utils import load_chat_prompt_from_yaml, shrink_movimentacao_90d_today, extract_score
from utils.api import fetch_data_as_json


app = Flask(__name__)
@app.template_filter('json_pretty')
def json_pretty(value):
    import json
    return json.dumps(value, ensure_ascii=False, indent=2)

def build_chain() -> SequentialChain:
    llm = LLM(model_name="gpt-4o", temperature=0.2, max_tokens=600)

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
            "dados_movimentacao": shrink_movimentacao_90d_today(ctx.get("movimentacao", {}), limit_today=80, limit_history=160)
        },
    )
    temporal_chain = ChainStep(
        name="temporal_analysis",
        prompt=temporal_prompt,
        input_vars=["dados_temporais"],
        output_key="temporal_analysis",
        preprocess=lambda ctx: {
            **ctx,
            "dados_temporais": shrink_movimentacao_90d_today(ctx.get("temporal", {}), limit_today=80, limit_history=160)
        },
    )
    address_chain = ChainStep(
        name="address_analysis",
        prompt=address_prompt,
        input_vars=["dados_endereco"],
        output_key="address_analysis",
        preprocess=lambda ctx: {
            **ctx,
            "dados_endereco": shrink_movimentacao_90d_today(ctx.get("address", {}), limit_today=80, limit_history=160)
        },
    )
    tokens_chain = ChainStep(
        name="tokens_analysis",
        prompt=tokens_prompt,
        input_vars=["dados_tokens"],
        output_key="tokens_analysis",
        preprocess=lambda ctx: {
            **ctx,
            "dados_tokens": shrink_movimentacao_90d_today(ctx.get("tokens", {}), limit_today=80, limit_history=160),
            "endereco_alvo": ctx.get("address", {}).get("address", "desconhecido"),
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


def try_parse_json(value: Any) -> Any:
    if isinstance(value, (dict, list)):
        return value
    if not isinstance(value, str):
        return value
    try:
        return json.loads(value)
    except Exception:
        return value


@app.get("/")
def index():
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


@app.get("/health")
def health():
    return {"status": "ok"}


if __name__ == "__main__":
    # Run for local dev: python src/app.py
    app.run(host="127.0.0.1", port=5000, debug=True)
