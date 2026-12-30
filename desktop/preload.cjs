const { contextBridge, ipcRenderer } = require("electron")

// Each function has a fixed purpose. File system paths never come from the page.
contextBridge.exposeInMainWorld("spur", {
  menu: () => ipcRenderer.invoke("window:menu"),
  loginCodex: () => ipcRenderer.invoke("codex:login"),
  loginAgy: () => ipcRenderer.invoke("agy:login"),
  cancelLogin: () => ipcRenderer.invoke("login:cancel"),
  scanSkills: () => ipcRenderer.invoke("skills:scan"),
  openSkills: slug => ipcRenderer.invoke("skills:open", slug),
  importSkill: () => ipcRenderer.invoke("skills:import"),
  createSkill: (slug, method) => ipcRenderer.invoke("skills:create", slug, method),
  copySkill: (key, slug) => ipcRenderer.invoke("skills:copy", key, slug),
  addStarter: key => ipcRenderer.invoke("skills:starter", key),
  reviewSkill: slug => ipcRenderer.invoke("skills:review", slug),
  saveSkill: (slug, checksum, previous) => ipcRenderer.invoke("skills:save", slug, checksum, previous),
  folders: () => ipcRenderer.invoke("folders:list"),
  inspectFolder: (mode, key, previous) => ipcRenderer.invoke("folders:inspect", mode, key, previous),
  discardFolder: token => ipcRenderer.invoke("folders:discard", token),
  confirmFolder: (token, label, chosen) => ipcRenderer.invoke("folders:confirm", token, label, chosen),
  revokeFolder: key => ipcRenderer.invoke("folders:revoke", key),
  openFolder: key => ipcRenderer.invoke("folders:open", key),
  pickRoomFolder: () => ipcRenderer.invoke("room:pick"),
  discardRoomFolder: token => ipcRenderer.invoke("room:discard", token),
  createInFolder: (form, token, access) => ipcRenderer.invoke("room:create", form, token, access),
  changeRoomFolder: (key, revision, token, access, empty) =>
    ipcRenderer.invoke("room:change", key, revision, token, access, empty),
  openRoomFolder: key => ipcRenderer.invoke("room:open", key),
  onReconnect(callback) {
    const listener = () => callback()
    ipcRenderer.on("spur:reconnected", listener)
    return () => ipcRenderer.removeListener("spur:reconnected", listener)
  },
})
