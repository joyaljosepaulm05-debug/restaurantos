const { contextBridge } = require('electron');

// Expose safe APIs to the renderer (Next.js)
// Currently nothing needed — the app runs entirely through HTTP
contextBridge.exposeInMainWorld('electronAPI', {
  platform: process.platform,
  version:  process.versions.electron,
});