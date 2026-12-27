import type { Agent } from "./model.mts"
import type { Product } from "./inquiry.mts"

export type Tool = {
  id: string; label: string; category: string; description: string; access: string; online?: boolean; produces?: Product[]
}
export type Scopes = Record<string, string[]>
export type Toolbox = {
  tools: Tool[]; presets: Scopes; skills?: { name: string; digest: string; description: string }[]
}
type Actor = Pick<Agent, "id" | "tools">

export function allowedTools(box: Toolbox, agent: Actor) {
  const preset = Object.hasOwn(box.presets, agent.id) ? box.presets[agent.id] : box.presets.custom
  return agent.tools?.filter(id => box.tools.some(t => t.id === id)) ?? preset
}

export function roundTools(box: Toolbox, agent: Actor, scopes: Scopes, online: boolean) {
  const granted = Object.hasOwn(scopes, agent.id) ? scopes[agent.id] : undefined
  return allowedTools(box, agent).filter(name =>
    (online || !box.tools.find(t => t.id === name)?.online) && (!granted || granted.includes(name)))
}

export function matchingTools(box: Toolbox, text: string, category: string) {
  const needle = text.trim().toLowerCase()
  return box.tools.filter(t => {
    if (category && category !== t.category) return false
    const fields = [t.label, t.description, t.id, t.category, t.access]
    if (t.id === "read_skill") for (const skill of box.skills ?? []) fields.push(skill.name, skill.description)
    return fields.some(v => v.toLowerCase().includes(needle))
  })
}
