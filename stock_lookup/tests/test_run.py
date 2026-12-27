"""
Tests for the stock lookup app's run: the typed tickers are validated (they come from a web form),
the report is built for them and published under the request id.
"""

from unittest.mock import MagicMock

import pytest

import config
from stock_lookup import __main__ as app, tickers as ticker_input


@pytest.fixture(autouse=True)
def restore_ticker_settings():
    names, competitors = dict(config.STOCK_NAMES), {t: list(p) for t, p in config.COMPETITOR_MAP.items()}
    yield
    config.STOCK_NAMES.clear()
    config.STOCK_NAMES.update(names)
    config.COMPETITOR_MAP.clear()
    config.COMPETITOR_MAP.update(competitors)


def test_tickers_are_upper_cased_and_de_duplicated():
    assert ticker_input.parse_tickers(' be, nvda  NVDA,005930.ks ^gspc ') == ['BE', 'NVDA', '005930.KS', '^GSPC']


@pytest.mark.parametrize('text', ['', ' , ', 'BE; rm -rf', 'BE,$(id)', 'A' * 20, ', '.join(f'T{i}' for i in range(11))])
def test_bad_ticker_input_is_refused(text):
    with pytest.raises(ValueError):
        ticker_input.parse_tickers(text)


@pytest.mark.parametrize('name, expected', [
    ('NVIDIA Corporation', 'NVIDIA'),
    ('Apple Inc.', 'Apple'),
    ('Samsung Electronics Co., Ltd.', 'Samsung Electronics'),
    ('Circle Internet Group', 'Circle Internet Group'),
    ('', ''),
])
def test_company_suffixes_are_dropped_for_news_searches(name, expected):
    assert ticker_input.clean_company_name(name) == expected


def test_watchlist_tickers_keep_their_settings_and_others_get_the_looked_up_name():
    watched = next(iter(ticker_input.WATCHLIST_NAMES))
    ticker_input.apply_tickers([watched, 'ZZZ', 'YYY'], {'ZZZ': 'Zeta'})

    assert config.STOCK_NAMES == {watched: ticker_input.WATCHLIST_NAMES[watched], 'ZZZ': 'Zeta', 'YYY': 'YYY'}
    assert config.COMPETITOR_MAP[watched] == ticker_input.WATCHLIST_COMPETITORS[watched]
    assert config.COMPETITOR_MAP['ZZZ'] == []


def test_run_builds_the_report_for_the_tickers_and_publishes_it_under_the_request_id(monkeypatch):
    report = {'stock_data': {'ZZZ': {}}}
    build = MagicMock(return_value=report)
    publish = MagicMock(return_value='https://raw.example/x.json')
    monkeypatch.setattr(app.builder, 'build_report', build)
    monkeypatch.setattr(app.publisher, 'publish', publish)
    monkeypatch.setattr(ticker_input, 'lookup_names', MagicMock(return_value={'ZZZ': 'Zeta'}))

    assert app.run('zzz', '20261204-abc123') == 0

    build.assert_called_once_with(['ZZZ'])
    assert config.STOCK_NAMES == {'ZZZ': 'Zeta'}
    publish.assert_called_once_with(report, '20261204-abc123')


def test_an_unpublished_result_fails_the_run(monkeypatch):
    monkeypatch.setattr(app.builder, 'build_report', MagicMock(return_value={'stock_data': {'ZZZ': {'error': None}}}))
    monkeypatch.setattr(app.publisher, 'publish', MagicMock(return_value=None))
    monkeypatch.setattr(ticker_input, 'lookup_names', MagicMock(return_value={}))

    assert app.run('ZZZ', '20261204-abc123') == 1


@pytest.mark.parametrize('stock_data', [{}, {'ZZZ': {'error': 'not found'}, 'YYY': {'error': 'not found'}}])
def test_no_price_for_any_ticker_fails_the_run_and_publishes_nothing(monkeypatch, stock_data):
    publish = MagicMock(return_value='https://raw.example/x.json')
    monkeypatch.setattr(app.builder, 'build_report', MagicMock(return_value={'stock_data': stock_data}))
    monkeypatch.setattr(app.publisher, 'publish', publish)
    monkeypatch.setattr(ticker_input, 'lookup_names', MagicMock(return_value={}))

    assert app.run('ZZZ YYY', '20261204-abc123') == 1
    publish.assert_not_called()


@pytest.mark.parametrize('tickers, request_id', [('', '20261204-abc123'), ('ZZZ', '../../main'), ('ZZZ', '')])
def test_bad_input_fails_before_collecting_anything(monkeypatch, tickers, request_id):
    build = MagicMock()
    monkeypatch.setattr(app.builder, 'build_report', build)

    assert app.run(tickers, request_id) == 1
    build.assert_not_called()
