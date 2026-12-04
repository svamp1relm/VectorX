// Headless-Chrome (CDP) tour of the VectorX dashboard. Needs node >=22 (global WebSocket) + google-chrome.
// Usage: node driver.mjs [outDir=/tmp] [baseUrl=http://127.0.0.1:5173/] [experimentId=auto]
import fs from 'node:fs'
import { spawn } from 'node:child_process'

const outDir = process.argv[2] ?? '/tmp'
const base = process.argv[3] ?? 'http://127.0.0.1:5173/'
const port = 9333
const chrome = spawn('google-chrome', [
  '--headless=new', '--no-sandbox', '--disable-gpu', `--remote-debugging-port=${port}`,
  '--user-data-dir=/tmp/vectorx-chrome-profile', '--no-proxy-server', 'about:blank',
], { stdio: 'ignore' })
const wait = (ms) => new Promise((r) => setTimeout(r, ms))
let targets
for (let i = 0; i < 50 && !targets; i++) {
  try { targets = await (await fetch(`http://127.0.0.1:${port}/json/list`)).json() } catch { await wait(200) }
}
const ws = new WebSocket(targets.find((t) => t.type === 'page').webSocketDebuggerUrl)
await new Promise((r) => ws.addEventListener('open', r, { once: true }))
let n = 0; const pending = new Map(); const errors = []
ws.addEventListener('message', (e) => {
  const m = JSON.parse(e.data)
  if (m.id && pending.has(m.id)) { const p = pending.get(m.id); pending.delete(m.id); m.error ? p.rej(new Error(m.error.message)) : p.res(m.result) }
  if (m.method === 'Runtime.exceptionThrown') errors.push(m.params.exceptionDetails.text)
})
const send = (method, params = {}) => new Promise((res, rej) => { const id = ++n; pending.set(id, { res, rej }); ws.send(JSON.stringify({ id, method, params })) })
const ev = async (expression) => (await send('Runtime.evaluate', { expression, awaitPromise: true, returnByValue: true })).result.value
const waitFor = async (expr, label) => { for (let i = 0; i < 100; i++) { if (await ev(expr)) return; await wait(100) } throw new Error('timeout: ' + label) }
const shot = async (name) => { const r = await send('Page.captureScreenshot', { format: 'png' }); const p = `${outDir}/vectorx-${name}.png`; fs.writeFileSync(p, Buffer.from(r.data, 'base64')); console.log(p) }
const q = (s) => `document.querySelector('${s}')`

try {
  await send('Page.enable'); await send('Runtime.enable')
  await send('Emulation.setDeviceMetricsOverride', { width: 1440, height: 1000, deviceScaleFactor: 1, mobile: false })
  await send('Page.navigate', { url: base })
  await waitFor(q('[data-testid^="experiment-row-"]'), 'experiment list')
  await shot('experiments')
  await ev(`${q('[data-testid^="experiment-row-"]')}.click()`)          // first row -> detail view
  await waitFor(q('[data-testid="back-button"]'), 'experiment detail')
  await wait(1500); await shot("experiment-detail")
  await ev(`document.querySelectorAll('[data-testid="view-switch"] button')[0].click()`)
  console.log('JS exceptions:', errors.length)
} finally { ws.close(); chrome.kill() }
