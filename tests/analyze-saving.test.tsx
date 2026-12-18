import { StrictMode } from "react"
import { act, fireEvent, render, screen, waitFor } from "@testing-library/react"
import { http, HttpResponse } from "msw"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import { server } from "./test-server"
import { deferred, serverFrame, workoutWire } from "./helpers/fixtures"
import { cameraStream, installCamera } from "./helpers/camera"
import { TestSocket } from "./helpers/socket"
import type { ServerFrame } from "@/types/pose"

const state = vi.hoisted(() => ({
  user: "user",
  token: vi.fn(),
  close: vi.fn(),
  detect: vi.fn(),
  create: vi.fn(),
}))
vi.mock("@/lib/auth-client", () => ({
  useSession: () => ({
    data: state.user ? { user: { id: state.user } } : null,
    isPending: false,
  }),
  getAccessToken: state.token,
}))
vi.mock("@mediapipe/tasks-vision", () => ({
  FilesetResolver: { forVisionTasks: async () => ({}) },
  PoseLandmarker: { createFromOptions: state.create },
}))
vi.mock("next/navigation", () => ({ usePathname: () => "/analyze" }))
import AnalyzePage from "@/app/analyze/page"

let camera: ReturnType<typeof installCamera>
let device: ReturnType<typeof cameraStream>
let nextFrame: FrameRequestCallback | undefined
let bodies: unknown[]
beforeEach(() => {
  vi.useFakeTimers({ toFake: ["setInterval", "clearInterval", "performance"] })
  state.user = "user"
  state.token.mockReset().mockResolvedValue("signed-jwt")
  state.detect.mockReset().mockReturnValue({ landmarks: [] })
  state.close.mockReset()
  state.create
    .mockReset()
    .mockResolvedValue({ detectForVideo: state.detect, close: state.close })
  TestSocket.instances = []
  nextFrame = undefined
  vi.stubGlobal("WebSocket", TestSocket)
  vi.stubGlobal(
    "requestAnimationFrame",
    vi.fn((cb) => {
      nextFrame = cb
      return 12
    })
  )
  vi.stubGlobal("cancelAnimationFrame", vi.fn())
  camera = installCamera()
  device = cameraStream()
  camera.getUserMedia.mockResolvedValue(device.stream)
  bodies = []
  server.use(
    http.post("http://localhost:8000/wk/me/record", async ({ request }) => {
      bodies.push(await request.json())
      return HttpResponse.json(workoutWire)
    })
  )
})
afterEach(() => {
  vi.useRealTimers()
  vi.restoreAllMocks()
  vi.unstubAllGlobals()
})

const button = (name: string) => screen.getByRole("button", { name })
const click = (name: string) => fireEvent.click(button(name))
const advance = (ms: number) => act(() => vi.advanceTimersByTime(ms))
const socket = () => TestSocket.instances.at(-1)!
const ack = () => act(() => socket().receive({ action: "reset", status: "ok" }))
function tick() {
  const video = document.querySelector("video")!
  video.currentTime += 0.1
  act(() => nextFrame!(performance.now()))
}
async function activate() {
  await act(async () => {
    click("啟用攝影機")
  })
  expect(button("開始訓練")).toBeDisabled()
  act(() => socket().open())
  expect(button("開始訓練")).toBeDisabled()
  advance(100)
  tick()
  expect(button("開始訓練")).toBeEnabled()
}
function frame(values: Partial<ServerFrame> = {}) {
  advance(100)
  tick()
  const id = JSON.parse(socket().sent.at(-1)!).frame_id
  act(() =>
    socket().receive(serverFrame({ frame_id: id, rep_count: 0, ...values }))
  )
  return id
}
async function start() {
  await activate()
  click("開始訓練")
  advance(3000)
  expect(socket().sent.map((s) => JSON.parse(s))).toEqual([{ action: "reset" }])
  ack()
  expect(button("停止並儲存")).toBeEnabled()
}

