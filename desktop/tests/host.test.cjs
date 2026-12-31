const { test } = require("node:test")
const assert = require("node:assert/strict")
const fs = require("node:fs/promises")
const os = require("node:os")
const path = require("node:path")
const { Backend, route, ROOT, isApp, externalLink, serviceOptions } = require("../host.cjs")

test("allow only the local app frame and ordinary web links", () => {
  assert.ok(isApp(ROOT))
  assert.ok(isApp(ROOT + "#members"))
  for (const target of ["file:///c:/file", "javascript:alert(1)", "data:text/plain,test", "https://fake@domain.com", "spur://desk.example.com/"])
    assert.ok(!externalLink(target) && !isApp(target))
  assert.equal(externalLink("https://example.org/paper").hostname, "example.org")
})

test("packaged assets cannot escape the UI directory", async () => {
  const blocked = () => assert.fail("unexpected backend request")
  for (const url of ["https://example.com/", ROOT + "main.cjs", ROOT + "assets/%2e%2e/package.json",
    ROOT + "api/state", ROOT + "assets/../../host.cjs"]) {
    assert.ok((await route(new Request(url), __dirname, blocked)).status >= 400)
  }
})

test("real private pipe supports large files and simultaneous requests, then lets go of the instance lock", async t => {
  const temp = await fs.mkdtemp(path.join(os.tmpdir(), "spur-desk-"))
  const host = new Backend({
    ...serviceOptions(false), script: path.join(__dirname, "service.py"), args: [temp],
  }, () => assert.fail("unexpected worker exit"))
  t.after(async () => {
    await host.close()
    await fs.rm(temp, { recursive: true, force: true })
  })
  const reply = await host.start()
  assert.equal(reply.event, "ready")
  const get = (url, body) => route(new Request(ROOT + "api/" + url, {
    method: body ? "POST" : "GET", headers: { "X-Spur-Client": "v2", "X-Spur-Filename": "readme.txt" }, body,
  }), temp, op => host.send(op))
  const text = "测试".repeat(200000)
  const info = await (await get("materials", text)).json()
  assert.equal(info.name, "readme.txt")
  const replies = await Promise.all([get("materials/" + info.id + "/file"), get("state"), get("methods")])
  assert.equal(await replies[0].text(), text)
  assert.equal((await replies[1].json()).materials[0].id, info.id)
  const methods = await replies[2].json()
  assert.equal(methods.length, 11)
  assert.deepEqual(methods.find(m => m.name === "ccf-idea-reviewer").dependencies, ["ccf-humanization", "ccf-common"])
  assert.deepEqual(methods.find(m => m.name === "nature-reviewer").dependencies, ["nature-shared"])
  await host.close()
  assert.equal(await fs.stat(path.join(temp, "store", "server.json")).catch(() => null), null)
  await assert.rejects(host.send({ op: "activity" }), /未连接/)
})
