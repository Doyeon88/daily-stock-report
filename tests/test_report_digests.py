"""
Tests for how the report page (docs/report.js) shows the merged summaries: one summary block per group with the
links collected below it, and the old per-article layout for reports saved before digests existed.
The page is rendered in Node with a minimal fake DOM; the tests are skipped where Node is not installed.
"""

import json
import os
import shutil
import subprocess

import pytest

REPORT_JS = os.path.join(os.path.dirname(os.path.dirname(__file__)), 'docs', 'report.js')

pytestmark = pytest.mark.skipif(shutil.which('node') is None, reason='node is not installed')

# A minimal DOM: elements remember their children, text and link target
PRELUDE = r"""
const r = require(%s);
function mk(tag) {
  return { tag, children: [], className: '', hidden: false, textContent: '', innerHTML: '', style: {}, attrs: {}, href: '',
           appendChild(c) { this.children.push(c); return c; },
           setAttribute(k, v) { this.attrs[k] = v; }, addEventListener() {} };
}
const ids = {};
const doc = { getElementById(id) { return ids[id] || (ids[id] = mk('div')); }, createElement: mk };
function walk(el, fn) { fn(el); for (const c of el.children) walk(c, fn); }
function all(el) { const out = []; walk(el, (e) => out.push(e)); return out; }
function text(el) { return all(el).map((e) => e.textContent).filter(Boolean).join(' | '); }
""" % json.dumps(REPORT_JS)


def _run(body: str):
    done = subprocess.run(['node', '-e', PRELUDE + body], capture_output=True, text=True, encoding='utf-8', timeout=30)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


def _article(title, url=None, **extra):
    return dict({'title': title, 'source': 'Reuters', 'published': '2026-11-29T20:00:00+00:00',
                 'url': url or f'https://news.example/{title}', 'snippet': 'An excerpt.'}, **extra)


def _digest(count=3, **extra):
    return dict({'summary': '• 첫째 줄\n• 둘째 줄', 'tone': '호재', 'opinion': '앞으로 좋아 보인다.', 'source': 'ai',
                 'count': count, 'bodies': 2}, **extra)


def _render(data):
    base = {'t': '2026-11-30T06:30:00+09:00', 's': [['A', 10, 9, 1, 11.1, 100, None]], 'g': []}
    return _run(f"""
      const data = Object.assign({json.dumps(base)}, {json.dumps(data)});
      r.renderReport(doc, data);
      const card = ids.cards.children[0];
      const blocks = all(card);
      const headings = blocks.filter((e) => e.tag === 'h3').map((e) => e.textContent);
      const anchors = blocks.filter((e) => e.tag === 'a').map((e) => ({{ text: e.textContent, href: e.href }}));
      const order = blocks.map((e) => e.className).filter((c) => ['digest', 'links-title', 'links', 'opinion'].includes(c));
      process.stdout.write(JSON.stringify({{
        headings, anchors, order, text: text(card),
        policy: ids['policy-list'] ? text(ids['policy-list']) : '',
        policyAnchors: ids['policy-list'] ? all(ids['policy-list']).filter((e) => e.tag === 'a').map((e) => e.href) : [],
        policyOrder: ids['policy-list'] ? all(ids['policy-list']).map((e) => e.className)
                                              .filter((c) => ['summary', 'meta', 'opinion', 'links-title', 'links'].includes(c)) : [],
      }}));
    """)


# ---------- pure helpers ----------

def test_a_digest_is_labelled_with_how_many_articles_it_merges_and_what_it_is_based_on():
    ai = _run(f"process.stdout.write(JSON.stringify(r.formatDigest({json.dumps(_digest())})))")
    assert ai == {'summary': '• 첫째 줄\n• 둘째 줄', 'tone': '호재', 'opinion': '앞으로 좋아 보인다.',
                  'label': '기사 3건을 합쳐 요약 · AI 종합 요약(본문 2건 포함) · ?미검증'}
    excerpt = _run(f"process.stdout.write(JSON.stringify(r.formatDigest({json.dumps(_digest(bodies=0, tone=None))})))")
    assert excerpt['label'] == '기사 3건을 합쳐 요약 · AI 종합 요약(제목·발췌 기준) · ?미검증' and excerpt['tone'] == ''
    snippets = _run(f"process.stdout.write(JSON.stringify(r.formatDigest({json.dumps(_digest(source='snippet'))})))")
    assert '기사 발췌 모음(AI 요약 없음)' in snippets['label']


