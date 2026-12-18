import { act, renderHook, waitFor } from "@testing-library/react"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import { deferred, serverFrame } from "./helpers/fixtures"
import { TestSocket } from "./helpers/socket"
import { cameraStream } from "./helpers/camera"

const boundary = vi.hoisted(() => ({
  token: vi.fn(),
  detect: vi.fn(),
  create: vi.fn(),
  close: vi.fn(),
}))
vi.mock("@/lib/auth-client", () => ({ getAccessToken: boundary.token }))
vi.mock("@mediapipe/tasks-vision", () => ({
  FilesetResolver: { forVisionTasks: vi.fn().mockResolvedValue({}) },
  PoseLandmarker: {
    createFromOptions: boundary.create,
  },
}))

import { EMPTY_POSE, usePoseAnalysis } from "@/hooks/use-pose-analysis"

describe("pose analysis lifecycle with a controlled camera/model boundary", () => {
  let nextFrame: FrameRequestCallback | undefined
  let now: number
  let video: HTMLVideoElement

  beforeEach(() => {
    TestSocket.instances = []
    boundary.token.mockReset().mockResolvedValue("signed-jwt")
    boundary.detect.mockReset().mockReturnValue({ landmarks: [] })
    boundary.close.mockReset()
    boundary.create.mockReset().mockImplementation(async () => ({
      detectForVideo: boundary.detect,
      close: boundary.close,
    }))
    now = 1000
    nextFrame = undefined
    vi.stubGlobal("WebSocket", TestSocket)
    vi.stubGlobal(
      "requestAnimationFrame",
      vi.fn((callback) => {
        nextFrame = callback
        return 1
      })
    )
    vi.stubGlobal("cancelAnimationFrame", vi.fn())
    vi.spyOn(performance, "now").mockImplementation(() => now)
    video = document.createElement("video")
    Object.defineProperty(video, "paused", { value: false })
    Object.defineProperty(video, "srcObject", { value: cameraStream().stream })
    Object.defineProperty(video, "readyState", {
      value: HTMLMediaElement.HAVE_CURRENT_DATA,
    })
  })
  afterEach(() => {
    vi.restoreAllMocks()
    vi.unstubAllGlobals()
  })

  function setup(active = true) {
    return renderHook(
      ({ active }) => usePoseAnalysis({ active, exercise: "squat", video }),
      { initialProps: { active } }
    )
  }
  async function connected() {
    await waitFor(() => expect(TestSocket.instances).toHaveLength(1))
    await waitFor(() => expect(nextFrame).toBeTypeOf("function"))
    const socket = TestSocket.instances[0]
    act(() => socket.open())
    return socket
  }
  function tick(seconds: number) {
    now += 100
    video.currentTime = seconds
    act(() => nextFrame?.(now))
  }

  it("stays idle without opening a socket or acquiring a JWT when inactive", () => {
    const { result } = setup(false)
    expect(result.current.status).toBe("idle")
    expect(result.current.pose).toEqual(EMPTY_POSE)
    expect(boundary.token).not.toHaveBeenCalled()
    expect(TestSocket.instances).toHaveLength(0)
  })

  it("sends pose_missing then only 33 keypoints with increasing frame ids and seconds", async () => {
    const { result, unmount } = setup()
    const socket = await connected()
    expect(socket.protocols).toEqual(["personai.v1", "signed-jwt"])
    expect(result.current.status).not.toBe("live")
    tick(1)
    expect(result.current.status).toBe("live")
    expect(JSON.parse(socket.sent[0])).toEqual({
      kind: "pose_missing",
      frame_id: 1,
      timestamp: 1.1,
    })
    boundary.detect.mockReturnValue({
      landmarks: [Array.from({ length: 33 }, () => ({ x: 0.5, y: 0.4 }))],
    })
    tick(2)
    expect(JSON.parse(socket.sent[1])).toEqual({
      kind: "landmarks",
      frame_id: 2,
      timestamp: 1.2,
      keypoints: Array.from({ length: 33 }, () => ({
        x: 0.5,
        y: 0.4,
        z: 0,
        visibility: 0,
      })),
    })
    const sent = socket.sent.length
    tick(2) // A repeated video time must not send another observation.
    expect(socket.sent).toHaveLength(sent)
    unmount()
    expect(socket.closes).toHaveLength(1)
    expect(cancelAnimationFrame).toHaveBeenCalled()
    expect(boundary.close).toHaveBeenCalledOnce()
    tick(3)
    expect(socket.sent).toHaveLength(sent)
  })

  it("ignores stale/duplicate results, preserves LOST reps, and resets only on request", async () => {
    const { result } = setup()
    const socket = await connected()
    for (let i = 1; i <= 11; i++) tick(i)
    act(() =>
      socket.receive(
        serverFrame({
          frame_id: 10,
          rep_count: 5,
          tracking_state: "LOST",
          tracking_hints: ["POSE_NOT_FOUND"],
        })
      )
    )
    act(() => {
      socket.receive(serverFrame({ frame_id: 9, rep_count: 99 }))
      socket.receive(serverFrame({ frame_id: 10, rep_count: 99 }))
    })
    expect(result.current.pose).toMatchObject({
      frameId: 10,
      reps: 5,
      trackingState: "LOST",
      calories: null,
      formErrors: [],
    })
    act(() => result.current.reset())
    expect(result.current.pose).toEqual(EMPTY_POSE)
    expect(socket.sent.at(-1)).toEqual(JSON.stringify({ action: "reset" }))
    act(() => socket.receive(serverFrame({ frame_id: 11, rep_count: 8 })))
    expect(result.current.pose).toEqual(EMPTY_POSE)
    tick(12)
    expect(socket.sent).toHaveLength(12)
    act(() => socket.receive({ action: "reset", status: "ok" }))
    act(() => socket.receive(serverFrame({ frame_id: 11, rep_count: 8 })))
    expect(result.current.pose).toEqual(EMPTY_POSE)
    tick(13)
    expect(JSON.parse(socket.sent[12]).frame_id).toBe(12)
  })

  it("closes the connection when stopped and ignores late server events", async () => {
    const { result, rerender } = setup()
    const socket = await connected()
    tick(1)
    tick(2)
    act(() => socket.receive(serverFrame({ frame_id: 2 })))
    rerender({ active: false })
    act(() => socket.receive(serverFrame({ frame_id: 3, rep_count: 99 })))
    expect(result.current.pose.reps).toBe(3)
    expect(result.current.status).toBe("idle")
    expect(socket.closes).toHaveLength(1)
  })

  it("does not connect after a pending JWT resolves following unmount", async () => {
    const token = deferred<string>()
    boundary.token.mockReturnValue(token.promise)
    const { unmount } = setup()
    await waitFor(() => expect(boundary.token).toHaveBeenCalledOnce())
    unmount()
    await act(async () => token.resolve("late-jwt"))
    expect(TestSocket.instances).toHaveLength(0)
  })

  it("shows JWT failure without attempting an unauthenticated socket", async () => {
    boundary.token.mockRejectedValue(new Error("登入已失效"))
    const { result } = setup()
    await waitFor(() => expect(result.current.status).toBe("error"))
    expect(result.current.error).toBe("登入已失效")
    expect(TestSocket.instances).toHaveLength(0)
  })

  it("does not declare readiness on socket open or model creation alone", async () => {
    const pending = deferred<unknown>()
    boundary.create.mockReturnValue(pending.promise)
    const { result } = setup()
    await waitFor(() => expect(TestSocket.instances).toHaveLength(1))
    act(() => TestSocket.instances[0].open())
    expect(result.current.status).toBe("loading-model")
    await act(async () =>
      pending.resolve({
        detectForVideo: boundary.detect,
        close: boundary.close,
      })
    )
    expect(result.current.status).not.toBe("live")
    tick(1)
    expect(result.current.status).toBe("live")
  })

  it("disposes a late model without scheduling or closing a replacement consumer", async () => {
    const pending = deferred<unknown>()
    const oldClose = vi.fn()
    boundary.create.mockReturnValueOnce(pending.promise)
    const first = setup()
    await waitFor(() => expect(boundary.create).toHaveBeenCalledOnce())
    first.unmount()
    const second = setup()
    await waitFor(() => expect(TestSocket.instances).toHaveLength(2))
    await waitFor(() => expect(nextFrame).toBeTypeOf("function"))
    act(() => TestSocket.instances[1].open())
    const scheduled = nextFrame
    await act(async () =>
      pending.resolve({ detectForVideo: boundary.detect, close: oldClose })
    )
    expect(nextFrame).toBe(scheduled)
    expect(oldClose).toHaveBeenCalledOnce()
    expect(boundary.close).not.toHaveBeenCalled()
    tick(1)
    expect(second.result.current.status).toBe("live")
    second.unmount()
    expect(boundary.close).toHaveBeenCalledOnce()
  })

  it("does not reuse readiness or send callbacks from a replaced video", async () => {
    const { result, rerender } = setup()
    const old = await connected()
    tick(1)
    expect(result.current.status).toBe("live")
    const staleFrame = nextFrame!
    const previous = video
    video = document.createElement("video")
    Object.defineProperties(video, {
      paused: { value: false },
      srcObject: { value: cameraStream().stream },
      readyState: { value: HTMLMediaElement.HAVE_CURRENT_DATA },
    })
    rerender({ active: true })
    expect(result.current.status).not.toBe("live")
    await waitFor(() => expect(TestSocket.instances).toHaveLength(2))
    const current = TestSocket.instances[1]
    act(() => current.open())
    previous.currentTime = 5
    act(() => staleFrame(1500))
    expect(current.sent).toHaveLength(0)
    expect(old.sent).toHaveLength(1)
    expect(result.current.status).not.toBe("live")
    tick(2)
    expect(result.current.status).toBe("live")
    expect(current.sent).toHaveLength(1)
  })

  it("closes only the model owned by the departing consumer", async () => {
    const closeFirst = vi.fn()
    boundary.create.mockResolvedValueOnce({
      detectForVideo: boundary.detect,
      close: closeFirst,
    })
    const first = setup()
    const second = setup()
    await waitFor(() => expect(boundary.create).toHaveBeenCalledTimes(2))
    first.unmount()
    expect(closeFirst).toHaveBeenCalledOnce()
    expect(boundary.close).not.toHaveBeenCalled()
    second.unmount()
    expect(boundary.close).toHaveBeenCalledOnce()
  })

  it("closes the transport after model creation fails and permits a clean restart", async () => {
    boundary.create.mockRejectedValueOnce(new Error("Model unavailable"))
    const { result, rerender } = setup()
    await waitFor(() => expect(result.current.status).toBe("error"))
    expect(result.current.error).toBe("Model unavailable")
    expect(TestSocket.instances[0].closes).toHaveLength(1)
    rerender({ active: false })
    rerender({ active: true })
    await waitFor(() => expect(TestSocket.instances).toHaveLength(2))
    act(() => TestSocket.instances[1].open())
    tick(1)
    expect(result.current.status).toBe("live")
    act(() => TestSocket.instances[0].receive(serverFrame({ rep_count: 99 })))
    expect(result.current.pose.reps).toBe(0)
  })

  it.each(["transport", "server", "detector", "close"])(
    "surfaces %s failures and stops work",
    async (kind) => {
      const { result } = setup()
      const socket = await connected()
      if (kind === "transport") {
        act(() => socket.onerror?.(new Event("error")))
        expect(result.current.error).toBe("無法連線至姿勢分析伺服器。")
      } else if (kind === "server") {
        act(() => socket.receive({ error: "Too many frames" }))
        expect(result.current.error).toBe("Too many frames")
      } else if (kind === "detector") {
        boundary.detect.mockImplementation(() => {
          throw new Error("Model failed")
        })
        tick(1)
        expect(result.current.error).toBe("Model failed")
      } else {
        act(() => socket.close(1006))
      }
      expect(result.current.status).toBe("error")
      expect(boundary.close).toHaveBeenCalledOnce()
      expect(socket.closes).toHaveLength(1)
      expect(cancelAnimationFrame).toHaveBeenCalled()
    }
  )
})
