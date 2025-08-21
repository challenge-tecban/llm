from dotenv import load_dotenv
import os
from utils.utils import collect_transactions
from typing import Dict, Any

load_dotenv()

def fetch_data_as_json(address: str = "0x4e83362442b8d1bec281594cea3050c8eb01311c") -> Dict[str, Any]:
    """
    Busca movimentação, temporais, endereço e tokens e retorna cada um como dict único com 'transactions'.
    """
    api_url = os.getenv("API_URL")
    etherscan_api_key = os.getenv("ETHERSCAN_API_KEY")
    if not api_url:
        raise EnvironmentError("environment variable API_URL is required but not set.")
    if not etherscan_api_key:
        raise EnvironmentError("environment variable ETHERSCAN_API_KEY is required but not set.")

    urls_movimentation = [
        f"{api_url}module=account&action=txlist&address={address}&sort=desc&apikey={etherscan_api_key}"
    ]
    temporary_urls = [
        f"{api_url}module=account&action=txlistinternal&address={address}&sort=desc&apikey={etherscan_api_key}"
    ]
    urls_address = [
        f"{api_url}module=account&action=txlist&address={address}&sort=desc&apikey={etherscan_api_key}",
        f"{api_url}module=account&action=txlistinternal&address={address}&sort=desc&apikey={etherscan_api_key}"
    ]
    urls_tokens = [
        f"{api_url}module=account&action=tokentx&address={address}&sort=desc&apikey={etherscan_api_key}"
    ]

    movimentacao = collect_transactions(urls_movimentation)
    temporal = collect_transactions(temporary_urls)
    address = collect_transactions(urls_address)
    tokens = collect_transactions(urls_tokens)
    return movimentacao, temporal, address, tokens