import type { Skill } from "./api"

type Response<T> = Promise<{ value: T; error?: never } | { value?: never; error: string }>
export type SkillAsset = { path: string; sha256: string; size: number }
export type SavedSkill = Skill & { body: string; slug?: string; files?: SkillAsset[] }
export type WorkingCopy = {
  slug: string
  name: string
  description: string
  display_name?: string
  short_description?: string
  count: number
  scripts: number
  notes?: string[]
  explicit_only?: boolean
  default_prompt?: string
  upstream?: string
  required_slugs?: string[]
  ignored: number
  sha256: string
  previous: Pick<Skill, "id" | "version" | "family" | "name" | "sha256"> | null
  state: "new" | "changed" | "same"
}
export type SkillReview = WorkingCopy & {
  files: (SkillAsset & { text: string; state: "new" | "changed" | "same" })[]
  removed: string[]
}
export type SkillDirectory = {
  root: string
  items: (WorkingCopy | { slug: string; state: "error"; error: string })[]
  omitted: number
  starters: Record<string, { title: string; slug: string; description: string; scripts: number; dependencies: string[] }>
}
type Method = Pick<SavedSkill, "name" | "description" | "body">

export type FolderMode = "source" | "delivery"
export type DirectoryPick = { token: string; path: string }
export type DirectoryAccess = "read" | "write"
export type RegisteredFolder = {
  id: string; label: string; mode: FolderMode; path: string; inputs: number; exports: number
}
export type FolderReview = {
  token: string; key: string | null; mode: FolderMode; label: string; directory: string; skipped: number
  files: { name: string; sha256: string; size: number; state: "new" | "changed" | "same" }[]
}

declare global {
  interface Window {
    spur?: {
      menu(): Response<void>
      loginCodex(): Response<boolean>
      loginAgy(): Response<boolean>
      cancelLogin(): Response<boolean>
      scanSkills(): Response<SkillDirectory>
      reviewSkill(slug: string): Response<SkillReview>
      openSkills(slug?: string): Response<void>
      copySkill(id: string, slug: string): Response<{ slug: string }>
      createSkill(slug: string, method: Method): Response<Skill>
      addStarter(key: string): Response<{ slug: string }>
      importSkill(): Response<{ slug: string; ignored: number } | null>
      saveSkill(slug: string, checksum: string, previous?: string): Response<Skill>
      folders(): Response<RegisteredFolder[]>
      inspectFolder(mode: FolderMode, key?: string | null, previous?: string): Response<FolderReview | null>
      discardFolder(token: string): Response<void>
      confirmFolder(token: string, label: string, chosen: string[]): Response<{ id: string; materials: string[] }>
      revokeFolder(key: string): Response<{ id: string }>
      openFolder(key: string): Response<void>
      pickRoomFolder(): Response<DirectoryPick | null>
      discardRoomFolder(token: string): Response<void>
      createInFolder(form: object, token: string, access: DirectoryAccess): Response<{ id: string }>
      changeRoomFolder(key: string, revision: number, token: string | null, access: DirectoryAccess, empty: boolean): Response<void>
      openRoomFolder(key: string): Response<void>
      onReconnect(handle: () => void): () => void
    }
  }
}

export const desktop = window.spur

export async function local<T>(request: Response<T>): Promise<T> {
  const reply = await request
  if ("error" in reply) throw new Error(reply.error)
  return reply.value
}
