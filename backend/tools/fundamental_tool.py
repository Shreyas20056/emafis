import math
import time
from typing import Any, Dict, Tuple
import yfinance as yf
from services.market_data import get_possible_symbols, WORKING_SYMBOL_CACHE

_FUND_CACHE_TTL = 900  # 15 minutes (fundamentals change slowly)
_fund_cache: Dict[str, Tuple[float, dict]] = {}


def _safe_float(val: Any, multiplier: float = 1.0, decimals: int = 2) -> Any:
    """Safely convert numeric values while preserving valid 0.0 values."""
    if val is None or isinstance(val, bool):
        return "N/A"
    try:
        num = float(val)
        if math.isnan(num) or math.isinf(num):
            return "N/A"
        return round(num * multiplier, decimals)
    except (TypeError, ValueError):
        return "N/A"


def fetch_fundamental_metrics(ticker: str, use_cache: bool = True) -> dict:
    """
    Fetches core fundamental valuation and profitability metrics
    from Yahoo Finance info dict using unified symbol resolution and TTL caching.
    """
    clean_ticker = ticker.strip().upper()

    if use_cache and clean_ticker in _fund_cache:
        ts, cached = _fund_cache[clean_ticker]
        if (time.monotonic() - ts) < _FUND_CACHE_TTL:
            return cached

    candidates = get_possible_symbols(clean_ticker)

    # Indices (e.g., ^NSEI, ^BSESN) do not have corporate fundamental ratios
    if candidates and candidates[0].startswith("^"):
        return {}

    for symbol in candidates:
        try:
            stock = yf.Ticker(symbol)
            info = stock.info or {}

            has_price = any(
                info.get(k) is not None
                for k in ("currentPrice", "regularMarketPrice", "previousClose")
            )
            if not info or not has_price:
                continue

            current_price = (
                info.get("currentPrice")
                or info.get("regularMarketPrice")
                or info.get("previousClose")
                or 0.0
            )

            WORKING_SYMBOL_CACHE[clean_ticker] = symbol
            result = {
                "symbol": symbol,
                "current_price": round(float(current_price), 2),
                "trailing_pe": _safe_float(info.get("trailingPE")),
                "forward_pe": _safe_float(info.get("forwardPE")),
                "price_to_sales": _safe_float(info.get("priceToSalesTrailing12Months")),
                "price_to_book": _safe_float(info.get("priceToBook")),
                "profit_margins_pct": _safe_float(info.get("profitMargins"), multiplier=100.0),
                "operating_margins_pct": _safe_float(info.get("operatingMargins"), multiplier=100.0),
                "return_on_equity_pct": _safe_float(info.get("returnOnEquity"), multiplier=100.0),
                "debt_to_equity": _safe_float(info.get("debtToEquity")),
                "free_cash_flow": _safe_float(info.get("freeCashflow"), decimals=0),
                "revenue_growth_pct": _safe_float(info.get("revenueGrowth"), multiplier=100.0),
            }
            _fund_cache[clean_ticker] = (time.monotonic(), result)
            return result

        except Exception as e:
            print(f"[WARN] Fundamental fetch failed for candidate {symbol} ({clean_ticker}): {e}")
            continue

    print(f"[WARN] Fundamental metrics unavailable for all candidates of {clean_ticker}")
    return {}