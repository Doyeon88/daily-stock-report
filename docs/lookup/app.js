// 종목 조회 앱의 로직 (docs/lookup/index.html). 매일 리포트와는 따로 동작합니다(stock_lookup/README.md).
// 웹(GitHub Pages), 안드로이드 앱, 윈도우 앱(lookup_app/)이 이 파일을 같이 씁니다.
//
// - 검색: 티커나 회사명으로 종목을 찾아 분석합니다. 회사명 검색은 Yahoo 검색을 쓰는데 브라우저에서는 막혀 있어서(CORS)
//   안드로이드·윈도우 앱에서만 됩니다. 웹에서는 종목코드(예: NVDA)를 그대로 넣으면 됩니다.
// - 즐겨찾기(♥): 처음에는 매일 리포트의 관심 종목(watchlist.json)이 들어 있고, 앱을 열면 즐겨찾기를 바로 분석합니다.
// - 분석: GitHub API로 "Stock Lookup" 워크플로(.github/workflows/stock_lookup.yml)를 실행하고, 진행 상황을 보여 주다가
//   끝나면 결과(lookup-data 브랜치의 results/<요청 ID>.json)를 리포트 화면(../report.html?d=...)으로 아래에 띄웁니다.
// 워크플로 실행에는 이 저장소의 Actions 쓰기 권한이 있는 GitHub 토큰이 필요하고, 토큰은 이 기기에만 저장합니다.

const REPO = 'Doyeon88/daily-stock-report';
const WORKFLOW = 'stock_lookup.yml';
const WORKFLOW_REF = 'main';
const DATA_BRANCH = 'lookup-data';
const API = 'https://api.github.com';
const SEARCH_URL = 'https://query2.finance.yahoo.com/v1/finance/search?quotesCount=8&newsCount=0&listsCount=0&q=';
const SEARCH_TYPES = ['EQUITY', 'ETF'];
const MAX_CHOICES = 8;
const MAX_TICKERS = 10;                       // stock_lookup/tickers.py의 MAX_TICKERS와 같게
const TICKER_PATTERN = /^\^?[A-Z0-9][A-Z0-9.=-]{0,14}$/;   // stock_lookup/tickers.py의 TICKER_PATTERN과 같게
const POLL_MS = 5000;
const MAX_POLL_FAILURES = 5;                  // 연속으로 이만큼 연결에 실패하면 멈춘다
const FIND_TIMEOUT_MS = 3 * 60 * 1000;        // 실행이 목록에 나타나기까지 기다리는 시간
const RUN_TIMEOUT_MS = 25 * 60 * 1000;        // 이보다 오래된 '진행 중' 기록은 버린다
const AUTO_RUN_AFTER_MS = 5 * 60 * 1000;      // 앱을 열 때 즐겨찾기 결과가 이보다 오래됐으면 바로 다시 분석
const SEARCH_DELAY_MS = 300;
const STORE = {
  token: 'stock-lookup.token', favorites: 'stock-lookup.favorites', pending: 'stock-lookup.pending', last: 'stock-lookup.last',
};

// 매일 리포트의 관심 종목(watchlist.json). stock_lookup/tests/test_app_files.py가 watchlist.json과 같은지 확인합니다
const DEFAULT_FAVORITES = [
  { symbol: 'BE', name: 'Bloom Energy' },
  { symbol: 'EROC', name: 'ERock' },
  { symbol: 'AAOI', name: 'Applied Optoelectronics' },
  { symbol: 'CRCL', name: 'Circle Internet Group' },
  { symbol: 'BWXT', name: 'BWX Technologies' },
  { symbol: 'TEM', name: 'Tempus AI' },
  { symbol: 'SYM', name: 'Symbotic' },
  { symbol: 'GEV', name: 'GE Vernova' },
  { symbol: 'GOOG', name: 'Alphabet' },
  { symbol: 'AMZN', name: 'Amazon' },
];

const STEP_LABELS = {
  'Set up job': '실행 준비',
  'Checkout repository': '코드 내려받기',
  'Set up Python': 'Python 준비',
  'Install dependencies': '패키지 설치',
  'Build report': '데이터 수집·요약',
};

