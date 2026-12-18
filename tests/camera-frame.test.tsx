import { act, render, screen, waitFor } from "@testing-library/react"
import userEvent from "@testing-library/user-event"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"

import { CameraFrame } from "@/components/fitness/camera-frame"
import { cameraStream, installCamera } from "./helpers/camera"
import { deferred } from "./helpers/fixtures"

let camera: ReturnType<typeof installCamera>
beforeEach(() => {
  camera = installCamera()
})
afterEach(() => {
  vi.restoreAllMocks()
  vi.unstubAllGlobals()
})
describe("camera permission UI with browser APIs replaced", () => {
  it("does not request camera access while inactive", () => {
    const ready = vi.fn()
    render(<CameraFrame active={false} onVideoReady={ready} />)
    expect(screen.getByText("相機尚未啟動")).toBeVisible()
    expect(ready).toHaveBeenCalledWith(null)
    expect(camera.getUserMedia).not.toHaveBeenCalled()
  })

  it("explains unsupported browsers without offering an unusable permission button", async () => {
    vi.stubGlobal("navigator", { userAgent: "test" })
    render(<CameraFrame active />)
    expect(await screen.findByText("瀏覽器不支援")).toBeVisible()
    expect(
      screen.queryByRole("button", { name: "授權使用相機" })
    ).not.toBeInTheDocument()
  })

  it("owns exactly one video-only stream until unmount and waits for playback", async () => {
    const { track, stream } = cameraStream()
    camera.getUserMedia.mockResolvedValue(stream)
    const playback = deferred<void>()
    camera.play.mockReturnValue(playback.promise)
    const ready = vi.fn()
    const { container, unmount } = render(
      <CameraFrame active onVideoReady={ready} />
    )
    await userEvent
      .setup()
      .click(await screen.findByRole("button", { name: "授權使用相機" }))
    expect(camera.getUserMedia).toHaveBeenCalledExactlyOnceWith({
      video: { facingMode: "user" },
      audio: false,
    })
    const video = container.querySelector("video")!
    expect(video.srcObject).toBe(stream)
    expect(video.muted && video.playsInline).toBe(true)
    expect(video).toHaveClass("-scale-x-100", "object-cover")
    expect(ready).not.toHaveBeenCalledWith(video)
    await act(async () => playback.resolve())
    expect(ready).toHaveBeenCalledWith(video)
    expect(track.stop).not.toHaveBeenCalled()
    unmount()
    expect(track.stop).toHaveBeenCalledOnce()
    expect(video.srcObject).toBeNull()
    expect(ready).toHaveBeenLastCalledWith(null)
  })

  it("keeps the pre-granted PK path and releases an ended track", async () => {
    camera.query.mockResolvedValue({ state: "granted" })
    const { track, stream } = cameraStream()
    camera.getUserMedia.mockResolvedValue(stream)
    const ready = vi.fn()
    const { container } = render(<CameraFrame active onVideoReady={ready} />)
    await waitFor(() =>
      expect(ready).toHaveBeenCalledWith(expect.any(HTMLVideoElement))
    )
    act(() => track.dispatchEvent(new Event("ended")))
    expect(ready).toHaveBeenLastCalledWith(null)
    expect(track.stop).toHaveBeenCalledOnce()
    expect(container.querySelector("video")?.srcObject ?? null).toBeNull()
    expect(screen.getByText("相機啟用失敗")).toBeVisible()
  })

  it("stops a late stream after unmount", async () => {
    const { track, stream } = cameraStream()
    const pending = deferred<typeof stream>()
    camera.getUserMedia.mockReturnValue(pending.promise)
    const { unmount } = render(<CameraFrame active />)
    await userEvent
      .setup()
      .click(await screen.findByRole("button", { name: "授權使用相機" }))
    unmount()
    await act(async () => pending.resolve(stream))
    expect(track.stop).toHaveBeenCalledOnce()
    expect(camera.play).not.toHaveBeenCalled()
  })

  it("releases the stream on playback failure", async () => {
    const { track, stream } = cameraStream()
    camera.getUserMedia.mockResolvedValue(stream)
    camera.play.mockRejectedValue(new Error("Playback failed"))
    render(<CameraFrame active />)
    await userEvent
      .setup()
      .click(await screen.findByRole("button", { name: "授權使用相機" }))
    expect(await screen.findByText("相機啟用失敗")).toBeVisible()
    expect(track.stop).toHaveBeenCalledOnce()
  })

  it.each([
    ["NotAllowedError", "相機權限被拒絕"],
    ["NotFoundError", "找不到相機"],
    ["NotReadableError", "相機啟用失敗"],
    ["UnknownError", "相機啟用失敗"],
  ])("explains %s and permits a retry", async (name, title) => {
    camera.getUserMedia
      .mockRejectedValueOnce(new DOMException("Device failure", name))
      .mockResolvedValueOnce(cameraStream().stream)
    const user = userEvent.setup()
    const ready = vi.fn()
    render(<CameraFrame active onVideoReady={ready} />)
    await user.click(
      await screen.findByRole("button", { name: "授權使用相機" })
    )
    expect(await screen.findByText(title)).toBeVisible()
    await user.click(
      screen.getByRole("button", {
        name: name === "NotAllowedError" ? "重新請求權限" : "授權使用相機",
      })
    )
    await waitFor(() =>
      expect(ready).toHaveBeenCalledWith(expect.any(HTMLVideoElement))
    )
    expect(camera.getUserMedia).toHaveBeenCalledTimes(2)
  })

  it("keeps a usable prompt when a browser has no permissions.query", async () => {
    vi.stubGlobal("navigator", {
      userAgent: "test",
      mediaDevices: { getUserMedia: camera.getUserMedia },
      permissions: {},
    })
    render(<CameraFrame active />)
    expect(
      await screen.findByRole("button", { name: "授權使用相機" })
    ).toBeEnabled()
    expect(camera.getUserMedia).not.toHaveBeenCalled()
  })

  it("falls back to an explicit prompt when the Permissions API cannot query cameras", async () => {
    camera.query.mockRejectedValue(new Error("Unsupported permission"))
    render(<CameraFrame active />)
    expect(
      await screen.findByRole("button", { name: "授權使用相機" })
    ).toBeEnabled()
    expect(camera.getUserMedia).not.toHaveBeenCalled()
  })
})
