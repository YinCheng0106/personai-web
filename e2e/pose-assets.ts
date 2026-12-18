import { createHash } from "node:crypto"
import { readFile } from "node:fs/promises"
import { expect, type Page } from "@playwright/test"

export async function usePoseAssets(page: Page) {
  // Use the installed WASM and a pinned lite model with Chromium's fake camera.
  const modelPath = process.env.PERSONAI_E2E_POSE_MODEL
  const model = modelPath
    ? await readFile(modelPath)
    : await (
        await page.request.get(
          "https://storage.googleapis.com/mediapipe-models/pose_landmarker/pose_landmarker_lite/float16/1/pose_landmarker_lite.task"
        )
      ).body()
  expect(createHash("sha256").update(model).digest("hex")).toBe(
    "59929e1d1ee95287735ddd833b19cf4ac46d29bc7afddbbf6753c459690d574a"
  )
  await page.route("**/vision_wasm*.{js,wasm}", (route) => {
    const name = new URL(route.request().url()).pathname.split("/").at(-1)
    return route.fulfill({
      path: "node_modules/@mediapipe/tasks-vision/wasm/" + name,
      headers: { "Access-Control-Allow-Origin": "*" },
    })
  })
  await page.route("**/{pose_landmarker_lite,pose}.task", (route) =>
    route.fulfill({
      body: model,
      headers: { "Access-Control-Allow-Origin": "*" },
    })
  )
}
