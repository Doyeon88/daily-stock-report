"""
Unit tests for main.py: the exit code must reflect failures so a scheduled run fails visibly,
and a failing optional collector (details, news, filings, comparison) must not stop the report
"""

from unittest.mock import MagicMock

import pytest

import main
from notifications import fcm_notifier, report_publisher
from scrapers import (
    analyst_changes, competitor_scraper, consensus, dilution, earnings_history, headlines, insiders, institutional,
    news_scraper, options_activity, policy_tracker, price_history, sec_filings, stock_details, summarizer,
    valuation_history, yfinance_scraper
)

OPTIONAL_COLLECTORS = (
    (stock_details, 'fetch_stock_details', {}),
    (news_scraper, 'fetch_news_bundle', {'news': {}, 'analyst': {}}),
    (sec_filings, 'fetch_sec_filings', {}),
    (competitor_scraper, 'compare_stocks', {'peers': {}, 'market': []}),
    (analyst_changes, 'fetch_analyst_changes', {}),
    (institutional, 'fetch_institutional', {}),
    (policy_tracker, 'fetch_policy_news', []),
    (consensus, 'fetch_consensus', {}),
    (headlines, 'fetch_candidates', []),
    (headlines, 'select_headlines', []),
    (summarizer, 'keep_readable', []),
    (summarizer, 'add_summaries', None),
    (summarizer, 'add_key_points', {}),
    (summarizer, 'add_section_opinions', {}),
    (earnings_history, 'fetch_earnings_history', {}),
    (insiders, 'fetch_insider_activity', {}),
    (dilution, 'fetch_dilution', {}),
    (options_activity, 'fetch_options', {}),
    (price_history, 'fetch_price_history', {}),
    (valuation_history, 'fetch_valuation_history', {}),
)


def _ok(ticker):
    return {
        'ticker': ticker, 'price': 10.0, 'previous_close': 9.0, 'change': 1.0,
        'change_percent': 11.11, 'volume': 100, 'error': None,
    }


def _failed(ticker):
    return {
        'ticker': ticker, 'price': None, 'previous_close': None, 'change': None,
        'change_percent': None, 'volume': None, 'error': 'network error',
    }


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    """No test in this file may touch the network: replace every collector and the publisher"""
    for module, name, empty in OPTIONAL_COLLECTORS:
        monkeypatch.setattr(module, name, MagicMock(return_value=empty))
    monkeypatch.setattr(report_publisher, 'publish_report', MagicMock(return_value=None))
    # The merged summaries (summarizer.add_digests) run for real; only their network access is replaced:
    # no page can be read and no AI answers, so a group's digest is made of its articles' excerpts
    monkeypatch.setattr(summarizer, 'fetch_article_text', MagicMock(return_value=''))
    monkeypatch.setattr(summarizer, 'fetch_page_description', MagicMock(return_value=''))
    monkeypatch.setattr(summarizer, 'ai_text', MagicMock(return_value=None))


def _run_main(monkeypatch, stock_data, notified, fcm_enabled=True):
    monkeypatch.setattr(yfinance_scraper, 'fetch_stock_data', MagicMock(return_value=stock_data))
    monkeypatch.setattr(fcm_notifier, 'send_report', MagicMock(return_value=notified))
    monkeypatch.setattr(main, 'ENABLE_FCM_NOTIFICATION', fcm_enabled)
    main.main()


def _assert_exits_with_failure(monkeypatch, **kwargs):
    with pytest.raises(SystemExit) as exc_info:
        _run_main(monkeypatch, **kwargs)
    assert exc_info.value.code == 1


def test_success_does_not_exit(monkeypatch):
    _run_main(monkeypatch, {'A': _ok('A'), 'B': _ok('B')}, notified=True)


def test_partial_data_failure_still_succeeds(monkeypatch):
    _run_main(monkeypatch, {'A': _ok('A'), 'B': _failed('B')}, notified=True)


def test_all_stock_data_failed_exits_with_error(monkeypatch):
    _assert_exits_with_failure(
        monkeypatch, stock_data={'A': _failed('A'), 'B': _failed('B')}, notified=True
    )


