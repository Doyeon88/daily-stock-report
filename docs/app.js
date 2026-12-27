// 종목 조회 앱(app.html)의 로직.
//
// 입력한 종목으로 GitHub Actions의 "On-demand Report" 워크플로(.github/workflows/on_demand_report.yml)를
// GitHub API로 실행하고, 진행 상황을 보여 주다가 끝나면 결과(report-data 브랜치의 ondemand/<요청 ID>.json)를
// 기존 리포트 페이지(report.html?d=...)로 아래에 띄웁니다. 매일 리포트와 같은 화면입니다.
// 워크플로 실행에는 이 저장소의 Actions 쓰기 권한이 있는 GitHub 토큰이 필요하고, 토큰은 이 기기의 브라우저에만 저장합니다.

const REPO = 'Doyeon88/daily-stock-report';
const WORKFLOW = 'on_demand_report.yml';
const WORKFLOW_REF = 'main';
const DATA_BRANCH = 'report-data';
const API = 'https://api.github.com';
const MAX_TICKERS = 10;                       // ondemand.py의 MAX_TICKERS와 같게
const TICKER_PATTERN = /^\^?[A-Z0-9][A-Z0-9.=-]{0,14}$/;   // ondemand.py의 TICKER_PATTERN과 같게
const POLL_MS = 5000;
const MAX_POLL_FAILURES = 5;                  // 연속으로 이만큼 연결에 실패하면 멈춘다
const FIND_TIMEOUT_MS = 3 * 60 * 1000;        // 실행이 목록에 나타나기까지 기다리는 시간
const RUN_TIMEOUT_MS = 25 * 60 * 1000;        // 이보다 오래된 '진행 중' 기록은 버린다
const AUTO_RUN_AFTER_MS = 5 * 60 * 1000;      // 페이지를 열 때 마지막 결과가 이보다 오래됐으면 자동으로 다시 수집
const STORE = { token: 'dsr.app.token', tickers: 'dsr.app.tickers', pending: 'dsr.app.pending', last: 'dsr.app.last' };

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

// 워크플로의 run-name이 "On-demand <종목> (<요청 ID>)"라서 제목으로 이번 요청의 실행을 찾는다
function findRun(runs, requestId) {
  return (runs || []).find((run) => String(run.display_title || run.name || '').endsWith('(' + requestId + ')')) || null;
}

function formatElapsed(ms) {
  const total = Math.max(0, Math.floor(ms / 1000));
  return Math.floor(total / 60) + ':' + String(total % 60).padStart(2, '0');
}

function describeRun(run, jobs) {
  if (!run) return 'GitHub에 실행을 요청했습니다';
  if (run.status === 'completed') return run.conclusion === 'success' ? '수집 완료, 결과를 불러오는 중' : '실행 실패';
  if (run.status !== 'in_progress') return 'GitHub에서 실행 대기 중';
  const steps = ((jobs || [])[0] || {}).steps || [];
  const current = steps.find((s) => s.status === 'in_progress') || steps.find((s) => s.status !== 'completed');
  if (!current) return '실행 중';
  const label = STEP_LABELS[current.name] || current.name;
  const index = steps.indexOf(current) + 1;
  return `실행 중: ${label} (${index}/${steps.length}단계)`;
}

function reportPageUrl(commitSha, requestId) {
  const data = `https://raw.githubusercontent.com/${REPO}/${commitSha}/ondemand/${requestId}.json`;
  return 'report.html?d=' + encodeURIComponent(data);
}

function apiErrorText(status) {
  if (status === 401) return 'GitHub 토큰이 올바르지 않거나 만료되었습니다. 설정에서 다시 넣어 주세요.';
  if (status === 403 || status === 404) {
    return '토큰 권한(이 저장소의 Actions 읽기·쓰기)이나 워크플로가 main에 올라가 있는지 확인해 주세요.';
  }
  if (status === 422) return 'GitHub가 실행 요청을 거절했습니다(워크플로 입력값 확인).';
  return 'GitHub에 연결하지 못했습니다' + (status ? ` (HTTP ${status})` : '') + '. 잠시 뒤 다시 시도해 주세요.';
}

// 페이지를 열 때: 진행 중인 실행이 있으면 이어서 확인, 아니면 결과가 없거나 오래됐거나 종목이 바뀌었을 때 다시 수집
function startupAction(state, now) {
  const { token, tickers, pending, last } = state;
  if (pending && pending.id && now - pending.startedAt < RUN_TIMEOUT_MS) return 'resume';
  if (!token || !tickers) return 'idle';
  if (!last || last.tickers !== tickers || now - last.finishedAt >= AUTO_RUN_AFTER_MS) return 'run';
  return 'idle';
}

