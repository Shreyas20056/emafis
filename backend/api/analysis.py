import time
import asyncio
from concurrent.futures import ThreadPoolExecutor
from fastapi import APIRouter, HTTPException, Query
from datetime import datetime

from models.schemas import AnalysisResponse, AgentContribution
from core.decision_engine import generate_final_decision
from core.xai import generate_xai_explanation
from services.market_data import get_current_price, get_ohlcv
from services.evaluation import evaluate_pending_recommendations
from database import recommendations_collection
from services.market_data import search_indian_stocks
from agents.news_agent import run_news_agent
from agents.technical_agent import run_technical_agent
from agents.risk_agent import run_risk_agent
from agents.macro_agent import run_macro_agent
from agents.fundamental_agent import run_fundamental_agent

router = APIRouter(prefix="/api", tags=["Analysis"])
executor = ThreadPoolExecutor(max_workers=10)

CACHE_TTL_SECONDS = 300  # 5 minutes
_analysis_cache: dict[str, tuple[float, AnalysisResponse]] = {}
_in_flight: dict[str, asyncio.Task] = {}


async def run_all_agents_parallel(ticker: str) -> dict:
    loop = asyncio.get_running_loop()
    news_res, tech_res, risk_res, macro_res, fund_res = await asyncio.gather(
        loop.run_in_executor(executor, run_news_agent, ticker),
        loop.run_in_executor(executor, run_technical_agent, ticker),
        loop.run_in_executor(executor, run_risk_agent, ticker),
        loop.run_in_executor(executor, run_macro_agent, ticker),
        loop.run_in_executor(executor, run_fundamental_agent, ticker),
    )
    return {
        "news": news_res,
        "technical": tech_res,
        "risk": risk_res,
        "macro": macro_res,
        "fundamental": fund_res,
    }


async def _compute_analysis(ticker: str) -> AnalysisResponse:
    loop = asyncio.get_running_loop()
    agent_results = await run_all_agents_parallel(ticker)

    decision = generate_final_decision(agent_results)
    current_price = await loop.run_in_executor(executor, get_current_price, ticker)

    contributions = []
    for name in ["news", "technical", "risk", "macro", "fundamental"]:
        result = agent_results[name]
        score = decision["scores"][name]
        weight = decision["dynamic_weights"][name]
        conf = decision["confidences"][name]

        if name == "news":
            factors = (getattr(result, "bullish_drivers", []) or []) + (getattr(result, "bearish_risks", []) or [])
        elif name == "technical":
            factors = getattr(result, "key_signals", []) or []
        elif name == "risk":
            factors = getattr(result, "key_risk_flags", []) or []
        elif name == "macro":
            factors = getattr(result, "key_macro_factors", []) or []
        else:
            factors = getattr(result, "key_fundamental_drivers", []) or []

        contributions.append(AgentContribution(
            agent=name,
            score=round(score, 4),
            weight=weight,
            weighted_score=round(score * weight, 4),
            confidence=round(conf, 3),
            key_factors=factors[:6],
            summary=getattr(result, "summary_explanation", "")
        ))

    # Non-blocking XAI call
    xai_text = await loop.run_in_executor(
        executor,
        lambda: generate_xai_explanation(
            ticker=ticker,
            action=decision["action"],
            confidence=decision["confidence"],
            regime=decision["market_regime"],
            weights=decision["dynamic_weights"],
            agent_results=agent_results,
        )
    )

    response = AnalysisResponse(
        ticker=ticker,
        action=decision["action"],
        confidence=decision["confidence"],
        weighted_score=decision["weighted_score"],
        market_regime=decision["market_regime"],
        dynamic_weights=decision["dynamic_weights"],
        agent_contributions=contributions,
        xai_explanation=xai_text,
        timestamp=datetime.utcnow().isoformat(),
        price_at_recommendation=current_price
    )

    try:
        rec_id = recommendations_collection.insert_one({
            "ticker": ticker,
            "action": decision["action"],
            "confidence": decision["confidence"],
            "weighted_score": decision["weighted_score"],
            "market_regime": decision["market_regime"],
            "dynamic_weights": decision["dynamic_weights"],
            "agent_scores": decision["scores"],
            "price_at_recommendation": current_price,
            "xai_explanation": xai_text,
            "created_at": datetime.utcnow(),
            "evaluated": False
        }).inserted_id
        print(f"[INFO] Saved recommendation to MongoDB collection 'recommendations' (ID: {rec_id})")
    except Exception as db_err:
        print(f"[WARN] Error saving recommendation to MongoDB: {db_err}")

    _analysis_cache[ticker] = (time.monotonic(), response)
    return response


@router.post("/analyze/{ticker}", response_model=AnalysisResponse)
async def analyze_stock(ticker: str, refresh: bool = Query(default=False)):
    ticker = ticker.upper().strip()

    if not refresh and ticker in _analysis_cache:
        ts, cached_resp = _analysis_cache[ticker]
        if (time.monotonic() - ts) < CACHE_TTL_SECONDS:
            return cached_resp

    if ticker in _in_flight:
        return await _in_flight[ticker]

    task = asyncio.create_task(_compute_analysis(ticker))
    _in_flight[ticker] = task
    try:
        return await task
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Analysis failed: {str(e)}")
    finally:
        _in_flight.pop(ticker, None)


@router.get("/chart/{ticker}")
async def get_chart_data(
    ticker: str,
    period: str = Query(default="3mo"),
):
    ticker = ticker.upper().strip()
    allowed_periods = {"1mo", "3mo", "6mo", "1y", "2y", "5y", "10y", "ytd", "max"}
    if period not in allowed_periods:
        raise HTTPException(status_code=400, detail="Unsupported chart period")

    loop = asyncio.get_running_loop()
    candles = await loop.run_in_executor(executor, get_ohlcv, ticker, period, "1d")
    if not candles:
        raise HTTPException(
            status_code=404,
            detail=f"No price history found for {ticker}",
        )

    return {
        "ticker": ticker,
        "period": period,
        "candles": candles,
    }
@router.get("/search")
def search_symbols(q: str = Query(..., min_length=1)):
    return {"results": search_indian_stocks(q, max_results=8)}