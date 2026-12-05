const { app, BrowserWindow, ipcMain, session } = require('electron');
const { autoUpdater } = require('electron-updater');
const fs = require('node:fs');
const path = require('node:path');
const { pathToFileURL } = require('node:url');
const { secureServerOrigin: serverOriginFor, verifiedUpdateUrl: updateUrlFor } = require('./origin-policy.cjs');
const { isTrustedPosUrl, listSystemPrinters, resolvePrinterTest } = require('./printer-policy.cjs');

const {resolveReceipt,receiptHtml}=require('./receipt-print.cjs');
const activePrints=new Set();
const originalAttempts=new Set();

app.setAppUserModelId('com.rteqsolutions.pos');

function readConfiguration() {
  const file = path.join(app.getPath('appData'), 'rteq-pos-desktop', 'pos-config.json');
  try {
    return JSON.parse(fs.readFileSync(file, 'utf8'));
  } catch {
    return {};
  }
}

function secureServerOrigin() {
  const configured = readConfiguration().serverUrl || process.env.RTEQ_POS_SERVER_URL || '';
  const localDev = process.env.NODE_ENV === 'development' && process.env.RTEQ_POS_ALLOW_INSECURE_LOCAL === 'true';
  return serverOriginFor(configured, localDev);
}

let mainWindow;
let serverOrigin;

function showLocalOfflinePage(message) {
  if (mainWindow && !mainWindow.isDestroyed()) {
    mainWindow.loadFile(path.join(__dirname, 'offline.html'), { query: { message } });
  }
}

function validateIpcSender(event) {
  return mainWindow && event.sender === mainWindow.webContents;
}

function isLocalOfflinePage(target) {
  const offlineUrl = pathToFileURL(path.join(__dirname, 'offline.html')).href;
  return target === offlineUrl || target.startsWith(`${offlineUrl}?`);
}

function isTrustedPosPage(event) {
  if (!validateIpcSender(event) || !serverOrigin) return false;
  return isTrustedPosUrl(event.sender.getURL(), serverOrigin);
}

ipcMain.handle('pos:version', (event) => validateIpcSender(event) ? app.getVersion() : '');
ipcMain.handle('pos:printers', async (event) => {
  if (!isTrustedPosPage(event)) return [];
  try {
    return listSystemPrinters(await event.sender.getPrintersAsync());
  } catch {
    return [];
  }
});
ipcMain.handle('pos:print-test', async (event, request) => {
  if (!isTrustedPosPage(event)) return { success: false, reason: 'POS page required.' };
  let selection;
  try {
    selection = resolvePrinterTest(await event.sender.getPrintersAsync(), request);
  } catch {
    return { success: false, reason: 'Installed printers are unavailable.' };
  }
  if (!selection) return { success: false, reason: 'Select an installed Windows printer and supported paper width.' };
  return new Promise((resolve) => {
    try {
      event.sender.print({
        silent: false,
        deviceName: selection.printerName,
        usePrinterDefaultPageSize: true,
        margins: { marginType: 'none' },
      }, (success, failureReason) => resolve({ success: Boolean(success), reason: success ? '' : failureReason || 'Print job failed.' }));
    } catch {
      resolve({ success: false, reason: 'Print job failed.' });
    }
  });
});
ipcMain.handle('pos:print-receipt',async(event,request)=>{
  if(!isTrustedPosPage(event)||event.senderFrame!==event.sender.mainFrame)return {success:false,reason:'POS page required.'};
  let selection;
  try{selection=resolveReceipt(await event.sender.getPrintersAsync(),request);}catch{return {success:false,reason:'Printer unavailable.'};}
  if(!selection)return {success:false,reason:'Invalid receipt or printer selection.'};
  const key=selection.receipt.id;
  if(activePrints.size||(!selection.reprint&&originalAttempts.has(key)))return {success:false,reason:'Print already attempted; use a marked copy.'};
  if(originalAttempts.size>=10000&&!selection.reprint)return {success:false,reason:'Restart POS before printing more originals.'};
  activePrints.add(key);
  if(!selection.reprint)originalAttempts.add(key);
  let window;
  try{
    window=new BrowserWindow({show:false,webPreferences:{nodeIntegration:false,contextIsolation:true,sandbox:true,webSecurity:true}});
    window.webContents.setWindowOpenHandler(()=>({action:'deny'}));
    window.webContents.on('will-navigate',e=>e.preventDefault());
    await window.loadURL('data:text/html;charset=utf-8,'+encodeURIComponent(receiptHtml(selection)));
    if(!isTrustedPosPage(event))return {success:false,reason:'POS page changed.'};
    return await new Promise(resolve=>{
      window.webContents.print({silent:!selection.reprint,deviceName:selection.printerName,
        usePrinterDefaultPageSize:true,margins:{marginType:'none'},printBackground:false},
        (success,reason)=>resolve({success:Boolean(success),reason:success?'':reason||'Print job failed.'}));
    });
  }catch{return {success:false,reason:'Receipt print failed; review printer before reprinting.'};}
  finally{activePrints.delete(key);if(window&&!window.isDestroyed())window.destroy();}
});
ipcMain.handle('pos:retry', async (event) => {
  if (!validateIpcSender(event) || !serverOrigin) return false;
  await loadPos();
  return true;
});