def test_undelivered_notification_exits_with_error(monkeypatch):
    _assert_exits_with_failure(monkeypatch, stock_data={'A': _ok('A')}, notified=False)


def test_disabled_fcm_is_not_a_failure(monkeypatch):
    _run_main(monkeypatch, {'A': _ok('A')}, notified=False, fcm_enabled=False)


def test_unexpected_exception_exits_with_error(monkeypatch):
    monkeypatch.setattr(
        yfinance_scraper, 'fetch_stock_data', MagicMock(side_effect=RuntimeError('boom'))
    )
    with pytest.raises(SystemExit) as exc_info:
        main.main()
    assert exc_info.value.code == 1


@pytest.mark.parametrize('module, name', [(m, n) for m, n, _ in OPTIONAL_COLLECTORS])
def test_failing_optional_collector_does_not_stop_the_report(monkeypatch, module, name):
    monkeypatch.setattr(module, name, MagicMock(side_effect=RuntimeError('source down')))
    send_report = MagicMock(return_value=True)
    monkeypatch.setattr(yfinance_scraper, 'fetch_stock_data', MagicMock(return_value={'A': _ok('A')}))
    monkeypatch.setattr(fcm_notifier, 'send_report', send_report)

    main.main()  # must not raise SystemExit

    report = send_report.call_args[0][0]
    assert report['stock_data']['A']['price'] == 10.0


def test_collected_extras_reach_the_report_and_the_published_link(monkeypatch):
    monkeypatch.setattr(stock_details, 'fetch_stock_details', MagicMock(return_value={'A': {'rsi14': 25.0}}))
    monkeypatch.setattr(
        news_scraper, 'fetch_news_bundle',
        MagicMock(return_value={'news': {'A': [{'title': 'Headline', 'snippet': 'An excerpt.'}]}, 'analyst': {'A': []}}))
    monkeypatch.setattr(
        report_publisher, 'publish_report', MagicMock(return_value='https://raw.example/report.json')
    )
    send_report = MagicMock(return_value=True)
    monkeypatch.setattr(yfinance_scraper, 'fetch_stock_data', MagicMock(return_value={'A': _ok('A')}))
    monkeypatch.setattr(fcm_notifier, 'send_report', send_report)

    main.main()

    report = send_report.call_args[0][0]
    assert report['news'] == {'A': [{'title': 'Headline', 'snippet': 'An excerpt.', 'tag': '중립', 'verified': False}]}
    assert report['tags'] == {'A': '중립'}
    assert 'A RSI 25 과매도' in report['flags']
    assert report['data_url'] == 'https://raw.example/report.json'


def _run_with_news(monkeypatch, news, policy=None):
    monkeypatch.setattr(
        news_scraper, 'fetch_news_bundle', MagicMock(return_value={'news': news, 'analyst': {}}))
    monkeypatch.setattr(policy_tracker, 'fetch_policy_news', MagicMock(return_value=policy or []))
    send_report = MagicMock(return_value=True)
    monkeypatch.setattr(yfinance_scraper, 'fetch_stock_data', MagicMock(return_value={'A': _ok('A')}))
    monkeypatch.setattr(fcm_notifier, 'send_report', send_report)
    main.main()
    return send_report.call_args[0][0]


def _news(name, content=True):
    return {'title': name, 'snippet': 'An excerpt.' if content else ''}


def test_news_keeps_only_articles_with_content_and_at_most_three(monkeypatch):
    articles = [_news('a1'), _news('empty1', False), _news('a2'), _news('a3'), _news('a4'), _news('empty2', False)]
    report = _run_with_news(monkeypatch, {'A': articles})
    assert [a['title'] for a in report['news']['A']] == ['a1', 'a2', 'a3']


def test_a_ticker_whose_articles_all_lack_content_shows_none(monkeypatch):
    report = _run_with_news(monkeypatch, {'A': [_news('empty1', False), _news('empty2', False)]})
    assert report['news']['A'] == []


def test_policy_articles_without_content_are_dropped_and_empty_searches_vanish(monkeypatch):
    policy = [
        {'query': 'kept', 'articles': [_news('p1'), _news('e1', False), _news('p2'), _news('p3'), _news('p4')]},
        {'query': 'dropped', 'articles': [_news('e2', False)]},
    ]
    report = _run_with_news(monkeypatch, {'A': []}, policy)
    assert [g['query'] for g in report['policy']] == ['kept']
    assert [a['title'] for a in report['policy'][0]['articles']] == ['p1', 'p2', 'p3']


