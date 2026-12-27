"""
Tests for the app page's pure functions (docs/lookup/app.js). They run in Node without a browser;
the tests are skipped where Node is not installed.
"""

import json
import os
import shutil
import subprocess

import pytest

APP_JS = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
                      'docs', 'lookup', 'app.js')

pytestmark = pytest.mark.skipif(shutil.which('node') is None, reason='node is not installed')


def _run(expression: str):
    script = f"const a = require({json.dumps(APP_JS)}); process.stdout.write(JSON.stringify({expression}));"
    done = subprocess.run(['node', '-e', script], capture_output=True, text=True, encoding='utf-8', timeout=30)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


def test_tickers_are_parsed_like_the_workflow_does():
    assert _run("a.parseTickers(' be, nvda  NVDA,005930.ks ')") == {'tickers': ['BE', 'NVDA', '005930.KS'], 'error': ''}
    assert _run("a.parseTickers('BE; rm')")['error']
    assert _run("a.parseTickers('  ')")['error']
    assert _run("a.parseTickers(Array.from({length: 11}, (_, i) => 'T' + i).join(','))")['error']


def test_request_id_is_a_valid_file_name():
    request_id = _run("a.newRequestId(new Date(Date.UTC(2026, 11, 4, 1, 2, 3)), () => 0.5)")
    assert request_id == '20261204010203-' + 's' * 6


def test_the_run_of_this_request_is_found_by_its_title():
    runs = [{'id': 1, 'display_title': 'Stock lookup BE (20261204010203-aaaaaa)'},
            {'id': 2, 'display_title': 'Stock lookup BE (20261204010203-bbbbbb)'}]
    assert _run(f"a.findRun({json.dumps(runs)}, '20261204010203-bbbbbb').id") == 2
    assert _run(f"a.findRun({json.dumps(runs)}, '20261204010203-cccccc')") is None


def test_progress_names_the_current_step():
    jobs = [{'steps': [{'name': 'Set up job', 'status': 'completed'},
                       {'name': 'Install dependencies', 'status': 'completed'},
                       {'name': 'Build report', 'status': 'in_progress'},
                       {'name': 'Complete job', 'status': 'queued'}]}]
    assert _run(f"a.describeRun({{status: 'in_progress'}}, {json.dumps(jobs)})") == '실행 중: 데이터 수집·요약 (3/4단계)'
    assert _run("a.describeRun({status: 'queued'}, null)") == 'GitHub에서 실행 대기 중'
    assert _run("a.formatElapsed(83500)") == '1:23'


def test_the_result_opens_in_the_report_page_pinned_to_the_commit():
    url = _run("a.reportPageUrl('abc123', '20261204010203-aaaaaa')")
    assert url == ('../report.html?d=' + 'https%3A%2F%2Fraw.githubusercontent.com%2FDoyeon88%2Fdaily-stock-report%2F'
                   'abc123%2Fresults%2F20261204010203-aaaaaa.json')


@pytest.mark.parametrize('state, expected', [
    ({'token': 't', 'tickers': 'BE', 'pending': {'id': 'x', 'startedAt': 1000}, 'last': None}, 'resume'),
    ({'token': 't', 'tickers': 'BE', 'pending': None, 'last': None}, 'run'),
    ({'token': 't', 'tickers': 'BE', 'pending': None, 'last': {'tickers': 'BE', 'finishedAt': 1000}}, 'idle'),
    ({'token': 't', 'tickers': 'BE', 'pending': None, 'last': {'tickers': 'BE', 'finishedAt': -400000}}, 'run'),
    ({'token': 't', 'tickers': 'BE', 'pending': None, 'last': {'tickers': 'GEV', 'finishedAt': 1000}}, 'run'),
    ({'token': None, 'tickers': 'BE', 'pending': None, 'last': None}, 'idle'),
])
def test_opening_the_page_resumes_or_refreshes(state, expected):
    assert _run(f"a.startupAction({json.dumps(state)}, 2000)") == expected

