"""半自动投注服务：strict/core 信号 → Polymarket goals 市场 → 确认下单。"""

import hmac
import time
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from pydantic import BaseModel

from . import config, events as events_cache, orders, signals, store
from .match import match_signals
from .polymarket import fetch_events, over_price

TEMPLATE = Path(__file__).parent / "templates" / "index.html"
SITE_DIR = (Path(__file__).parent.parent / "site").resolve()
DATA_DIR = Path(config.ROOT).resolve() / "data"
security = HTTPBasic(auto_error=False)

app = FastAPI(title="Polymarket 4+ signals", docs_url=None, redoc_url=None)

_board = {"ts": 0.0, "items": []}
BOARD_TTL = 90


def auth(creds: HTTPBasicCredentials | None = Depends(security)):
    if not config.SITE_USER:
        return
    ok = creds is not None and hmac.compare_digest(
        creds.username.encode(), config.SITE_USER.encode()
    ) and hmac.compare_digest(creds.password.encode(), config.SITE_PASS.encode())
    if not ok:
        raise HTTPException(401, "auth required", headers={"WWW-Authenticate": "Basic"})


def board(force: bool = False):
    if force or time.time() - _board["ts"] > BOARD_TTL:
        sigs = signals.fetch_strict_core()
        evs = events_cache.load()
        if evs is None:
            evs = events_cache.refresh(sigs)
            evs = events_cache.load() or []
        items = match_signals(sigs, evs)
        _board.update(ts=time.time(), items=items)
    return _board["items"]


@app.get("/", response_class=HTMLResponse)
def index(_: None = Depends(auth)):
    return TEMPLATE.read_text(encoding="utf-8")


@app.get("/fixtures", response_class=HTMLResponse)
def fixtures_page(_: None = Depends(auth)):
    return FileResponse(SITE_DIR / "index.html")


@app.get("/fixtures/{path:path}")
def fixtures_static(path: str, _: None = Depends(auth)):
    if path.startswith("data/"):
        target = (DATA_DIR / path[5:]).resolve()
        base = DATA_DIR
    else:
        target = (SITE_DIR / path).resolve()
        base = SITE_DIR
    if not target.is_file() or not target.is_relative_to(base):
        raise HTTPException(404)
    return FileResponse(target)


@app.get("/api/signals")
def api_signals(force: int = 0, _: None = Depends(auth)):
    items = board(bool(force))
    return {
        "updatedAt": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(_board["ts"])),
        "dryRun": config.DRY_RUN or not config.PRIVATE_KEY,
        "defaultAmount": config.DEFAULT_AMOUNT,
        "maxAmount": config.MAX_AMOUNT,
        "count": len(items),
        "signals": items,
    }


class OrderIn(BaseModel):
    match_id: str
    line: str
    amount: float


@app.post("/api/order")
def place(req: OrderIn, _: None = Depends(auth)):
    items = board()
    item = next((s for s in items if s["match_id"] == req.match_id), None)
    if not item:
        raise HTTPException(404, "信号不存在或已过期，请刷新")
    market = (item.get("markets") or {}).get(req.line)
    if not market:
        raise HTTPException(404, f"没有 {req.line} 线市场")
    price, odds, depth = over_price(market["token_id"])
    if not price:
        raise HTTPException(502, "取最新报价失败")
    try:
        result = orders.place_market_buy(market["token_id"], req.amount, price)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(502, f"下单失败: {exc}") from exc
    row_id = store.record(req.match_id, req.line, market["token_id"], price, req.amount, result)
    return {
        "order_row_id": row_id,
        "match": f"{item['home']} vs {item['away']}",
        "line": req.line,
        "price": price,
        "odds": odds,
        "depth": depth,
        **result,
    }


@app.get("/api/orders")
def api_orders(_: None = Depends(auth)):
    return {"orders": store.recent(20)}
