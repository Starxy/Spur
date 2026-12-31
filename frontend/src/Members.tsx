import { useState } from "react"
import {
  ArrowRight,
  CheckCircle2,
  ChevronRight,
  Copy,
  MessageSquare,
  Pencil,
  Plus,
  UserPlus,
  UserRoundCheck,
  UserRoundMinus,
} from "lucide-react"
import { skillLabels, toolLabels, environmentTitle } from "./WorkFields"
import { Avatar } from "./Avatar"
import { Reconnect } from "./Connections"
import { MemoryButton } from "./Memory"
import { Research } from "./Research"
import { RoomList } from "./RoomList"
import {
  active,
  api,
  emptyPlan,
  goChat,
  memberWorking,
  modes,
  names,
  modelLabel,
  navigate,
  settings,
  showTime,
  unavailable,
  type Member,
  type Setup,
  type Summary,
} from "./api"
import { Back, Confirm, Icon, SearchBox, Start, StatusLabel, type Desk } from "./shared"

const templates: Partial<Setup>[] = [
  {
    name: "Nora",
    role: "统计方法审查",
    color: "indigo",
    instructions: "审查研究设计、对照条件与统计假设。引用材料时标出原文位置，说明还缺哪些证据。",
  },
  {
    name: "Miles",
    role: "研究规划",
    color: "jade",
    instructions: "梳理研究目标和现有证据，找出关键分歧与下一步需要决定的事。区分已有发现与待验证的设想。",
  },
  {
    name: "Zoe",
    role: "数据分析",
    color: "sky",
    instructions: "核对数据质量和计算过程，复查结果并解释差异。修改程序时保留原件，写明验证方法。",
  },
]

function Welcome({ desk }: { desk: Desk }) {
  const { edit } = desk
  const setup = desk.data.setup_required
  return (
    <div className="welcome">
      <div className="welcome-lead">
        <div>
          <h1>组建你的科研团队</h1>
          {setup ? <p>连接 Codex 或 Antigravity，<br />自动为三位成员配好模型。</p> : <p>
            为第一位 AI 成员设定职责和模型，
            <br className="desktop-break" />
            就能直接单聊、一起核对材料。
          </p>}
          {setup ? <button className="primary" onClick={desk.connections}>连接 AI 服务</button>
          : <button className="primary" onClick={() => edit({})}>
            <UserPlus size={17} />
            创建成员
          </button>}
        </div>
        <Research />
      </div>
      <h3>从角色模板开始</h3>
      <div className="templates">
        {templates.map((t, i) => (
          <button key={t.name} onClick={() => edit({ template: t })}>
            <Avatar color={t.color} size={44} />
            <span className="grow">
              <span className="human">
                <strong>{t.name}</strong>
                <span>{t.role}</span>
              </span>
              <span className="hint">
                {
                  [
                    "检查分析假设，标出需要补证的原文",
                    "梳理研究问题，整理下一步计划",
                    "核对数据与代码，解释结果差异",
                  ][i]
                }
              </span>
            </span>
            <ArrowRight size={17} />
          </button>
        ))}
      </div>
    </div>
  )
}

export function Chats({ chats, desk }: { chats: Summary[]; desk: Desk }) {
  return (
    <div className="list">
      {chats.map((c) => {
        const person = desk.data.members.find((m) => m.id === c.member_id)!
        return (
          <button key={c.id} className="list-row" onClick={() => goChat(c.id)}>
            <Avatar color={person.color} working={active(c.status)} size={36} />
            <span className="grow">
              <strong className="ellipsis">{c.title || "新单聊"}</strong>
              <span className="hint line">
                {person.name}
                <span>{showTime(c.updated_at)}</span>
              </span>
            </span>
            <StatusLabel value={c.status} />
            <ChevronRight size={16} />
          </button>
        )
      })}
    </div>
  )
}

