// Local production acceptance with synthetic video and real MediaPipe + API.
import { chromium, expect } from "@playwright/test"
import { randomBytes } from "node:crypto"

const web = "http://localhost:3410"
const api = "http://localhost:8410"
const model = Promise.withResolvers()
const browser = await chromium.launch({
  args: [
    "--use-fake-device-for-media-stream",
    "--use-fake-ui-for-media-stream",
    "--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE localhost",
  ],
})
try {
  const page = await browser.newPage({
    serviceWorkers: "block",
    permissions: ["camera"],
  })
  const button = (name) => page.getByRole("button", { name, exact: true })
  const start = button("開始訓練")
  const stop = button("停止並儲存")
  const stage = page.getByLabel("訓練相機")
  const assets = new Set()
  const sockets = []
  const events = []
  const writes = []
  let external = 0
  let modelRequested = false
  await page.addInitScript(() => {
    const devices = navigator.mediaDevices
    const acquire = devices.getUserMedia.bind(devices)
    window.cameraRequests = 0
    devices.getUserMedia = (...args) => {
      window.cameraRequests++
      return acquire(...args)
    }
  })
  await page.route("**/*", async (route) => {
    const request = route.request()
    const { origin, pathname } = new URL(request.url())
    if (![web, api].includes(origin)) {
      external++
      return route.abort()
    }
    if (pathname === "/wk/me/record" && request.method() === "POST")
      writes.push(request.postDataJSON())
    // Hold the real model response so a premature start cannot race the test.
    if (pathname === "/vision/pose.task") {
      modelRequested = true
      await model.promise
    }
    return route.continue()
  })
  page.on("response", (res) => {
    const { pathname, origin } = new URL(res.url())
    if (origin === web && pathname.startsWith("/vision/") && res.ok())
      assets.add(pathname)
  })
  page.on("websocket", (socket) => {
    if (!socket.url().startsWith("ws://localhost:8410/ws/analyze/")) {
      external++
      return
    }
    sockets.push(socket)
    for (const direction of ["framesent", "framereceived"]) {
      socket.on(direction, ({ payload }) => {
        const data = JSON.parse(String(payload))
        events.push({ direction, data, time: performance.now() })
      })
    }
  })
  const checkPreview = async () => {
    await expect(stop).toHaveCount(0)
    await expect(stage).not.toContainText("Reps")
    for (const value of ["0", "0:00", "未估算", "0%"])
      await expect(page.getByText(value, { exact: true }).first()).toBeVisible()
    expect(events).toHaveLength(0)
    expect(writes).toHaveLength(0)
  }
  const pass = randomBytes(20).toString("hex")
  await page.goto(web + "/register?redirect=%2Fanalyze")
  await page.getByLabel("顯示名稱").fill("QA")
  await page
    .getByLabel("Email")
    .fill(randomBytes(12).toString("hex") + "@personai.test")
  await page.getByLabel("密碼", { exact: true }).fill(pass)
  await page.getByLabel("再次輸入密碼").fill(pass)
  await page.getByRole("button", { name: "建立帳號" }).click()
  await page.waitForURL("**/analyze")
  await expect(button("啟用攝影機")).toBeVisible()
  await expect(start).toBeDisabled()
  await checkPreview()
  expect(await page.evaluate(() => window.cameraRequests)).toBe(0)
  expect(sockets).toHaveLength(0)
  await button("啟用攝影機").click()
  await expect.poll(() => modelRequested, { timeout: 15000 }).toBe(true)
  await expect(start).toBeDisabled()
  await checkPreview()
  model.resolve()
  await expect(start).toBeEnabled({ timeout: 25000 })
  await expect(page.getByText(/已就緒，請調整位置/)).toBeVisible()
  expect(assets.has("/vision/pose.task")).toBe(true)
  for (const ext of [".js", ".wasm"])
    expect(
      [...assets].some(
        (path) => path.startsWith("/vision/wasm/") && path.endsWith(ext)
      )
    ).toBe(true)

  const preview = await page.locator("video").evaluateHandle((video) => {
    const stream = video.srcObject
    return { video, stream, track: stream.getVideoTracks()[0] }
  })
  const checkLive = async () => {
    expect(
      await preview.evaluate(
        ({ video, stream, track }) =>
          window.cameraRequests === 1 &&
          video === document.querySelector("video") &&
          video.srcObject === stream &&
          stream.getVideoTracks()[0] === track &&
          track.readyState === "live" &&
          video.readyState >= 2 &&
          !video.paused
      )
    ).toBe(true)
    expect(sockets).toHaveLength(1)
    expect(sockets[0].isClosed()).toBe(false)
  }
  await checkLive()
  await checkPreview()
  const clicked = performance.now()
  await start.click()
  for (const second of ["3", "2", "1"]) {
    await expect(stage.getByRole("status")).toHaveText(second)
    await checkPreview()
  }
  await expect(stop).toBeEnabled({ timeout: 8000 })
  const [reset, ack] = events
  expect(reset.direction).toBe("framesent")
  expect(reset.data.action).toBe("reset")
  const countdownMs = Math.round(reset.time - clicked)
  expect(countdownMs).toBeGreaterThanOrEqual(3000)
  expect(countdownMs).toBeLessThan(5000)
  expect(ack.direction).toBe("framereceived")
  expect(ack.data).toMatchObject({ action: "reset", status: "ok" })
  await button("專注模式").click()
  await expect(stage).toHaveAttribute("aria-modal", "true")
  await checkLive()
  await button("退出專注模式").click()
  await checkLive()
  await expect(page.getByText(/^0:0[1-9]$/)).toBeVisible()
  await expect
    .poll(
      () =>
        events.filter(
          (e) =>
            e.direction === "framereceived" && e.data.frame_id !== undefined
        ).length
    )
    .toBeGreaterThanOrEqual(3)
  expect(writes).toHaveLength(0)
  const saved = page.waitForResponse(
    (res) =>
      res.url() === api + "/wk/me/record" && res.request().method() === "POST"
  )
  await stop.click()
  const elapsed = performance.now() - ack.time
  const response = await saved
  expect(response.status()).toBe(201)
  const record = await response.json()
  await expect(page.getByText("本次訓練已儲存。")).toBeVisible()
  await expect.poll(() => sockets[0].isClosed()).toBe(true)
  expect(await preview.evaluate(({ track }) => track.readyState)).toBe("ended")
  await preview.dispose()
  expect(await page.evaluate(() => window.cameraRequests)).toBe(1)
  expect(sockets).toHaveLength(1)
  let sent = 0
  let received = 0
  for (const { direction, data } of events.slice(2)) {
    if (direction === "framesent") expect(data.frame_id).toBe(++sent)
    else {
      expect(data.frame_id).toBe(++received)
      expect(received).toBeLessThanOrEqual(sent)
    }
  }
  expect(writes).toHaveLength(1)
  expect(writes[0].duration_sec).toBeGreaterThanOrEqual(1)
  // Allow event delivery latency, but never include the preparation countdown.
  expect(writes[0].duration_sec).toBeLessThanOrEqual(Math.ceil(elapsed / 1000))
  expect(writes[0].calories_burned).toBeNull()
  expect(record).toMatchObject(writes[0])
  const history = page.waitForResponse(
    (res) => res.url() === api + "/wk/me" && res.request().method() === "GET"
  )
  await page.goto(web + "/history")
  const result = await history
  expect(result.status()).toBe(200)
  expect(await result.json()).toEqual([record])
  expect(writes).toHaveLength(1)
  expect(external).toBe(0)
  console.log({ assets: [...assets], countdownMs, sent, received, external })
  console.log(
    "PASS local camera, model, reset ACK, focus, save, cleanup, history"
  )
} catch (error) {
  console.error("FAIL", error.name, error.stack?.match(/offline\.mjs:\d+/)?.[0])
  process.exitCode = 1
} finally {
  model.resolve()
  await browser.close()
}