describe("individual preparation and training with controlled hardware and transport", () => {
  it("waits for explicit activation, cancels a 30-second permission prompt and releases late results", async () => {
    const pending = deferred<typeof device.stream>()
    camera.getUserMedia.mockReturnValueOnce(pending.promise)
    render(
      <StrictMode>
        <AnalyzePage />
      </StrictMode>
    )
    await act(async () => {})
    expect(camera.getUserMedia).not.toHaveBeenCalled()
    expect(button("開始訓練")).toBeDisabled()
    await act(async () => {
      click("啟用攝影機")
    })
    advance(30000)
    expect(camera.getUserMedia).toHaveBeenCalledOnce()
    expect(button("開始訓練")).toBeDisabled()
    expect(screen.getByText("0:00")).toBeVisible()
    click("取消準備")
    const late = cameraStream()
    await activate()
    await act(async () => pending.resolve(late.stream))
    expect(late.track.stop).toHaveBeenCalledOnce()
    expect(device.track.stop).not.toHaveBeenCalled()
    expect(document.querySelector("video")!.srcObject).toBe(device.stream)
    expect(bodies).toHaveLength(0)
  })

  it("recovers from denial and model initialization failure without saving", async () => {
    camera.getUserMedia.mockRejectedValueOnce(
      new DOMException("Denied", "NotAllowedError")
    )
    render(<AnalyzePage />)
    await act(async () => {
      click("啟用攝影機")
    })
    expect(screen.getByText(/拒絕相機/)).toBeVisible()
    state.create.mockRejectedValueOnce(new Error("Model unavailable"))
    await act(async () => {
      click("啟用攝影機")
    })
    expect(screen.getByText(/Model unavailable/)).toBeVisible()
    expect(device.track.stop).toHaveBeenCalledOnce()
    device = cameraStream()
    camera.getUserMedia.mockResolvedValue(device.stream)
    await activate()
    expect(bodies).toHaveLength(0)
  })

  it("keeps preview only until three seconds and the reset ACK, and cancels back to ready", async () => {
    render(<AnalyzePage />)
    await activate()
    advance(30000)
    tick()
    expect(socket().sent).toHaveLength(0)
    click("開始訓練")
    expect(screen.getByText("3")).toBeVisible()
    advance(2000)
    expect(screen.getByText("1")).toBeVisible()
    tick()
    click("取消倒數")
    advance(4000)
    expect(camera.getUserMedia).toHaveBeenCalledOnce()
    expect(device.track.stop).not.toHaveBeenCalled()
    expect(button("開始訓練")).toBeEnabled()
    click("開始訓練")
    advance(2999)
    tick()
    expect(socket().sent).toHaveLength(0)
    advance(1)
    expect(socket().sent).toEqual(['{"action":"reset"}'])
    act(() => socket().receive({ action: "reset", status: "failed" }))
    advance(2000)
    tick()
    expect(socket().sent).toHaveLength(1)
    expect(screen.queryByRole("button", { name: "停止並儲存" })).toBeNull()
    expect(screen.getByText("0:00")).toBeVisible()
    ack()
    advance(1000)
    expect(screen.getByText("0:01")).toBeVisible()
    expect(bodies).toHaveLength(0)
  })

  it("uses a monotonic deadline even when only one timer callback runs", async () => {
    render(<AnalyzePage />)
    await activate()
    const clock = vi.spyOn(performance, "now").mockReturnValue(5000)
    click("開始訓練")
    clock.mockReturnValue(8050)
    advance(100)
    expect(socket().sent).toEqual(['{"action":"reset"}'])
    ack()
    clock.mockReturnValue(11250)
    advance(250)
    expect(screen.getByText("0:03")).toBeVisible()
  })

  it("refuses to start a countdown when the track silently ends before the click", async () => {
    render(<AnalyzePage />)
    await activate()
    device.track.readyState = "ended"
    click("開始訓練")
    expect(screen.queryByRole("button", { name: "取消倒數" })).toBeNull()
    expect(button("啟用攝影機")).toBeEnabled()
    expect(socket().sent).toHaveLength(0)
  })

  it("times out a missing reset ACK and ignores it after recovery", async () => {
    vi.useFakeTimers({
      toFake: [
        "setInterval",
        "clearInterval",
        "setTimeout",
        "clearTimeout",
        "performance",
      ],
    })
    render(<AnalyzePage />)
    await activate()
    click("開始訓練")
    advance(3000)
    const old = socket()
    advance(5000)
    expect(screen.getByRole("alert")).toHaveTextContent("逾時")
    expect(old.closes).toHaveLength(1)
    expect(device.track.stop).toHaveBeenCalledOnce()
    device = cameraStream()
    camera.getUserMedia.mockResolvedValue(device.stream)
    await activate()
    act(() => old.receive({ action: "reset", status: "ok" }))
    expect(button("開始訓練")).toBeEnabled()
    expect(bodies).toHaveLength(0)
  })

  it("checks live playback again on ACK, before starting the timer", async () => {
    render(<AnalyzePage />)
    await activate()
    click("開始訓練")
    advance(3000)
    device.track.muted = true
    ack()
    advance(2000)
    expect(button("啟用攝影機")).toBeEnabled()
    expect(screen.getByText("0:00")).toBeVisible()
    expect(bodies).toHaveLength(0)
  })

  it("keeps the last training summary without saving on track termination", async () => {
    render(<AnalyzePage />)
    await start()
    frame({ rep_count: 2, calories: 1.1 })
    advance(900)
    act(() => device.track.dispatchEvent(new Event("ended")))
    advance(5000)
    expect(button("啟用攝影機")).toBeEnabled()
    expect(screen.getByText("1.1 kcal")).toBeVisible()
    expect(screen.getByText("0:01")).toBeVisible()
    expect(bodies).toHaveLength(0)
  })

  it.each([0, null])(
    "preserves the weight-dependent zero (%s) if stopped during a baseline reset",
    async (calories) => {
      render(<AnalyzePage />)
      fireEvent.click(screen.getByRole("button", { name: /伏地挺身/ }))
      await start()
      frame({ state: "descending", calories })
      advance(1000)
      frame({
        state: "up",
        angles: { left_elbow: 170, right_elbow: 170 },
        rep_count: 1,
        calories: calories === null ? null : 0.57,
      })
      expect(JSON.parse(socket().sent.at(-1)!)).toEqual({ action: "reset" })
      click("停止並儲存")
      ack()
      await screen.findByText("本次訓練已儲存。")
      expect(bodies[0]).toMatchObject({
        reps: 0,
        calories_burned: calories,
        errors_count: 0,
      })
    }
  )

  it("coalesces a manual reset with a pending push-up baseline ACK", async () => {
    render(<AnalyzePage />)
    fireEvent.click(screen.getByRole("button", { name: /伏地挺身/ }))
    await start()
    advance(2000)
    frame({ state: "descending" })
    frame({
      state: "up",
      angles: { left_elbow: 170, right_elbow: 170 },
      rep_count: 1,
    })
    click("重置")
    expect(
      socket().sent.filter((s) => s === '{"action":"reset"}')
    ).toHaveLength(2)
    ack()
    advance(1000)
    expect(button("停止並儲存")).toBeEnabled()
    expect(screen.getByText("0:01")).toBeVisible()
  })

  it.each(["socket", "track", "silent track", "playback"])(
    "aborts countdown on %s loss",
    async (kind) => {
      render(<AnalyzePage />)
      await activate()
      click("開始訓練")
      advance(2900)
      if (kind === "socket") act(() => socket().close(1006))
      if (kind === "track")
        act(() => device.track.dispatchEvent(new Event("ended")))
      if (kind === "silent track") device.track.readyState = "ended"
      if (kind === "playback") fireEvent.pause(document.querySelector("video")!)
      advance(5000)
      ack()
      expect(button("啟用攝影機")).toBeEnabled()
      expect(socket().sent).toHaveLength(0)
      expect(device.track.stop).toHaveBeenCalledOnce()
      expect(state.close).toHaveBeenCalledOnce()
      expect(bodies).toHaveLength(0)
    }
  )

  it("freezes tracking statistics, counts distinct active errors and submits exactly once", async () => {
    const response = deferred<Response>()
    const submitted = deferred<void>()
    let auth: string | null = null
    server.use(
      http.post("http://localhost:8000/wk/me/record", async ({ request }) => {
        auth = request.headers.get("authorization")
        bodies.push(await request.json())
        submitted.resolve()
        return response.promise
      })
    )
    render(<AnalyzePage />)
    await start()
    const error = { form_errors: ["SQUAT_KNEE_VALGUS"], rep_count: 3 }
    frame(error)
    frame(error)
    frame({
      tracking_state: "PAUSED",
      tracking_hints: ["POSE_NOT_FOUND"],
      rep_count: 99,
      calories: 90,
    })
    expect(screen.getByText(/目前暫停姿勢判定/)).toBeVisible()
    advance(1400)
    frame(error)
    frame({ rep_count: 3 })
    frame(error)
    const stop = button("停止並儲存")
    act(() => {
      stop.click()
      stop.click()
    })
    expect(button("儲存中…")).toBeDisabled()
    expect(button("重置")).toBeDisabled()
    expect(device.track.stop).toHaveBeenCalledOnce()
    expect(socket().closes).toHaveLength(1)
    expect(state.close).toHaveBeenCalledOnce()
    expect(cancelAnimationFrame).toHaveBeenCalledWith(12)
    act(() =>
      socket().receive(
        serverFrame({ frame_id: 7, rep_count: 99, calories: 999 })
      )
    )
    advance(4000)
    await submitted.promise
    expect(bodies).toHaveLength(1)
    expect(auth).toBe("Bearer signed-jwt")
    expect(bodies[0]).toMatchObject({
      calories_burned: null,
      errors_count: 2,
      reps: 3,
      duration_sec: 2,
    })
    await act(async () => response.resolve(HttpResponse.json(workoutWire)))
    expect(await screen.findByText("本次訓練已儲存。")).toBeVisible()
    expect(bodies).toHaveLength(1)
    expect(screen.getByText("3")).toBeVisible()
    expect(screen.getByText("0:02")).toBeVisible()
    expect(button("啟用攝影機")).toBeEnabled()
    expect(button("開始訓練")).toBeDisabled()
  })

  it("holds a partial push-up out of stats until the backend confirms a clean UP baseline", async () => {
    render(<AnalyzePage />)
    fireEvent.click(screen.getByRole("button", { name: /伏地挺身/ }))
    await start()
    const angles = { left_elbow: 170, right_elbow: 170 }
    const bad = { form_errors: ["PUSHUP_HIP_SAG"], calories: 0 }
    frame({ ...bad, tracking_state: "ACQUIRING", state: "up" })
    frame({
      ...bad,
      state: "up",
      angles: { left_elbow: null, right_elbow: null },
    })
    frame({ ...bad, state: "descending" })
    frame({ ...bad, state: "bottom" })
    frame({ ...bad, state: "ascending" })
    const stale = frame({
      ...bad,
      state: "up",
      angles,
      rep_count: 1,
      calories: 0.57,
    })
    expect(JSON.parse(socket().sent.at(-1)!)).toEqual({ action: "reset" })
    expect(screen.queryByText("0.6 kcal")).toBeNull()
    ack()
    act(() =>
      socket().receive(
        serverFrame({ frame_id: stale, rep_count: 30, calories: 55, angles })
      )
    )
    expect(screen.queryByText("55.0 kcal")).toBeNull()
    expect(frame({ state: "up", angles, calories: 0 })).toBeGreaterThan(stale)
    frame({ state: "descending", calories: 0 })
    frame({ state: "bottom", calories: 0 })
    frame({ state: "ascending", calories: 0 })
    frame({ state: "up", angles, rep_count: 1, calories: 0.57 })
    click("停止並儲存")
    await waitFor(() => expect(bodies).toHaveLength(1))
    expect(bodies[0]).toMatchObject({
      exercise_type: "pushup",
      reps: 1,
      calories_burned: 0.57,
      errors_count: 0,
    })
  })

  it("rejects in-flight pre-reset frames on both sides of the ACK and restarts with a new stream", async () => {
    render(<AnalyzePage />)
    await start()
    frame({ rep_count: 4, calories: 3 })
    advance(100)
    tick()
    const stale = serverFrame({
      frame_id: 2,
      rep_count: 5,
      calories: 7,
      form_errors: ["SQUAT_KNEE_VALGUS"],
    })
    click("重置")
    act(() => socket().receive(stale))
    ack()
    act(() => socket().receive(stale))
    expect(screen.queryByText("7.0 kcal")).toBeNull()
    expect(frame({ calories: 0 })).toBe(3)
    advance(900)
    click("停止並儲存")
    await screen.findByText("本次訓練已儲存。")
    expect(bodies[0]).toMatchObject({
      reps: 0,
      calories_burned: 0,
      duration_sec: 1,
      errors_count: 0,
    })
    const first = socket()
    device = cameraStream()
    camera.getUserMedia.mockResolvedValue(device.stream)
    await start()
    act(() => first.receive(stale))
    advance(1000)
    click("停止並儲存")
    await screen.findByText("本次訓練已儲存。")
    expect(bodies).toHaveLength(2)
    expect(bodies[1]).toMatchObject({
      reps: 0,
      calories_burned: null,
      errors_count: 0,
    })
    expect(camera.getUserMedia).toHaveBeenCalledTimes(2)
    expect(state.close).toHaveBeenCalledTimes(2)
  })

  it("retains the final summary on save failure and releases controls for reset", async () => {
    server.use(
      http.post("http://localhost:8000/wk/me/record", () =>
        HttpResponse.json({ detail: "private db host" }, { status: 500 })
      )
    )
    render(<AnalyzePage />)
    await start()
    frame({ rep_count: 4, calories: 2.5 })
    advance(1900)
    click("停止並儲存")
    expect(
      await screen.findByText("服務暫時無法使用，請稍後再試。")
    ).toBeVisible()
    expect(screen.queryByText("本次訓練已儲存。")).not.toBeInTheDocument()
    expect(screen.getByText("2.5 kcal")).toBeVisible()
    expect(screen.getByText("4")).toBeVisible()
    expect(screen.getByText("0:02")).toBeVisible()
    click("重置")
    expect(screen.queryByText("服務暫時無法使用，請稍後再試。")).toBeNull()
    expect(screen.getByText("0:00")).toBeVisible()
  })

  it.each(["logout", "navigation", "account change"])(
    "releases active resources on %s without posting",
    async (kind) => {
      const view = render(<AnalyzePage />)
      await start()
      advance(2000)
      if (kind === "navigation") view.unmount()
      else {
        state.user = kind === "logout" ? "" : "other"
        view.rerender(<AnalyzePage />)
      }
      expect(device.track.stop).toHaveBeenCalledOnce()
      expect(state.close).toHaveBeenCalledOnce()
      expect(socket().closes).toHaveLength(1)
      expect(cancelAnimationFrame).toHaveBeenCalledWith(12)
      expect(vi.getTimerCount()).toBe(0)
      expect(bodies).toHaveLength(0)
    }
  )

  it("does not post with a late save JWT after switching accounts", async () => {
    const view = render(<AnalyzePage />)
    await start()
    advance(2000)
    const pending = deferred<string>()
    state.token.mockReturnValueOnce(pending.promise)
    click("停止並儲存")
    expect(state.token).toHaveBeenCalledTimes(2)
    state.user = "other"
    view.rerender(<AnalyzePage />)
    await act(async () => pending.resolve("late-token"))
    expect(bodies).toHaveLength(0)
    expect(screen.getByText("0:00")).toBeVisible()
  })
})

