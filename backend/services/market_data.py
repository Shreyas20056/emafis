import math
import time
import requests
import yfinance as yf
from typing import List, Dict, Any, Tuple

# Cached map of resolved ticker symbols for instant lookups
WORKING_SYMBOL_CACHE: Dict[str, str] = {}

# Lightweight TTL caches to avoid repeated Yahoo Finance hits
_PRICE_CACHE_TTL = 120  # 2 minutes
_OHLCV_CACHE_TTL = 300  # 5 minutes
_SEARCH_CACHE_TTL = 600 # 10 minutes

_price_cache: Dict[str, Tuple[float, float]] = {}
_ohlcv_cache: Dict[Tuple[str, str, str], Tuple[float, List[Dict[str, Any]]]] = {}
_search_cache: Dict[str, Tuple[float, List[Dict[str, str]]]] = {}

_SEARCH_HEADERS = {"User-Agent": "Mozilla/5.0"}

# Only keep indices, rebrands, and special tickers here
EXPLICIT_SYMBOL_MAP: Dict[str, List[str]] = {
    "NIFTY": ["^NSEI"],
    "NIFTY50": ["^NSEI"],
    "NIFTY 50": ["^NSEI"],
    "BANKNIFTY": ["^NSEBANK"],
    "NIFTYBANK": ["^NSEBANK"],
    "NIFTY BANK": ["^NSEBANK"],
    "NIFTY SMALLCAP": ["^CNXSC", "HDFCSML250.NS"],
    "NIFTYSMALLCAP": ["^CNXSC"],
    "NIFTY MIDCAP": ["NIFTYMIDCAP150.NS"],
    "SENSEX": ["^BSESN"],
    "TATAMOTORS": ["TATAMOTORS.NS", "TMPV.NS", "TMCV.NS", "TATAMOTORS.BO"],
    "TATASTEEL": ["TATASTEEL.NS", "TATASTEEL.BO"],
    "TATA STEEL": ["TATASTEEL.NS", "TATASTEEL.BO"],
    "ZOMATO": ["ETERNAL.NS", "ETERNAL.BO"],
    "ETERNAL": ["ETERNAL.NS", "ETERNAL.BO"],
}


def search_indian_stocks(query: str, max_results: int = 8) -> List[Dict[str, str]]:
    """
    Search Yahoo Finance for any Indian stock, ETF, or index matching a name or symbol.
    Prioritizes NSE (.NS) and BSE (.BO) equities.
    """
    q = query.strip()
    if not q:
        return []

    cache_key = q.upper()
    if cache_key in _search_cache:
        ts, cached = _search_cache[cache_key]
        if (time.monotonic() - ts) < _SEARCH_CACHE_TTL:
            return cached[:max_results]

    try:
        resp = requests.get(
            "https://query1.finance.yahoo.com/v1/finance/search",
            params={"q": q, "quotesCount": 12, "newsCount": 0},
            headers=_SEARCH_HEADERS,
            timeout=5,
        )
        if resp.status_code != 200:
            return []

        quotes = resp.json().get("quotes", [])
        nse_matches, bse_matches, other_matches = [], [], []

        for item in quotes:
            sym = item.get("symbol", "")
            qtype = item.get("quoteType", "")
            if not sym or qtype not in ("EQUITY", "INDEX", "ETF"):
                continue

            entry = {
                "symbol": sym,
                "name": item.get("longname") or item.get("shortname") or sym,
                "exchange": item.get("exchDisp") or item.get("exchange") or "",
                "type": qtype,
            }

            if sym.endswith(".NS") or sym in ("^NSEI", "^NSEBANK", "^CNXSC"):
                nse_matches.append(entry)
            elif sym.endswith(".BO") or sym == "^BSESN":
                bse_matches.append(entry)
            else:
                other_matches.append(entry)

        results = (nse_matches + bse_matches + other_matches)[:max_results]
        _search_cache[cache_key] = (time.monotonic(), results)
        return results
    except Exception as e:
        print(f"[WARN] Symbol search failed for '{query}': {e}")
        return []