// ---------- 순수 함수 (DOM 없이 시험할 수 있음) ----------

function parseTickers(text) {
  const tickers = [];
  for (const raw of String(text || '').trim().toUpperCase().split(/[\s,]+/)) {
    if (!raw) continue;
    if (!TICKER_PATTERN.test(raw)) return { tickers: [], error: '잘못된 종목 코드: ' + raw.slice(0, 20) };
    if (!tickers.includes(raw)) tickers.push(raw);
  }
  if (!tickers.length) return { tickers: [], error: '종목을 하나 이상 넣어 주세요' };
  if (tickers.length > MAX_TICKERS) return { tickers: [], error: `종목은 한 번에 ${MAX_TICKERS}개까지입니다` };
  return { tickers, error: '' };
}

function newRequestId(now = new Date(), random = Math.random) {
  const stamp = now.toISOString().replace(/[-:T]/g, '').slice(0, 14);   // UTC yyyymmddhhmmss
  const suffix = Array.from({ length: 6 }, () => 'abcdefghijklmnopqrstuvwxyz0123456789'[Math.floor(random() * 36)]).join('');
  return stamp + '-' + suffix;
}

// 워크플로의 run-name이 "Stock lookup <종목> (<요청 ID>)"라서 제목으로 이번 요청의 실행을 찾는다
function findRun(runs, requestId) {
  return (runs || []).find((run) => String(run.display_title || run.name || '').endsWith('(' + requestId + ')')) || null;
}

function formatElapsed(ms) {
  const total = Math.max(0, Math.floor(ms / 1000));
  return Math.floor(total / 60) + ':' + String(total % 60).padStart(2, '0');
}

function describeRun(run, jobs) {
  if (!run) return 'GitHub에 실행을 요청했습니다';
  if (run.status === 'completed') return run.conclusion === 'success' ? '분석 완료, 결과를 불러오는 중' : '실행 실패';
  if (run.status !== 'in_progress') return 'GitHub에서 실행 대기 중';
  const steps = ((jobs || [])[0] || {}).steps || [];
  const current = steps.find((s) => s.status === 'in_progress') || steps.find((s) => s.status !== 'completed');
  if (!current) return '실행 중';
  const label = STEP_LABELS[current.name] || current.name;
  const index = steps.indexOf(current) + 1;
  return `실행 중: ${label} (${index}/${steps.length}단계)`;
}

function reportPageUrl(commitSha, requestId) {
  const data = `https://raw.githubusercontent.com/${REPO}/${commitSha}/results/${requestId}.json`;
  return '../report.html?d=' + encodeURIComponent(data);
}

function apiErrorText(status) {
  if (status === 401) return 'GitHub 토큰이 올바르지 않거나 만료되었습니다. 설정에서 다시 넣어 주세요.';
  if (status === 403 || status === 404) {
    return '토큰 권한(이 저장소의 Actions 읽기·쓰기)이나 워크플로가 main에 올라가 있는지 확인해 주세요.';
  }
  if (status === 422) return 'GitHub가 실행 요청을 거절했습니다(워크플로 입력값 확인).';
  return 'GitHub에 연결하지 못했습니다' + (status ? ` (HTTP ${status})` : '') + '. 잠시 뒤 다시 시도해 주세요.';
}

// 앱을 열 때: 진행 중인 실행이 있으면 이어서 확인, 아니면 즐겨찾기 결과가 없거나 오래됐거나 즐겨찾기가 바뀌었을 때 바로 분석
// state.tickers는 즐겨찾기 종목을 쉼표로 이은 글자
function startupAction(state, now) {
  const { token, tickers, pending, last } = state;
  if (pending && pending.id && now - pending.startedAt < RUN_TIMEOUT_MS) return 'resume';
  if (!token || !tickers) return 'idle';
  if (!last || last.tickers !== tickers || now - last.finishedAt >= AUTO_RUN_AFTER_MS) return 'run';
  return 'idle';
}

