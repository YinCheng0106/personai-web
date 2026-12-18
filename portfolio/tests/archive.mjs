import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'

const read = path => readFileSync(new URL('../' + path, import.meta.url), 'utf8')
const html = read('public/index.html')
const script = read('public/site.js')
const config = JSON.parse(read('vercel.json'))

test('retirement notice is available before JavaScript runs', () => {
  assert.match(html, /線上展示已永久關閉/)
  assert.doesNotMatch(html, /重新檢查|登入體驗|嘗試連線/)
})

test('no demo routes, polling or backend connections', () => {
  assert.doesNotMatch(html + script, /yincheng\.app|\/api\//)
  assert.doesNotMatch(script, /fetch\s*\(|WebSocket|XMLHttpRequest|sendBeacon|EventSource/)
  assert.equal(config.functions, undefined)
  const policy = config.headers[0].headers.find(h => h.key === 'Content-Security-Policy')
  assert.match(policy.value, /connect-src 'none'/)
})

test('chapter links and assets resolve inside the static site', () => {
  for (const [, url] of html.matchAll(/(?:src|href)="([^"]+)"/g)) {
    if (url.startsWith('#')) assert.ok(html.includes('id="' + url.slice(1) + '"'), url)
    else {
      assert.match(url, /^\/[\w./-]+$/)
      assert.ok(read('public' + url).length > 0)
    }
  }
})