@pytest.mark.parametrize('value', ['null', '{}', '{"summary": ""}'])
def test_no_digest_means_none(value):
    assert _run(f"process.stdout.write(JSON.stringify(r.formatDigest({value})))") is None


def test_links_keep_title_source_and_time_and_drop_unsafe_addresses():
    links = _run("process.stdout.write(JSON.stringify(r.formatArticleLinks(["
                 "{title: 'Good', source: 'AP', published: '2026-11-29T20:00:00+00:00', url: 'https://a.test/x'},"
                 "{title: 'Bad', url: 'javascript:alert(1)'}])))")
    assert links[0] == {'text': 'Good', 'url': 'https://a.test/x', 'meta': 'AP · 11-30 05:00 KST'}
    assert links[1]['url'] is None
    assert _run("process.stdout.write(JSON.stringify(r.formatArticleLinks(undefined)))") == []


# ---------- the ticker tab ----------

def test_news_show_one_summary_block_and_the_links_below_it():
    articles = [_article('First'), _article('Second'), _article('Third')]
    page = _render({'news': {'A': articles}, 'digests': {'news': {'A': _digest()}}})
    assert '기사 (3건 종합)' in page['headings']
    assert page['text'].count('첫째 줄') == 1                       # the summary is shown once, not once per article
    assert [a['href'] for a in page['anchors']] == [f'https://news.example/{t}' for t in ('First', 'Second', 'Third')]
    # summary block (with its AI opinion) first, then the collected links
    assert page['order'] == ['digest', 'opinion', 'links-title', 'links']
    assert '앞으로 좋아 보인다.' in page['text'] and '호재' in page['text']


def test_analyst_report_articles_get_their_own_merged_block_with_links_below():
    reports = [_article('UBS note'), _article('Citi note')]
    page = _render({'analyst_articles': {'A': reports}, 'digests': {'reports': {'A': _digest(count=2)}}})
    assert '애널리스트 리포트 기사 (2건 종합)' in page['headings']
    assert [a['text'] for a in page['anchors']] == ['UBS note', 'Citi note']
    assert '리포트 기사' not in page['text'].replace('애널리스트 리포트 기사 (2건 종합)', '')   # no per-article rows
    assert page['order'] == ['digest', 'opinion', 'links-title', 'links']


def test_without_digests_an_old_report_still_shows_its_per_article_summaries():
    articles = [_article('Old story', summary='• 기사별 요약', summary_source='ai', summary_basis='body',
                         opinion='기사별 의견', tag='호재', tag_source='ai')]
    page = _render({'news': {'A': articles}})
    assert '기사 (1)' in page['headings'] and '기사별 요약' in page['text'] and '기사별 의견' in page['text']
    assert 'digest' not in page['order'] and 'links-title' not in page['order']


def test_nothing_is_shown_for_a_ticker_without_articles():
    page = _render({'digests': {'news': {'A': _digest()}}})
    assert not [h for h in page['headings'] if h.startswith('기사')] and page['anchors'] == []


# ---------- the policy box ----------

def test_a_policy_search_shows_one_summary_and_its_links_last():
    policy = [{'query': 'data center bill', 'articles': [_article('Bill passes'), _article('Vote delayed')]}]
    page = _render({'policy': policy, 'digests': {'policy': {'data center bill': _digest(count=2)}}})
    assert 'data center bill' in page['policy'] and page['policy'].count('첫째 줄') == 1
    assert page['policyAnchors'] == ['https://news.example/Bill passes', 'https://news.example/Vote delayed']
    order = page['policyOrder']
    assert order[:5] == ['summary', 'meta', 'opinion', 'links-title', 'links']   # summary, basis, AI opinion, then links
    assert set(order[5:]) == {'meta'}                                           # after that only each link's source/time


def test_an_old_policy_report_without_digests_keeps_the_per_article_rows():
    policy = [{'query': 'old query', 'articles': [_article('Old policy story', summary='• 요약', summary_source='ai')]}]
    page = _render({'policy': policy})
    assert 'Old policy story' in page['policy'] and '요약' in page['policy']
    assert 'links-title' not in page['policyOrder']
