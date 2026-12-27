"""
Checks on the app files that need no browser: the default favorites follow the daily report's watchlist,
the icons the manifest names exist, and build_web.py collects the screens the Android/Windows apps load.
"""

import json
import os
import re
import shutil
import struct
import sys
import tempfile

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
LOOKUP = os.path.join(ROOT, 'docs', 'lookup')
sys.path.insert(0, os.path.join(ROOT, 'lookup_app'))

import build_web  # noqa: E402


def _read(*parts):
    with open(os.path.join(ROOT, *parts), encoding='utf-8') as f:
        return f.read()


def test_default_favorites_are_the_watchlist_tickers():
    block = re.search(r'const DEFAULT_FAVORITES = \[(.*?)\];', _read('docs', 'lookup', 'app.js'), re.S).group(1)
    favorites = re.findall(r"\{ symbol: '([^']+)', name: '([^']+)' \}", block)
    watchlist = json.loads(_read('watchlist.json'))['tickers']
    assert favorites == [(t['symbol'], t['name']) for t in watchlist]


def test_manifest_icons_exist_with_their_sizes():
    manifest = json.loads(_read('docs', 'lookup', 'manifest.webmanifest'))
    for icon in manifest['icons']:
        with open(os.path.join(LOOKUP, icon['src']), 'rb') as f:
            head = f.read(24)
        assert head[:8] == b'\x89PNG\r\n\x1a\n'
        width, height = struct.unpack('>II', head[16:24])
        assert f'{width}x{height}' == icon['sizes']


def test_build_web_collects_the_app_and_report_screens():
    work = tempfile.mkdtemp(dir=os.path.join(ROOT, 'lookup_app'))
    try:
        target = os.path.join(work, 'www')
        build_web.build(target)
        for path in ('index.html', 'report.html', 'report.js', 'lookup/index.html', 'lookup/app.js',
                     'lookup/manifest.webmanifest', 'lookup/icon-512.png'):
            assert os.path.isfile(os.path.join(target, path)), path
        assert 'lookup/index.html' in open(os.path.join(target, 'index.html'), encoding='utf-8').read()
    finally:
        shutil.rmtree(work)


@pytest.mark.parametrize('target', [os.path.join(ROOT, 'docs'), os.path.join(ROOT, 'www'),
                                    os.path.join(ROOT, 'lookup_app', 'mobile')])
def test_build_web_refuses_folders_it_must_not_wipe(target):
    with pytest.raises(ValueError):
        build_web.build(target)
