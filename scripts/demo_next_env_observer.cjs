/* Phase 2B-1R observation hook, never included as an application credential.
 * Load with NODE_OPTIONS=--require=<explicit exported path> in the sandbox.
 * Observe and validate the real @next/env load in CLI/worker processes.
 */
// Synchronous built-in access for the pinned Node build toolchain (Node 26).
const Module = process.getBuiltinModule('module')
const fs = process.getBuiltinModule('fs')
const path = process.getBuiltinModule('path')

const expected = {
  NEXT_PUBLIC_BETTER_AUTH_URL: 'https://demo.yincheng.app',
  NEXT_PUBLIC_API_BASE: 'https://api-demo.yincheng.app',
  NEXT_PUBLIC_WS_BASE: 'wss://api-demo.yincheng.app',
  BETTER_AUTH_URL: 'https://demo.yincheng.app',
  BETTER_AUTH_TRUSTED_ORIGINS: 'https://demo.yincheng.app',
  AUTH_ISSUER: 'https://demo.yincheng.app',
  AUTH_AUDIENCE: 'personai-api',
  AUTH_JWKS_URL: 'https://demo.yincheng.app/api/auth/jwks',
  CORS_ORIGINS: 'https://demo.yincheng.app',
}
const privateKeys = ['DATABASE_URL', 'BETTER_AUTH_SECRET', 'BETTER_AUTH_SECRETS', 'AUTH_SECRET']
const receipts = process.env.PERSONAI_BUILD_ENV_RECEIPTS
if (!receipts || !path.isAbsolute(receipts)) throw new Error('E_ENV_OBSERVER_DESTINATION')
const s = fs.lstatSync(receipts)
if (!s.isDirectory() || s.isSymbolicLink() || s.uid !== process.getuid() || (s.mode & 0o777) !== 0o700) {
  throw new Error('E_ENV_OBSERVER_DESTINATION')
}
const load = Module._load
Module._load = function (request) {
  const original = load.apply(this, arguments)
  if (request !== '@next/env' && !request.endsWith('/@next/env/dist/index.js')) return original
  return {
    ...original,
    loadEnvConfig(...args) {
      const result = original.loadEnvConfig(...args)
      const env = result.combinedEnv
      const valid = result.loadedEnvFiles.length === 0 &&
        process.env.NODE_ENV === 'production' &&
        Object.entries(expected).every(([k, v]) => env[k] === v && process.env[k] === v) &&
        !privateKeys.some(k => k in env || k in process.env) &&
        !Object.keys(env).some(k => (k.startsWith('PG') || k.startsWith('NEXT_PUBLIC_')) && !(k in expected)) &&
        !Object.values(env).some(v => String(v).toLowerCase().includes('trycloudflare.com'))
      // Unknown values, secrets, and their hashes never enter the receipt.
      fs.appendFileSync(path.join(receipts, `next-env.${process.pid}.jsonl`), JSON.stringify({
        pid: process.pid, valid, nodeEnv: process.env.NODE_ENV,
        publicAndAuth: valid ? expected : null,
        dotenvFilesLoaded: result.loadedEnvFiles.length,
        privateInputsAbsent: !privateKeys.some(k => k in env || k in process.env),
      }) + '\n', { mode: 0o600 })
      if (!valid) throw new Error('E_EFFECTIVE_BUILD_ENV')
      return result
    },
  }
}
