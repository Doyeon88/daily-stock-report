"""
Tests for the report page's price + PER overlay chart (docs/report.js). The functions are pure, so they run in Node
without a browser; the tests are skipped where Node is not installed.
"""

import json
import os
import shutil
import subprocess

import pytest

REPORT_JS = os.path.join(os.path.dirname(os.path.dirname(__file__)), 'docs', 'report.js')

pytestmark = pytest.mark.skipif(shutil.which('node') is None, reason='node is not installed')


def _run(expression: str):
    script = f"const r = require({json.dumps(REPORT_JS)}); process.stdout.write(JSON.stringify({expression}));"
    done = subprocess.run(['node', '-e', script], capture_output=True, text=True, encoding='utf-8', timeout=30)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


def _entry(**changes):
    entry = {
        'years': 5,
        'd': ['2022-01-07', '2022-06-03', '2023-01-06', '2023-06-02', '2024-01-05'],
        'p': [100.0, 120.0, 90.0, 150.0, 200.0],
        'pe': [None, 30.0, 25.0, None, 20.0],
        'latest_pe': 20.0, 'median_pe': 25.0, 'pe_percentile': 33,
        'pe_weeks': 3, 'loss_weeks': 1, 'no_eps_weeks': 1, 'capped_weeks': 0, 'quarters': 8,
    }
    entry.update(changes)
    return entry


def _svg(entry):
    return _run(f"r.buildValuationChartSvg({json.dumps(entry)})")


def _lines(entry):
    return _run(f"r.formatValuationHistory({json.dumps(entry)})")


def test_chart_overlays_the_price_and_per_lines_with_both_axes():
    svg = _svg(_entry())
    assert svg.startswith('<svg class="chart" viewBox="0 0 320 190"') and svg.endswith('</svg>')
    assert '주가(왼쪽)' in svg and 'PER(오른쪽)' in svg
    assert svg.count('<path') == 3                  # the price line + two PER stretches (a gap breaks the line)
    assert 'x</text>' in svg                        # right axis labels are multiples
    for year in ('2022', '2023', '2024'):
        assert f'>{year}</text>' in svg


def test_per_line_breaks_at_every_gap():
    entry = _entry(pe=[10.0, None, 12.0, None, 14.0])
    assert _svg(entry).count('<path') == 4          # three single-point stretches + the price line


def test_chart_without_any_per_still_draws_the_price():
    svg = _svg(_entry(pe=[None] * 5, latest_pe=None))
    assert svg.count('<path') == 1 and 'PER 없음' in svg and 'PER(오른쪽)' not in svg


def test_first_year_label_is_dropped_when_the_data_starts_at_the_end_of_a_year():
    entry = _entry(d=['2021-12-31', '2022-01-07', '2022-06-03', '2023-01-06', '2024-01-05'])
    svg = _svg(entry)
    assert '>2021</text>' not in svg and '>2022</text>' in svg


@pytest.mark.parametrize('entry', [
    None, {}, _entry(d=[]), _entry(d=['2022-01-07'], p=[1.0], pe=[None]),
    _entry(p=[1.0, 2.0]),                           # lengths disagree
    _entry(p=[100.0, 'x', 90.0, 150.0, 200.0]),
    _entry(d=['2022-01-07', 'not a date', '2023-01-06', '2023-06-02', '2024-01-05']),
])
def test_unusable_data_gives_no_chart(entry):
    assert _svg(entry) == ''


def test_nothing_from_the_data_can_inject_markup():
    entry = _entry(d=['2022-01-07', '<script>alert(1)</script>', '2023-01-06', '2023-06-02', '2024-01-05'])
    assert _svg(entry) == ''
    svg = _svg(_entry(pe=[None, 'abc', 25.0, None, 20.0]))
    assert '<script' not in svg and 'NaN' not in svg and svg.startswith('<svg')


