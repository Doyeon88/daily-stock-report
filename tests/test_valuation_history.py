"""
Tests for the 5-year price and PER history: weekly closes, TTM EPS without look-ahead, the PER gaps (loss, no EPS,
runaway values) and the report payload. Yahoo is never called.
"""

import json
from datetime import date, datetime
from unittest.mock import MagicMock

import pandas as pd
import pytest

from processors.report_payload import build_full_payload
from scrapers import valuation_history as vh


def _quarters(*eps_values, start=date(2024, 1, 31)):
    """(report day, EPS) pairs, one per ~91 days"""
    return [(date.fromordinal(start.toordinal() + 91 * i), eps) for i, eps in enumerate(eps_values)]


def _daily(start, days, price=10.0):
    return [(date.fromordinal(start.toordinal() + i), price + i * 0.01) for i in range(days)]


# ---------- weekly closes ----------

def test_weekly_closes_keep_the_last_trading_day_of_each_week():
    daily = [(date(2026, 1, 5), 1.0), (date(2026, 1, 9), 2.0), (date(2026, 1, 12), 3.0), (date(2026, 1, 14), 4.0)]
    assert vh.weekly_closes(daily) == [(date(2026, 1, 9), 2.0), (date(2026, 1, 14), 4.0)]


def test_weekly_closes_of_nothing_is_empty():
    assert vh.weekly_closes([]) == []


# ---------- TTM EPS ----------

def test_ttm_eps_needs_four_quarters_and_sums_the_latest_four():
    records = _quarters(0.1, 0.2, 0.3, 0.4, 0.5)
    series = vh.ttm_eps_series(records)
    assert [eps for _, eps in series] == [1.0, 1.4]
    assert series[0][0] == records[3][0]            # known from the 4th report, not earlier


def test_ttm_eps_ignores_input_order():
    records = _quarters(0.1, 0.2, 0.3, 0.4)
    assert vh.ttm_eps_series(list(reversed(records))) == vh.ttm_eps_series(records)


def test_ttm_eps_skips_a_window_with_a_missing_quarter():
    records = _quarters(0.1, 0.2, 0.3, 0.4)
    gap = [records[0], records[1], records[2], (date.fromordinal(records[3][0].toordinal() + 91), 0.4)]
    assert vh.ttm_eps_series(gap) == []             # 4 reports spanning 5 quarters is not a trailing year


# ---------- the history ----------

def test_per_uses_only_eps_that_was_public_at_the_time():
    records = _quarters(1.0, 1.0, 1.0, 1.0)         # TTM EPS 4.0 from the 4th report (2024-10-30)
    after = records[3][0]
    # one close in the week before the report (EPS not public yet), one on the report day, one a week later
    closes = [(date.fromordinal(after.toordinal() - 8), 40.0), (after, 40.0), (date.fromordinal(after.toordinal() + 7), 40.0)]
    result = vh.parse_valuation_history(closes, records)
    assert result['pe'] == [None, 10.0, 10.0]
    assert result['no_eps_weeks'] == 1 and result['pe_weeks'] == 2


def test_per_changes_in_steps_when_new_eps_arrives():
    records = _quarters(1.0, 1.0, 1.0, 1.0, 2.0)    # TTM 4.0, then 5.0
    first, second = vh.ttm_eps_series(records)
    closes = [(first[0], 50.0), (second[0], 50.0)]
    result = vh.parse_valuation_history(closes, records)
    assert result['pe'] == [12.5, 10.0]


def test_loss_making_stretch_has_no_per_and_is_counted():
    records = _quarters(-0.5, -0.5, -0.5, -0.5, 0.0)
    closes = [(vh.ttm_eps_series(records)[0][0], 5.0)]
    result = vh.parse_valuation_history(closes, records)
    assert result['pe'] == [None] and result['loss_weeks'] == 1
    assert result['latest_pe'] is None and result['median_pe'] is None and result['pe_percentile'] is None


def test_runaway_per_is_left_out_and_counted():
    records = _quarters(0.001, 0.001, 0.001, 0.001)   # TTM EPS 0.004 -> PER 2500 at $10
    closes = [(records[3][0], 10.0)]
    result = vh.parse_valuation_history(closes, records)
    assert result['pe'] == [None] and result['capped_weeks'] == 1


def test_without_any_eps_the_price_is_still_returned():
    closes = _daily(date(2026, 1, 5), 20)
    result = vh.parse_valuation_history(closes, [])
    assert len(result['p']) == len(result['d']) == len(result['pe']) == 3
    assert set(result['pe']) == {None}
    assert result['quarters'] == 0 and result['latest_pe'] is None