// Yahoo 검색 응답 -> [{symbol, name, exchange}] (주식·ETF만, 종목코드 형식에 맞는 것만)
function parseSearchResults(json) {
  const out = [];
  for (const quote of (json && json.quotes) || []) {
    const symbol = String(quote.symbol || '').toUpperCase();
    if (!SEARCH_TYPES.includes(quote.quoteType) || !TICKER_PATTERN.test(symbol)) continue;
    if (out.some((r) => r.symbol === symbol)) continue;
    out.push({ symbol, name: String(quote.shortname || quote.longname || symbol), exchange: String(quote.exchDisp || '') });
  }
  return out;
}

function localMatches(query, items) {
  const q = String(query || '').trim().toUpperCase();
  if (!q) return [];
  return (items || []).filter((it) => it.symbol.includes(q) || String(it.name || '').toUpperCase().includes(q));
}

// 검색 결과로 보여 줄 항목. remote: Yahoo 결과(검색을 못 쓰면 null). known: 즐겨찾기 등 이미 아는 종목
// 여러 종목을 쉼표로 넣으면 '함께 분석' 한 줄. 입력한 글자와 똑같은 종목코드는 항상 첫 줄이다(Enter·분석 버튼이 첫 줄을 고르므로).
// 검색을 못 쓰거나 결과가 없으면 입력한 종목코드로 바로 분석하는 줄을 첫 줄로 만든다
function searchChoices(query, remote, known) {
  const text = String(query || '').trim();
  if (!text) return [];
  const parsed = parseTickers(text);
  if (!parsed.error && parsed.tickers.length > 1) {
    return [{ symbol: parsed.tickers.join(', '), name: `${parsed.tickers.length}개 종목 함께 분석`, exchange: '',
              tickers: parsed.tickers }];
  }
  const hasRemote = !!(remote && remote.length);
  const choices = hasRemote ? remote.slice() : [];
  for (const m of localMatches(text, known)) {
    if (!choices.some((c) => c.symbol === m.symbol)) choices.push(m);
  }
  const direct = !parsed.error ? parsed.tickers[0] : null;
  if (direct) {
    const index = choices.findIndex((c) => c.symbol === direct);
    if (index >= 0) choices.unshift(...choices.splice(index, 1));
    else if (!hasRemote) choices.unshift({ symbol: direct, name: '종목코드로 바로 분석', exchange: '' });
  }
  return choices.slice(0, MAX_CHOICES);
}

function isFavorite(favorites, symbol) {
  return (favorites || []).some((f) => f.symbol === symbol);
}

function toggleFavorite(favorites, item) {
  const list = favorites || [];
  if (isFavorite(list, item.symbol)) return { favorites: list.filter((f) => f.symbol !== item.symbol), error: '' };
  if (list.length >= MAX_TICKERS) {
    return { favorites: list, error: `즐겨찾기는 ${MAX_TICKERS}개까지입니다(한 번에 분석할 수 있는 종목 수).` };
  }
  return { favorites: [...list, { symbol: item.symbol, name: item.name || item.symbol }], error: '' };
}

function favoritesText(favorites) {
  return (favorites || []).map((f) => f.symbol).join(', ');
}

// ---------- 화면 ----------

