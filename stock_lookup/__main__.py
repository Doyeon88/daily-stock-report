"""
종목 조회 앱 실행: 입력한 종목으로 리포트를 만들어 lookup-data 브랜치에 저장한다.
GitHub Actions(.github/workflows/stock_lookup.yml)가 앱 페이지(docs/lookup/)의 요청을 받아 실행한다.

    python -m stock_lookup --tickers "BE, NVDA" --request-id 20261204-abc123
"""

import argparse
import logging
import os
import sys

from stock_lookup import builder, publisher, tickers as ticker_input

logger = logging.getLogger('stock_lookup')


def run(tickers_text: str, request_id: str) -> int:
    """Exit code: 0 when the report was published, 1 otherwise"""
    try:
        tickers = ticker_input.parse_tickers(tickers_text)
    except ValueError as e:
        logger.error(f"Stock lookup - invalid tickers: {e}")
        return 1
    if not ticker_input.valid_request_id(request_id):
        logger.error("Stock lookup - invalid request id")
        return 1

    logger.info(f"Stock lookup for {tickers} (request {request_id})")
    try:
        ticker_input.apply_tickers(tickers, ticker_input.lookup_names(tickers))
        report = builder.build_report(tickers)
    except Exception as e:
        logger.error(f"Stock lookup - failed: {e}", exc_info=True)
        return 1

    # 매일 리포트(main.py)처럼 가격을 하나도 받지 못하면 실패로 끝낸다(없는 종목코드 등). 빈 리포트는 저장하지 않는다
    stock_data = report.get('stock_data') or {}
    if not stock_data or all(data.get('error') is not None for data in stock_data.values()):
        logger.error(f"Stock lookup - no price data for {tickers}; check the tickers")
        return 1

    url = publisher.publish(report, request_id)
    if not url:
        logger.error("Stock lookup - the result could not be published")
        return 1
    logger.info(f"Stock lookup - published: {url}")
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog='python -m stock_lookup', description='On-demand stock report')
    parser.add_argument('--tickers', default=os.getenv('TICKERS', ''), help='comma or space separated tickers')
    parser.add_argument('--request-id', default=os.getenv('REQUEST_ID', ''), help='id chosen by the app page')
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(name)s - %(levelname)s - %(message)s')
    return run(args.tickers, args.request_id)


if __name__ == '__main__':
    sys.exit(main())
