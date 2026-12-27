"""
Tests for ondemand.py: the ticker app's run builds the daily report for the typed tickers and stores it
under ondemand/<request id>.json. The input comes from a web form, so it is validated.
"""

from unittest.mock import MagicMock

import pytest

import config
import ondemand


@pytest.fixture(autouse=True)
def restore_ticker_settings():
    names, competitors = dict(config.STOCK_NAMES), {t: list(p) for t, p in config.COMPETITOR_MAP.items()}
    yield
    config.STOCK_NAMES.clear()
    config.STOCK_NAMES.update(names)
    config.COMPETITOR_MAP.clear()
    config.COMPETITOR_MAP.update(competitors)


def test_tickers_are_upper_cased_and_de_duplicated():
    assert ondemand.parse_tickers(' be, nvda  NVDA,005930.ks ^gspc ') == ['BE', 'NVDA', '005930.KS', '^GSPC']


@pytest.mark.parametrize('text', ['', ' , ', 'BE; rm -rf', 'BE,$(id)', 'A' * 20, ', '.join(f'T{i}' for i in range(11))])
def test_bad_ticker_input_is_refused(text):
    with pytest.raises(ValueError):
        ondemand.parse_tickers(text)


@pytest.mark.parametrize('name, expected', [
    ('NVIDIA Corporation', 'NVIDIA'),
    ('Apple Inc.', 'Apple'),
    ('Samsung Electronics Co., Ltd.', 'Samsung Electronics'),
    ('Circle Internet Group', 'Circle Internet Group'),
    ('', ''),
])
def test_company_suffixes_are_dropped_for_news_searches(name, expected):
    assert ondemand.clean_company_name(name) == expected


def test_use_tickers_keeps_watchlist_settings_and_fills_in_the_rest():
    watched = config.STOCKS_TO_TRACK[0]
    config.use_tickers([watched, 'ZZZ', 'YYY'], {'ZZZ': 'Zeta'})

    assert config.STOCK_NAMES == {watched: config.WATCHLIST_NAMES[watched], 'ZZZ': 'Zeta', 'YYY': 'YYY'}
    assert set(config.COMPETITOR_MAP) == {watched, 'ZZZ', 'YYY'}
    assert config.COMPETITOR_MAP['ZZZ'] == []


def test_run_builds_the_report_for_the_tickers_and_publishes_it_under_the_request_id(monkeypatch):
    from notifications import report_publisher
    report = {'stock_data': {'ZZZ': {}}}
    build = MagicMock(return_value=report)
    publish = MagicMock(return_value='https://raw.example/x.json')
    monkeypatch.setattr(ondemand.daily, 'build_report', build)
    monkeypatch.setattr(report_publisher, 'publish_report', publish)
    monkeypatch.setattr(ondemand, 'lookup_names', MagicMock(return_value={'ZZZ': 'Zeta'}))

    assert ondemand.run('zzz', '20261204-abc123') == 0

    build.assert_called_once_with(['ZZZ'])
    assert config.STOCK_NAMES == {'ZZZ': 'Zeta'}
    publish.assert_called_once_with(report, path='ondemand/20261204-abc123.json')


def test_publishing_is_retried_and_a_final_failure_fails_the_run(monkeypatch):
    from notifications import report_publisher
    publish = MagicMock(return_value=None)
    monkeypatch.setattr(ondemand.daily, 'build_report', MagicMock(return_value={}))
    monkeypatch.setattr(report_publisher, 'publish_report', publish)
    monkeypatch.setattr(ondemand, 'lookup_names', MagicMock(return_value={}))
    monkeypatch.setattr(ondemand.time, 'sleep', MagicMock())

    assert ondemand.run('ZZZ', '20261204-abc123') == 1
    assert publish.call_count == ondemand.PUBLISH_ATTEMPTS


@pytest.mark.parametrize('tickers, request_id', [('', '20261204-abc123'), ('ZZZ', '../../main'), ('ZZZ', '')])
def test_bad_input_fails_before_collecting_anything(monkeypatch, tickers, request_id):
    build = MagicMock()
    monkeypatch.setattr(ondemand.daily, 'build_report', build)

    assert ondemand.run(tickers, request_id) == 1
    build.assert_not_called()
