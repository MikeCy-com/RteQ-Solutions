const { contextBridge, ipcRenderer } = require('electron');

contextBridge.exposeInMainWorld('rteqPosDesktop', Object.freeze({
  version: () => ipcRenderer.invoke('pos:version'),
  retryConnection: () => ipcRenderer.invoke('pos:retry'),
}));
