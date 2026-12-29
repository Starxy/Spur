import { useState } from "react"
import {
  BookOpen, BookOpenText, CalendarRange, ChartNoAxesCombined, CheckCheck, ChevronRight, CodeXml, GitCompare,
  FileDiff, FilePenLine, FlaskConical, ListChecks, Microscope, Presentation, Quote, Ruler, Scale, Table2,
  type LucideIcon,
} from "lucide-react"
import { skillTitle, type Member, type Skill } from "./api"
import { SearchBox } from "./Members"

export const skillIcons: Record<string, LucideIcon> = {
  question: Microscope, literature: BookOpenText, coverage: ListChecks, evidence: ChartNoAxesCombined,
  experiment: FlaskConical, brief: Presentation, writing: FilePenLine, decide: Scale, deliver: CheckCheck,
  schedule: CalendarRange, summary: Table2, compare: FileDiff, quantity: Ruler, contrast: GitCompare, claim: Quote,
  office: FilePenLine,
}
const labels = { all: "全部", general: "通用", research: "科研", personal: "个人" }
type Group = keyof typeof labels

export function SkillLibrary({ skills, members, show }: {
  skills: Skill[]
  members: Member[]
  show: (value: Skill) => void
}) {
  const [category, choose] = useState<Group>("all")
  const [filter, query] = useState("")
  const groups = Object.keys(labels) as Group[]
  const rows = skills.map(s => ({
    skill: s,
    group: s.category ?? "personal" as const,
    owners: members.filter(m => m.skills.includes(s.id)).map(m => m.name + (m.disabled ? "（已停用）" : "")),
  }))
  const counts = (key: Group) => key === "all" ? rows.length : rows.filter(r => r.group === key).length
  const terms = filter.trim().toLowerCase().split(/\s+/)
  const matches = rows.filter(({ skill: s, owners, group }) => {
    if (category !== "all" && group !== category) return false
    const text = [skillTitle(s), s.description, s.short_description, labels[group], s.slug && "$" + s.slug,
      s.script_count ? "python 脚本" : "", s.explicit_only ? "仅点名" : "", ...owners].join(" ").toLowerCase()
    return terms.every(term => text.includes(term))
  })
  return (
    <section className="skill-library" aria-label="已保存的技能">
      <div className="skills-filters">
        <div role="group" aria-label="技能分类">
          {groups.map(group => (group === "all" || counts(group) > 0 || category === group) && (
            <button key={group} type="button" onClick={() => choose(group)}
              aria-pressed={group === category}>
              {labels[group]} <span>{counts(group)}</span>
            </button>
          ))}
        </div>
        <SearchBox value={filter} set={query} hint="搜索技能、用途或成员" />
      </div>
      <div className="list resource-list">
        {matches.map(({ skill: s, group, owners }) => {
          const Glyph = skillIcons[s.starter || ""] || BookOpen
          return (
            <button key={s.id} type="button" className="list-row skill-row" onClick={() => show(s)}>
              <span className={"skill-symbol " + group}><Glyph size={19} /></span>
              <span className="grow">
                <span className="skill-name">
                  <strong>{skillTitle(s)}</strong>
                  <span className="version">v{s.version}</span>
                  {!!s.script_count && <span className="script-label"><CodeXml size={14} />Python</span>}
                  {s.explicit_only && <span className="warn-text">仅点名</span>}
                </span>
                <span className="hint">{s.short_description || s.description}</span>
                <span className="skill-meta">
                  {s.slug && <code>{"$" + s.slug}</code>}
                  {!!s.reference_count && <span>{s.reference_count} 份参考</span>}
                  {!!s.asset_count && <span>{s.asset_count} 份资源</span>}
                  <span className="skill-owners">{owners.join("、") || "未分配"}</span>
                </span>
              </span>
              <ChevronRight size={16} />
            </button>
          )
        })}
        {!matches.length && <div className="empty-skills" role="status">
          没有符合条件的技能
          <button type="button" className="link" onClick={() => { choose("all"); query("") }}>清除筛选</button>
        </div>}
      </div>
    </section>
  )
}
