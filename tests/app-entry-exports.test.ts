// @vitest-environment node
import { readdirSync, readFileSync } from "node:fs"
import { resolve } from "node:path"
import ts from "typescript"
import { describe, expect, it } from "vitest"

// Export-name contract of the pinned Next 16.1.7 Page/Layout type guard.
// Next's full build remains responsible for values, props and client/server rules.
const allowed = new Set([
  "default",
  "config",
  "generateStaticParams",
  "unstable_prefetch",
  "revalidate",
  "dynamic",
  "dynamicParams",
  "fetchCache",
  "preferredRegion",
  "runtime",
  "maxDuration",
  "metadata",
  "generateMetadata",
  "viewport",
  "generateViewport",
])

// Ask TypeScript for `typeof import(...)` properties, as Next does. This handles
// aliases, wildcard re-exports and erased type exports without regexing user code.
function runtimeExports(entry: string, files: Record<string, string>) {
  const options: ts.CompilerOptions = {
    noLib: true,
    module: ts.ModuleKind.ESNext,
    moduleResolution: ts.ModuleResolutionKind.Bundler,
    jsx: ts.JsxEmit.Preserve,
  }
  const host = ts.createCompilerHost(options)
  host.fileExists = (path) => path in files
  host.readFile = (path) => files[path]
  host.getSourceFile = (path, languageVersion) =>
    path in files
      ? ts.createSourceFile(path, files[path], languageVersion, true)
      : undefined
  const program = ts.createProgram(Object.keys(files), options, host)
  const checker = program.getTypeChecker()
  const source = program.getSourceFile(entry)!
  const symbol = checker.getSymbolAtLocation(source)!
  return checker
    .getTypeOfSymbolAtLocation(symbol, source)
    .getProperties()
    .map((s) => s.name)
    .sort()
}

function prohibited(entry: string, files: Record<string, string>) {
  return runtimeExports(entry, files).filter((name) => !allowed.has(name))
}

function entries(directory: string): string[] {
  return readdirSync(directory, { withFileTypes: true }).flatMap((entry) => {
    const path = resolve(directory, entry.name)
    return entry.isDirectory()
      ? entries(path)
      : /^(page|layout)\.tsx$/.test(entry.name)
        ? [path]
        : []
  })
}

describe("Next Page and Layout export regression", () => {
  it("keeps the allowlist aligned with the installed, pinned Next type guard", () => {
    const next = JSON.parse(
      readFileSync(resolve("node_modules/next/package.json"), "utf8")
    )
    expect(next.version).toBe("16.1.7")
    const plugin = readFileSync(
      resolve(
        "node_modules/next/dist/build/webpack/plugins/next-types-plugin/index.js"
      ),
      "utf8"
    )
    const guard = plugin
      .split("checkFields<Diff<{")[1]
      .split("}, TEntry, ''>>()")[0]
    const names = [...guard.matchAll(/^  ([a-zA-Z_]+)\??:/gm)].map(
      (match) => match[1]
    )
    expect([...allowed].sort()).toEqual(["default", ...names].sort())
  })

  it.each(entries(resolve("src/app")))(
    "allows the actual entrypoint %s",
    (path) => {
      expect(
        prohibited("/entry.tsx", { "/entry.tsx": readFileSync(path, "utf8") })
      ).toEqual([])
    }
  )

  it("accepts all supported names and type-only exports", () => {
    const source = [...allowed]
      .map((name) =>
        name === "default"
          ? "export default function Page() { return null }"
          : `export const ${name} = undefined`
      )
      .join("\n")
    expect(
      prohibited("/entry.ts", {
        "/entry.ts":
          source +
          '\nexport type Props = { name: string }; export interface LayoutProps {}\nexport type { helper } from "./shared"',
        "/shared.ts": "export function helper() {}",
      })
    ).toEqual([])
  })

  it.each([
    "validateName",
    "validateEmail",
    "validatePassword",
    "validateConfirm",
  ])("detects the previously invalid %s Page export", (name) => {
    expect(
      prohibited("/entry.ts", {
        "/entry.ts": `export default function Page() {}; export function ${name}() {}`,
      })
    ).toEqual([name])
  })

  it.each([
    'export { helper as validateName } from "./shared"',
    'export * from "./shared"',
    'export * as validators from "./shared"',
  ])("detects prohibited indirect exports: %s", (source) => {
    expect(
      prohibited("/entry.ts", {
        "/entry.ts": source,
        "/shared.ts": "export function helper() {}",
      })
    ).toHaveLength(1)
  })

  it("keeps the registration imports on the pure module and the default Page compatible", () => {
    const page = readFileSync(resolve("src/app/register/page.tsx"), "utf8")
    const source = ts.createSourceFile(
      "page.tsx",
      page,
      ts.ScriptTarget.Latest,
      true,
      ts.ScriptKind.TSX
    )
    const imports = source.statements.filter(ts.isImportDeclaration)
    const validators = imports.find(
      (node) =>
        ts.isStringLiteral(node.moduleSpecifier) &&
        node.moduleSpecifier.text === "@/lib/register-validation"
    )
    const bindings = validators?.importClause?.namedBindings
    expect(
      bindings &&
        ts.isNamedImports(bindings) &&
        bindings.elements.map((node) => node.name.text).sort()
    ).toEqual([
      "validateConfirm",
      "validateEmail",
      "validateName",
      "validatePassword",
    ])
    expect(runtimeExports("/entry.tsx", { "/entry.tsx": page })).toEqual([
      "default",
    ])
    const validationSource = readFileSync(
      resolve("src/lib/register-validation.ts"),
      "utf8"
    )
    const parsed = ts.createSourceFile(
      "validators.ts",
      validationSource,
      ts.ScriptTarget.Latest,
      true
    )
    expect(parsed.statements.some(ts.isImportDeclaration)).toBe(false)
  })
})
