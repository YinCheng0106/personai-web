import { expect, test, type WebSocketRoute } from "@playwright/test"

import { usePoseAssets } from "./pose-assets"

for (const width of [1280, 390]) {
  test.describe(`PK timer at ${width}px (mock transport)`, () => {
    test.use({ viewport: { width, height: 844 } })
    test("prepares, plays, ends with server scores, and leaves", async ({
      page,
    }, testInfo) => {
      await page.route("**/api/auth/get-session**", (route) =>
        route.fulfill({
          json: {
            session: {
              id: "pk-session",
              token: "fixture",
              userId: "pk-user",
              expiresAt: "2099-01-01T00:00:00Z",
            },
            user: {
              id: "pk-user",
              name: "PK Fixture",
              email: "pk@personai.test",
              emailVerified: false,
            },
          },
        })
      )
      await page.route("**/api/auth/token", (route) =>
        route.fulfill({ json: { token: "synthetic-pk-token" } })
      )
      await usePoseAssets(page)
      const commands: unknown[] = []
      const resets: number[] = []
      let frames = 0
      let connections = 0
      let respond = false
      await page.routeWebSocket(
        "ws://localhost:8000/ws/analyze/**",
        (socket) => {
          connections++
          socket.onMessage((data) => {
            const frame = JSON.parse(data.toString())
            if (frame.action === "reset") {
              resets.push(frames)
              socket.send(JSON.stringify({ action: "reset", status: "ok" }))
            } else {
              frames++
              if (respond)
                socket.send(
                  JSON.stringify({
                    frame_id: frame.frame_id,
                    processing_ms: 1,
                    rep_count: 0,
                    state: "IDLE",
                    angles: {},
                    tracking_state: "LOST",
                    tracking_hints: ["MOVE_LEFT"],
                    confidence: 0,
                    is_visible: false,
                    calories: null,
                  })
                )
            }
          })
        }
      )
      let transport!: WebSocketRoute
      await page.routeWebSocket("ws://localhost:8000/ws/pk**", (socket) => {
        transport = socket
        socket.onMessage((data) => commands.push(JSON.parse(data.toString())))
      })
      await page.clock.install()
      await page.goto("/pk")
      await page.getByLabel("4 位數房號").fill("1234")
      await page.getByRole("button", { name: "加入", exact: true }).click()
      await expect(page.getByText("已連線 · 房號 1234")).toBeVisible()
      transport.send(
        JSON.stringify({
          type: "ROOM_STATE",
          player_count: 2,
          ready: false,
          opponent_ready: true,
          opponent_score: 0,
          exercise_type: "squat",
          phase: "waiting",
        })
      )
      const ready = page.getByRole("button", { name: "準備完成" })
      await expect(ready).toBeDisabled()
      await expect.poll(() => frames, { timeout: 15000 }).toBeGreaterThan(0)
      await expect(ready).toBeDisabled()
      respond = true
      await expect(ready).toBeEnabled()
      expect(commands).toEqual([])
      const preview = await page.locator("video").evaluateHandle((video) => ({
        element: video,
        track: (
          (video as HTMLVideoElement).srcObject as MediaStream
        ).getVideoTracks()[0],
      }))
      const checkPreview = async () => {
        await expect(page.locator("video")).toBeVisible()
        expect(
          await preview.evaluate(
            ({ element, track }) =>
              element === document.querySelector("video") &&
              (
                (element as HTMLVideoElement).srcObject as MediaStream
              ).getVideoTracks()[0] === track &&
              track.readyState === "live"
          )
        ).toBe(true)
        expect(connections).toBe(1)
      }
      await checkPreview()
      await ready.click()
      await expect
        .poll(() => commands)
        .toEqual([{ type: "READY", ready: true }])
      await page.clock.pauseAt(
        new Date((await page.evaluate(() => Date.now())) + 300)
      )
      const timing = {
        server_time_ms: 1_000_000,
        starts_at_ms: 1_010_000,
        ends_at_ms: 1_070_000,
      }
      transport.send(
        JSON.stringify({
          type: "GAME_START",
          countdown_seconds: 10,
          duration_seconds: 60,
          ...timing,
        })
      )
      await expect(page.getByText("準備開始！")).toBeVisible()
      await expect(page.getByText("請稍微向左移動")).toBeVisible()
      await checkPreview()
      await page.screenshot({
        path: testInfo.outputPath("countdown.png"),
        fullPage: true,
      })
      await page.clock.fastForward(10_000)
      await expect(page.getByRole("timer")).toHaveText(/^0$/)
      expect(resets).toHaveLength(0)
      expect(commands).toEqual([{ type: "READY", ready: true }])
      await expect(page.getByText("你的分數")).toHaveCount(0)
      transport.send(
        JSON.stringify({
          type: "GAME_BEGIN",
          duration_seconds: 60,
          ...timing,
          server_time_ms: 1_010_000,
        })
      )
      await expect(page.getByText("01:00")).toBeVisible()
      await expect(page.getByText("即時姿勢辨識中")).toBeVisible()
      expect(resets).toHaveLength(1)
      await checkPreview()
      await page.clock.fastForward(60_000)
      await expect(page.getByText("00:00")).toBeVisible()
      transport.send(
        JSON.stringify({
          type: "GAME_END",
          score: 4,
          opponent_score: 2,
          result: "win",
        })
      )
      await expect(page.getByText("你贏了！")).toBeVisible()
      expect(await preview.evaluate(({ track }) => track.readyState)).toBe(
        "ended"
      )
      await expect(page.locator("video")).toHaveCount(0)
      expect(commands).toEqual([{ type: "READY", ready: true }])
      await expect(
        page.getByRole("main").getByText("4", { exact: true })
      ).toBeVisible()
      await expect(
        page.getByRole("main").getByText("2", { exact: true })
      ).toBeVisible()
      expect(
        await page.evaluate(
          () => document.documentElement.scrollWidth <= window.innerWidth
        )
      ).toBe(true)
      await page.screenshot({
        path: testInfo.outputPath("result.png"),
        fullPage: true,
      })
      await page.getByRole("button", { name: "返回 PK 大廳" }).click()
      await expect(
        page.getByRole("button", { name: "建立對戰房間" })
      ).toBeVisible()
    })
  })
}
