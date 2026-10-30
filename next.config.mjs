import { lstatSync } from "node:fs"
import { verifyLocalFonts } from "./scripts/verify_local_fonts.mjs"

verifyLocalFonts()

const releaseId = process.env.PERSONAI_RELEASE_ID
if (releaseId !== undefined && !/^[a-f0-9]{32}$/.test(releaseId)) {
  throw new Error("Invalid PersonAI release identity")
}

if (releaseId !== undefined) {
  for (const suffix of ["", `/${releaseId}`, `/${releaseId}/next`]) {
    try {
      const entry = lstatSync(new URL(`.demo-releases${suffix}`, import.meta.url))
      if (entry.isSymbolicLink() || !entry.isDirectory() || suffix.endsWith("/next")) {
        throw new Error("Unsafe or existing PersonAI build output")
      }
    } catch (error) {
      if (error.code !== "ENOENT") throw error
    }
  }
}

// Only a constrained identity can select an isolated output. No arbitrary paths.
// This option alone does not authorize a build or isolate Next's env loader.
/** @type {import('next').NextConfig} */
const nextConfig = releaseId
  ? { distDir: `.demo-releases/${releaseId}/next` }
  : {}

export default nextConfig
