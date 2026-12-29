import time
import yfinance as yf
import pandas as pd
import numpy as np
from typing import Dict, Tuple
from services.market_data import get_possible_symbols, WORKING_SYMBOL_CACHE

_RISK_CACHE_TTL = 300  # 5 minutes
_risk_cache: Dict[Tuple[str, str], Tuple[float, dict]] = {}


def fetch_risk_metrics(
    ticker: str,
    period: str = "1y",
    risk_free_rate: float = 0.068,
    use_cache: bool = True,
) -> dict:
    """
    Downloads historical daily prices for an Indian stock/index and NIFTY 50 benchmark (^NSEI)
    to calculate Annualized Return, Volatility, Sharpe Ratio, Max Drawdown, Beta, and 95% VaR.
    Risk-free rate defaults to 6.8% (RBI 10-Yr G-Sec yield).
    """
    clean_ticker = ticker.strip().upper()
    cache_key = (clean_ticker, period)

    if use_cache and cache_key in _risk_cache:
        ts, cached = _risk_cache[cache_key]
        if (time.monotonic() - ts) < _RISK_CACHE_TTL:
            return cached

    benchmark = "^NSEI"
    candidates = get_possible_symbols(clean_ticker)

    for symbol in candidates:
        try:
            is_benchmark = (symbol == benchmark)

            if is_benchmark:
                raw = yf.Ticker(benchmark).history(period=period)
                if raw.empty or "Close" not in raw.columns:
                    continue
                df = pd.DataFrame({symbol: raw["Close"]}).dropna()
            else:
                downloaded = yf.download(
                    [symbol, benchmark],
                    period=period,
                    progress=False,
                    auto_adjust=True,
                )
                if downloaded is None or downloaded.empty or "Close" not in downloaded:
                    continue

                close_data = downloaded["Close"]
                if isinstance(close_data, pd.Series):
                    continue
                if symbol not in close_data.columns or benchmark not in close_data.columns:
                    continue

                df = close_data[[symbol, benchmark]].dropna()

            if len(df) < 31:
                continue

            ticker_returns = df[symbol].pct_change().dropna()
            if len(ticker_returns) < 30:
                continue

            # 1. Annualized Volatility & Return
            annualized_volatility = float(ticker_returns.std() * np.sqrt(252))
            annualized_return = float(ticker_returns.mean() * 252)

            # 2. Sharpe Ratio (vs RBI 10-Yr G-Sec yield)
            sharpe_ratio = (
                float((annualized_return - risk_free_rate) / annualized_volatility)
                if annualized_volatility > 0
                else 0.0
            )

            # 3. Maximum Drawdown
            cumulative_returns = (1 + ticker_returns).cumprod()
            peak = cumulative_returns.cummax()
            drawdown = (cumulative_returns - peak) / peak
            max_drawdown = float(drawdown.min())

            # 4. Beta vs NIFTY 50 (consistent ddof=1 via pandas)
            if is_benchmark:
                beta = 1.0
            else:
                market_returns = df[benchmark].pct_change().dropna()
                market_var = float(market_returns.var())
                beta = (
                    float(ticker_returns.cov(market_returns) / market_var)
                    if market_var > 0
                    else 1.0
                )

            # 5. Daily Value at Risk (95% Confidence Level)
            var_95 = float(np.percentile(ticker_returns, 5))

            WORKING_SYMBOL_CACHE[clean_ticker] = symbol
            result = {
                "symbol": symbol,
                "current_price": round(float(df[symbol].iloc[-1]), 2),
                "annualized_return_pct": round(annualized_return * 100, 2),
                "annualized_volatility_pct": round(annualized_volatility * 100, 2),
                "sharpe_ratio": round(sharpe_ratio, 2),
                "max_drawdown_pct": round(abs(max_drawdown) * 100, 2),
                "beta": round(beta, 2),
                "var_95_daily_pct": round(abs(var_95) * 100, 2),
            }
            _risk_cache[cache_key] = (time.monotonic(), result)
            return result

        except Exception as e:
            print(f"[WARN] Risk calc failed for candidate {symbol} ({clean_ticker}): {e}")
            continue

    print(f"[WARN] Risk metrics unavailable for all candidates of {clean_ticker}")
    return {}