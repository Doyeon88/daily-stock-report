"""
Tests for the merged summaries (scrapers/summarizer.add_digests): the articles of a group (a ticker's news, a ticker's
analyst-report articles, one policy search) are summarized TOGETHER in one short digest instead of one by one.
Pages and AI are never really called.
"""

import json
from unittest.mock import MagicMock

import pytest

from processors.report_payload import build_full_payload
from scrapers import summarizer


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    monkeypatch.setattr(summarizer, '_unusable', set())
    monkeypatch.setattr(summarizer, '_text_cache', {})
    monkeypatch.setattr(summarizer, 'fetch_article_text', MagicMock(return_value=''))
    monkeypatch.setattr(summarizer, 'fetch_page_description', MagicMock(return_value=''))
    monkeypatch.setattr(summarizer, 'ai_text', MagicMock(return_value=None))


def art(title, snippet='', url=None):
    return {'title': title, 'snippet': snippet, 'url': url or f'https://x.test/{title}'}


def answer(lines=('첫째 줄', '둘째 줄', '셋째 줄'), tone='호재', opinion='1~2문장 의견.'):
    return json.dumps({'lines': list(lines), 'tone': tone, 'opinion': opinion}, ensure_ascii=False)


# ---------- the answer ----------

def test_a_digest_answer_has_short_bullet_lines_one_tone_and_one_opinion():
    digest = summarizer.parse_ai_digest(answer())
    assert digest == {'summary': '• 첫째 줄\n• 둘째 줄\n• 셋째 줄', 'tone': '호재', 'opinion': '1~2문장 의견.'}


def test_too_many_or_too_long_lines_are_cut():
    long_line = '가' * 300
    digest = summarizer.parse_ai_digest(answer(lines=[long_line] + [f'줄{i}' for i in range(10)]))
    lines = digest['summary'].split('\n')
    assert len(lines) == summarizer.MAX_DIGEST_LINES
    assert len(lines[0]) <= summarizer.MAX_DIGEST_LINE_LENGTH + 2          # bullet + the clip's ellipsis
    long_opinion = summarizer.parse_ai_digest(answer(opinion='나' * 600))['opinion']
    assert len(long_opinion) <= summarizer.MAX_DIGEST_OPINION_LENGTH


def test_a_single_line_has_no_bullet_and_an_unknown_tone_is_ignored():
    digest = summarizer.parse_ai_digest(answer(lines=['한 줄뿐'], tone='매수'))
    assert digest['summary'] == '한 줄뿐' and digest['tone'] is None


@pytest.mark.parametrize('text', [None, '', 'no json here', '{"lines": []}', '{"lines": [1, 2]}', '{"tone": "호재"}', '{bad'])
def test_unusable_answers_give_none(text):
    assert summarizer.parse_ai_digest(text) is None


def test_the_prompt_asks_for_one_merged_summary_of_all_the_articles():
    prompt = summarizer.build_digest_prompt(
        [art('First story', 'excerpt one'), art('Second story')], {1: 'full text of the second'}, 'BE')
    assert '아래 기사 2개를 하나의 기사처럼 합쳐서' in prompt and '기사별로 나누지 말고' in prompt
    assert 'BE 관련으로 모았습니다' in prompt
    assert 'First story' in prompt and 'excerpt one' in prompt and 'Second story' in prompt
    assert '본문: full text of the second' in prompt
    assert '추측·평가·투자 의견을 넣지 않습니다' in prompt
    assert f'{summarizer.MIN_DIGEST_LINES}~{summarizer.MAX_DIGEST_LINES}줄' in prompt
    assert 'JSON 객체 하나' in prompt


# ---------- add_digests ----------

def test_one_ai_call_merges_the_whole_group_and_the_group_is_cut_in_place(monkeypatch):
    ai = MagicMock(return_value=answer())
    monkeypatch.setattr(summarizer, 'ai_text', ai)
    group = [art('a1', 'x'), art('a2', 'x'), art('a3', 'x'), art('a4', 'x')]
    original = group
    [digest] = summarizer.add_digests([group], keep=3, contexts=['BE'])
    assert ai.call_count == 1
    assert group is original and [a['title'] for a in group] == ['a1', 'a2', 'a3']      # trimmed where the caller sees it
    assert digest == {'summary': '• 첫째 줄\n• 둘째 줄\n• 셋째 줄', 'tone': '호재', 'opinion': '1~2문장 의견.',
                      'source': 'ai', 'count': 3, 'bodies': 0}
    prompt = ai.call_args[0][0]
    assert 'a1' in prompt and 'a3' in prompt and 'a4' not in prompt