export function Work({ desk }: { desk: Desk }) {
  const [keyword, setKeyword] = useState("")
  const { data } = desk
  const all = data.chats.filter((c) => {
    const name = data.members.find((m) => m.id === c.member_id)?.name
    return (c.title + " " + name).toLowerCase().includes(keyword.trim().toLowerCase())
  })
  const teams = data.rooms
    .filter(
      (r) =>
        r.stage !== "archived" &&
        (
          r.title +
          " " +
          r.goal +
          " " +
          data.members
            .filter((m) => r.member_ids.includes(m.id))
            .map((m) => m.name)
            .join(" ")
        )
          .toLowerCase()
          .includes(keyword.trim().toLowerCase())
    )
    .sort((a, b) => urgency(b) - urgency(a))
  function urgency(r: (typeof data.rooms)[number]) {
    if (r.stage !== "active") return 0
    if (r.decisions || r.issues) return 3
    return r.active ? 2 : r.pending ? 1 : 0
  }
  const needs = all.filter((c) => c.status === "unknown" || c.status === "blocked" || c.status === "failed")
  const ongoing = all.filter((c) => active(c.status))
  const history = all.filter((c) => !needs.includes(c) && !ongoing.includes(c))
  return (
    <div className="page-scroll">
      <div className="page">
        <div className="heading work-heading">
          <h1>后台工作</h1>
          {(data.chats.length > 0 || data.rooms.length > 0) && (
            <SearchBox value={keyword} set={setKeyword} hint="查找记录或成员" />
          )}
          <button className="primary" onClick={desk.start}>
            <Plus size={17} />
            新建单聊
          </button>
        </div>
        {!!teams.length && (
          <section>
            <h3>课题与群聊</h3>
            <RoomList desk={desk} rooms={teams} work />
          </section>
        )}
        {!all.length && !teams.length && (
          <p className="empty">{keyword ? "没有匹配的记录。" : "还没有工作记录。选择一位成员开始对话。"}</p>
        )}
        {needs.length > 0 && (
          <section>
            <h3>需要处理</h3>
            <Chats chats={needs} desk={desk} />
          </section>
        )}
        {ongoing.length > 0 && (
          <section>
            <h3>后台工作</h3>
            <Chats chats={ongoing} desk={desk} />
          </section>
        )}
        {history.length > 0 && (
          <section>
            <h3>其他单聊</h3>
            <Chats chats={history} desk={desk} />
          </section>
        )}
      </div>
    </div>
  )
}

export function Members({ desk }: { desk: Desk }) {
  const { data, edit } = desk
  const [disabled, setDisabled] = useState(false)
  const [keyword, setKeyword] = useState("")
  const members = data.members.filter(
    (m) => !!m.disabled === disabled && (m.name + m.role).toLowerCase().includes(keyword.trim().toLowerCase())
  )
  if (!data.members.length)
    return (
      <div className="page-scroll welcome-page">
        <Welcome desk={desk} />
      </div>
    )
  return (
    <div className="page-scroll">
      <div className="page">
        <div className="heading">
          <div>
            <h1>我的成员</h1>
            <MemoryButton label="团队约定" />
          </div>
          <button className="primary" onClick={() => edit({})}>
            <UserPlus size={17} />
            创建成员
          </button>
        </div>
        <div className="filter-bar">
          <div className="segments">
            <button aria-pressed={!disabled} onClick={() => setDisabled(false)}>
              在用
            </button>
            <button aria-pressed={disabled} onClick={() => setDisabled(true)}>
              已停用
            </button>
          </div>
          <SearchBox hint="查找成员或职责" value={keyword} set={setKeyword} />
        </div>
        {!members.length && (
          <p className="empty">
            {keyword ? "没有匹配的成员。" : disabled ? "没有已停用的成员。" : "可以在已停用列表中恢复成员。"}
          </p>
        )}
        <div className="list">
          {members.map((m) => {
            const chats = data.chats.filter((c) => c.member_id === m.id)
            const ready = !unavailable(m, data.runtimes[m.runtime], data.runtimes.codex)
            const login = !disabled && data.runtimes[m.runtime].state === "login"
            return (
              <div className="member-row" key={m.id}>
                <button className="list-row" onClick={() => navigate("person", m.id)}>
                  <Avatar color={m.color} size={42} working={memberWorking(data, m.id)} />
                  <span className="grow">
                    <strong className="ellipsis">{m.name}</strong>
                    <span className="ellipsis hint">{m.role}</span>
                  </span>
                  <span className="runtime-column">
                    <span>{names[m.runtime]}</span>
                    <span className="ellipsis hint">{ready || m.disabled ? modelLabel(m, data) : login ? "需要登录" : "检查连接"}</span>
                  </span>
                </button>
                {disabled ? (
                  <button className="secondary" onClick={() => navigate("person", m.id)}>
                    查看成员
                  </button>
                ) : chats.length ? (
                  <button className="secondary" onClick={() => goChat(chats[0].id)}>
                    <MessageSquare size={15} />
                    继续单聊
                  </button>
                ) : (
                  <Start member={m} className="secondary" />
                )}
                {login ? <Reconnect desk={desk} name={m.runtime} compact /> :
                <Icon label={"查看" + m.name + "的资料"} onClick={() => navigate("person", m.id)}>
                  <ChevronRight size={17} />
                </Icon>}
              </div>
            )
          })}
        </div>
        <div className="template-shortcuts">
          <span>从模板创建</span>
          {templates.map((t) => (
            <button key={t.name} onClick={() => edit({ template: t })}>
              <Avatar size={24} color={t.color} />
              {t.role}
            </button>
          ))}
        </div>
      </div>
    </div>
  )
}