def test_each_group_gets_one_merged_summary_and_no_article_keeps_its_own(monkeypatch):
    policy = [{'query': 'bill', 'articles': [_news('p1'), _news('p2')]}]
    report = _run_with_news(monkeypatch, {'A': [_news('a1'), _news('a2'), _news('a3')]}, policy)
    digests = report['digests']
    assert set(digests['news']) == {'A'} and digests['news']['A']['count'] == 3
    assert set(digests['policy']) == {'bill'} and digests['policy']['bill']['count'] == 2
    assert digests['reports'] == {}
    assert all('summary' not in a and 'opinion' not in a for a in report['news']['A'])
    assert all('summary' not in a and 'opinion' not in a for a in report['policy'][0]['articles'])


def test_one_ai_call_per_group_not_per_article(monkeypatch):
    ai = MagicMock(return_value='{"lines": ["첫째 줄", "둘째 줄"], "tone": "호재", "opinion": "의견"}')
    monkeypatch.setattr(summarizer, 'ai_text', ai)
    policy = [{'query': 'bill', 'articles': [_news('p1'), _news('p2')]}]
    report = _run_with_news(monkeypatch, {'A': [_news('a1'), _news('a2'), _news('a3')]}, policy)
    assert ai.call_count == 2                          # the ticker's articles together + the policy search together
    assert report['digests']['news']['A']['summary'] == '• 첫째 줄\n• 둘째 줄'
    assert report['digests']['news']['A']['opinion'] == '의견'
    assert report['tags']['A'] == '호재'               # the group's tone is what tags the ticker's news


def test_a_failing_digest_step_does_not_stop_the_report(monkeypatch):
    monkeypatch.setattr(summarizer, 'add_digests', MagicMock(side_effect=RuntimeError('boom')))
    report = _run_with_news(monkeypatch, {'A': [_news('a1')]})
    assert report['digests'] == {'news': {}, 'reports': {}, 'policy': {}}


def test_price_and_per_history_reaches_the_report(monkeypatch):
    ticker = main.STOCKS_TO_TRACK[0]    # the data-quality section is built per watchlist ticker
    history = {ticker: {'d': ['2026-01-02', '2026-01-09'], 'p': [10.0, 11.0], 'pe': [None, 20.0]}}
    monkeypatch.setattr(valuation_history, 'fetch_valuation_history', MagicMock(return_value=history))
    send_report = MagicMock(return_value=True)
    monkeypatch.setattr(yfinance_scraper, 'fetch_stock_data', MagicMock(return_value={ticker: _ok(ticker)}))
    monkeypatch.setattr(fcm_notifier, 'send_report', send_report)

    main.main()

    report = send_report.call_args[0][0]
    assert report['valuation_history'] == history
    assert '주가·PER 이력' not in report['data_quality'][ticker]['missing']
    others = [t for t in main.STOCKS_TO_TRACK if t != ticker]
    assert all('주가·PER 이력' in report['data_quality'][t]['missing'] for t in others)


def test_build_report_covers_only_the_requested_tickers(monkeypatch):
    fetch = MagicMock(return_value={'ZZZ': _ok('ZZZ')})
    monkeypatch.setattr(yfinance_scraper, 'fetch_stock_data', fetch)
    monkeypatch.setattr(main, 'USER_EVENTS', [
        {'date': '2099-01-01', 'label': 'general', 'tickers': []},
        {'date': '2099-01-01', 'label': 'other ticker', 'tickers': ['BE']},
        {'date': '2099-01-01', 'label': 'requested ticker', 'tickers': ['ZZZ']},
    ])
    build_calendar = MagicMock(return_value=[])
    monkeypatch.setattr('processors.calendar_events.build_calendar', build_calendar)

    report = main.build_report(['ZZZ'])

    fetch.assert_called_once_with(['ZZZ'])
    assert list(report['data_quality']) == ['ZZZ']
    assert [e['label'] for e in build_calendar.call_args.args[2]] == ['general', 'requested ticker']
