"""
Tests for stock_lookup/publisher.py: results go to the app's own branch (created on first use), never to the
daily report's branch, and every commit skips CI.
"""

import base64
import json
from unittest.mock import MagicMock

import pytest

from stock_lookup import publisher

REPORT = {'timestamp': '2026-12-04T13:00:00+09:00', 'flags': [],
          'stock_data': {'NVDA': {'price': 150.0, 'previous_close': 149.0, 'change': 1.0,
                                  'change_percent': 0.67, 'volume': 10, 'error': None}}}


def _response(status=200, body=None):
    response = MagicMock(status_code=status)
    response.json.return_value = body or {}
    if status >= 400 and status != 404:
        response.raise_for_status.side_effect = RuntimeError(f'HTTP {status}')
    return response


@pytest.fixture
def github(monkeypatch):
    monkeypatch.setenv('GITHUB_TOKEN', 'ghs_token')
    monkeypatch.setenv('GITHUB_REPOSITORY', 'owner/repo')
    monkeypatch.setattr(publisher.time, 'sleep', MagicMock())
    calls = {'get': MagicMock(return_value=_response(200)),
             'post': MagicMock(side_effect=[_response(201, {'sha': 'tree1'}), _response(201, {'sha': 'commit1'}),
                                            _response(201)]),
             'put': MagicMock(return_value=_response(201, {'commit': {'sha': 'abc1234def'}}))}
    for name, mock in calls.items():
        monkeypatch.setattr(publisher.requests, name, mock)
    return calls


def test_result_is_committed_to_the_lookup_branch_and_pinned_to_the_commit(github):
    url = publisher.publish(REPORT, '20261204-abc123')

    assert url == 'https://raw.githubusercontent.com/owner/repo/abc1234def/results/20261204-abc123.json'
    put = github['put'].call_args
    assert put.args[0] == 'https://api.github.com/repos/owner/repo/contents/results/20261204-abc123.json'
    assert put.kwargs['json']['branch'] == 'lookup-data'
    assert put.kwargs['json']['message'].endswith('[skip ci]')
    payload = json.loads(base64.b64decode(put.kwargs['json']['content']).decode('utf-8'))
    assert payload['v'] == 2 and payload['s'][0][0] == 'NVDA' and payload['portfolio'] is None
    github['post'].assert_not_called()   # the branch exists: nothing to create


def test_a_missing_branch_is_created_as_its_own_history(github):
    github['get'].return_value = _response(404)

    assert publisher.publish(REPORT, '20261204-abc123')

    tree, commit, ref = (c.args[0].rsplit('/', 1)[1] for c in github['post'].call_args_list)
    assert (tree, commit, ref) == ('trees', 'commits', 'refs')
    commit_body = github['post'].call_args_list[1].kwargs['json']
    assert commit_body['parents'] == [] and commit_body['message'].endswith('[skip ci]')
    assert github['post'].call_args_list[2].kwargs['json'] == {'ref': 'refs/heads/lookup-data', 'sha': 'commit1'}


def test_a_failed_commit_is_retried_then_gives_none(github):
    github['put'].side_effect = RuntimeError('409 conflict')

    assert publisher.publish(REPORT, '20261204-abc123') is None
    assert github['put'].call_count == publisher.ATTEMPTS


def test_nothing_is_published_without_credentials(monkeypatch):
    monkeypatch.delenv('GITHUB_TOKEN', raising=False)
    monkeypatch.delenv('GITHUB_REPOSITORY', raising=False)
    put = MagicMock()
    monkeypatch.setattr(publisher.requests, 'put', put)

    assert publisher.publish(REPORT, '20261204-abc123') is None
    put.assert_not_called()
