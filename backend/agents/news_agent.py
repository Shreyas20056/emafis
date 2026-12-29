import os
import sys
import time
import re
from pathlib import Path
from typing import Tuple, Dict
from pydantic import BaseModel, Field
from langchain_core.prompts import ChatPromptTemplate

# Ensure backend directory is in sys.path for standalone execution
BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from core.llm import get_groq_llm
from tools.finhub_tool import fetch_stock_news


# ==========================================
# 1. STRUCTURED OUTPUT SCHEMA
# ==========================================
class NewsAgentOutput(BaseModel):
    ticker: str
    sentiment_score: float = Field(
        ...,
        description="Market sentiment score ranging from -1.0 (Very Bearish) to +1.0 (Very Bullish)"
    )
    confidence: float = Field(..., description="Agent confidence score from 0.0 to 1.0")
    analyzed_articles_count: int
    bullish_drivers: list[str] = Field(..., description="Short bullet points highlighting positive drivers")
    bearish_risks: list[str] = Field(..., description="Short bullet points highlighting negative risks")
    summary_explanation: str = Field(..., description="Short 1-2 sentence explanation of overall news impact")


# Lightweight 5-min cache to protect API & Groq TPM quotas
_NEWS_CACHE_TTL = 300
_news_cache: Dict[str, Tuple[float, NewsAgentOutput]] = {}

# Deterministic keyword lexicons for zero-token fallback
_BULLISH_WORDS = {
    "surge", "surges", "jump", "jumps", "rally", "rallies", "gain", "gains",
    "profit", "beat", "beats", "record", "growth", "bullish", "upgrade",
    "upgraded", "buy", "outperform", "order", "contract", "win", "wins",
    "strong", "expansion", "dividend", "breakout", "high", "rise", "rises",
}
_BEARISH_WORDS = {
    "fall", "falls", "drop", "drops", "plunge", "plunges", "slump", "loss",
    "losses", "miss", "misses", "weak", "downgrade", "downgraded", "sell",
    "cut", "cuts", "probe", "fraud", "penalty", "fine", "lawsuit", "crash",
    "decline", "declines", "warning", "debt", "bearish", "low", "slip", "slips",
}

SYSTEM_PROMPT = """You are a Financial News Sentiment Agent analyzing recent headlines for {ticker}.
Rules:
- Use ONLY the provided headlines.
- Return sentiment_score between -1.0 (very bearish) and +1.0 (very bullish).
- Return confidence between 0.2 and 0.9 based on headline clarity and agreement.
- Keep bullish_drivers and bearish_risks concise (max 3 short bullets each).
- Keep summary_explanation under 2 sentences."""


def _fallback_sentiment(ticker: str, articles: list[dict]) -> NewsAgentOutput:
    """Deterministic lexicon-based fallback when Groq is unavailable or rate-limited."""
    bull_hits = 0
    bear_hits = 0
    bullish_drivers = []
    bearish_risks = []

    for art in articles:
        headline = (art.get("headline") or "").strip()
        if not headline:
            continue
        words = set(re.findall(r"[a-z]+", headline.lower()))
        b_pos = len(words & _BULLISH_WORDS)
        b_neg = len(words & _BEARISH_WORDS)
        bull_hits += b_pos
        bear_hits += b_neg

        if b_pos > b_neg and len(bullish_drivers) < 3:
            bullish_drivers.append(headline)
        elif b_neg > b_pos and len(bearish_risks) < 3:
            bearish_risks.append(headline)

    total = bull_hits + bear_hits
    if total == 0:
        score = 0.0
        conf = 0.45
    else:
        score = round(max(-1.0, min(1.0, (bull_hits - bear_hits) / total)), 2)
        conf = round(min(0.75, 0.45 + (total * 0.03)), 2)

    return NewsAgentOutput(
        ticker=ticker,
        sentiment_score=score,
        confidence=conf,
        analyzed_articles_count=len(articles),
        bullish_drivers=bullish_drivers or ["Active coverage; no strong positive catalyst detected"],
        bearish_risks=bearish_risks or ["No explicit negative headline flags detected"],
        summary_explanation=(
            f"Rule-based sentiment from {len(articles)} recent headlines for {ticker}: "
            f"{bull_hits} bullish vs {bear_hits} bearish keyword signals (score: {score:+.2f})."
        ),
    )


def run_news_agent(ticker: str, use_cache: bool = True) -> NewsAgentOutput:
    ticker = ticker.upper().strip()

    if use_cache and ticker in _news_cache:
        ts, cached = _news_cache[ticker]
        if (time.monotonic() - ts) < _NEWS_CACHE_TTL:
            return cached

    articles = fetch_stock_news(ticker) or []
    if not articles:
        output = NewsAgentOutput(
            ticker=ticker,
            sentiment_score=0.0,
            confidence=0.2,
            analyzed_articles_count=0,
            bullish_drivers=["No recent news coverage found"],
            bearish_risks=["Lack of recent news visibility"],
            summary_explanation=f"No recent news articles were retrieved for {ticker} over the past 7 days.",
        )
        _news_cache[ticker] = (time.monotonic(), output)
        return output

    # Trim to top 6 headlines only to minimize token usage
    top_articles = [a for a in articles if a.get("headline")][:6]
    formatted_news = "\n".join(
        f"- [{a.get('source', 'News')}] {a['headline'].strip()}"
        for a in top_articles
    )

    output = None
    if os.getenv("GROQ_API_KEY"):
        try:
            llm = get_groq_llm(temperature=0.1, max_tokens=280).with_structured_output(NewsAgentOutput)
            prompt = ChatPromptTemplate.from_messages([
                ("system", SYSTEM_PROMPT),
                ("human", "Headlines for {ticker}:\n{news_text}"),
            ])
            result = (prompt | llm).invoke({"ticker": ticker, "news_text": formatted_news})

            # Enforce safe bounds and deterministic metadata
            result.ticker = ticker
            result.analyzed_articles_count = len(top_articles)
            result.sentiment_score = round(max(-1.0, min(1.0, float(result.sentiment_score))), 2)
            result.confidence = round(max(0.0, min(1.0, float(result.confidence))), 2)
            result.bullish_drivers = (result.bullish_drivers or [])[:3]
            result.bearish_risks = (result.bearish_risks or [])[:3]
            output = result
        except Exception as e:
            print(f"[WARN] News agent Groq fallback triggered for {ticker} ({e})")

    if output is None:
        output = _fallback_sentiment(ticker, top_articles)

    _news_cache[ticker] = (time.monotonic(), output)
    return output


if __name__ == "__main__":
    # Load .env only when running this file directly
    env_path = BACKEND_DIR / ".env"
    if env_path.exists():
        for line in env_path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))

    test_ticker = "RELIANCE"
    print(f"Running News Agent for {test_ticker}...")
    print(run_news_agent(test_ticker, use_cache=False))