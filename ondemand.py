"""
On-demand report for the ticker app (docs/app.html)

The app page starts the "On-demand Report" workflow through the GitHub API with the tickers typed in.
This script builds the same report as the daily run for those tickers (main.build_report) and commits it
to the data branch as ondemand/<request id>.json, where the app page picks it up. No push notification.

    python ondemand.py --tickers "BE, NVDA" --request-id 20261204-abc123
"""

import argparse
import logging
import os
import re
import sys
import time
from typing import Dict, List, Optional

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import config
import main as daily

logger = logging.getLogger(__name__)

MAX_TICKERS = 10
TICKER_PATTERN = re.compile(r'^\^?[A-Z0-9][A-Z0-9.=-]{0,14}$')
REQUEST_ID_PATTERN = re.compile(r'^[A-Za-z0-9-]{8,64}$')
PUBLISH_ATTEMPTS = 3
PUBLISH_RETRY_DELAY = 3
# 회사명 뒤의 법인 형태는 뉴스 검색어에서 뺀다 ("NVIDIA Corporation" -> "NVIDIA")
_COMPANY_SUFFIX = re.compile(
    r'[,\s]+(?:Inc|Incorporated|Corp|Corporation|Co|Company|Ltd|Limited|plc|N\.V|S\.A|SE|AG)\.?$', re.I)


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
        if ticker in config.WATCHLIST_NAMES:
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


def publish(report: Dict, request_id: str) -> Optional[str]:
    """Commit the report as ondemand/<request id>.json; retried because the daily run may commit at the same time"""
    from notifications import report_publisher

    for attempt in range(1, PUBLISH_ATTEMPTS + 1):
        url = report_publisher.publish_report(report, path=f"ondemand/{request_id}.json")
        if url or attempt == PUBLISH_ATTEMPTS:
            return url
        time.sleep(PUBLISH_RETRY_DELAY)
    return None


def run(tickers_text: str, request_id: str) -> int:
    """Exit code: 0 when the report was published, 1 otherwise"""
    try:
        tickers = parse_tickers(tickers_text)
    except ValueError as e:
        logger.error(f"On-demand report - invalid tickers: {e}")
        return 1
    if not REQUEST_ID_PATTERN.match(request_id or ''):
        logger.error("On-demand report - invalid request id")
        return 1

    logger.info(f"On-demand report for {tickers} (request {request_id})")
    try:
        config.use_tickers(tickers, lookup_names(tickers))
        logger.info(f"- Names: {config.STOCK_NAMES}")
        report = daily.build_report(tickers)
    except Exception as e:
        logger.error(f"On-demand report - failed: {e}", exc_info=True)
        return 1

    url = publish(report, request_id)
    if not url:
        logger.error("On-demand report - the report could not be published")
        return 1
    logger.info(f"On-demand report - published: {url}")
    return 0


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.strip().splitlines()[0])
    parser.add_argument('--tickers', default=os.getenv('TICKERS', ''), help='comma or space separated tickers')
    parser.add_argument('--request-id', default=os.getenv('REQUEST_ID', ''), help='id chosen by the app page')
    return parser.parse_args(argv)


if __name__ == '__main__':
    daily.configure_logging()
    args = parse_args()
    sys.exit(run(args.tickers, args.request_id))