def test_summary_lines_for_a_profitable_history():
    lines = _lines(_entry())
    assert lines[0]['text'] == '현재 PER 20.0배 · 5년 중앙값 25.0배 · 5년 내 하위 33% 수준(낮을수록 과거 대비 저렴)'
    assert lines[1]['text'] == 'PER을 그리지 않은 구간: 적자 1주 · EPS 이력 없음 1주'
    assert lines[2] == {'text': '주가 $100.00 → $200.00 (+100%, 2022년~)', 'tone': 'up'}


def test_summary_lines_say_why_there_is_no_per():
    loss = _lines(_entry(pe=[None] * 5, latest_pe=None, median_pe=None, pe_percentile=None, loss_weeks=5, no_eps_weeks=0))
    assert loss[0]['text'] == '현재 PER 없음: 최근 4분기 EPS 합이 0 이하(적자)'
    missing = _lines(_entry(pe=[None] * 5, latest_pe=None, loss_weeks=0, no_eps_weeks=5, median_pe=None, pe_percentile=None))
    assert missing[0]['text'].startswith('PER 이력 없음')
    assert _lines(None) == [] and _lines({'p': [1.0]}) == []
    assert _lines({'p': [1.0, 2.0]}) == []          # prices without dates


def test_a_falling_price_is_marked_as_down():
    lines = _lines(_entry(p=[200.0, 120.0, 90.0, 150.0, 100.0]))
    assert lines[-1]['tone'] == 'down' and '(-50%' in lines[-1]['text']


def test_report_page_draws_the_chart_in_the_ticker_tab():
    """renderReport with a minimal fake DOM: the ticker card gets the svg, the lines and the formula note"""
    script = r"""
      const r = require(%s);
      const made = [];
      const doc = {
        els: {},
        getElementById(id) { return this.els[id] || (this.els[id] = mk('div', id)); },
        createElement(tag) { return mk(tag); },
      };
      function mk(tag, id) {
        const el = { tag, id, children: [], className: '', hidden: false, textContent: '', innerHTML: '',
          style: {}, appendChild(c) { this.children.push(c); return c; },
          setAttribute() {}, addEventListener() {}, attrs: {} };
        made.push(el);
        return el;
      }
      const entry = %s;
      r.renderReport(doc, { t: '2026-01-01T07:00:00+09:00', s: [['A', 10, 9, 1, 11.1, 100, null]], g: [],
                            valuation_history: { A: entry } });
      const holder = made.find((e) => e.className === 'chart-wrap');
      process.stdout.write(JSON.stringify({
        svg: holder && holder.innerHTML.slice(0, 40),
        notes: made.filter((e) => e.className === 'meta' && /PER = 주별/.test(e.textContent)).length,
        heading: made.filter((e) => e.tag === 'h3' && /주가와 PER/.test(e.textContent)).length,
      }));
    """ % (json.dumps(REPORT_JS), json.dumps(_entry()))
    done = subprocess.run(['node', '-e', script], capture_output=True, text=True, encoding='utf-8', timeout=30)
    assert done.returncode == 0, done.stderr
    result = json.loads(done.stdout)
    assert result['svg'].startswith('<svg class="chart"') and result['notes'] == 1 and result['heading'] == 1


def test_report_page_skips_the_section_without_history():
    script = r"""
      const r = require(%s);
      const made = [];
      function mk(tag) {
        const el = { tag, children: [], className: '', hidden: false, textContent: '', innerHTML: '',
          style: {}, appendChild(c) { this.children.push(c); return c; }, setAttribute() {}, addEventListener() {} };
        made.push(el);
        return el;
      }
      const cache = {};
      const doc = { getElementById(id) { return cache[id] || (cache[id] = mk('div')); }, createElement: mk };
      r.renderReport(doc, { t: '2026-01-01T07:00:00+09:00', s: [['A', 10, 9, 1, 11.1, 100, null]], g: [] });
      process.stdout.write(JSON.stringify({ wraps: made.filter((e) => e.className === 'chart-wrap').length }));
    """ % json.dumps(REPORT_JS)
    done = subprocess.run(['node', '-e', script], capture_output=True, text=True, encoding='utf-8', timeout=30)
    assert done.returncode == 0, done.stderr
    assert json.loads(done.stdout) == {'wraps': 0}
