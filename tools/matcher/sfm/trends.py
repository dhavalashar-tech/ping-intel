"""Google Trends: compare search demand for different wordings, on YouTube or Google Search.

Uses the unofficial `pytrends` library: Google's official Trends API has limited access.
Google rate-limits it, so expect the occasional "try again in a minute" error.
"""
from __future__ import annotations

import pandas as pd

TIMEFRAMES = {
    "Past 90 days": "today 3-m",
    "Past 12 months": "today 12-m",
    "Past 5 years": "today 5-y",
}


def _client():
    from pytrends.request import TrendReq
    return TrendReq(hl="en-IN", tz=-330, timeout=(10, 25), retries=1, backoff_factor=0.5)


def compare(terms: list[str], geo: str = "IN", timeframe: str = "today 12-m", youtube: bool = True) -> dict:
    """Up to 5 terms. Returns {"over_time": DataFrame, "by_region": DataFrame, "averages": dict}.

    Values are Google's 0-100 relative interest (100 = the peak among these terms), not search counts.
    """
    terms = [t.strip() for t in terms if t.strip()][:5]
    if not terms:
        raise ValueError("Add at least one term.")
    py = _client()
    py.build_payload(terms, timeframe=timeframe, geo=geo, gprop="youtube" if youtube else "")
    over = py.interest_over_time()
    if isinstance(over, pd.DataFrame) and "isPartial" in over.columns:
        over = over.drop(columns=["isPartial"])
    try:
        region = py.interest_by_region(resolution="REGION", inc_low_vol=False)
        region = region[(region.T != 0).any()].sort_values(terms[0], ascending=False)
    except Exception:
        region = pd.DataFrame()
    averages = {t: round(float(over[t].mean()), 1) for t in terms if t in over} if not over.empty else {}
    return {"over_time": over, "by_region": region, "averages": averages}


def related_queries(term: str, geo: str = "IN", timeframe: str = "today 12-m", youtube: bool = True) -> dict:
    """Top and rising related searches for one term."""
    py = _client()
    py.build_payload([term], timeframe=timeframe, geo=geo, gprop="youtube" if youtube else "")
    rq = py.related_queries().get(term, {}) or {}
    return {"top": rq.get("top"), "rising": rq.get("rising")}

