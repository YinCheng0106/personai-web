'use strict'
import http from 'node:http'
import { readFile } from 'node:fs/promises'
import { join } from 'node:path'
import config from '../vercel.json' with { type: 'json' }
const headers = config.headers[0].headers
const types = {
  html: 'text/html; charset=utf-8', js: 'text/javascript', css: 'text/css',
  svg: 'image/svg+xml', woff2: 'font/woff2', png: 'image/png', txt: 'text/plain'
}

http.createServer(async (req, res) => {
  for (const {key,value} of headers) res.setHeader(key,value)
  const path = req.url.split('?')[0]
  const asset = path === '/' ? '/index.html' : path
  const type = types[asset.split('.').at(-1)]
  if (type && /^\/(assets\/)?[\w-]+\.[a-z0-9]+$/.test(asset)) {
    try {
      const bytes = await readFile(join(import.meta.dirname, '../public', asset))
      res.setHeader('Content-Type', type)
      return res.end(bytes)
    } catch {}
  }
  res.writeHead(404)
  res.end()
}).listen(47638, '127.0.0.1', () => console.log('http://127.0.0.1:47638'))
