// 종목 조회 앱 - 윈도우 (Electron). 화면은 www/(lookup_app/build_web.py가 docs/에서 모은 파일)를 그대로 띄운다.
// 회사명 검색(Yahoo)은 브라우저에서 CORS로 막혀 있어서 이 메인 프로세스가 대신 요청한다(preload.js의 stockLookupNative.search).
const path = require('path');
const { app, BrowserWindow, ipcMain, net, shell } = require('electron');

const SEARCH_URL = 'https://query2.finance.yahoo.com/v1/finance/search?quotesCount=8&newsCount=0&listsCount=0&q=';
const MAX_QUERY_LENGTH = 60;

const isWebUrl = (url) => /^https?:\/\//i.test(String(url || ''));

function createWindow() {
  const win = new BrowserWindow({
    width: 960,
    height: 1000,
    minWidth: 360,
    minHeight: 480,
    title: '종목 조회',
    autoHideMenuBar: true,
    icon: path.join(__dirname, 'www', 'lookup', 'icon-512.png'),
    webPreferences: {
      preload: path.join(__dirname, 'preload.js'),
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: true,
    },
  });
  // 기사·공시 링크와 GitHub 링크는 기본 브라우저로 연다
  win.webContents.setWindowOpenHandler(({ url }) => {
    if (isWebUrl(url)) shell.openExternal(url);
    return { action: 'deny' };
  });
  win.webContents.on('will-navigate', (event, url) => {
    if (isWebUrl(url)) {
      event.preventDefault();
      shell.openExternal(url);
    }
  });
  win.loadFile(path.join(__dirname, 'www', 'lookup', 'index.html'));
}

ipcMain.handle('stock-lookup:search', async (_event, query) => {
  const text = String(query || '').trim().slice(0, MAX_QUERY_LENGTH);
  if (!text) return { quotes: [] };
  const response = await net.fetch(SEARCH_URL + encodeURIComponent(text));
  if (!response.ok) throw new Error('HTTP ' + response.status);
  return response.json();
});

if (!app.requestSingleInstanceLock()) {
  app.quit();
} else {
  app.on('second-instance', () => {
    const [win] = BrowserWindow.getAllWindows();
    if (win) {
      if (win.isMinimized()) win.restore();
      win.focus();
    }
  });
  app.whenReady().then(createWindow);
  app.on('window-all-closed', () => app.quit());
}
