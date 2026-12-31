// Build only from locked dependencies, application sources and a clean uv CPython.
import { execFileSync } from "node:child_process"
import { copyFileSync, cpSync, existsSync, mkdirSync, mkdtempSync, readFileSync, renameSync, rmSync, writeFileSync } from "node:fs"
import { basename, dirname, join, relative, resolve } from "node:path"
import { packager } from "@electron/packager"
import { flipFuses, FuseVersion, FuseV1Options as Fuse } from "@electron/fuses"
import pkg from "./package.json" with { type: "json" }

if (process.platform !== "win32" || process.arch !== "x64") throw Error("请在 Windows x64 上打包。")
const root = import.meta.dirname
const backend = resolve(root, "../backend")
const build = join(root, "build")
const release = join(root, "release", pkg.version, "Spur-win32-x64")
mkdirSync(build, { recursive: true })
const stage = mkdtempSync(join(build, "pack-"))
const service = join(stage, "service")
const app = join(stage, "app")
const ui = resolve(root, "../frontend/build/desktop")
const run = (command, args) => execFileSync(command, args, { cwd: backend, windowsHide: true, stdio: "inherit" })

function bundlePython() {
  const python = execFileSync("uv", ["python", "find", "--system", "--managed-python", "3.12"], {
    cwd: backend, encoding: "utf-8", windowsHide: true,
  }).trim()
  const base = dirname(python)
  mkdirSync(service)
  for (const file of ["python.exe", "python3.dll", "python312.dll", "vcruntime140.dll", "vcruntime140_1.dll", "LICENSE.txt"]) {
    copyFileSync(join(base, file), join(service, file))
  }
  cpSync(join(base, "DLLs"), join(service, "DLLs"), {
    recursive: true,
    filter: file => !/^(_test|_ctypes_test|_tk|tk|tcl)/i.test(basename(file)),
  })
  const omit = new Set(["site-packages", "__pycache__", "idlelib", "tkinter", "turtledemo", "test", "tests", "ensurepip", "venv", "lib2to3"])
  cpSync(join(base, "Lib"), join(service, "Lib"), {
    recursive: true,
    filter: file => !omit.has(basename(file)) && !file.endsWith(".pyc"),
  })
  writeFileSync(join(service, "python312._pth"), "DLLs\nLib\n.\nimport site\n")
  const requirements = join(stage, "requirements.txt")
  run("uv", ["export", "--frozen", "--no-dev", "--no-emit-project", "--output-file", requirements, "--quiet"])
  run("uv", ["pip", "install", "--python", python, "--target", join(service, "Lib/site-packages"),
    "--link-mode", "copy", "--require-hashes", "--only-binary", ":all:", "--no-deps", "-r", requirements])
  const src = join(backend, "spur")
  cpSync(src, join(service, "spur"), {
    recursive: true,
    filter(file) {
      const name = relative(src, file).replaceAll("\\", "/")
      return !name || name === "schema.sql" || name === "upstream.toml" || /^\w+\.py$/.test(name)
    },
  })
  run(join(service, "python.exe"), ["-I", "-B", "-X", "utf8", "-c", `
import sys, win32api, win32job, yaml, sqlite3, pypdf
from pathlib import Path
from spur import starters
for key in starters.STARTERS:
    source = starters.package(key, Path(sys.argv[1]))
    for name, data in source.files.items():
        target = starters.METHODS / source.slug / name
        target.parent.mkdir(exist_ok=True, parents=True)
        target.write_bytes(data)
    assert starters.package(key).checksum == source.checksum, source.slug
import spur.desktop, spur.bridge
print("Verified", len(starters.STARTERS), "complete skill packages")
`, join(src, "methods")])
}

function prepareUI() {
  mkdirSync(app)
  for (const name of ["main.cjs", "shell.cjs", "host.cjs", "actions.cjs", "preload.cjs", "notices.cjs", "spur.ico"]) {
    copyFileSync(join(root, name), join(app, name))
  }
  cpSync(ui, join(app, "ui"), {
    recursive: true, filter: file => ["desktop", "assets", "index.html"].includes(basename(file)) || /\.(js|css|woff2)$/.test(file),
  })
  const { name, version, description, productName, main } = pkg
  writeFileSync(join(app, "package.json"), JSON.stringify({ name, version, description, productName, main }))
}

async function assemble() {
  const [folder] = await packager({
    dir: app, out: join(stage, "out"), name: pkg.productName, icon: join(root, "spur.ico"),
    arch: "x64", platform: "win32", electronVersion: pkg.devDependencies.electron, prune: false,
    win32metadata: { CompanyName: pkg.productName, FileDescription: pkg.description },
    asar: true, extraResource: [service, join(ui, "frontend-licenses.md")],
  })
  await flipFuses(join(folder, "Spur.exe"), {
    version: FuseVersion.V1,
    [Fuse.RunAsNode]: false,
    [Fuse.EnableNodeOptionsEnvironmentVariable]: false,
    [Fuse.EnableNodeCliInspectArguments]: false,
    [Fuse.EnableCookieEncryption]: true,
    [Fuse.EnableEmbeddedAsarIntegrityValidation]: true,
    [Fuse.OnlyLoadAppFromAsar]: true,
    [Fuse.GrantFileProtocolExtraPrivileges]: false,
  })
  return folder
}

try {
  prepareUI()
  bundlePython()
  const folder = await assemble()
  const guide = "开放讨论与技能.md"
  const bundledGuide = filename => readFileSync(filename, "utf8")
    .replaceAll("../docs/" + guide, guide)
    .replaceAll("../backend/spur/", "resources/service/spur/")
  writeFileSync(join(folder, "快速上手.md"), bundledGuide(join(root, "README.md")))
  writeFileSync(join(folder, guide), bundledGuide(join(root, "../docs", guide)))
  // Only replace a previous generated build. A running application stays untouched.
  mkdirSync(dirname(release), { recursive: true })
  const previous = join(stage, "previous")
  const marker = "Spur-build.json"
  writeFileSync(join(folder, marker), JSON.stringify({ name: pkg.name, version: pkg.version }))
  if (existsSync(release)) {
    if (JSON.parse(readFileSync(join(release, marker), "utf8")).name !== pkg.name) throw Error("请检查打包目录。")
    renameSync(release, previous)
  }
  try {
    renameSync(folder, release)
  } catch (error) {
    if (existsSync(previous)) renameSync(previous, release)
    throw error
  }
  console.log(join(release, "Spur.exe"))
} finally {
  rmSync(stage, { recursive: true, force: true, maxRetries: 3 })
}