export function Person({ m, desk }: { m: Member; desk: Desk }) {
  const [confirm, setConfirm] = useState<Member>()
  const { data } = desk
  const chats = data.chats.filter((c) => c.member_id === m.id)
  const check = data.runtimes[m.runtime]
  const warning = unavailable(m, check, data.runtimes.codex)
  return (
    <div className="page-scroll">
      <div className="page">
        <div className="line">
          <Back label="返回成员列表" onClick={() => navigate("members")} />
          我的成员
        </div>
        <div className="heading person-heading">
          <Avatar size={64} color={m.color} working={memberWorking(data, m.id)} />
          <div className="grow">
            <h1>
              {m.name}
              {!!m.disabled && <span className="hint"> 已停用</span>}
            </h1>
            <p>{m.role}</p>
          </div>
          {!m.disabled && <Start label="新建单聊" member={m} />}
        </div>
        <section className="profile">
          <div className="line">
            <h3 className="grow">成员设置</h3>
            <button className="link" onClick={() => desk.edit({ member: m })}>
              <Pencil size={15} />
              编辑
            </button>
          </div>
          <dl className="facts">
            <dt>运行时</dt>
            <dd>
              {names[m.runtime]}　{modelLabel(m, data)}
            </dd>
            <dt>原生模式</dt>
            <dd>联网搜索、工作目录读写与终端执行</dd>
            <dt>受限模式</dt>
            <dd>
              {environmentTitle(m)}　{modes[m.terminal]}
            </dd>
            <dt>技能</dt>
            <dd>{skillLabels(m, data).join("、") || "未分配"}</dd>
            <dt>MCP 服务</dt>
            <dd>{toolLabels({...m,tools:m.tools.filter(t=>t.startsWith("srv_"))},data).join("、") || "未分配"}</dd>
            <dt>其他授权</dt>
            <dd>{toolLabels({...m,tools:m.tools.filter(t=>!t.startsWith("srv_"))},data).join("、") || "无"}</dd>
            <dt>角色指令</dt>
            <dd className="pre">{m.instructions || "未填写"}</dd>
          </dl>
          {warning ? (
            <p className="warning note">
              {warning}
              <Reconnect desk={desk} name={m.runtime} />
            </p>
          ) : (
            <p className="line success">
              <CheckCircle2 size={15} />
              连接自检通过<span className="hint">每轮投递前会核对实际配置</span>
            </p>
          )}
        </section>
        <div className="profile-actions">
          <button
            className="quiet"
            onClick={() => desk.edit({ template: { ...settings(m), name: "", ...emptyPlan } })}
          >
            <Copy size={15} />
            复制成员
          </button>
          <button className="quiet" onClick={() => setConfirm(m)}>
            {m.disabled ? <UserRoundCheck size={16} /> : <UserRoundMinus size={16} />}
            {m.disabled ? "恢复成员" : "停用成员"}
          </button>
        </div>
        <section>
          {data.rooms.some((r) => r.member_ids.includes(m.id)) && (
            <>
              <h3>参与的课题与群聊</h3>
              <RoomList desk={desk} rooms={data.rooms.filter((r) => r.member_ids.includes(m.id))} />
            </>
          )}
        </section>
        <section>
          <h3>全部单聊</h3>
          {chats.length ? <Chats chats={chats} desk={desk} /> : <p className="empty">还没有单聊。</p>}
        </section>
        {confirm && (
          <Confirm
            close={() => setConfirm(undefined)}
            danger={!confirm.disabled}
            title={confirm.disabled ? "恢复这位成员？" : "停用这位成员？"}
            label={confirm.disabled ? "确认恢复" : "确认停用"}
            onConfirm={async () => {
              await api("/members/" + confirm.id, "PUT", {
                ...settings(confirm),
                revision: confirm.revision,
                disabled: !confirm.disabled,
              })
            }}
          >
            {confirm.disabled
              ? "恢复后需要重新邀请加入群聊和课题，并重新授权材料。"
              : "将该成员移出所有群聊和课题，收回授权。取消其单聊和相关群聊、课题的排队工作，请求中断在途工作。保留已有记录和署名。"}
          </Confirm>
        )}
      </div>
    </div>
  )
}