def get_possible_symbols(ticker: str) -> List[str]:
    """
    Returns ordered candidate yfinance symbols for any Indian stock, index,
    or company name (e.g., 'TATA STEEL' -> ['TATASTEEL.NS', ...]).
    """
    clean = ticker.strip().upper()

    if clean in WORKING_SYMBOL_CACHE:
        return [WORKING_SYMBOL_CACHE[clean]]

    if clean in EXPLICIT_SYMBOL_MAP:
        return EXPLICIT_SYMBOL_MAP[clean]

    compact = clean.replace(" ", "")
    if compact in EXPLICIT_SYMBOL_MAP:
        return EXPLICIT_SYMBOL_MAP[compact]

    if compact.endswith((".NS", ".BO")) or compact.startswith("^"):
        return [compact]

    candidates: List[str] = []

    # Fast local guesses when there are no spaces
    if " " not in clean:
        candidates.extend([f"{compact}.NS", compact, f"{compact}.BO"])

    # Live Yahoo Finance lookup for names with spaces, typos, or rebrands
    for m in search_indian_stocks(clean, max_results=5):
        sym = m["symbol"]
        if sym not in candidates:
            candidates.append(sym)

    # Last-resort compact fallback
    fallback = f"{compact}.NS"
    if fallback not in candidates:
        candidates.append(fallback)

    return candidates


def get_current_price(ticker: str, use_cache: bool = True) -> float:
    """Get live price for any Indian stock or index with TTL caching."""
    clean_ticker = ticker.strip().upper()

    if use_cache and clean_ticker in _price_cache:
        ts, cached_price = _price_cache[clean_ticker]
        if (time.monotonic() - ts) < _PRICE_CACHE_TTL:
            return cached_price

    for sym in get_possible_symbols(clean_ticker):
        try:
            data = yf.Ticker(sym).history(period="5d")
            if not data.empty and "Close" in data.columns:
                price = round(float(data["Close"].iloc[-1]), 2)
                WORKING_SYMBOL_CACHE[clean_ticker] = sym
                _price_cache[clean_ticker] = (time.monotonic(), price)
                return price
        except Exception:
            continue

    print(f"[WARN] Price fetch failed for {ticker}")
    return 0.0


def get_ohlcv(
    ticker: str,
    period: str = "3mo",
    interval: str = "1d",
    use_cache: bool = True,
) -> List[Dict[str, Any]]:
    """Return OHLCV price history for stock or index charts."""
    clean_ticker = ticker.strip().upper()
    cache_key = (clean_ticker, period, interval)

    if use_cache and cache_key in _ohlcv_cache:
        ts, cached_records = _ohlcv_cache[cache_key]
        if (time.monotonic() - ts) < _OHLCV_CACHE_TTL:
            return cached_records

    for sym in get_possible_symbols(clean_ticker):
        try:
            df = yf.Ticker(sym).history(period=period, interval=interval)
            if df.empty:
                df = yf.Ticker(sym).history(period="6mo", interval=interval)

            if not df.empty:
                WORKING_SYMBOL_CACHE[clean_ticker] = sym
                records = []
                for idx, row in df.iterrows():
                    vol = row["Volume"] if "Volume" in row else 0
                    records.append({
                        "time": idx.strftime("%Y-%m-%d"),
                        "open": round(float(row["Open"]), 2),
                        "high": round(float(row["High"]), 2),
                        "low": round(float(row["Low"]), 2),
                        "close": round(float(row["Close"]), 2),
                        "volume": int(vol) if not pd_isna(vol) else 0,
                    })
                _ohlcv_cache[cache_key] = (time.monotonic(), records)
                return records
        except Exception as e:
            print(f"[WARN] Error loading chart for candidate {sym}: {e}")
            continue

    print(f"[WARN] OHLCV chart fetch failed for all candidates of {ticker}")
    return []


def pd_isna(val) -> bool:
    try:
        return math.isnan(float(val))
    except Exception:
        return True