def test_the_groups_tone_tags_its_articles_and_nothing_else(monkeypatch):
    monkeypatch.setattr(summarizer, 'ai_text', MagicMock(side_effect=[answer(tone='악재'), answer(tone='호재')]))
    one, two = [art('a', 'x')], [art('b', 'x')]
    summarizer.add_digests([one, two], keep=3)
    assert one[0]['ai_tag'] == '악재' and two[0]['ai_tag'] == '호재'
    assert 'summary' not in one[0] and 'opinion' not in one[0]          # articles no longer carry their own summary


def test_articles_without_content_are_dropped_before_the_ai_sees_them(monkeypatch):
    ai = MagicMock(return_value=answer())
    monkeypatch.setattr(summarizer, 'ai_text', ai)
    group = [art('title only'), art('with excerpt', 'text'), art('another title only')]
    [digest] = summarizer.add_digests([group], keep=3)
    assert [a['title'] for a in group] == ['with excerpt'] and digest['count'] == 1
    assert 'title only' not in ai.call_args[0][0]


def test_a_page_that_can_be_read_counts_even_without_an_excerpt(monkeypatch):
    monkeypatch.setattr(summarizer, 'fetch_article_text',
                        MagicMock(side_effect=lambda url: 'the full text' if url.endswith('read') else ''))
    ai = MagicMock(return_value=answer())
    monkeypatch.setattr(summarizer, 'ai_text', ai)
    group = [art('unreadable'), art('read')]
    [digest] = summarizer.add_digests([group], keep=3)
    assert [a['title'] for a in group] == ['read'] and digest['bodies'] == 1
    assert '본문: the full text' in ai.call_args[0][0]


def test_the_pages_own_description_is_the_last_source_of_content(monkeypatch):
    monkeypatch.setattr(summarizer, 'fetch_page_description', MagicMock(return_value='Described by the page.'))
    group = [art('no text no excerpt')]
    [digest] = summarizer.add_digests([group], keep=3)
    assert group[0]['snippet'] == 'Described by the page.' and digest['count'] == 1


def test_a_group_without_any_content_has_no_digest_and_is_emptied(monkeypatch):
    ai = MagicMock(return_value=answer())
    monkeypatch.setattr(summarizer, 'ai_text', ai)
    group = [art('title only'), art('also title only')]
    assert summarizer.add_digests([group], keep=3) == [None] and group == [] and ai.call_count == 0


def test_every_group_gets_its_own_limit(monkeypatch):
    monkeypatch.setattr(summarizer, 'ai_text', MagicMock(return_value=answer()))
    news, reports = [art(f'n{i}', 'x') for i in range(5)], [art(f'r{i}', 'x') for i in range(5)]
    summarizer.add_digests([news, reports], keep=[3, 1])
    assert len(news) == 3 and len(reports) == 1


def test_without_a_working_ai_the_digest_is_made_of_the_excerpts(monkeypatch):
    group = [art('a1', 'First excerpt.'), art('a2', 'Second excerpt.')]
    [digest] = summarizer.add_digests([group], keep=3)
    assert digest == {'summary': '• First excerpt.\n• Second excerpt.', 'tone': None, 'opinion': None,
                      'source': 'snippet', 'count': 2, 'bodies': 0}
    assert 'ai_tag' not in group[0]


def test_an_unusable_ai_answer_is_retried_once_then_the_excerpts_are_used(monkeypatch):
    ai = MagicMock(return_value='sorry, no JSON')
    monkeypatch.setattr(summarizer, 'ai_text', ai)
    [digest] = summarizer.add_digests([[art('a', 'An excerpt.')]], keep=3)
    assert ai.call_count == 2 and digest['source'] == 'snippet'


def test_an_article_in_two_groups_is_read_once_and_stays_in_both(monkeypatch):
    shared = art('shared', 'x')
    summarizer.add_digests([[shared, art('only news', 'x')], [shared]], keep=3)
    assert summarizer.fetch_article_text.call_count == 2                  # the shared article + the other one
    reads = [call.args[0] for call in summarizer.fetch_article_text.call_args_list]
    assert reads.count(shared['url']) == 1


def test_without_page_reading_only_the_excerpts_are_used():
    group = [art('title only'), art('with excerpt', 'text')]
    [digest] = summarizer.add_digests([group], keep=3, fetch_pages=False)
    assert summarizer.fetch_article_text.call_count == 0 and [a['title'] for a in group] == ['with excerpt']
    assert digest['count'] == 1


def test_no_groups_is_fine():
    assert summarizer.add_digests([], keep=3) == []
    assert summarizer.add_digests([[]], keep=3) == [None]


# ---------- the report ----------

def test_the_published_payload_carries_the_digests():
    digests = {'news': {'BE': {'summary': '• x', 'count': 2}}, 'reports': {}, 'policy': {'bill': {'summary': 'y'}}}
    assert build_full_payload({'digests': digests})['digests'] == digests
    assert build_full_payload({})['digests'] == {}
