import { useState } from "react"
import { Avatar } from "./Avatar"
import { Reconnect } from "./Connections"
import { WorkFields } from "./WorkFields"
import {
  api, colors, defaultRuntime, emptyPlan, navigate, selectSkill, settings, skillTitle, suggestedModel, unavailable, useAction,
  type Member, type Runtime, type Setup,
} from "./api"
import { Busy, Confirm, Dialog, ErrorNote, type Desk, type Editor } from "./shared"

const colorNames = ["蓝芽", "金猫", "天蓝色文件", "紫云", "粉色山峰", "紫兔", "橙色小屋", "绿叶"]

export function MemberEditor({ desk, editor, close }: { desk: Desk; editor: Editor; close: () => void }) {
  const current = editor.member
  const extra = editor.addSkill
  const [draft, setDraft] = useState<Setup>(() =>
    current
      ? { ...settings(current), skills: extra ? selectSkill(desk.data.skills, current.skills, extra).ids ?? current.skills : current.skills,
          tools: editor.addServer ? [...current.tools,editor.addServer].sort() : current.tools }
      : {
          name: "",
          role: "",
          instructions: "",
          runtime: defaultRuntime(desk.data),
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
  const defaultModel = suggestedModel(check)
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
  const profileOnly = changes.every(k => ["name", "role", "instructions", "runtime", "model"].includes(k))
  const affects = (!profileOnly || changes.includes("runtime")) &&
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
        <div className="dialog-body form-body member-identity">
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
                placeholder="例如，许澄"
                value={draft.name}
                onChange={(e) => update({ name: e.target.value })}
              />
            </label>
            <label>
              职责
              <input
                required
                maxLength={80}
                placeholder="例如，假设构想"
                value={draft.role}
                onChange={(e) => update({ role: e.target.value })}
              />
            </label>
          </div>
          <div className="form-grid">
            <label>
              模型服务
              <select
                aria-label="模型服务"
                value={draft.runtime}
                onChange={(e) => {
                  const runtime = e.target.value as Runtime
                  update({ runtime, model: "", terminal: runtime === "agy" ? "off" : draft.terminal })
                }}
              >
                <option value="codex">Codex</option>
                <option value="agy">Antigravity (agy)</option>
              </select>
            </label>
            <label>
              模型
              <select aria-label="模型" value={model} onChange={(e) => update({ model: e.target.value })} required>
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
          {warning && (
            <div className="warning note">
              {warning}{" "}
              <Reconnect desk={desk} name={draft.runtime} />
            </div>
          )}
          <details className="member-option">
            <summary>角色指令 <span className="hint">{actual.instructions || "可选"}</span></summary>
            <textarea
              rows={4}
              aria-label="角色指令"
              value={draft.instructions}
              maxLength={8000}
              placeholder="希望成员如何分析、引用材料和说明不确定性？"
              onChange={(e) => update({ instructions: e.target.value })}
            />
          </details>
          {onlyAddedSkills && extra && draft.skills.includes(extra.id) && (
            <div className="note" role="status">
              已为 {draft.name} 勾选“{skillTitle(extra)}” v{extra.version}。
              {!!extra.required_slugs?.length && "同时选中依赖 " + extra.required_slugs.join("、") + "。"}
              保存设置后生效，工具和课题授权不变。
            </div>
          )}
          {editor.addServer && draft.tools.includes(editor.addServer) && (
            <p className="note" role="status">已选中外部服务「{data.servers.find(s => s.id === editor.addServer)?.label}」。保存后，此成员可调用该服务的所有工具。</p>
          )}
          <details className="member-option member-permissions" open={editor.addServer ? true : undefined}>
            <summary>技能与权限
              <span className="hint">
                {draft.skills.length} 项技能 · {draft.tools.length} 项工具
              </span>
            </summary>
            <div className="form-body">
              <WorkFields desk={desk} value={draft} update={update} runtime={draft.runtime} />
            </div>
          </details>
          <span className="hint">成员可联网、使用终端和读写工作目录。课题委托需单独分配技能与服务，群聊不继承。</span>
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
      {confirm && profileOnly ? (
        <Confirm title="切换默认模型服务？" label="切换服务" close={() => setConfirm(false)}
          onConfirm={async () => { await submit() }} afterConfirm={close}>
          <p>跟随默认模型的对话后续会把近期问答和已授权资料发给新服务。已排队和正在执行的消息保持不变。</p>
        </Confirm>
      ) : confirm && onlyAddedSkills ? (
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