describe("individual camera focus", () => {
  const stage = () => screen.getByLabelText("訓練相機")
  const enter = () => click("專注模式")
  const exit = () => click("退出專注模式")
  const change = (element: HTMLElement | null) => {
    Object.defineProperty(document, "fullscreenElement", {
      configurable: true,
      value: element,
    })
    fireEvent(document, new Event("fullscreenchange"))
  }
  afterEach(() => {
    Reflect.deleteProperty(document, "fullscreenElement")
    Reflect.deleteProperty(document, "exitFullscreen")
  })

  it("keeps a single preview through CSS focus, cancellation, countdown, ACK and live training", async () => {
    render(<AnalyzePage />)
    await activate()
    const original = document.querySelector("video")!
    const connection = socket()
    const root = document.documentElement
    const overflow = root.style.overflow
    enter()
    expect(screen.getByRole("dialog")).toBe(stage())
    expect(button("退出專注模式")).toHaveFocus()
    expect(root.style.overflow).toBe("hidden")
    fireEvent.keyDown(document, { key: "Tab", shiftKey: true })
    expect(button("開始訓練")).toHaveFocus()
    fireEvent.keyDown(document, { key: "Tab" })
    expect(button("退出專注模式")).toHaveFocus()
    fireEvent.keyDown(document, { key: "Escape" })
    expect(button("專注模式")).toHaveFocus()
    expect(root.style.overflow).toBe(overflow)
    enter()
    click("開始訓練")
    advance(1000)
    exit()
    expect(screen.getByText("2")).toBeVisible()
    enter()
    click("取消倒數")
    expect(button("開始訓練")).toBeEnabled()
    exit()
    click("開始訓練")
    advance(2000)
    enter()
    expect(screen.getByText("1")).toBeVisible()
    advance(999)
    tick()
    expect(connection.sent).toEqual([])
    advance(1)
    exit()
    tick()
    expect(connection.sent).toEqual(['{"action":"reset"}'])
    ack()
    const values = {
      rep_count: 4,
      calories: 3.2,
      form_errors: ["SQUAT_KNEE_VALGUS", "SQUAT_TORSO_LEAN"],
      confidence: 0.87,
    }
    const id = frame(values)
    enter()
    advance(1100)
    expect(stage()).toHaveTextContent("0:01")
    expect(stage()).toHaveTextContent("Reps4")
    expect(stage()).toHaveTextContent("3.2 kcal")
    expect(stage()).toHaveTextContent("膝蓋內扣")
    expect(stage()).not.toHaveTextContent("87%")
    expect(screen.getByText("87%")).toBeInTheDocument()
    exit()
    expect(frame(values)).toBe(id + 1)
    expect(document.querySelector("video")).toBe(original)
    expect(original.srcObject).toBe(device.stream)
    expect(camera.getUserMedia).toHaveBeenCalledOnce()
    expect(camera.play).toHaveBeenCalledOnce()
    expect(state.create).toHaveBeenCalledOnce()
    expect(state.close).not.toHaveBeenCalled()
    expect(TestSocket.instances).toEqual([connection])
    expect(connection.closes).toHaveLength(0)
    expect(device.track.stop).not.toHaveBeenCalled()
    enter()
    advance(1000)
    click("停止並儲存")
    expect(await screen.findByText("本次訓練已儲存。")).toBeVisible()
    expect(bodies).toEqual([
      expect.objectContaining({
        reps: 4,
        calories_burned: 3.2,
        errors_count: 1,
        duration_sec: 2,
      }),
    ])
  })

  it("requests fullscreen on the complete stage and follows browser exit", async () => {
    render(<AnalyzePage />)
    await activate()
    const target = stage()
    const request = vi.fn(async () => change(target))
    document.exitFullscreen = vi.fn(async () => change(null))
    target.requestFullscreen = request
    await act(async () => enter())
    expect(request).toHaveBeenCalledOnce()
    expect(request.mock.contexts[0]).toBe(target)
    expect(target).toContainElement(button("開始訓練"))
    change(null)
    expect(screen.queryByRole("dialog")).toBeNull()
    expect(button("專注模式")).toHaveFocus()
    expect(stage()).toBe(target)
    expect(device.track.stop).not.toHaveBeenCalled()
  })

  it("retains viewport mode after rejection, and releases a cancelled preview", async () => {
    render(<AnalyzePage />)
    await activate()
    document.exitFullscreen = vi.fn()
    stage().requestFullscreen = vi.fn().mockRejectedValue(new Error("denied"))
    await act(async () => enter())
    expect(stage().requestFullscreen).toHaveBeenCalledOnce()
    expect(stage()).toHaveClass("fixed")
    click("取消準備")
    expect(screen.queryByRole("dialog")).toBeNull()
    expect(device.track.stop).toHaveBeenCalledOnce()
    expect(state.close).toHaveBeenCalledOnce()
    expect(bodies).toHaveLength(0)
  })

  it("closes a late native grant after leaving viewport mode", async () => {
    render(<AnalyzePage />)
    await activate()
    const pending = deferred<void>()
    const target = stage()
    target.requestFullscreen = () => pending.promise
    document.exitFullscreen = vi.fn(async () => change(null))
    enter()
    exit()
    change(target)
    await act(async () => pending.resolve())
    expect(document.exitFullscreen).toHaveBeenCalledOnce()
    expect(button("專注模式")).toHaveFocus()
  })

  it("finishes and saves the summary even when native exit rejects", async () => {
    render(<AnalyzePage />)
    await start()
    const target = stage()
    target.requestFullscreen = async () => change(target)
    document.exitFullscreen = vi.fn().mockRejectedValue(new Error("blocked"))
    await act(async () => enter())
    frame({ rep_count: 5, calories: 2.7 })
    advance(1900)
    click("停止並儲存")
    expect(document.exitFullscreen).toHaveBeenCalledOnce()
    expect(target.isConnected).toBe(false)
    expect(device.track.stop).toHaveBeenCalledOnce()
    expect(state.close).toHaveBeenCalledOnce()
    expect(socket().closes).toHaveLength(1)
    expect(await screen.findByText("本次訓練已儲存。")).toBeVisible()
    expect(screen.getByText("0:02")).toBeVisible()
    expect(screen.getByText("2.7 kcal")).toBeVisible()
    expect(bodies).toEqual([
      expect.objectContaining({ reps: 5, duration_sec: 2 }),
    ])
    expect(screen.queryByRole("dialog")).toBeNull()
  })
})