// ---------- 화면 ----------

function createApp(doc, win) {
  const $ = (id) => doc.getElementById(id);
  const storage = win.localStorage;
  const load = (key) => { try { return JSON.parse(storage.getItem(key)); } catch (e) { return null; } };
  const save = (key, value) => (value == null ? storage.removeItem(key) : storage.setItem(key, JSON.stringify(value)));
  let generation = 0;   // 새 실행을 시작하면 이전 확인 루프를 멈춘다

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

  function setBusy(busy) {
    $('run').disabled = busy;
    $('run').textContent = busy ? '수집 중…' : '새로고침';
  }

  function showReport(last) {
    if (!last || !last.url) return;
    const frame = $('report-frame');
    if (frame.getAttribute('src') !== last.url) frame.setAttribute('src', last.url);
    frame.hidden = false;
    $('empty').hidden = true;
  }

  async function gh(path, options = {}) {
    const token = load(STORE.token);
    let response;
    try {
      response = await win.fetch(API + path, {
        ...options,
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
        setStatus(`${pending.tickers} · 실행 실패(${run.conclusion}).`, { error: true, link: run.html_url });
        return;
      }
      setStatus(`${pending.tickers} · ${describeRun(run)}`);
      const path = `ondemand/${pending.id}.json`;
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
      setStatus(`${pending.tickers} · ${new Date(last.finishedAt).toLocaleString('ko-KR')} 수집 (${elapsed()} 걸림)`);
    } catch (e) {
      if (myGeneration !== generation) return;
      // 권한·찾기 실패는 다시 열어도 같으므로 진행 기록을 지운다. 연결 문제면 남겨 두어 다시 열 때 이어서 확인한다
      if ((e.status && e.status < 500) || e.userText) save(STORE.pending, null);
      setStatus(e.userText || apiErrorText(e.status), { error: true, link: run && run.html_url });
    } finally {
      if (myGeneration === generation) setBusy(false);
    }
  }

  async function start() {
    const { tickers, error } = parseTickers($('tickers').value);
    if (error) return setStatus(error, { error: true });
    if (!load(STORE.token)) {
      $('settings').open = true;
      return setStatus('먼저 아래 설정에서 GitHub 토큰을 넣어 주세요.', { error: true });
    }
    const text = tickers.join(', ');
    $('tickers').value = text;
    save(STORE.tickers, text);
    const pending = { id: newRequestId(), tickers: text, startedAt: Date.now() };
    const myGeneration = ++generation;
    setBusy(true);
    setStatus(`${text} · GitHub에 실행 요청 중`);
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
    const fromUrl = new URLSearchParams(win.location.search).get('t');
    const parsed = fromUrl ? parseTickers(fromUrl) : null;
    if (parsed && !parsed.error) save(STORE.tickers, parsed.tickers.join(', '));
    const state = {
      token: load(STORE.token), tickers: load(STORE.tickers), pending: load(STORE.pending), last: load(STORE.last),
    };
    $('tickers').value = state.tickers || '';
    $('token').value = state.token ? '(저장됨)' : '';

    $('run-form').addEventListener('submit', (event) => { event.preventDefault(); start(); });
    $('save-token').addEventListener('click', () => {
      const value = $('token').value.trim();
      if (!value || value === '(저장됨)') return;
      save(STORE.token, value);
      $('token').value = '(저장됨)';
      $('settings').open = false;
      setStatus('토큰을 저장했습니다. 종목을 넣고 새로고침을 누르세요.');
    });
    $('clear-token').addEventListener('click', () => {
      save(STORE.token, null);
      $('token').value = '';
      setStatus('토큰을 지웠습니다.');
    });

    showReport(state.last);
    if (state.last) {
      setStatus(`마지막 결과: ${state.last.tickers} · ${new Date(state.last.finishedAt).toLocaleString('ko-KR')}`);
    }
    if (!state.token) {
      $('settings').open = true;
      setStatus('처음 한 번, 아래 설정에서 GitHub 토큰을 넣어 주세요.');
    }
    const action = startupAction(state, Date.now());
    if (action === 'resume') track(state.pending, ++generation);
    else if (action === 'run') start();
  }

  return { init, start };
}

if (typeof document !== 'undefined' && typeof window !== 'undefined') {
  createApp(document, window).init();
}
if (typeof module !== 'undefined') {
  module.exports = {
    parseTickers, newRequestId, findRun, formatElapsed, describeRun, reportPageUrl, apiErrorText, startupAction,
    MAX_TICKERS, REPO,
  };
}
