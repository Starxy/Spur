import { useState } from "react"
import { ChevronRight, Plug, RefreshCw, Unplug } from "lucide-react"
import { api, showTime, type MCPServer, useAction } from "./api"
import { desktop } from "./desktop"
import { Busy, Confirm, Dialog, ErrorNote, type Desk } from "./shared"

export function ConnectServer({ close, saved }: {
  close: () => void; saved?: (server: MCPServer) => void
}) {
  const [transport, setTransport] = useState<"http" | "stdio">("http")
  const [label, setLabel] = useState("")
  const [url, setUrl] = useState("")
  const [command, setCommand] = useState("")
  const [args, setArgs] = useState("")
  const [trusted, trust] = useState(false)
  const action = useAction()
  const http = transport === "http"
  const config = http ? { label, url } : { label, command, args: args.split(/\r?\n/).filter(s => s.trim()) }
  return <Dialog title="接入 MCP 服务" close={close} busy={action.busy} className="skill-editor">
    <div className="dialog-body form-body">
      <label>服务名称
        <input data-focus value={label} onChange={e => setLabel(e.target.value)} maxLength={48} placeholder="例如，文献库" />
      </label>
      <div className="segments" role="group" aria-label="连接方式">
        <button type="button" aria-pressed={http} onClick={() => {setTransport("http"); trust(false)}}>Streamable HTTP</button>
        <button type="button" aria-pressed={!http} disabled={!desktop} onClick={() => {setTransport("stdio"); trust(false)}}>stdio</button>
      </div>
      {http ? <>
        <label>服务地址
          <input value={url} onChange={e => {setUrl(e.target.value); trust(false)}} placeholder="http://127.0.0.1:3000/mcp" />
        </label>
        <p className="hint">支持 HTTPS 和本机回环地址。地址中不能含账号、密钥或查询参数。{!desktop && "启动本机 stdio 服务请使用桌面版。"}</p>
      </> : <>
        <label>可执行文件
          <input value={command} onChange={e => {setCommand(e.target.value); trust(false)}} placeholder="例如，uvx 或 node.exe" />
        </label>
        <label>启动参数，每行一个
          <textarea rows={4} value={args} onChange={e => {setArgs(e.target.value); trust(false)}} placeholder="含空格的路径也写在同一行，无需引号" />
        </label>
        <p className="hint">检查和使用服务时会以你的系统账号运行此程序。参数保存在本机，请勿填写密码或令牌。</p>
      </>}
      <label className="line">
        <input type="checkbox" checked={trusted} onChange={e => trust(e.target.checked)} />
        <span>我信任此服务，允许{http ? "连接并读取工具清单" : "启动程序并读取工具清单"}。</span>
      </label>
      <p className="hint">接入后需分配给成员。获得授权的成员可以向服务发送参数并调用其全部工具，包括写入操作。</p>
      <ErrorNote message={action.error} />
    </div>
    <div className="actions">
      <button type="button" className="secondary" onClick={close} disabled={action.busy}>取消</button>
      <button type="button" className="primary" disabled={action.busy || !trusted || !label.trim() || !(http ? url : command).trim()}
        onClick={() => action.run(() => api<MCPServer>("/mcp/servers","POST",config), server => {saved?.(server); close()})}>
        {action.busy ? <Busy /> : <Plug size={15} />} 检测并接入
      </button>
    </div>
  </Dialog>
}

function ServerRow({ desk, server }: { desk: Desk; server: MCPServer }) {
  const action = useAction()
  const [remove, confirm] = useState(false)
  const [selected, select] = useState("")
  const owners = desk.data.members.filter(m => m.tools.includes(server.id))
  const available = desk.data.members.filter(m => !m.disabled && m.tools.length < 16 && !owners.includes(m))
  const member = available.find(m => m.id === selected)
  const path = "/mcp/servers/" + server.id
  const localOnly = server.transport === "stdio" && !desktop
  return <section className="mcp-server">
    <div className="line">
      <strong className="grow">{server.label}</strong>
      <span className="hint">{localOnly ? "仅桌面版" : server.enabled ? "已启用" : "已停用"}</span>
      <button type="button" className="secondary small" disabled={action.busy || localOnly}
        onClick={() => action.run(() => api(path, "PATCH", { enabled: !server.enabled }))}>
        {server.enabled ? "停用" : "启用"}
      </button>
      <button type="button" className="secondary small" disabled={action.busy || localOnly}
        onClick={() => action.run(() => api(path + "/check","POST",{}))}>
        {action.busy ? <Busy /> : <RefreshCw size={14} />} 检查连接
      </button>
      {!owners.length && <button type="button" className="link small" disabled={action.busy} onClick={() => confirm(true)}>移除</button>}
    </div>
    <p className="hint">{server.transport === "http" ? "Streamable HTTP" : "stdio"} · {server.endpoint} · 上次检查 {showTime(server.checked_at)}</p>
    <details>
      <summary>{server.tools.length} 项工具</summary>
      {server.tools.map(t => <div className="permission-row" key={t.name}>
        <span><strong>{t.name}</strong> {t.read_only && <span className="hint">服务声明只读</span>}
          <span className="hint">{t.description}</span></span>
      </div>)}
    </details>
    <div className="line">
      <span className="hint">{owners.length ? "已分配" : "尚未分配"}</span>
      {owners.map(m => <button type="button" key={m.id} className="link small"
        onClick={() => desk.edit({member:m})}>{m.name}{m.disabled ? "（已停用）" : ""}<ChevronRight size={13} /></button>)}
    </div>
    {!!available.length && !localOnly && <div className="line assign-skill">
      <select value={member?.id || ""} aria-label={"分配 " + server.label + " 给成员"} onChange={e => select(e.target.value)}>
        <option value="">选择成员</option>
        {available.map(m => <option key={m.id} value={m.id}>{m.name} · {m.role}</option>)}
      </select>
      <button type="button" disabled={!member} className="secondary small"
        onClick={() => member && desk.edit({member, addServer:server.id})}>分配服务</button>
    </div>}
    <ErrorNote message={action.error} />
    {remove && <Confirm close={() => confirm(false)} title="移除服务？" label="移除" danger
      onConfirm={async () => { await api(path + "/remove","POST",{}) }}>
      <p>将移除「{server.label}」的连接设置。历史工作记录继续保留。</p>
    </Confirm>}
  </section>
}

export function MCPServers({ desk }: { desk: Desk }) {
  const { servers } = desk.data
  return <>
    <p className="hint">原生模式按成员连接外部服务。启停和工具清单更新从下一轮生效，已经开始的调用会继续执行。</p>
    {servers.length ? servers.map(server => <ServerRow key={server.id} desk={desk} server={server} />) :
      <p className="hint line"><Unplug size={16} /> 尚未接入 MCP 服务。</p>}
  </>
}
