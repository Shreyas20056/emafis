import os
import sys
from pathlib import Path
from pydantic import BaseModel, Field

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from tools.macro_tool import fetch_macro_indicators


class MacroAgentOutput(BaseModel):
    ticker: str
    macro_score: float = Field(..., description="Macroeconomic score from -1.0 to +1.0")
    confidence: float = Field(..., description="Agent confidence score between 0.0 and 1.0")
    key_macro_factors: list[str]
    macro_environment: str
    summary_explanation: str


def run_macro_agent(ticker: str) -> MacroAgentOutput:
    metrics = fetch_macro_indicators(ticker)

    if not metrics:
        return MacroAgentOutput(
            ticker=ticker,
            macro_score=0.0,
            confidence=0.2,
            key_macro_factors=["Unable to retrieve current macroeconomic benchmark data"],
            macro_environment="Neutral / Data Unavailable",
            summary_explanation=f"Could not retrieve macroeconomic indicators for {ticker}."
        )

    nifty = metrics.get("NIFTY_50_Index", {})
    bank_nifty = metrics.get("BANK_NIFTY_Index", {})
    usd_inr = metrics.get("USD_INR_Exchange", {})
    crude = metrics.get("Brent_Crude_Oil", {})

    score = 0.0
    factors = []

    nifty_chg = nifty.get("1m_change_pct")
    if isinstance(nifty_chg, (int, float)):
        if nifty_chg > 2.0:
            score += 0.30
            factors.append(f"NIFTY 50 bullish 1M momentum ({nifty_chg:+.2f}%)")
        elif nifty_chg < -2.0:
            score -= 0.30
            factors.append(f"NIFTY 50 bearish 1M trend ({nifty_chg:+.2f}%)")
        else:
            factors.append(f"NIFTY 50 range-bound 1M ({nifty_chg:+.2f}%)")

    bank_chg = bank_nifty.get("1m_change_pct")
    if isinstance(bank_chg, (int, float)):
        if bank_chg > 2.5:
            score += 0.20
            factors.append(f"Bank NIFTY strength ({bank_chg:+.2f}%)")
        elif bank_chg < -2.5:
            score -= 0.20
            factors.append(f"Bank NIFTY drag ({bank_chg:+.2f}%)")

    crude_chg = crude.get("1m_change_pct")
    if isinstance(crude_chg, (int, float)):
        if crude_chg > 8.0:
            score -= 0.25
            factors.append(f"Brent crude spike ({crude_chg:+.2f}%) raises inflation risk")
        elif crude_chg < -6.0:
            score += 0.20
            factors.append(f"Cooling Brent crude ({crude_chg:+.2f}%) supports margins")

    fx_chg = usd_inr.get("1m_change_pct")
    if isinstance(fx_chg, (int, float)):
        if fx_chg > 1.5:
            score -= 0.15
            factors.append(f"Weakening INR vs USD ({fx_chg:+.2f}%)")
        elif fx_chg < -1.0:
            score += 0.10
            factors.append(f"Strengthening INR vs USD ({fx_chg:+.2f}%)")

    score = round(max(-1.0, min(1.0, score)), 2)
    env = (
        "Bullish Tailwinds" if score > 0.20
        else "Macro Headwinds" if score < -0.20
        else "Neutral Macro Regime"
    )

    return MacroAgentOutput(
        ticker=ticker,
        macro_score=score,
        confidence=0.78,
        key_macro_factors=factors or ["Neutral Indian macro indicators"],
        macro_environment=env,
        summary_explanation=(
            f"Macro regime for {ticker} is {env}. "
            f"NIFTY 50: {nifty.get('value', 'N/A')} ({nifty_chg}% 1M), "
            f"Brent Crude: ${crude.get('value', 'N/A')} ({crude_chg}% 1M), "
            f"USD/INR: {usd_inr.get('value', 'N/A')} ({fx_chg}% 1M)."
        ),
    )