async function loadPos() {
  serverOrigin = secureServerOrigin();
  if (!serverOrigin) {
    showLocalOfflinePage('Configure an approved HTTPS RTEQ OS server URL before using this POS app.');
    return;
  }
  try {
    await mainWindow.loadURL(`${serverOrigin}/workspace/pos`);
  } catch {
    showLocalOfflinePage('The RTEQ OS server is unavailable. Reconnect before creating or finalizing a sale.');
  }
}

function createWindow() {
  mainWindow = new BrowserWindow({
    width: 1440,
    height: 960,
    minWidth: 960,
    minHeight: 640,
    backgroundColor: '#f5f6f8',
    title: 'RTEQ POS',
    autoHideMenuBar: true,
    webPreferences: {
      preload: path.join(__dirname, 'preload.cjs'),
      nodeIntegration: false,
      contextIsolation: true,
      sandbox: true,
      webSecurity: true,
      allowRunningInsecureContent: false,
    },
  });

  const contents = mainWindow.webContents;
  contents.setWindowOpenHandler(() => ({ action: 'deny' }));
  contents.on('will-navigate', (event, target) => {
    if (isLocalOfflinePage(target)) return;
    if (!serverOrigin || new URL(target).origin !== serverOrigin) event.preventDefault();
  });
  contents.on('will-redirect', (event, target) => {
    if (isLocalOfflinePage(target)) return;
    if (!serverOrigin || new URL(target).origin !== serverOrigin) event.preventDefault();
  });
  contents.on('did-fail-load', (_event, code, _description, _url, isMainFrame) => {
    if (isMainFrame && code !== -3) showLocalOfflinePage('The RTEQ OS server is unavailable. Reconnect before creating or finalizing a sale.');
  });
  mainWindow.on('closed', () => { mainWindow = null; });
  loadPos();
}

app.whenReady().then(() => {
  session.defaultSession.setPermissionRequestHandler((_webContents, _permission, callback) => callback(false));
  createWindow();
  app.on('activate', () => { if (BrowserWindow.getAllWindows().length === 0) createWindow(); });

  const config = readConfiguration();
  const updateUrl = updateUrlFor(config.updateUrl || process.env.RTEQ_POS_UPDATE_URL || '');
  if (app.isPackaged) {
    if (updateUrl) autoUpdater.setFeedURL({ provider: 'generic', url: updateUrl });
    autoUpdater.checkForUpdatesAndNotify().catch(() => {});
  }
});

app.on('window-all-closed', () => { if (process.platform !== 'darwin') app.quit(); });
