"""
입력한 종목으로 리포트를 만든다 (수집 → 요약 → 리포트). 알림은 보내지 않는다.

매일 리포트(main.py)와 같은 수집기·처리기를 같은 순서로 부르지만, main.py와 섞이지 않도록 이 앱의 흐름을 따로 둔다.
매일 리포트와 다른 점: 종목을 인자로 받고, 직접 입력한 이벤트·시나리오 EPS는 그 종목 것만 쓰며, 포트폴리오는 넣지 않는다.
"""

import logging
from datetime import datetime
from typing import Dict, List

import pytz

from config import (
    ANALYST_REPORTS_PER_TICKER, CHECKLIST, HEADLINE_MAX, HEADLINE_MIN, NEWS_LIMIT, SCENARIO_EPS, SCENARIO_NOTES,
    STOCK_NAMES, TIMEZONE, USER_EVENTS, VALUATION_MULTIPLES
)

logger = logging.getLogger(__name__)


def _collect_optional(name, collect, default):
    """An optional part of the report; the report is still built without it if it fails"""
    try:
        return collect()
    except Exception as e:
        logger.error(f"[WARN] {name} unavailable, continuing without it: {e}")
        return default


def events_for(tickers: List[str], events: List[Dict]) -> List[Dict]:
    """User-entered events that are general or about one of the tickers"""
    return [e for e in events or [] if not e.get('tickers') or set(e['tickers']) & set(tickers)]


