"""
5년 주가와 PER 이력 (Yahoo Finance, 키 없음)

Yahoo에는 과거 PER 시계열이 없어서 직접 계산합니다. 주별 마지막 종가를 '그 시점까지 발표된 직전 4분기 EPS 합'(TTM EPS)으로 나눈 값이
PER이고, EPS는 Yahoo가 집계한 발표 EPS(애널리스트 기준이라 GAAP과 다를 수 있음)입니다. EPS가 분기마다 바뀌므로 PER 선은
발표일마다 계단처럼 움직입니다. 적자(TTM EPS 0 이하)이거나 EPS가 0에 가까워 PER이 폭등한 구간은 비워 둡니다.
"""

import logging
import statistics
from bisect import bisect_right
from datetime import date, timedelta
from typing import Dict, List, Optional, Sequence, Tuple

import yfinance as yf

from scrapers.earnings_history import AFTER_CLOSE_HOUR
from scrapers.retry import call_with_retry

logger = logging.getLogger(__name__)

YEARS = 5
PERIOD = f'{YEARS}y'
EARNINGS_LIMIT = 32          # 5년(20분기) + TTM에 필요한 3분기 + 여유
TTM_QUARTERS = 4
MAX_TTM_SPAN_DAYS = 330      # 연속한 4개 분기 발표일의 간격 상한: 넘으면 중간 분기가 빠진 것이라 TTM으로 쓰지 않는다
MAX_PE = 200                 # 이보다 높은 PER은 EPS가 0에 가까워 생긴 폭등으로 보고 그리지 않는다


def _num(value) -> Optional[float]:
    try:
        value = float(value)
    except (TypeError, ValueError):
        return None
    return None if value != value else value


def weekly_closes(daily: Sequence[Tuple[date, float]]) -> List[Tuple[date, float]]:
    """Last close of each ISO week, oldest first (the newest week ends on the latest day available)"""
    last = {}
    for day, close in sorted(daily):
        iso = day.isocalendar()
        last[(iso[0], iso[1])] = (day, close)
    return sorted(last.values())


def ttm_eps_series(records: Sequence[Tuple[date, float]]) -> List[Tuple[date, float]]:
    """
    Args:
        records: (day the EPS became public, reported EPS) per quarter, any order

    Returns:
        (day, sum of that quarter's EPS and the 3 before it) from the 4th quarter on, oldest first.
        A window whose first and last report are too far apart (a quarter is missing) is skipped.
    """
    ordered = sorted(records)
    series = []
    for i in range(TTM_QUARTERS - 1, len(ordered)):
        window = ordered[i - TTM_QUARTERS + 1:i + 1]
        if (window[-1][0] - window[0][0]).days > MAX_TTM_SPAN_DAYS:
            continue
        series.append((ordered[i][0], round(sum(eps for _, eps in window), 4)))
    return series


def parse_valuation_history(
    closes: Sequence[Tuple[date, float]], records: Sequence[Tuple[date, float]]
) -> Optional[Dict]:
    """
    Args:
        closes: daily (day, close) pairs, oldest first (split-adjusted, not dividend-adjusted)
        records: (day the EPS became public, reported EPS) per quarter

    Returns:
        {'d': [ISO date], 'p': [weekly close], 'pe': [PER or None], 'latest_pe', 'median_pe', 'pe_percentile',
         'pe_weeks', 'loss_weeks', 'no_eps_weeks', 'capped_weeks', 'quarters', 'years'}
        or None when there is no price. pe_percentile is the share (%) of weeks whose PER was at or below the latest,
        so a low value means cheap against its own history.
    """
    weekly = weekly_closes(closes)
    if not weekly:
        return None
    ttm = ttm_eps_series(records)
    report_days = [day for day, _ in ttm]

    dates, prices, pes = [], [], []
    loss = no_eps = capped = 0
    for day, close in weekly:
        i = bisect_right(report_days, day) - 1
        pe = None
        if i < 0:
            no_eps += 1
        elif ttm[i][1] <= 0:
            loss += 1
        else:
            pe = round(close / ttm[i][1], 1)
            if pe > MAX_PE:
                pe, capped = None, capped + 1
        dates.append(day.isoformat())
        prices.append(round(close, 2))
        pes.append(pe)

    known = [pe for pe in pes if pe is not None]
    latest = pes[-1]
    return {
        'years': YEARS,
        'd': dates, 'p': prices, 'pe': pes,
        'latest_pe': latest,
        'median_pe': round(statistics.median(known), 1) if known else None,
        'pe_percentile': round(100 * sum(1 for v in known if v <= latest) / len(known)) if known and latest is not None else None,
        'pe_weeks': len(known), 'loss_weeks': loss, 'no_eps_weeks': no_eps, 'capped_weeks': capped,
        'quarters': len(records),
    }


def _eps_records(frame) -> List[Tuple[date, float]]:
    """(day the EPS became public, reported EPS) from Yahoo's earnings dates; upcoming rows (no EPS yet) are skipped"""
    records = {}
    for when, row in frame.iterrows():
        eps = _num(row.get('Reported EPS'))
        if eps is None:
            continue
        day = when.date() if hasattr(when, 'date') else when
        # Results after the close are first priced in by the next session
        if getattr(when, 'hour', 0) >= AFTER_CLOSE_HOUR:
            day += timedelta(days=1)
        records[day] = eps
    return sorted(records.items())


def fetch_valuation_history(tickers: List[str]) -> Dict[str, Dict]:
    """ticker -> parse_valuation_history result; tickers without any price are left out"""
    results = {}
    for ticker in tickers:
        try:
            stock = yf.Ticker(ticker)
            history = call_with_retry(
                lambda: stock.history(period=PERIOD, interval='1d', auto_adjust=False), f"{ticker} {PERIOD} history")
            closes = [(index.date(), float(close)) for index, close in history['Close'].dropna().items()]
            if not closes:
                continue
            try:
                frame = call_with_retry(lambda: stock.get_earnings_dates(limit=EARNINGS_LIMIT), f"{ticker} earnings dates")
                records = _eps_records(frame) if frame is not None and not getattr(frame, 'empty', True) else []
            except Exception as e:
                logger.warning(f"{ticker}: EPS history unavailable, showing the price only: {e}")
                records = []
            parsed = parse_valuation_history(closes, records)
            if parsed:
                results[ticker] = parsed
        except Exception as e:
            logger.error(f"{ticker}: valuation history unavailable: {e}")
    return results
