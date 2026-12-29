const { contextBridge, ipcRenderer } = require("electron")

// Each function has a fixed purpose. File system paths never come from the page.
contextBridge.exposeInMainWorld("spur", {
  scanSkills: () => ipcRenderer.invoke("skills:scan"),
  openSkills: slug => ipcRenderer.invoke("skills:open", slug),
  importSkill: () => ipcRenderer.invoke("skills:import"),
  createSkill: (slug, method) => ipcRenderer.invoke("skills:create", slug, method),
  copySkill: (key, slug) => ipcRenderer.invoke("skills:copy", key, slug),
  addStarter: key => ipcRenderer.invoke("skills:starter", key),
  reviewSkill: slug => ipcRenderer.invoke("skills:review", slug),
  saveSkill: (slug, checksum, previous) => ipcRenderer.invoke("skills:save", slug, checksum, previous),
  onReconnect(callback) {
    const listener = () => callback()
    ipcRenderer.on("spur:reconnected", listener)
    return () => ipcRenderer.removeListener("spur:reconnected", listener)
  },
})
