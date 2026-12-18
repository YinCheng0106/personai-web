import { expect, test } from "@playwright/test"
import { usePoseAssets } from "./pose-assets"

for (const mobile of [false, true]) {
  test.describe(
    mobile ? "mobile viewport fallback" : "desktop fullscreen",
    () => {
      test.use({
        viewport: { width: mobile ? 390 : 1280, height: 844 },
        colorScheme: mobile ? "dark" : "light",
      })

      test("keeps one camera and analysis connection through theme changes, focus and save", async ({
        page,
      }, testInfo) => {
        await page.route("**/api/auth/get-session**", (route) =>
          route.fulfill({
            json: {
              session: {
                id: "focus",
                token: "fixture",
                userId: "user",
                expiresAt: "2099-01-01T00:00:00Z",
              },
              user: {
                id: "user",
                name: "訓練測試",
                email: "focus@personai.test",
                emailVerified: false,
              },
            },
          })
        )
        await page.route("**/api/auth/token", (route) =>
          route.fulfill({ json: { token: "fixture" } })
        )
        await usePoseAssets(page)
        const records: unknown[] = []
        await page.route(
          "http://localhost:8000/wk/me/record",
          async (route) => {
            const record = route.request().postDataJSON()
            records.push(record)
            await route.fulfill({
              status: 201,
              json: {
                ...record,
                id: "record",
                form_score: 90,
                timestamp: new Date().toISOString(),
              },
            })
          }
        )
        let connections = 0
        let resets = 0
        let feedback = "normal"
        const ids: number[] = []
        await page.routeWebSocket(
          "ws://localhost:8000/ws/analyze/**",
          (socket) => {
            connections++
            socket.onMessage((data) => {
              const frame = JSON.parse(data.toString())
              if (frame.action === "reset") {
                resets++
                socket.send(JSON.stringify({ action: "reset", status: "ok" }))
                return
              }
              ids.push(frame.frame_id)
              const lost = feedback === "lost"
              const errors = mobile
                ? [
                    "PUSHUP_DEPTH_INSUFFICIENT",
                    "PUSHUP_HIP_PIKE",
                    "PUSHUP_HIP_SAG",
                  ]
                : [
                    "SQUAT_DEPTH_INSUFFICIENT",
                    "SQUAT_TORSO_LEAN",
                    "SQUAT_KNEE_VALGUS",
                  ]
              socket.send(
                JSON.stringify({
                  frame_id: frame.frame_id,
                  processing_ms: 1,
                  state: "UP",
                  angles: { left_elbow: 170, right_elbow: 170 },
                  rep_count: ids.length === 1 ? 0 : 4,
                  tracking_state: lost ? "LOST" : "ACTIVE",
                  tracking_hints: lost ? ["POSE_NOT_FOUND"] : [],
                  form_errors: feedback === "normal" ? [] : errors,
                  confidence: 0.87,
                  is_visible: !lost,
                  calories: 3.2,
                })
              )
            })
          }
        )
        await page.goto("/analyze")
        await expect
          .poll(() =>
            page
              .locator("header img")
              .first()
              .evaluate((image) => (image as HTMLImageElement).naturalWidth)
          )
          .toBeGreaterThan(0)
        const button = (name: string) =>
          page.getByRole("button", { name, exact: true })
        if (mobile) await page.getByRole("button", { name: /伏地挺身/ }).click()
        await button("啟用攝影機").click()
        await expect(button("開始訓練")).toBeEnabled({ timeout: 15000 })
        const stage = page.getByLabel("訓練相機")
        const notice = stage.getByRole("status")
        const preview = await page.locator("video").evaluateHandle((video) => {
          const stream = (video as HTMLVideoElement).srcObject as MediaStream
          return { video, stream, track: stream.getVideoTracks()[0] }
        })
        const checkPreview = async () => {
          expect(
            await preview.evaluate(
              ({ video, stream, track }) =>
                video === document.querySelector("video") &&
                (video as HTMLVideoElement).srcObject === stream &&
                stream.getVideoTracks()[0] === track &&
                track.readyState === "live"
            )
          ).toBe(true)
          expect(connections).toBe(1)
        }
        const switchTheme = async () => {
          const root = page.locator("html")
          const dark = await root.evaluate((el) =>
            el.classList.contains("dark")
          )
          await page.keyboard.press("d")
          await expect(root).toHaveClass(dark ? /\blight\b/ : /\bdark\b/)
          await checkPreview()
        }
        const capture = async (name: string) =>
          page.screenshot({ path: testInfo.outputPath(name + ".png") })
        const enter = button("專注模式")
        const exit = button("退出專注模式")
        const native = () =>
          stage.evaluate((element) => document.fullscreenElement === element)
        if (mobile)
          await stage.evaluate((element) => {
            Object.defineProperty(element, "requestFullscreen", {
              value: undefined,
              configurable: true,
              writable: true,
            })
          })
        await enter.focus()
        await page.keyboard.press("Enter")
        await expect(exit).toBeFocused()
        await expect.poll(native).toBe(!mobile)
        await expect(stage).toHaveAttribute("aria-modal", "true")
        await expect(page.locator("header")).toHaveJSProperty("inert", true)
        await page.keyboard.press("Shift+Tab")
        await expect(button("開始訓練")).toBeFocused()
        await page.keyboard.press("Tab")
        await expect(exit).toBeFocused()
        if (mobile) await page.keyboard.press("Escape")
        else await page.evaluate(() => document.exitFullscreen())
        await expect(enter).toBeFocused()
        await expect(page.locator("header")).toHaveJSProperty("inert", false)
        await checkPreview()
        if (mobile)
          await stage.evaluate((element) => {
            element.requestFullscreen = async () => {
              element.dataset.rejected = "true"
              throw new Error("permission denied")
            }
          })
        await button("開始訓練").click()
        await enter.click()
        await expect(notice).toHaveText(/^[1-3]$/)
        await expect(button("取消倒數")).toBeInViewport()
        if (mobile) await expect(stage).toHaveAttribute("data-rejected", "true")
        await expect(notice.locator("span")).toBeInViewport({ ratio: 1 })
        await switchTheme()
        await expect(notice).toHaveText(/^[1-3]$/)
        await capture("countdown")
        await exit.click()
        await expect(enter).toBeFocused()
        expect(resets).toBe(0)
        expect(ids).toHaveLength(0)
        await expect(stage).toContainText("Reps4", { timeout: 8000 })
        await expect(stage).not.toContainText(/Confidence|信心度|87%/)
        await expect(page.getByText("87%")).toBeVisible()
        await expect(notice).toBeEmpty()
        await capture("normal")
        feedback = "form"
        const primary = mobile ? "身體下沉" : "膝蓋內扣"
        await expect(notice).toContainText(primary)
        await expect(notice).not.toContainText("深度不足")
        await expect(
          page.getByRole("listitem").filter({
            hasText: /深度不足|身體下沉|臀部過高|膝蓋內扣|軀幹過度前傾/,
          })
        ).toHaveCount(3)
        await expect(notice).toBeInViewport({ ratio: 1 })
        await switchTheme()
        await expect(notice).toContainText(primary)
        await expect(stage).toContainText("Reps4")
        await expect(stage).toContainText("3.2 kcal")
        await capture("primary")
        feedback = "lost"
        await expect(notice).toContainText("目前無法偵測到人物")
        await expect(notice).not.toContainText(primary)
        await expect(stage).toContainText("Reps4")
        await capture("lost")
        feedback = "form"
        await expect(notice).toContainText(primary)
        await expect(page.getByText(/^0:0[1-9]$/)).toBeVisible()
        const before = ids.length
        await enter.click()
        await expect.poll(native).toBe(!mobile)
        await checkPreview()
        await expect(stage).toContainText("3.2 kcal")
        await expect(stage).toContainText("Reps4")
        await expect(stage).toContainText(/計時0:0[1-9]/)
        const checkLayout = async () => {
          await expect(button("停止並儲存")).toBeInViewport({ ratio: 1 })
          await expect(exit).toBeInViewport({ ratio: 1 })
          await expect(notice).toBeInViewport({ ratio: 1 })
          expect(
            await stage.evaluate((el) => {
              const rect = el.getBoundingClientRect()
              const hint = el.querySelector('[role="status"]')!
              const video = el.querySelector("video")!.getBoundingClientRect()
              return (
                rect.width === innerWidth &&
                rect.height === innerHeight &&
                hint.scrollWidth <= hint.clientWidth &&
                hint.getBoundingClientRect().bottom <= video.bottom
              )
            })
          ).toBe(true)
        }
        await checkLayout()
        const timer = stage.getByText("計時").locator("..")
        const elapsed = async () => {
          const [minutes, seconds] = (await timer.innerText())
            .replace("計時", "")
            .split(":")
            .map(Number)
          return minutes * 60 + seconds
        }
        const previous = await elapsed()
        expect(previous).toBeGreaterThan(0)
        await switchTheme()
        await expect(stage).toContainText("Reps4")
        await expect(stage).toContainText("3.2 kcal")
        await expect(notice).toContainText(primary)
        expect(await elapsed()).toBeGreaterThanOrEqual(previous)
        await checkLayout()
        await capture("focus")
        if (mobile) {
          await page.setViewportSize({ width: 320, height: 568 })
          await checkLayout()
          await page.setViewportSize({ width: 844, height: 390 })
          await checkLayout()
          await capture("landscape")
        }
        await exit.click()
        await expect(enter).toBeFocused()
        await enter.click()
        await expect.poll(native).toBe(!mobile)
        await expect.poll(() => ids.length).toBeGreaterThan(before)
        await checkPreview()
        expect(resets).toBe(1)
        expect(ids.every((id, i) => i === 0 || id === ids[i - 1] + 1)).toBe(
          true
        )
        if (!mobile)
          await page.evaluate(() => {
            document.exitFullscreen = async () => {
              throw new Error("exit blocked")
            }
          })
        await button("停止並儲存").click()
        await expect(page.getByText("本次訓練已儲存。")).toBeVisible()
        await expect(page.getByRole("dialog")).toHaveCount(0)
        await expect
          .poll(() => page.evaluate(() => document.fullscreenElement === null))
          .toBe(true)
        expect(await preview.evaluate(({ track }) => track.readyState)).toBe(
          "ended"
        )
        expect(
          (records[0] as { duration_sec: number }).duration_sec
        ).toBeGreaterThanOrEqual(previous)
        expect(records).toEqual([
          expect.objectContaining({
            reps: 4,
            calories_burned: 3.2,
            errors_count: 1,
          }),
        ])
      })
    }
  )
}
