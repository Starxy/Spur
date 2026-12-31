import { expect, type Page } from "@playwright/test"

export async function project(p: Page, fixture = "project"): Promise<string> {
  const response = await p.request.post("/api/test/" + fixture, { headers: { "X-Spur-Client": "v2" }, data: {} })
  expect(response.ok()).toBeTruthy()
  return (await response.json()).room_id
}
