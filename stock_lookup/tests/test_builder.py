"""
Tests for stock_lookup/builder.py: the report covers only the typed tickers and a failing source only drops its part.
No test here touches the network.
"""

from unittest.mock import MagicMock

import pytest

from scrapers import (
    analyst_changes, competitor_scraper, consensus, dilution, earnings_history, headlines, insiders, institutional,
    news_scraper, options_activity, policy_tracker, price_history, sec_filings, stock_details, summarizer,
    valuation_history, yfinance_scraper
)
from stock_lookup import builder

COLLECTORS = (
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
    (summarizer, 'add_key_points', {}),
    (summarizer, 'add_section_opinions', {}),
    (earnings_history, 'fetch_earnings_history', {}),
    (insiders, 'fetch_insider_activity', {}),
    (dilution, 'fetch_dilution', {}),
    (options_activity, 'fetch_options', {}),
    (price_history, 'fetch_price_history', {}),
    (valuation_history, 'fetch_valuation_history', {}),
)


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    for module, name, empty in COLLECTORS:
        monkeypatch.setattr(module, name, MagicMock(return_value=empty))
    monkeypatch.setattr(summarizer, 'fetch_article_text', MagicMock(return_value=''))
    monkeypatch.setattr(summarizer, 'fetch_page_description', MagicMock(return_value=''))
    monkeypatch.setattr(summarizer, 'ai_text', MagicMock(return_value=None))
    monkeypatch.setattr(yfinance_scraper, 'fetch_stock_data', MagicMock(return_value={'ZZZ': {
        'ticker': 'ZZZ', 'price': 10.0, 'previous_close': 9.0, 'change': 1.0, 'change_percent': 11.11,
        'volume': 100, 'error': None}}))


def test_the_report_covers_only_the_typed_tickers():
    report = builder.build_report(['ZZZ'])

    yfinance_scraper.fetch_stock_data.assert_called_once_with(['ZZZ'])
    assert list(report['stock_data']) == ['ZZZ']
    assert list(report['data_quality']) == ['ZZZ']
    assert report.get('portfolio') is None and report.get('portfolio_public') is None


def test_only_general_events_and_those_of_the_typed_tickers_are_kept():
    events = [{'label': 'general', 'tickers': []}, {'label': 'other', 'tickers': ['BE']},
              {'label': 'typed', 'tickers': ['ZZZ', 'BE']}]
    assert [e['label'] for e in builder.events_for(['ZZZ'], events)] == ['general', 'typed']


@pytest.mark.parametrize('module, name', [(m, n) for m, n, _ in COLLECTORS])
def test_a_failing_source_does_not_stop_the_report(monkeypatch, module, name):
    monkeypatch.setattr(module, name, MagicMock(side_effect=RuntimeError('source down')))

    report = builder.build_report(['ZZZ'])

    assert report['stock_data']['ZZZ']['price'] == 10.0
