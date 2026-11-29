"""
Tests for the content rules: policy, headlines, reports and articles come only from the last 48 hours,
articles without content (title only) are left out, and the watchlist holds the agreed tickers.
"""

import json
import os
from datetime import datetime, timedelta, timezone

import config
from scrapers import analyst_changes, headlines, news_scraper, policy_tracker, summarizer

NOW = datetime(2026, 11, 30, 0, 0, tzinfo=timezone.utc)


def _article(title, hours_ago, snippet='An excerpt.'):
    return {'title': title, 'source': 'S', 'url': f'https://x.test/{title.replace(" ", "-")}',
            'published': NOW - timedelta(hours=hours_ago), 'snippet': snippet}


# ---------- one 48-hour window for everything ----------

def test_every_source_uses_the_same_48_hour_window():
    assert config.CONTENT_LOOKBACK_HOURS == 48
    assert config.NEWS_LOOKBACK_DAYS * 24 == config.CONTENT_LOOKBACK_HOURS
    assert config.HEADLINE_LOOKBACK_HOURS == config.CONTENT_LOOKBACK_HOURS
    assert news_scraper.ANALYST_LOOKBACK_DAYS == config.NEWS_LOOKBACK_DAYS       # reports (analyst articles)
    assert analyst_changes.LOOKBACK_DAYS == config.NEWS_LOOKBACK_DAYS            # Yahoo rating changes


def test_articles_older_than_48_hours_are_dropped_and_newer_ones_kept():
    merged = news_scraper._merge([_article('Fresh', 47), _article('Stale', 49)], NOW)
    assert [a['title'] for a in merged] == ['Fresh']


def test_at_most_three_articles_per_ticker_are_shown_but_more_are_fetched_to_choose_from():
    assert config.NEWS_LIMIT == 3
    assert config.NEWS_CANDIDATES > config.NEWS_LIMIT


# ---------- policy ----------

def test_policy_search_asks_for_two_days_and_returns_the_candidates(monkeypatch):
    asked = []

    def fake_query(query, now, lookback_days=None):
        asked.append(lookback_days)
        return [_article(f'Bill {i}', 1 + i) for i in range(7)] + [_article('Old bill', 60)]

    monkeypatch.setattr(news_scraper, 'google_news_query', fake_query)
    result = policy_tracker.fetch_policy_news(['data center bill'], NOW)
    assert asked == [2]
    titles = [a['title'] for a in result[0]['articles']]
    assert len(titles) == policy_tracker.PER_QUERY_CANDIDATES and 'Old bill' not in titles
    assert policy_tracker.PER_QUERY == 3


def test_policy_query_with_only_stale_articles_is_omitted(monkeypatch):
    monkeypatch.setattr(news_scraper, 'google_news_query', lambda q, now, lookback_days=None: [_article('Old', 72)])
    assert policy_tracker.fetch_policy_news(['q'], NOW) == []


# ---------- headlines ----------

def _headline(title, hours_ago, snippet='An excerpt.', category='시황'):
    return dict(_article(title, hours_ago, snippet), category=category)


def _candidates(monkeypatch, pool):
    monkeypatch.setattr(headlines, 'FINNHUB_API_KEY', None)
    monkeypatch.setattr(headlines, 'call_with_retry', lambda fetch, description: fetch())
    monkeypatch.setattr(headlines, '_fetch_rss', lambda name, url, category: pool if category == '시황' else [])
    monkeypatch.setattr(headlines, '_fetch_google', lambda query, category, now: [])
    return headlines.fetch_candidates(NOW)


def test_headlines_cover_48_hours_but_not_more(monkeypatch):
    titles = [a['title'] for a in _candidates(monkeypatch, [_headline('Fresh', 47), _headline('Stale', 49)])]
    assert titles == ['Fresh']


def test_headlines_without_an_excerpt_are_left_out(monkeypatch):
    titles = [a['title'] for a in _candidates(monkeypatch, [_headline('Has text', 2), _headline('Title only', 1, '')])]
    assert titles == ['Has text']


def test_a_newer_title_only_copy_does_not_hide_the_copy_with_an_excerpt(monkeypatch):
    pool = [_headline('Fed holds rates', 1, ''), _headline('Fed holds rates', 3, 'Full story text.')]
    result = _candidates(monkeypatch, pool)
    assert [(a['title'], a['snippet']) for a in result] == [('Fed holds rates', 'Full story text.')]


def test_headline_google_search_follows_the_window(monkeypatch):
    asked = []
    monkeypatch.setattr(headlines, 'google_news_query',
                        lambda query, now, lookback_days=None: asked.append(lookback_days) or [])
    headlines._fetch_google('stocks', '시황', NOW)
    assert asked == [config.NEWS_LOOKBACK_DAYS]


# ---------- articles without content ----------

def test_title_only_articles_have_no_content():
    assert not summarizer.has_content({'title': 'x'})
    assert not summarizer.has_content({'title': 'x', 'snippet': ''}, body='')


def test_an_excerpt_or_a_read_page_counts_as_content():
    assert summarizer.has_content({'snippet': 'An excerpt.'})
    assert summarizer.has_content({'snippet': ''}, body='The page text.')


# ---------- the watchlist ----------

def test_watchlist_has_the_agreed_tickers():
    tickers = set(config.STOCKS_TO_TRACK)
    assert {'GEV', 'GOOG', 'AMZN'} <= tickers
    assert not ({'NBIS', 'INIO'} & tickers)
    assert set(config.COMPETITOR_MAP) == set(config.STOCK_NAMES) == tickers
    assert all(config.COMPETITOR_MAP[t] for t in ('GEV', 'GOOG', 'AMZN'))


def test_checklists_and_scenarios_only_name_tracked_tickers():
    path = os.path.join(os.path.dirname(os.path.dirname(__file__)), 'watchlist.json')
    data = json.load(open(path, encoding='utf-8'))
    tracked = {t['symbol'] for t in data['tickers']}
    assert set(data['checklist']) <= tracked
    for event in data['events']:
        assert set(event.get('tickers') or []) <= tracked
