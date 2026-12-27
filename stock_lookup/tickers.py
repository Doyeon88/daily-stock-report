"""
입력한 종목의 검사와 종목별 설정(회사명·경쟁사)
"""

import logging
import re
from typing import Dict, List, Optional

import config

logger = logging.getLogger(__name__)

MAX_TICKERS = 10
TICKER_PATTERN = re.compile(r'^\^?[A-Z0-9][A-Z0-9.=-]{0,14}$')
REQUEST_ID_PATTERN = re.compile(r'^[A-Za-z0-9-]{8,64}$')
# 회사명 뒤의 법인 형태는 뉴스 검색어에서 뺀다 ("NVIDIA Corporation" -> "NVIDIA")
_COMPANY_SUFFIX = re.compile(
    r'[,\s]+(?:Inc|Incorporated|Corp|Corporation|Co|Company|Ltd|Limited|plc|N\.V|S\.A|SE|AG)\.?$', re.I)

# watchlist.json에서 읽은 값 (apply_tickers가 config의 dict를 바꾸기 전에 복사해 둔다)
WATCHLIST_NAMES = dict(config.STOCK_NAMES)
WATCHLIST_COMPETITORS = {t: list(peers) for t, peers in config.COMPETITOR_MAP.items()}


def parse_tickers(text: str) -> List[str]:
    """
    'be, nvda NVDA' -> ['BE', 'NVDA']. Raises ValueError for an empty list, a malformed symbol
    or more than MAX_TICKERS tickers (the input comes from a web form).
    """
    tickers = []
    for raw in re.split(r'[\s,]+', (text or '').strip().upper()):
        if not raw:
            continue
        if not TICKER_PATTERN.match(raw):
            raise ValueError(f"잘못된 종목 코드: {raw[:20]!r}")
        if raw not in tickers:
            tickers.append(raw)
    if not tickers:
        raise ValueError("종목을 하나 이상 넣어 주세요")
    if len(tickers) > MAX_TICKERS:
        raise ValueError(f"종목은 한 번에 {MAX_TICKERS}개까지입니다")
    return tickers


def valid_request_id(request_id: Optional[str]) -> bool:
    return bool(REQUEST_ID_PATTERN.match(request_id or ''))


def clean_company_name(name: Optional[str]) -> str:
    name = re.sub(r'\s+', ' ', name or '').strip()
    while True:
        shorter = _COMPANY_SUFFIX.sub('', name).strip()
        if shorter == name or not shorter:
            return name
        name = shorter


def lookup_names(tickers: List[str]) -> Dict[str, str]:
    """Company names from Yahoo for the tickers that are not on the watchlist (used in news searches)"""
    import yfinance as yf

    names = {}
    for ticker in tickers:
        if ticker in WATCHLIST_NAMES:
            continue
        try:
            info = yf.Ticker(ticker).get_info() or {}
            name = clean_company_name(info.get('shortName') or info.get('longName'))
        except Exception as e:
            logger.warning(f"No company name for {ticker}, searching news by the ticker: {e}")
            name = ''
        if name:
            names[ticker] = name
    return names


def apply_tickers(tickers: List[str], names: Optional[Dict[str, str]] = None) -> None:
    """
    Point the collectors' ticker settings (config.STOCK_NAMES, config.COMPETITOR_MAP) at the typed tickers.
    Watchlist tickers keep their watchlist name and competitors; others get the looked-up name and no competitors.
    The collectors import these dicts, so they are changed in place rather than replaced.
    """
    names = names or {}
    config.STOCK_NAMES.clear()
    config.STOCK_NAMES.update({t: WATCHLIST_NAMES.get(t) or names.get(t) or t for t in tickers})
    config.COMPETITOR_MAP.clear()
    config.COMPETITOR_MAP.update({t: list(WATCHLIST_COMPETITORS.get(t, [])) for t in tickers})
