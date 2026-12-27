"""
결과 저장: 이 앱 전용 브랜치(lookup-data)에 results/<요청 ID>.json으로 커밋한다.

매일 리포트의 report-data 브랜치와 섞이지 않게 브랜치를 따로 쓰고, 없으면 처음 저장할 때 빈 브랜치로 만든다.
커밋 메시지에 [skip ci]를 붙여 테스트·Pages 배포를 일으키지 않는다.
"""

import base64
import json
import logging
import os
import time
from typing import Dict, Optional

import requests

from processors.report_payload import build_full_payload

logger = logging.getLogger(__name__)

API = 'https://api.github.com'
REQUEST_TIMEOUT = 20
ATTEMPTS = 3
RETRY_DELAY = 3
DATA_BRANCH = (os.getenv('LOOKUP_DATA_BRANCH') or '').strip() or 'lookup-data'
BRANCH_README = '종목 조회 앱(docs/lookup/)의 결과 저장용 브랜치입니다. results/<요청 ID>.json, stock_lookup/publisher.py가 커밋합니다.\n'


def _headers(token: str) -> Dict[str, str]:
    return {'Authorization': f'Bearer {token}', 'Accept': 'application/vnd.github+json',
            'X-GitHub-Api-Version': '2022-11-28'}


def ensure_branch(repo: str, token: str, branch: str = DATA_BRANCH) -> None:
    """Create the data branch as a new, unrelated history (only a README) if it does not exist yet"""
    base = f'{API}/repos/{repo}/git'
    response = requests.get(f'{base}/ref/heads/{branch}', headers=_headers(token), timeout=REQUEST_TIMEOUT)
    if response.status_code == 200:
        return
    if response.status_code != 404:
        response.raise_for_status()

    def post(path, body):
        r = requests.post(f'{base}/{path}', headers=_headers(token), json=body, timeout=REQUEST_TIMEOUT)
        return r

    tree = post('trees', {'tree': [{'path': 'README.md', 'mode': '100644', 'type': 'blob', 'content': BRANCH_README}]})
    tree.raise_for_status()
    commit = post('commits', {'message': f'Start {branch} [skip ci]', 'tree': tree.json()['sha'], 'parents': []})
    commit.raise_for_status()
    ref = post('refs', {'ref': f'refs/heads/{branch}', 'sha': commit.json()['sha']})
    if ref.status_code == 422:   # another run created it in the meantime
        return
    ref.raise_for_status()
    logger.info(f"Created data branch '{branch}'")


def _put(repo: str, token: str, path: str, content: bytes, message: str) -> str:
    response = requests.put(
        f'{API}/repos/{repo}/contents/{path}', headers=_headers(token),
        json={'message': message, 'content': base64.b64encode(content).decode('ascii'), 'branch': DATA_BRANCH},
        timeout=REQUEST_TIMEOUT,
    )
    response.raise_for_status()
    return response.json()['commit']['sha']


def publish(report: Dict, request_id: str) -> Optional[str]:
    """
    Commit the report as results/<request id>.json on the data branch

    Returns:
        str: raw URL pinned to the commit (the app opens it in docs/report.html), None if publishing failed
    """
    token = (os.getenv('GITHUB_TOKEN') or '').strip()
    repo = (os.getenv('GITHUB_REPOSITORY') or '').strip()
    if not token or not repo:
        logger.error("Result not published: GITHUB_TOKEN / GITHUB_REPOSITORY are not set")
        return None

    path = f'results/{request_id}.json'
    content = json.dumps(build_full_payload(report), ensure_ascii=False, separators=(',', ':')).encode('utf-8')
    for attempt in range(1, ATTEMPTS + 1):
        try:
            ensure_branch(repo, token)
            sha = _put(repo, token, path, content, f'Stock lookup {request_id} [skip ci]')
            logger.info(f"Result published: {path} @ {sha[:7]}")
            return f'https://raw.githubusercontent.com/{repo}/{sha}/{path}'
        except Exception as e:
            # 다른 실행이 같은 브랜치에 동시에 커밋하면 충돌(409)이 날 수 있어 몇 번 다시 시도한다
            logger.warning(f"Publishing failed (attempt {attempt}/{ATTEMPTS}): {e}")
            if attempt < ATTEMPTS:
                time.sleep(RETRY_DELAY)
    return None