def build_report(tickers: List[str]) -> Dict:
    """The full report for the tickers (report_generator.generate_report format)"""
    from scrapers import (
        analyst_changes, competitor_scraper, consensus, dilution, earnings_history, headlines, insiders,
        institutional, news_scraper, options_activity, policy_tracker, price_history, sec_filings, stock_details,
        summarizer, valuation_history, yfinance_scraper
    )
    from processors import (
        calendar_events, data_quality, key_points, opinion_material, report_generator, signals, tagging, valuation
    )

    logger.info(f"Collecting prices for {tickers}...")
    stock_data = yfinance_scraper.fetch_stock_data(tickers)

    details = _collect_optional("Stock details", lambda: stock_details.fetch_stock_details(tickers, stock_data), {})

    logger.info("Collecting news and analyst articles...")
    bundle = _collect_optional("News", lambda: news_scraper.fetch_news_bundle(tickers), {'news': {}, 'analyst': {}})
    news, analyst_articles = bundle.get('news', {}), bundle.get('analyst', {})

    def prepare_reports():
        spare = ANALYST_REPORTS_PER_TICKER + 2
        for ticker in list(analyst_articles):
            analyst_articles[ticker] = summarizer.keep_readable(analyst_articles[ticker], spare)
    _collect_optional("Readable analyst reports", prepare_reports, None)

    # 기사·리포트·정책은 묶음(종목별 기사, 종목별 리포트, 정책 검색어별)마다 합쳐 요약 하나를 만든다
    digests = {'news': {}, 'reports': {}, 'policy': {}}

    def build_article_digests():
        keys = [('news', t) for t in news] + [('reports', t) for t in analyst_articles]
        groups = [news[t] if kind == 'news' else analyst_articles[t] for kind, t in keys]
        keeps = [NEWS_LIMIT if kind == 'news' else ANALYST_REPORTS_PER_TICKER for kind, _ in keys]
        contexts = [t if kind == 'news' else f"{t}의 애널리스트 리포트·목표가" for kind, t in keys]
        for (kind, ticker), digest in zip(keys, summarizer.add_digests(groups, keeps, contexts)):
            if digest:
                digests[kind][ticker] = digest
    _collect_optional("Article digests", build_article_digests, None)

    logger.info("Collecting filings...")
    filings = _collect_optional("SEC filings", lambda: sec_filings.fetch_sec_filings(tickers), {})

    def summarize_press_releases():
        texts = [(ticker, f, f.pop('_press_text', None))
                 for ticker, info in filings.items() for f in info.get('filings', [])]
        groups = {}
        for ticker, f, text in texts:
            if not f.get('press_url') or not text:
                continue
            summarizer.remember_text(f['press_url'], text)
            f['press_release'] = {'title': f"{ticker} {f['form']} {f['date']} 보도자료"
                                  + (f" ({f['label']})" if f.get('label') else ''),
                                  'url': f['press_url'], 'snippet': '', 'published': f['date']}
            groups.setdefault(ticker, []).append(f['press_release'])
        if groups:
            summarizer.add_summaries(list(groups.values()), contexts=list(groups))
    _collect_optional("Press release summaries", summarize_press_releases, None)

    logger.info("Collecting market, analyst, consensus, 13F and policy data...")
    comparison = _collect_optional("Competitor comparison", lambda: competitor_scraper.compare_stocks(tickers), {})
    consensus_data = _collect_optional("Consensus", lambda: consensus.fetch_consensus(tickers), {})
    analyst = _collect_optional("Analyst changes", lambda: analyst_changes.fetch_analyst_changes(tickers), {})
    holders = _collect_optional("13F holders", lambda: institutional.fetch_institutional(tickers), {})
    policy = _collect_optional("Policy news", policy_tracker.fetch_policy_news, [])

    def build_policy_digests():
        results = summarizer.add_digests([g['articles'] for g in policy], policy_tracker.PER_QUERY,
                                         contexts=[f"정책 검색 '{g['query']}'" for g in policy])
        for group, digest in zip(policy, results):
            if digest:
                digests['policy'][group['query']] = digest
        policy[:] = [g for g in policy if g['articles']]
    _collect_optional("Policy digests", build_policy_digests, None)

    headline_list = _collect_optional(
        "Headlines", lambda: headlines.select_headlines(headlines.fetch_candidates(), minimum=HEADLINE_MIN,
                                                        maximum=HEADLINE_MAX), [])

    logger.info("Collecting earnings, insiders, dilution, options, price history...")
    earnings = _collect_optional("Earnings history", lambda: earnings_history.fetch_earnings_history(tickers), {})
    insider = _collect_optional("Insider trades", lambda: insiders.fetch_insider_activity(tickers), {})
    dilution_data = _collect_optional("Dilution check", lambda: dilution.fetch_dilution(tickers), {})
    option_data = _collect_optional(
        "Options", lambda: options_activity.fetch_options(tickers, stock_data, details), {})
    valuation_data = _collect_optional(
        "Price and PER history", lambda: valuation_history.fetch_valuation_history(tickers), {})
    history = _collect_optional("Price history", lambda: price_history.fetch_price_history(tickers), {})
    signal_data = _collect_optional("Technical signals", lambda: signals.build_signals(history, tickers), {})
    risk = _collect_optional("Risk metrics", lambda: signals.risk_metrics(history, tickers), {})

    today = datetime.now(pytz.timezone(TIMEZONE)).date()
    calendar = calendar_events.build_calendar(today, details, events_for(tickers, USER_EVENTS))
    valuations = {}
    for ticker in tickers:
        if ticker not in SCENARIO_EPS:
            continue
        result = valuation.scenario_valuation(
            (stock_data.get(ticker) or {}).get('price'), SCENARIO_EPS[ticker], VALUATION_MULTIPLES)
        if result:
            result['note'] = SCENARIO_NOTES.get(ticker, '')
            valuations[ticker] = result

    def collect_key_points():
        materials = {
            t: key_points.build_material(
                t, details.get(t), tagging.tag_news(news.get(t, [])), analyst_articles.get(t, []),
                analyst.get(t), {'filings': tagging.tag_filings((filings.get(t) or {}).get('filings', []))},
                news_digest=digests['news'].get(t), report_digest=digests['reports'].get(t))
            for t in tickers
        }
        return summarizer.add_key_points(materials)
    points = _collect_optional("Key points", collect_key_points, {})

    def collect_opinions():
        risk_rows = (risk or {}).get('per_ticker') or {}
        materials = {
            t: opinion_material.build_ticker_material(
                t, STOCK_NAMES.get(t, t), details.get(t), earnings.get(t), insider.get(t), filings.get(t),
                dilution_data.get(t), option_data.get(t), signal_data.get(t), holders.get(t), risk_rows.get(t))
            for t in tickers
        }
        materials[opinion_material.MARKET_KEY] = opinion_material.build_market_material(risk)
        return summarizer.add_section_opinions(materials)
    opinions = _collect_optional("Section opinions", collect_opinions, {})

    sections = {'details': details, 'news': news, 'filings': filings, 'analyst': analyst,
                'earnings_history': earnings, 'insiders': insider, 'dilution': dilution_data,
                'options': option_data, 'signals': signal_data, 'valuation_history': valuation_data}
    quality = _collect_optional("Data quality", lambda: data_quality.build_data_quality(tickers, sections), {})

    extras = {
        'analyst_articles': {t: tagging.tag_news(items) for t, items in analyst_articles.items()},
        'key_points': points,
        'headlines': headline_list,
        'analyst': analyst, 'consensus': consensus_data, 'institutional': holders, 'policy': policy,
        'calendar': calendar, 'valuation': valuations,
        'portfolio': None, 'portfolio_public': None,   # 결과가 공개 저장소에 남으므로 포트폴리오는 넣지 않는다
        'checklist': calendar_events.build_checklists(tickers, calendar, CHECKLIST),
        'earnings_history': earnings, 'insiders': insider, 'dilution': dilution_data, 'options': option_data,
        'signals': signal_data, 'risk': risk, 'opinions': opinions, 'data_quality': quality,
        'valuation_history': valuation_data, 'digests': digests,
    }
    report = report_generator.generate_report(stock_data, details, news, filings, comparison, extras)
    logger.info(f"Report built ({len(report['flags'])} signal(s))")
    return report
