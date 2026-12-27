"""
Tests for the ticker app page's pure functions (docs/app.js). They run in Node without a browser;
the tests are skipped where Node is not installed.
"""

import json
import os
import shutil
import subprocess

import pytest

APP_JS = os.path.join(os.path.dirname(os.path.dirname(__file__)), 'docs', 'app.js')

pytestmark = pytest.mark.skipif(shutil.which('node') is None, reason='node is not installed')


def _run(expression: str):
    script = f"const a = require({json.dumps(APP_JS)}); process.stdout.write(JSON.stringify({expression}));"
    done = subprocess.run(['node', '-e', script], capture_output=True, text=True, timeout=30)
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
    runs = [{'id': 1, 'display_title': 'On-demand BE (20261204010203-aaaaaa)'},
            {'id': 2, 'display_title': 'On-demand BE (20261204010203-bbbbbb)'}]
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
    assert url == ('report.html?d=' + 'https%3A%2F%2Fraw.githubusercontent.com%2FDoyeon88%2Fdaily-stock-report%2F'
                   'abc123%2Fondemand%2F20261204010203-aaaaaa.json')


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