function createApp(doc, win) {
  const $ = (id) => doc.getElementById(id);
  const storage = win.localStorage;
  const load = (key) => { try { return JSON.parse(storage.getItem(key)); } catch (e) { return null; } };
  const save = (key, value) => (value == null ? storage.removeItem(key) : storage.setItem(key, JSON.stringify(value)));
  let generation = 0;   // 새 분석을 시작하면 이전 확인 루프를 멈춘다
  let favorites = Array.isArray(load(STORE.favorites)) ? load(STORE.favorites) : DEFAULT_FAVORITES.slice();
  let choices = [];
  let searchSeq = 0;
  let searchTimer = null;
  let busy = false;

  const nativeSearch = () => (win.stockLookupNative && typeof win.stockLookupNative.search === 'function'
    ? win.stockLookupNative.search : null);
  // 안드로이드 앱(Capacitor)은 네이티브 HTTP로 요청해 CORS에 막히지 않는다
  const isAndroidApp = () => !!(win.Capacitor && typeof win.Capacitor.isNativePlatform === 'function'
    && win.Capacitor.isNativePlatform());
  const canSearchNames = () => !!nativeSearch() || isAndroidApp();

  function setStatus(text, { error = false, link = null } = {}) {
    const el = $('status');
    el.textContent = text;
    el.className = error ? 'error' : '';
    if (link) {
      const a = doc.createElement('a');
      a.href = link;
      a.target = '_blank';
      a.rel = 'noopener';
      a.textContent = ' 실행 기록 보기';
      el.appendChild(a);
    }
  }

  function setBusy(value) {
    busy = value;
    $('run-favorites').disabled = busy || !favorites.length;
    $('run-favorites').textContent = busy ? '분석 중…' : '즐겨찾기 분석';
  }

  function showReport(last) {
    if (!last || !last.url) return;
    const frame = $('report-frame');
    if (frame.getAttribute('src') !== last.url) frame.setAttribute('src', last.url);
    frame.hidden = false;
    $('empty').hidden = true;
  }

  function heartButton(item) {
    const on = isFavorite(favorites, item.symbol);
    const button = doc.createElement('button');
    button.type = 'button';
    button.className = 'heart' + (on ? ' on' : '');
    button.textContent = on ? '♥' : '♡';
    button.setAttribute('aria-pressed', on ? 'true' : 'false');
    button.setAttribute('aria-label', `${item.symbol} 즐겨찾기 ${on ? '해제' : '추가'}`);
    button.addEventListener('click', () => {
      const result = toggleFavorite(favorites, item);
      if (result.error) return setStatus(result.error, { error: true });
      favorites = result.favorites;
      save(STORE.favorites, favorites);
      renderFavorites();
      renderChoices();
    });
    return button;
  }

  function renderFavorites() {
    const box = $('favorites');
    box.textContent = '';
    for (const fav of favorites) {
      const chip = doc.createElement('span');
      chip.className = 'chip';
      const name = doc.createElement('button');
      name.type = 'button';
      name.className = 'chip-name';
      name.textContent = fav.symbol;
      name.title = `${fav.name} 분석`;
      name.addEventListener('click', () => start([fav.symbol]));
      chip.append(name, heartButton(fav));
      box.appendChild(chip);
    }
    $('favorites-empty').hidden = favorites.length > 0;
    $('favorites-count').textContent = `${favorites.length}/${MAX_TICKERS}`;
    setBusy(busy);
  }

  function renderChoices() {
    const list = $('results');
    list.textContent = '';
    for (const choice of choices) {
      const li = doc.createElement('li');
      if (!choice.tickers) li.appendChild(heartButton(choice));
      const pick = doc.createElement('button');
      pick.type = 'button';
      pick.className = 'choice';
      const symbol = doc.createElement('b');
      symbol.textContent = choice.symbol;
      const name = doc.createElement('span');
      name.className = 'choice-name';
      name.textContent = choice.name + (choice.exchange ? ' · ' + choice.exchange : '');
      pick.append(symbol, name);
      pick.addEventListener('click', () => choose(choice));
      li.appendChild(pick);
      list.appendChild(li);
    }
    list.hidden = !choices.length;
  }

  async function searchRemote(query) {
    try {
      const native = nativeSearch();
      if (native) return parseSearchResults(await native(query));
      if (!isAndroidApp()) return null;
      const response = await win.fetch(SEARCH_URL + encodeURIComponent(query));
      return response.ok ? parseSearchResults(await response.json()) : null;
    } catch (e) {
      return null;
    }
  }

  async function runSearch() {
    const query = $('search').value.trim();
    const seq = ++searchSeq;
    const known = [...favorites, ...DEFAULT_FAVORITES.filter((d) => !isFavorite(favorites, d.symbol))];
    choices = searchChoices(query, null, known);   // 아는 종목부터 바로 보여 주고 검색 결과가 오면 바꾼다
    renderChoices();
    if (!query || !canSearchNames()) return;
    const remote = await searchRemote(query);
    if (seq !== searchSeq) return;
    choices = searchChoices(query, remote, known);
    renderChoices();
  }

  function clearSearch() {
    $('search').value = '';
    choices = [];
    searchSeq++;
    renderChoices();
  }

  function choose(choice) {
    clearSearch();
    start(choice.tickers || [choice.symbol]);
  }

  async function gh(path, options = {}) {
    const token = load(STORE.token);
    let response;
    try {
      response = await win.fetch(API + path, {
        ...options,
        cache: 'no-store',   // GitHub 응답은 60초 캐시를 허락해서, 그대로 두면 진행 상황·완료가 늦게 보인다
        headers: {
          Accept: 'application/vnd.github+json',
          Authorization: 'Bearer ' + token,
          'X-GitHub-Api-Version': '2022-11-28',
          ...(options.body ? { 'Content-Type': 'application/json' } : {}),
        },
      });
    } catch (e) {
      throw Object.assign(new Error('network'), { status: 0 });
    }
    if (!response.ok) throw Object.assign(new Error('HTTP ' + response.status), { status: response.status });
    return response.status === 204 ? null : response.json();
  }

  const sleep = (ms) => new Promise((resolve) => win.setTimeout(resolve, ms));

  async function track(pending, myGeneration) {
    setBusy(true);
    let run = null;
    let failures = 0;
    const elapsed = () => formatElapsed(Date.now() - pending.startedAt);
    try {
      while (true) {
        try {
          run = run ? await gh(`/repos/${REPO}/actions/runs/${run.id}`)
            : findRun((await gh(`/repos/${REPO}/actions/workflows/${WORKFLOW}/runs?event=workflow_dispatch&per_page=30`)).workflow_runs, pending.id);
          failures = 0;
        } catch (e) {
          // 잠깐 끊긴 것(네트워크·GitHub 5xx)은 몇 번 더 시도한다
          if ((e.status && e.status < 500) || ++failures > MAX_POLL_FAILURES) throw e;
        }
        if (myGeneration !== generation) return;
        if (run && run.status === 'completed') break;
        if (!run && Date.now() - pending.startedAt > FIND_TIMEOUT_MS) {
          throw Object.assign(new Error('run not found'), { userText: 'GitHub에서 실행을 찾지 못했습니다. 다시 시도해 주세요.' });
        }
        let jobs = null;
        if (run && run.status === 'in_progress') {
          jobs = await gh(`/repos/${REPO}/actions/runs/${run.id}/jobs`).catch(() => null);
        }
        setStatus(`${pending.tickers} · ${describeRun(run, jobs && jobs.jobs)} · ${elapsed()}`);
        await sleep(POLL_MS);
        if (myGeneration !== generation) return;
      }

      if (run.conclusion !== 'success') {
        save(STORE.pending, null);
        setStatus(`${pending.tickers} · 실행 실패(${run.conclusion}). 종목코드가 맞는지 확인해 주세요.`,
                  { error: true, link: run.html_url });
        return;
      }
      setStatus(`${pending.tickers} · ${describeRun(run)}`);
      const path = `results/${pending.id}.json`;
      const commits = await gh(`/repos/${REPO}/commits?sha=${DATA_BRANCH}&path=${encodeURIComponent(path)}&per_page=1`);
      if (myGeneration !== generation) return;
      save(STORE.pending, null);
      if (!commits || !commits.length) {
        setStatus(`${pending.tickers} · 결과 파일이 저장되지 않았습니다.`, { error: true, link: run.html_url });
        return;
      }
      const last = { url: reportPageUrl(commits[0].sha, pending.id), tickers: pending.tickers, finishedAt: Date.now() };
      save(STORE.last, last);
      showReport(last);
      setStatus(`${pending.tickers} · ${new Date(last.finishedAt).toLocaleString('ko-KR')} 분석 (${elapsed()} 걸림)`);
    } catch (e) {
      if (myGeneration !== generation) return;
      // 권한·찾기 실패는 다시 열어도 같으므로 진행 기록을 지운다. 연결 문제면 남겨 두어 다시 열 때 이어서 확인한다
      if ((e.status && e.status < 500) || e.userText) save(STORE.pending, null);
      setStatus(e.userText || apiErrorText(e.status), { error: true, link: run && run.html_url });
    } finally {
      if (myGeneration === generation) setBusy(false);
    }
  }

  async function start(tickers) {
    const { tickers: list, error } = parseTickers((tickers || []).join(','));
    if (error) return setStatus(error, { error: true });
    if (!load(STORE.token)) {
      $('settings').open = true;
      return setStatus('먼저 아래 설정에서 GitHub 토큰을 넣어 주세요.', { error: true });
    }
    const text = list.join(', ');
    const pending = { id: newRequestId(), tickers: text, startedAt: Date.now() };
    const myGeneration = ++generation;
    setBusy(true);
    setStatus(`${text} · GitHub에 분석 요청 중`);
    try {
      await gh(`/repos/${REPO}/actions/workflows/${WORKFLOW}/dispatches`, {
        method: 'POST',
        body: JSON.stringify({ ref: WORKFLOW_REF, inputs: { tickers: text, request_id: pending.id } }),
      });
    } catch (e) {
      if (myGeneration === generation) {
        setBusy(false);
        setStatus(apiErrorText(e.status), { error: true });
      }
      return;
    }
    save(STORE.pending, pending);
    await track(pending, myGeneration);
  }

  function init() {
    save(STORE.favorites, favorites);
    // ?t=BE,NVDA: 검색창만 채우고 고를 때까지 기다린다(링크를 여는 것만으로 저장된 토큰으로 분석이 시작되지 않게)
    const fromUrl = (new URLSearchParams(win.location.search).get('t') || '').trim().slice(0, 200);
    const state = {
      token: load(STORE.token), tickers: favoritesText(favorites), pending: load(STORE.pending), last: load(STORE.last),
    };
    $('token').value = state.token ? '(저장됨)' : '';
    $('search-note').hidden = canSearchNames();

    $('search-form').addEventListener('submit', async (event) => {
      event.preventDefault();
      win.clearTimeout(searchTimer);
      const query = $('search').value.trim();
      await runSearch();
      if (choices.length) return choose(choices[0]);
      if (query) setStatus(parseTickers(query).error || '찾는 종목이 없습니다.', { error: true });
    });
    $('search').addEventListener('input', () => {
      win.clearTimeout(searchTimer);
      searchTimer = win.setTimeout(runSearch, SEARCH_DELAY_MS);
    });
    $('run-favorites').addEventListener('click', () => start(favorites.map((f) => f.symbol)));
    $('save-token').addEventListener('click', () => {
      const value = $('token').value.trim();
      if (!value || value === '(저장됨)') return;
      save(STORE.token, value);
      $('token').value = '(저장됨)';
      $('settings').open = false;
      setStatus('토큰을 저장했습니다. 즐겨찾기를 분석합니다.');
      if (favorites.length) start(favorites.map((f) => f.symbol));
    });
    $('clear-token').addEventListener('click', () => {
      save(STORE.token, null);
      $('token').value = '';
      setStatus('토큰을 지웠습니다.');
    });

    renderFavorites();
    showReport(state.last);
    if (fromUrl) {
      $('search').value = fromUrl;
      runSearch();
    }
    if (state.last) {
      setStatus(`마지막 결과: ${state.last.tickers} · ${new Date(state.last.finishedAt).toLocaleString('ko-KR')}`);
    }
    if (!state.token) {
      $('settings').open = true;
      setStatus('처음 한 번, 아래 설정에서 GitHub 토큰을 넣어 주세요.');
      return;
    }
    const action = startupAction(state, Date.now());
    if (action === 'resume') track(state.pending, ++generation);
    else if (action === 'run' && !fromUrl) start(favorites.map((f) => f.symbol));
    else if (fromUrl) setStatus('검색 결과에서 분석할 종목을 눌러 주세요.');
  }

  return { init, start };
}

if (typeof document !== 'undefined' && typeof window !== 'undefined') {
  createApp(document, window).init();
}
if (typeof module !== 'undefined') {
  module.exports = {
    parseTickers, newRequestId, findRun, formatElapsed, describeRun, reportPageUrl, apiErrorText, startupAction,
    parseSearchResults, localMatches, searchChoices, isFavorite, toggleFavorite, favoritesText,
    DEFAULT_FAVORITES, MAX_TICKERS, REPO,
  };
}