YAHOO = {'quotes': [
    {'symbol': 'NVDA', 'shortname': 'NVIDIA Corporation', 'quoteType': 'EQUITY', 'exchDisp': 'NASDAQ'},
    {'symbol': 'NVD=F', 'shortname': 'NVIDIA futures', 'quoteType': 'FUTURE'},
    {'symbol': 'NVDL', 'longname': 'GraniteShares 2x Long NVDA', 'quoteType': 'ETF', 'exchDisp': 'NASDAQ'},
    {'symbol': 'NVDA', 'shortname': 'duplicate', 'quoteType': 'EQUITY'},
]}


def test_search_keeps_stocks_and_etfs_once():
    assert _run(f"a.parseSearchResults({json.dumps(YAHOO)})") == [
        {'symbol': 'NVDA', 'name': 'NVIDIA Corporation', 'exchange': 'NASDAQ'},
        {'symbol': 'NVDL', 'name': 'GraniteShares 2x Long NVDA', 'exchange': 'NASDAQ'},
    ]


def test_without_name_search_the_typed_ticker_comes_first_then_known_stocks():
    choices = _run("a.searchChoices('bloom', null, a.DEFAULT_FAVORITES)")
    assert [c['symbol'] for c in choices] == ['BLOOM', 'BE']          # the text as a ticker, then the watchlist match
    assert _run("a.searchChoices('nvda', null, a.DEFAULT_FAVORITES)") == [
        {'symbol': 'NVDA', 'name': '종목코드로 바로 분석', 'exchange': ''}]


@pytest.mark.parametrize('query, first', [('GE', 'GE'), ('ai', 'AI'), ('ON', 'ON'), ('gev', 'GEV'), ('be', 'BE')])
def test_an_exact_ticker_is_the_first_choice_so_enter_analyzes_it(query, first):
    assert _run(f"a.searchChoices({json.dumps(query)}, null, a.DEFAULT_FAVORITES)[0].symbol") == first


def test_name_search_results_come_first_and_no_raw_ticker_row_is_added():
    remote = json.dumps([{'symbol': 'NVDA', 'name': 'NVIDIA Corporation', 'exchange': 'NASDAQ'}])
    assert [c['symbol'] for c in _run(f"a.searchChoices('nvidia', {remote}, a.DEFAULT_FAVORITES)")] == ['NVDA']


def test_an_exact_ticker_in_the_name_search_results_moves_to_the_top():
    remote = json.dumps([{'symbol': 'GEV', 'name': 'GE Vernova', 'exchange': 'NYSE'},
                         {'symbol': 'GE', 'name': 'GE Aerospace', 'exchange': 'NYSE'}])
    assert [c['symbol'] for c in _run(f"a.searchChoices('ge', {remote}, [])")] == ['GE', 'GEV']


def test_several_typed_tickers_become_one_combined_choice():
    assert _run("a.searchChoices('be, nvda', null, [])") == [
        {'symbol': 'BE, NVDA', 'name': '2개 종목 함께 분석', 'exchange': '', 'tickers': ['BE', 'NVDA']}]


def test_hearts_add_and_remove_favorites_up_to_one_run():
    added = _run("a.toggleFavorite([{symbol: 'BE', name: 'Bloom'}], {symbol: 'NVDA', name: 'NVIDIA'})")
    assert added == {'favorites': [{'symbol': 'BE', 'name': 'Bloom'}, {'symbol': 'NVDA', 'name': 'NVIDIA'}], 'error': ''}
    assert _run("a.toggleFavorite([{symbol: 'BE', name: 'Bloom'}], {symbol: 'BE'})") == {'favorites': [], 'error': ''}
    full = _run("a.toggleFavorite(a.DEFAULT_FAVORITES, {symbol: 'NVDA', name: 'NVIDIA'})")
    assert full['error'] and len(full['favorites']) == 10
    assert _run("a.favoritesText(a.DEFAULT_FAVORITES.slice(0, 2))") == 'BE, EROC'
