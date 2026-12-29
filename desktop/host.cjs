const { spawn } = require("node:child_process")
const { createInterface } = require("node:readline")
const { readFile } = require("node:fs/promises")
const path = require("node:path")

const ROOT = "spur://desk/"
const TYPES = { ".js": "text/javascript", ".css": "text/css", ".html": "text/html", ".woff2": "font/woff2" }
const CSP = [
  "default-src 'none'", "script-src 'self'", "connect-src 'self'", "img-src 'self' blob: data:",
  "style-src 'self' 'unsafe-inline'", "font-src 'self'", "object-src 'none'", "base-uri 'none'",
  "form-action 'none'", "frame-ancestors 'none'", "frame-src 'none'",
].join("; ")

function serviceOptions(packaged, resources) {
  const base = packaged ? path.join(resources, "service") : path.resolve(__dirname, "../backend")
  return {
    python: packaged ? path.join(base, "python.exe") : path.join(base, ".venv", "Scripts", "python.exe"),
    script: path.join(base, "spur", "desktop.py"),
    ui: packaged ? path.join(__dirname, "ui") : path.resolve(__dirname, "../frontend/build/desktop"),
  }
}

class Backend {
  constructor(options, lost) {
    this.options = options
    this.lost = lost
    this.pending = new Map()
    this.serial = 0
    this.closed = false
  }

  login() {
    const { python, script } = this.options
    return new Promise((resolve, reject) => {
      // Only the CLI gets a console. No provider output or credentials enter the page.
      const proc = spawn(python, ["-I", "-B", "-X", "utf8", script, "--login"], {
        cwd: path.dirname(script), windowsHide: true, stdio: "ignore",
      })
      proc.once("error", () => reject(new Error("无法打开登录窗口，请检查桌面版安装。")))
      proc.once("exit", code => code === 0 ? resolve(true)
        : reject(new Error("登录未完成。请检查本机是否已安装 Codex 命令行，或重新登录。")))
    })
  }

  start(takeover) {
    const { python, script, args = [] } = this.options
    const params = ["-I", "-B", "-X", "utf8", "-u", script, ...args]
    if (takeover) params.push("--take-over", takeover)
    const child = spawn(python, params, { cwd: path.dirname(script), windowsHide: true, stdio: "pipe" })
    this.child = child
    const lines = createInterface({ input: child.stdout, crlfDelay: Infinity })
    child.stderr.on("data", data => process.stderr?.write(data))
    child.stdin.on("error", () => child.stdin.destroy())
    this.ended = new Promise(resolve => child.once("close", resolve))
    return new Promise((resolve, reject) => {
      let started = false
      const timer = setTimeout(() => {
        reject(new Error("本机后台启动超时，请检查其他实例。"))
        child.stdin.end()
      }, 90000)
      child.once("error", () => reject(new Error("未找到桌面版运行环境，请重新安装。")))
      child.once("close", () => {
        clearTimeout(timer)
        const error = new Error("本机后台已断开，请检查投递记录后再操作。")
        reject(error)
        for (const { reject } of this.pending.values()) reject(error)
        this.pending.clear()
        if (!this.closed && started) this.lost()
      })
      lines.on("line", line => {
        let msg
        try {
          msg = JSON.parse(line)
        } catch {
          child.stdin.end()
          return
        }
        if (!started && msg.event) {
          clearTimeout(timer)
          if (msg.event === "failed") reject(new Error(msg.error))
          else if (msg.event === "ready" || msg.event === "occupied") {
            started = msg.event === "ready"
            resolve(msg)
          }
          return
        }
        this.pending.get(msg.id)?.resolve(msg)
        this.pending.delete(msg.id)
      })
    })
  }

  send(message) {
    if (this.closed || !this.child?.stdin.writable) return Promise.reject(new Error("本机后台未连接。"))
    if (this.pending.size >= 64) return Promise.reject(new Error("等待中的操作过多，请稍后重试。"))
    const id = ++this.serial
    return new Promise((resolve, reject) => {
      this.pending.set(id, { resolve, reject })
      this.child.stdin.write(JSON.stringify({ ...message, id }) + "\n", error => {
        if (error) {
          this.pending.delete(id)
          reject(new Error("本机后台已断开。"))
        }
      })
    })
  }

  close() {
    this.closed = true
    if (this.child?.stdin.writable) this.child.stdin.end()
    return this.ended
  }
}

function isApp(url) {
  return url === ROOT || url.startsWith(ROOT + "#")
}

function externalLink(raw) {
  try {
    const target = new URL(raw)
    if (["https:", "http:"].includes(target.protocol) && !target.username && !target.password) return target
  } catch {
    // A malformed link stays inert.
  }
}

function failure(status, message) {
  return Response.json({ message }, { status })
}

async function route(req, ui, send) {
  if (!req.url.startsWith(ROOT)) return failure(403, "请求来源不符。")
  const url = new URL(req.url)
  const headers = {
    "Content-Security-Policy": CSP, "Cache-Control": "no-store",
    "X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer",
  }
  if (url.pathname.startsWith("/api/")) {
    if (req.headers.get("X-Spur-Client") !== "v2") return failure(403, "请从桌面工作台访问。")
    const payload = Buffer.from(await req.arrayBuffer())
    if (payload.length > 8 * 1024 * 1024) return failure(413, "每份材料最多 8 MiB。")
    try {
      const result = await send({
        op: "api", path: url.pathname + url.search, method: req.method,
        filename: req.headers.get("X-Spur-Filename") || "", data: payload.toString("base64"),
      })
      if (result.error) return failure(result.status, result.error)
      return new Response(Buffer.from(result.data, "base64"), {
        status: result.status, headers: { ...headers, "Content-Type": result.type },
      })
    } catch {
      return failure(503, "桌面后台未连接。恢复后请核对是否已收到请求，再决定是否重试。")
    }
  }
  const file = url.pathname === "/" ? "index.html" : url.pathname.slice(1)
  if (req.method !== "GET" || (file !== "index.html" && !/^assets\/[\w.-]+\.(js|css|woff2)$/.test(file)))
    return failure(404, "未找到界面资源。")
  try {
    const data = await readFile(path.join(ui, file))
    const type = TYPES[path.extname(file)]
    return new Response(data, { headers: { ...headers, "Content-Type": type.startsWith("text/") ? type + "; charset=utf-8" : type } })
  } catch {
    return failure(404, "界面资源不完整。")
  }
}

module.exports = { Backend, serviceOptions, isApp, externalLink, route, ROOT }
