from lib.llm import LLM, ChainStep, SequentialChain
from utils.utils import load_chat_prompt_from_yaml, shrink_movimentacao_for_prompt, shrink_movimentacao_90d_today
from utils.api import fetch_movimentacao_as_json

def main():
    llm = LLM(model_name="gpt-4.1-mini", temperature=0.2, max_tokens=600)
    # Load the prompt for movimentation analysis
    movimentation_prompt = load_chat_prompt_from_yaml("config/movimentation.yaml")
    temporal_prompt = load_chat_prompt_from_yaml("config/temporal.yaml")
    address_prompt = load_chat_prompt_from_yaml("config/address.yaml")
    final_analysis_prompt = load_chat_prompt_from_yaml("config/final_analysis.yaml")
    tokens_prompt = load_chat_prompt_from_yaml("config/tokens.yaml")

    # Define the chain step for movimentation analysis
    movimentation_chain = ChainStep(
        name="movimentation_analysis",
        prompt=movimentation_prompt,
        input_vars=["movimentacao"],
        output_key="movimentation_analysis",
        preprocess=lambda ctx: {
            **ctx,
            # Use the 90d+today summary for consistency with prompts
            "movimentacao": shrink_movimentacao_90d_today(ctx.get("movimentacao", {}), limit_today=80, limit_history=160),
        }
    )
    temporal_chain = ChainStep(
        name="temporal_analysis",
        prompt=temporal_prompt,
        # YAML espera {dados_temporais}
        input_vars=["dados_temporais"],
        output_key="temporal_analysis",
        preprocess=lambda ctx: {
            **ctx,
            "dados_temporais": shrink_movimentacao_90d_today(ctx.get("movimentacao", {}), limit_today=80, limit_history=160),
        }
    )
    address_chain = ChainStep(
        name="address_analysis",
        prompt=address_prompt,
        # YAML espera {dados_endereco}
        input_vars=["dados_endereco"],
        output_key="address_analysis",
        preprocess=lambda ctx: {
            **ctx,
            "dados_endereco": shrink_movimentacao_90d_today(ctx.get("movimentacao", {}), limit_today=80, limit_history=160),
        }
    )
    tokens_chain = ChainStep(
        name="tokens_analysis",
        prompt=tokens_prompt,
        # YAML espera {dados_tokens}
        input_vars=["dados_tokens"],
        output_key="tokens_analysis",
        preprocess=lambda ctx: {
            **ctx,
            "dados_tokens": shrink_movimentacao_90d_today(ctx.get("movimentacao", {}), limit_today=80, limit_history=160),
        }
    )
    final_analysis_chain = ChainStep(
        name="final_analysis",
        prompt=final_analysis_prompt,
        # YAML espera {contexto_movimentacao}, {contexto_temporal}, {contexto_endereco}, {contexto_tokens}
        input_vars=["contexto_movimentacao", "contexto_temporal", "contexto_endereco", "contexto_tokens"],
        output_key="final_analysis",
        preprocess=lambda ctx: {
            **ctx,
            "contexto_movimentacao": ctx.get("movimentation_analysis", "desconhecido"),
            "contexto_temporal": ctx.get("temporal_analysis", "desconhecido"),
            "contexto_endereco": ctx.get("address_analysis", "desconhecido"),
            "contexto_tokens": ctx.get("tokens_analysis", "desconhecido"),
        }
    )

    # A chain espera a chave 'movimentacao' no contexto.
    # Empacotamos o JSON retornado pela API dentro dessa chave.
    ctx_transaction = {"movimentacao": fetch_movimentacao_as_json()}
    # Build the sequential chain with all steps
    final_chain = SequentialChain(llm, steps=[movimentation_chain, temporal_chain, address_chain, tokens_chain, final_analysis_chain])
    result = final_chain.invoke(ctx_transaction) # Assuming final_analysis_prompt contains the necessary input data
    print(result)

if __name__ == "__main__":
    main()