const { contextBridge, ipcRenderer } = require('electron');

contextBridge.exposeInMainWorld('rteqPosDesktop', Object.freeze({
  version: () => ipcRenderer.invoke('pos:version'),
  printers: () => ipcRenderer.invoke('pos:printers'),
  printReceipt: (request) => ipcRenderer.invoke('pos:print-receipt', request),
  printTestSlip: (request) => ipcRenderer.invoke('pos:print-test', request),
  retryConnection: () => ipcRenderer.invoke('pos:retry'),
}));