def test_no_price_gives_none():
    assert vh.parse_valuation_history([], _quarters(1, 1, 1, 1)) is None


def test_latest_median_and_percentile():
    records = _quarters(1.0, 1.0, 1.0, 1.0)         # TTM EPS 4.0
    start = records[3][0]
    prices = [80.0, 40.0, 20.0, 60.0]               # PER 20, 10, 5, 15 -> the latest (15) is above 2 of 4
    closes = [(date.fromordinal(start.toordinal() + 7 * i), p) for i, p in enumerate(prices)]
    result = vh.parse_valuation_history(closes, records)
    assert result['latest_pe'] == 15.0
    assert result['median_pe'] == 12.5
    assert result['pe_percentile'] == 75            # 3 of the 4 weeks are at or below 15x


# ---------- fetching (yfinance mocked) ----------

def _frame(rows):
    index = pd.DatetimeIndex([r[0] for r in rows], tz='America/New_York')
    return pd.DataFrame({'Reported EPS': [r[1] for r in rows]}, index=index)


def test_eps_records_skip_upcoming_rows_and_count_after_close_results_on_the_next_day():
    frame = _frame([
        (datetime(2026, 5, 7, 16, 5), 0.50),        # after the close -> priced in on 05-08
        (datetime(2026, 2, 5, 7, 0), 0.40),         # before the open -> same day
        (datetime(2026, 8, 6, 16, 5), float('nan')),  # upcoming
    ])
    assert vh._eps_records(frame) == [(date(2026, 2, 5), 0.40), (date(2026, 5, 8), 0.50)]


def _install_ticker(monkeypatch, history, earnings):
    stock = MagicMock()
    stock.history.return_value = history
    if isinstance(earnings, Exception):
        stock.get_earnings_dates.side_effect = earnings
    else:
        stock.get_earnings_dates.return_value = earnings
    monkeypatch.setattr(vh.yf, 'Ticker', MagicMock(return_value=stock))
    monkeypatch.setattr('scrapers.retry.time.sleep', lambda s: None)
    return stock


def _history(days=30, price=10.0):
    index = pd.date_range('2026-01-05', periods=days, freq='B', tz='America/New_York')
    return pd.DataFrame({'Close': [price + i * 0.1 for i in range(days)]}, index=index)


def test_fetch_builds_the_history_and_asks_for_unadjusted_closes(monkeypatch):
    earnings = _frame([(datetime(2025, m, 10, 7, 0), 1.0) for m in (2, 5, 8, 11)])
    stock = _install_ticker(monkeypatch, _history(), earnings)
    result = vh.fetch_valuation_history(['A'])
    assert set(result) == {'A'} and result['A']['latest_pe'] is not None
    assert stock.history.call_args.kwargs == {'period': '5y', 'interval': '1d', 'auto_adjust': False}


def test_fetch_keeps_the_price_when_eps_cannot_be_read(monkeypatch):
    _install_ticker(monkeypatch, _history(), RuntimeError('yahoo said no'))
    result = vh.fetch_valuation_history(['A'])
    assert result['A']['quarters'] == 0 and set(result['A']['pe']) == {None} and result['A']['p']


def test_fetch_leaves_out_a_ticker_without_a_price(monkeypatch):
    _install_ticker(monkeypatch, pd.DataFrame({'Close': []}), _frame([]))
    assert vh.fetch_valuation_history(['A']) == {}


def test_fetch_leaves_out_a_ticker_whose_price_fails(monkeypatch):
    stock = _install_ticker(monkeypatch, _history(), _frame([]))
    stock.history.side_effect = RuntimeError('network error')
    assert vh.fetch_valuation_history(['A']) == {}


# ---------- payload ----------

def test_full_payload_carries_the_history_and_stays_compact():
    closes = _daily(date(2021, 11, 29), 5 * 365)
    entry = vh.parse_valuation_history(closes, _quarters(*([0.5] * 24), start=date(2021, 1, 31)))
    payload = build_full_payload({'valuation_history': {'A': entry}})
    assert payload['valuation_history'] == {'A': entry}
    size = len(json.dumps(payload, ensure_ascii=False, separators=(',', ':')).encode('utf-8'))
    assert 250 <= len(entry['d']) <= 270
    assert size < 15_000                             # one ticker, about 5 years of weekly points


def test_payload_without_history_is_an_empty_mapping():
    assert build_full_payload({})['valuation_history'] == {}


@pytest.mark.parametrize('limit, years', [(vh.EARNINGS_LIMIT, vh.YEARS)])
def test_earnings_limit_covers_the_window_plus_the_ttm_warmup(limit, years):
    assert limit >= years * 4 + (vh.TTM_QUARTERS - 1)
