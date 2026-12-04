"""Polymarket CLOB 市价单（FAK）。未配置私钥或 dry-run 时只做估算。"""

import json

from . import config


def _client():
    from py_clob_client.client import ClobClient

    client = ClobClient(
        config.CLOB,
        key=config.PRIVATE_KEY,
        chain_id=137,
        signature_type=config.SIGNATURE_TYPE,
        funder=config.FUNDER or None,
    )
    client.set_api_creds(client.create_or_derive_api_creds())
    return client


def place_market_buy(token_id: str, amount_usdc: float, ask_price: float | None) -> dict:
    if amount_usdc <= 0 or amount_usdc > config.MAX_AMOUNT:
        raise ValueError(f"金额必须在 (0, {config.MAX_AMOUNT}] USDC 之间")
    estimate = None
    if ask_price:
        estimate = round(amount_usdc / ask_price, 2)
    if config.DRY_RUN or not config.PRIVATE_KEY:
        return {
            "dry_run": True,
            "token_id": token_id,
            "amount_usdc": amount_usdc,
            "ask_price": ask_price,
            "estimated_shares": estimate,
            "note": "TRADE_DRY_RUN=1 或未配置私钥，未提交订单",
        }

    from py_clob_client.clob_types import MarketOrderArgs, OrderType
    from py_clob_client.order_builder.constants import BUY

    client = _client()
    signed = client.create_market_order(
        MarketOrderArgs(
            token_id=token_id,
            amount=amount_usdc,
            side=BUY,
            order_type=OrderType.FAK,
        )
    )
    resp = client.post_order(signed, OrderType.FAK)
    return {
        "dry_run": False,
        "token_id": token_id,
        "amount_usdc": amount_usdc,
        "estimated_shares": estimate,
        "response": resp,
    }


def summarize(resp: dict) -> str:
    return json.dumps(resp, ensure_ascii=False)
