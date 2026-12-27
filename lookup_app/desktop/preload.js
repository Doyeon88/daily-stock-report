// 화면(docs/lookup/app.js)에 회사명 검색 하나만 열어 준다. Node 기능은 화면에 넘기지 않는다.
const { contextBridge, ipcRenderer } = require('electron');

contextBridge.exposeInMainWorld('stockLookupNative', {
  search: (query) => ipcRenderer.invoke('stock-lookup:search', String(query || '')),
});
