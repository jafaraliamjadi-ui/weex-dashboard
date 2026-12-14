"""
Weex Futures read-only dashboard API.

- Only GET endpoints. It never places, changes or cancels orders.
- The Weex keys stay on the VPS (in .env). The phone only knows DASHBOARD_TOKEN.
"""
import base64
import hashlib
import hmac
import os
import secrets
import time
from pathlib import Path

import httpx
from dotenv import load_dotenv
from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

load_dotenv()

BASE_URL = os.getenv("WEEX_BASE_URL", "https://api-contract.weex.com")
API_KEY = os.getenv("WEEX_API_KEY", "")
SECRET = os.getenv("WEEX_SECRET_KEY", "")
PASSPHRASE = os.getenv("WEEX_PASSPHRASE", "")
TOKEN = os.getenv("DASHBOARD_TOKEN", "")
FORCE_IPV4 = os.getenv("WEEX_FORCE_IPV4", "1") != "0"

ASSETS_PATH = "/capi/v2/account/assets"
POSITIONS_PATH = "/capi/v2/account/position/allPosition"

STATIC_DIR = Path(__file__).parent / "static"
app = FastAPI(title="Weex Dashboard", docs_url=None, redoc_url=None)

# The APK loads its page from the phone itself, so its origin differs from the server.
# Safe here: every data route still requires the bearer token (no cookies are used).
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["GET"],
    allow_headers=["Authorization"],
)


# ---------- auth for the phone app ----------
def require_token(authorization: str = Header(default="")):
    supplied = authorization.removeprefix("Bearer ").strip()
    if not TOKEN or not secrets.compare_digest(supplied, TOKEN):
        raise HTTPException(status_code=401, detail="unauthorized")


# ---------- Weex signed GET ----------
def _sign(timestamp: str, method: str, path: str, query: str = "", body: str = "") -> str:
    message = f"{timestamp}{method.upper()}{path}{query}{body}"
    digest = hmac.new(SECRET.encode(), message.encode(), hashlib.sha256).digest()
    return base64.b64encode(digest).decode()


async def weex_get(path: str, query: str = ""):
    if not (API_KEY and SECRET and PASSPHRASE):
        raise HTTPException(status_code=500, detail="Weex keys are not configured")
    ts = str(int(time.time() * 1000))
    q = f"?{query}" if query else ""
    headers = {
        "ACCESS-KEY": API_KEY,
        "ACCESS-SIGN": _sign(ts, "GET", path, q),
        "ACCESS-PASSPHRASE": PASSPHRASE,
        "ACCESS-TIMESTAMP": ts,
        "Content-Type": "application/json",
        "locale": "en-US",
    }
    # Weex rejects IPv6 from some servers (503 from CloudFront), so force IPv4 by default.
    transport = httpx.AsyncHTTPTransport(local_address="0.0.0.0") if FORCE_IPV4 else None
    async with httpx.AsyncClient(timeout=15, transport=transport) as client:
        r = await client.get(f"{BASE_URL}{path}{q}", headers=headers)
    if r.status_code != 200:
        raise HTTPException(status_code=502, detail=f"Weex HTTP {r.status_code}: {r.text[:200]}")
    return r.json()


# ---------- tolerant parsing (field names can differ slightly) ----------
def _num(d: dict, *keys, default=0.0) -> float:
    for k in keys:
        if k in d and d[k] not in (None, ""):
            try:
                return float(d[k])
            except (TypeError, ValueError):
                pass
    return default


def _txt(d: dict, *keys, default="") -> str:
    for k in keys:
        if d.get(k) not in (None, ""):
            return str(d[k])
    return default


def _as_list(payload):
    if isinstance(payload, list):
        return payload
    if isinstance(payload, dict):
        for k in ("data", "list", "positions", "assets"):
            if isinstance(payload.get(k), list):
                return payload[k]
    return []


def parse_balance(payload) -> dict:
    rows = _as_list(payload)
    usdt = next((r for r in rows if _txt(r, "coinName", "coin", "currency").upper() == "USDT"), None)
    if usdt is None and rows:
        usdt = rows[0]
    usdt = usdt or {}
    return {
        "coin": _txt(usdt, "coinName", "coin", "currency", default="USDT"),
        "equity": _num(usdt, "equity", "balance", "total"),
        "available": _num(usdt, "available", "availableBalance"),
        "frozen": _num(usdt, "frozen", "locked"),
        "unrealized_pnl": _num(usdt, "unrealizePnl", "unrealizedPnl", "unrealised_pnl"),
    }


def parse_positions(payload) -> list[dict]:
    out = []
    for p in _as_list(payload):
        size = _num(p, "size", "holdAmount", "total", "position")
        if size == 0:
            continue
        pnl = _num(p, "unrealizePnl", "unrealizedPnl", "unrealised_pnl")
        margin = _num(p, "margin_size", "marginSize", "margin", "initialMargin")
        lev = _num(p, "leverage", default=0.0)
        notional = _num(p, "open_value", "openValue", "notional")
        if margin <= 0 and notional > 0 and lev > 0:
            margin = notional / lev
        pnl_pct = (pnl / margin * 100.0) if margin > 0 else 0.0
        out.append(
            {
                "symbol": _txt(p, "symbol").replace("cmt_", "").upper(),
                "side": _txt(p, "side", "holdSide", "positionSide").upper(),
                "size": size,
                "leverage": lev,
                "entry_price": _num(p, "avg_cost", "avgPrice", "openPrice", "entryPrice"),
                "margin": margin,
                "pnl": pnl,
                "pnl_pct": round(pnl_pct, 2),
            }
        )
    return out


# ---------- routes ----------
@app.get("/api/summary", dependencies=[Depends(require_token)])
async def summary():
    assets_raw = await weex_get(ASSETS_PATH)
    pos_raw = await weex_get(POSITIONS_PATH)
    balance = parse_balance(assets_raw)
    positions = parse_positions(pos_raw)
    total_margin = sum(p["margin"] for p in positions)
    total_pnl = sum(p["pnl"] for p in positions)
    return {
        "updated_at": int(time.time()),
        "balance": balance,
        "positions": positions,
        "totals": {
            "open_count": len(positions),
            "pnl": total_pnl,
            "pnl_pct": round(total_pnl / total_margin * 100.0, 2) if total_margin > 0 else 0.0,
        },
    }


@app.get("/api/raw", dependencies=[Depends(require_token)])
async def raw():
    """Debug only: raw Weex responses, to check field names."""
    return {
        "assets": await weex_get(ASSETS_PATH),
        "positions": await weex_get(POSITIONS_PATH),
    }


@app.get("/")
async def index():
    return FileResponse(STATIC_DIR / "index.html")


app.mount("/", StaticFiles(directory=STATIC_DIR), name="static")
