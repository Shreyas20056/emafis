import time
from typing import Dict, Tuple
import yfinance as yf
import pandas as pd
import numpy as np
from services.market_data import get_possible_symbols, WORKING_SYMBOL_CACHE

_TECH_CACHE_TTL = 300  # 5 minutes
_tech_cache: Dict[Tuple[str, str], Tuple[float, dict]] = {}


def fetch_technical_indicators(
    ticker: str,
    period: str = "6mo",
    use_cache: bool = True,
) -> dict:
    """
    Downloads historical price data using unified symbol resolution and computes
    SMA (20/50), Wilder's RSI (14), MACD (12/26/9), and Bollinger Bands (20, 2σ).
    """
    clean_ticker = ticker.strip().upper()
    cache_key = (clean_ticker, period)

    if use_cache and cache_key in _tech_cache:
        ts, cached = _tech_cache[cache_key]
        if (time.monotonic() - ts) < _TECH_CACHE_TTL:
            return cached

    candidates = get_possible_symbols(clean_ticker)

    for symbol in candidates:
        try:
            df = yf.Ticker(symbol).history(period=period, auto_adjust=True)
            if df is None or df.empty or "Close" not in df.columns:
                continue

            df = df.dropna(subset=["Close"]).copy()
            # SMA_50 + prev/latest comparison requires at least 51 trading days
            if len(df) < 51:
                continue

            close = df["Close"]

            # 1. Simple Moving Averages
            df["SMA_20"] = close.rolling(window=20).mean()
            df["SMA_50"] = close.rolling(window=50).mean()

            # 2. Wilder's RSI (14-period EWM)
            delta = close.diff()
            gain = delta.where(delta > 0, 0.0)
            loss = -delta.where(delta < 0, 0.0)

            avg_gain = gain.ewm(alpha=1 / 14, min_periods=14, adjust=False).mean()
            avg_loss = loss.ewm(alpha=1 / 14, min_periods=14, adjust=False).mean()

            rs = avg_gain / avg_loss.replace(0, np.nan)
            rsi = 100.0 - (100.0 / (1.0 + rs))
            # If avg_loss == 0 and avg_gain > 0 -> RSI is 100; if both 0 -> 50
            rsi = np.where((avg_loss == 0) & (avg_gain > 0), 100.0, rsi)
            df["RSI"] = pd.Series(rsi, index=df.index).fillna(50.0)

            # 3. MACD (12, 26, 9)
            ema_12 = close.ewm(span=12, adjust=False).mean()
            ema_26 = close.ewm(span=26, adjust=False).mean()
            df["MACD"] = ema_12 - ema_26
            df["MACD_Signal"] = df["MACD"].ewm(span=9, adjust=False).mean()

            # 4. Bollinger Bands (20, 2σ)
            std_20 = close.rolling(window=20).std()
            df["BB_Upper"] = df["SMA_20"] + (std_20 * 2)
            df["BB_Lower"] = df["SMA_20"] - (std_20 * 2)

            indicator_cols = ["Close", "SMA_20", "SMA_50", "RSI", "MACD", "MACD_Signal", "BB_Upper", "BB_Lower"]
            df = df.dropna(subset=indicator_cols)
            if len(df) < 2:
                continue

            latest = df.iloc[-1]
            prev = df.iloc[-2]

            if prev["MACD"] < prev["MACD_Signal"] and latest["MACD"] > latest["MACD_Signal"]:
                macd_crossover = "Bullish"
            elif prev["MACD"] > prev["MACD_Signal"] and latest["MACD"] < latest["MACD_Signal"]:
                macd_crossover = "Bearish"
            else:
                macd_crossover = "Neutral"

            WORKING_SYMBOL_CACHE[clean_ticker] = symbol
            result = {
                "symbol": symbol,
                "current_price": round(float(latest["Close"]), 2),
                "sma_20": round(float(latest["SMA_20"]), 2),
                "sma_50": round(float(latest["SMA_50"]), 2),
                "rsi": round(float(latest["RSI"]), 2),
                "macd": round(float(latest["MACD"]), 2),
                "macd_signal": round(float(latest["MACD_Signal"]), 2),
                "macd_crossover": macd_crossover,
                "bb_upper": round(float(latest["BB_Upper"]), 2),
                "bb_lower": round(float(latest["BB_Lower"]), 2),
                "trend_50d": "Bullish" if latest["Close"] > latest["SMA_50"] else "Bearish",
            }
            _tech_cache[cache_key] = (time.monotonic(), result)
            return result

        except Exception as e:
            print(f"[WARN] Technical calc failed for candidate {symbol} ({clean_ticker}): {e}")
            continue

    print(f"[WARN] Technical indicators unavailable for all candidates of {clean_ticker}")
    return {}