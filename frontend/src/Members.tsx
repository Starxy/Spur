import { useState } from "react"
import {
  ArrowRight,
  CheckCircle2,
  ChevronRight,
  Copy,
  MessageSquare,
  Pencil,
  Plus,
  Search,
  UserPlus,
  UserRoundCheck,
  UserRoundMinus,
  X,
} from "lucide-react"
import { WorkFields, skillLabels, toolLabels, environmentTitle } from "./WorkFields"
import { Avatar } from "./Avatar"
import { Example, ReadingExample } from "./Example"
import { MemoryButton } from "./Memory"
import { Research } from "./Research"
import { RoomList } from "./RoomList"
import {
  active,
  api,
  colors,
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
  useAction,
  type Member,
  type Runtime,
  type Setup,
  type Summary,
} from "./api"
import { Back, Busy, Confirm, Dialog, ErrorNote, Icon, Start, StatusLabel, type Desk, type Editor } from "./shared"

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
  return (
    <div className="welcome">
      <div className="welcome-lead">
        <div>
          <h2>组建你的科研团队</h2>
          <p>
            为第一位 AI 成员设定职责和模型，
            <br className="desktop-break" />
            就能直接单聊、一起核对材料。
          </p>
          <div className="line">
            <button className="primary" onClick={() => edit({})}>
              <UserPlus size={17} />
              创建成员
            </button>
            <ReadingExample desk={desk} design />
            <Example desk={desk} />
          </div>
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
        <div className="heading">
          <div>
            <h2>{data.rooms.length ? "工作记录" : "单聊记录"}</h2>
            <p>关闭网页后，运行中的本机后台会继续处理消息。</p>
          </div>
          <button className="primary" onClick={desk.start}>
            <Plus size={17} />
            新建单聊
          </button>
        </div>
        {(data.chats.length > 0 || data.rooms.length > 0) && (
          <SearchBox
            value={keyword}
            set={setKeyword}
            hint={data.rooms.length ? "查找课题、群聊、单聊或成员" : "查找单聊标题或成员"}
          />
        )}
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

export function SearchBox({ value, set, hint }: { value: string; set: (value: string) => void; hint: string }) {
  return (
    <div className="search">
      <Search size={15} />
      <input aria-label={hint} placeholder={hint} value={value} onChange={(e) => set(e.target.value)} />
      {value && (
        <Icon label="清除搜索" onClick={() => set("")}>
          <X size={14} />
        </Icon>
      )}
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
            <h2>我的成员</h2>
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
                    <span className="ellipsis hint">{ready || m.disabled ? modelLabel(m, data) : "检查连接"}</span>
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
                <Icon label={"查看" + m.name + "的资料"} onClick={() => navigate("person", m.id)}>
                  <ChevronRight size={17} />
                </Icon>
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
            <h2>
              {m.name}
              {!!m.disabled && <span className="hint"> 已停用</span>}
            </h2>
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
            <dt>工作环境</dt>
            <dd>
              {environmentTitle(m)}　{modes[m.terminal]}
            </dd>
            <dt>技能</dt>
            <dd>{skillLabels(m, data).join("、") || "未分配"}</dd>
            <dt>MCP 工具</dt>
            <dd>{toolLabels(m, data).join("、") || "仅随任务提供的基础工具"}</dd>
            <dt>角色指令</dt>
            <dd className="pre">{m.instructions || "未填写"}</dd>
          </dl>
          {warning ? (
            <p className="warning note">
              {warning}
              <button className="link" onClick={desk.connections}>
                检查连接
              </button>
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

const colorNames = ["绿芽", "金猫", "蓝色文件", "紫云", "粉色山峰", "紫兔", "橙色小屋", "绿叶"]

export function MemberEditor({ desk, editor, close }: { desk: Desk; editor: Editor; close: () => void }) {
  const current = editor.member
  const extra = editor.addSkill
  const [draft, setDraft] = useState<Setup>(() =>
    current
      ? { ...settings(current), skills: extra ? [...current.skills, extra.id].sort() : current.skills }
      : {
          name: "",
          role: "",
          instructions: "",
          runtime: "codex",
          model: "",
          color: "jade",
          ...emptyPlan,
          ...editor.template,
        }
  )
  const { data } = desk
  const action = useAction()
  const [confirm, setConfirm] = useState(false)
  const check = data.runtimes[draft.runtime]
  const defaultModel = check.models.find((o) => o.default)?.id || ""
  const model = draft.model || defaultModel
  const actual: Setup = {
    ...draft,
    model,
    name: draft.name.trim(),
    role: draft.role.trim(),
    instructions: draft.instructions.trim(),
  }
  const warning = unavailable(actual, check, data.runtimes.codex)
  const changes = current ? (Object.keys(actual) as (keyof Setup)[]).filter(
    (k) => k !== "color" && JSON.stringify(actual[k]) !== JSON.stringify(current[k])
  ) : []
  const onlyAddedSkills = current && changes.length === 1 && changes[0] === "skills" &&
    actual.skills.length > current.skills.length && current.skills.every(id => actual.skills.includes(id))
  const inRooms = data.rooms.filter(r => r.member_ids.includes(current?.id || ""))
  const affects = changes.length > 0 &&
    (data.chats.some(c => c.member_id === current?.id) || (!onlyAddedSkills && inRooms.length > 0))
  const update = (values: Partial<Setup>) => {
    setDraft({ ...draft, ...values })
    action.setError("")
  }
  const submit = async () => {
    const result = current
      ? await api<Member>("/members/" + current.id, "PUT", {
          ...actual,
          revision: current.revision,
          disabled: !!current.disabled,
        })
      : await api<Member>("/members", "POST", actual)
    return result
  }
  function saved(member: Member) {
    if (!current) {
      if (editor.onCreated) editor.onCreated(member)
      else navigate("person", member.id)
    }
    close()
  }
  return (
    <Dialog title={current ? "编辑成员" : "创建成员"} close={close} className="member-editor" busy={action.busy}>
      <form
        onSubmit={(e) => {
          e.preventDefault()
          if (affects) setConfirm(true)
          else void action.run(submit, saved)
        }}
      >
        <div className="dialog-body member-columns">
          <div className="form-body member-identity">
            <fieldset className="faces">
              <legend>成员头像</legend>
              {colors.map((c, i) => (
                <button
                  key={c}
                  type="button"
                  aria-label={colorNames[i]}
                  title={colorNames[i]}
                  aria-pressed={draft.color === c}
                  onClick={() => update({ color: c })}
                >
                  <Avatar color={c} size={38} />
                </button>
              ))}
            </fieldset>
            <div className="form-grid">
              <label>
                名字
                <input
                  data-focus
                  required
                  maxLength={32}
                  placeholder="例如，Nora"
                  value={draft.name}
                  onChange={(e) => update({ name: e.target.value })}
                />
              </label>
              <label>
                职责
                <input
                  required
                  maxLength={80}
                  placeholder="例如，统计方法审查"
                  value={draft.role}
                  onChange={(e) => update({ role: e.target.value })}
                />
              </label>
            </div>
            <label>
              角色指令 <span className="hint">可选</span>
              <textarea
                rows={3}
                value={draft.instructions}
                maxLength={8000}
                placeholder="希望成员如何分析、引用材料和说明不确定性？"
                onChange={(e) => update({ instructions: e.target.value })}
              />
            </label>
            <div className="form-grid">
              <label>
                运行时
                <select
                  value={draft.runtime}
                  onChange={(e) => {
                    const runtime = e.target.value as Runtime
                    update({ runtime, model: "", ...emptyPlan })
                  }}
                >
                  <option value="codex">Codex</option>
                  <option value="agy">Antigravity</option>
                </select>
              </label>
              <label>
                模型
                <select value={model} onChange={(e) => update({ model: e.target.value })} required>
                  {!model && (
                    <option value="">
                      {check.checking ? "正在读取模型…" : check.models.length ? "默认模型不可用，请选择" : "暂时没有可用模型"}
                    </option>
                  )}
                  {model && !check.models.some((o) => o.id === model) && (
                    <option value={model}>{model}（未核实）</option>
                  )}
                  {check.models.map((o) => (
                    <option key={o.id} value={o.id}>
                      {o.id}{o.effort && " · " + o.effort}
                    </option>
                  ))}
                </select>
              </label>
            </div>
          </div>
          <div className="form-body member-permissions">
            {onlyAddedSkills && extra && draft.skills.includes(extra.id) && (
              <div className="note" role="status">
                已为 {draft.name} 勾选“{extra.name}” v{extra.version}。保存设置后生效，工具和课题授权不变。
              </div>
            )}
            <WorkFields desk={desk} value={draft} update={update} runtime={draft.runtime} />
            {warning ? (
              <div className="warning note">
                {warning}{" "}
                <button type="button" className="link" onClick={desk.connections}>
                  运行连接
                </button>
              </div>
            ) : (
              <div className="success line">
                <CheckCircle2 size={15} />
                模型可用{draft.terminal !== "off" && "，终端自检通过"}
              </div>
            )}
          </div>
        </div>
        <ErrorNote message={action.error} />
        <div className="actions">
          <button type="button" className="secondary" disabled={action.busy} onClick={close}>
            取消
          </button>
          <button
            type="submit"
            className="primary"
            disabled={action.busy || !actual.name || !actual.role || !model || (!current && !!warning)}
          >
            {action.busy && <Busy />}
            {current ? "保存设置" : "创建成员"}
          </button>
        </div>
      </form>
      {confirm && onlyAddedSkills ? (
        <Confirm
          title="给单聊新增技能？"
          label="新增并收回单聊材料"
          close={() => setConfirm(false)}
          onConfirm={async () => { await submit() }}
          afterConfirm={close}
        >
          <p>该成员的单聊将取消排队、请求中断进行中的工作，并从新会话开始。已有记录可回看，材料需重新授权。</p>
          <p>群聊和课题继续原有安排。要在课题中使用新技能，请另行勾选委托权限。</p>
        </Confirm>
      ) : confirm && (
        <Confirm
          title={
            inRooms.length
              ? "更改成员的工作设置？"
              : "更改所有单聊的成员设置？"
          }
          close={() => setConfirm(false)}
          label="更改并收回授权"
          onConfirm={async () => { await submit() }}
          afterConfirm={close}
        >
          <p>将收回该成员已有的材料与课题工作权限，取消排队并请求中断正在进行的工作。旧会话保留给你回看。</p>
          <p>之后从独立的新会话开始，需要重新选择可分享的材料。</p>
          {inRooms.length > 0 && (
            <p>
              同时停止所在群聊和课题的现有安排，收回该成员的负责人权限。涉及{" "}
              {inRooms.map((r) => r.title).join("、")}
              。
            </p>
          )}
        </Confirm>
      )}
    </Dialog>
  )
}
