import { createHash } from "node:crypto"
import { lstatSync, readFileSync } from "node:fs"

// Always run when Next loads its config, including direct `next build` calls.
// Missing/corrupt inputs are errors; this verifier has no acquisition path.
export function verifyLocalFonts(
  directory = new URL("../public/fonts/geist/", import.meta.url)
) {
  const names = [
    "Geist-Variable.woff2",
    "GeistMono-Variable.woff2",
    "LICENSE.txt",
    "OFL.txt",
  ]
  const fail = () => { throw new Error("E_LOCAL_FONT_INTEGRITY") }
  try {
    if (!lstatSync(directory).isDirectory() || lstatSync(directory).isSymbolicLink()) fail()
    const manifestUrl = new URL("manifest.json", directory)
    if (!lstatSync(manifestUrl).isFile() || lstatSync(manifestUrl).isSymbolicLink()) fail()
    const manifest = JSON.parse(readFileSync(manifestUrl, "utf8"))
    if (manifest.release !== "v1.7.2" ||
        manifest.commit !== "a73329da8fc62afc917f796555202e4997f79b7c" ||
        manifest.license !== "OFL-1.1" ||
        Object.keys(manifest.files).sort().join() !== [...names].sort().join()) fail()
    for (const name of names) {
      const url = new URL(name, directory)
      if (!lstatSync(url).isFile() || lstatSync(url).isSymbolicLink()) fail()
      const bytes = readFileSync(url)
      const expected = manifest.files[name]
      if (bytes.length !== expected.bytes ||
          createHash("sha256").update(bytes).digest("hex") !== expected.sha256) fail()
      if (name.endsWith(".woff2") &&
          (bytes.toString("ascii", 0, 4) !== "wOF2" ||
           expected.weight !== "100 900" || expected.style !== "normal")) fail()
    }
    return manifest
  } catch {
    fail()
  }
}
