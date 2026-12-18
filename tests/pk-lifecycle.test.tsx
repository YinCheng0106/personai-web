import { StrictMode } from "react"
import { act, fireEvent, render, screen, waitFor } from "@testing-library/react"
import userEvent from "@testing-library/user-event"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import type { ServerFrame } from "@/types/pose"
import { cameraStream, installCamera } from "./helpers/camera"
import { deferred, serverFrame } from "./helpers/fixtures"
import { TestSocket } from "./helpers/socket"

const state = vi.hoisted(() => ({
  user: "pk-user",
  token: vi.fn(),
  create: vi.fn(),
  detect: vi.fn(),
  close: vi.fn(),
}))
vi.mock("@mediapipe/tasks-vision", () => ({
  FilesetResolver: { forVisionTasks: async () => ({}) },
  PoseLandmarker: { createFromOptions: state.create },
}))
vi.mock("@/lib/auth-client", () => ({
  useSession: () => ({
    data: state.user ? { user: { id: state.user } } : null,
    isPending: false,
  }),
  getAccessToken: state.token,
}))
vi.mock("next/navigation", () => ({ usePathname: () => "/pk" }))
import PKPage from "@/app/pk/page"

let camera: ReturnType<typeof installCamera>
let device: ReturnType<typeof cameraStream>
let nextFrame: FrameRequestCallback | undefined
beforeEach(() => {
  vi.useFakeTimers({ toFake: ["setInterval", "clearInterval", "performance"] })
  state.user = "pk-user"
  state.create.mockReset().mockResolvedValue({
    detectForVideo: state.detect,
    close: state.close,
  })
  state.detect.mockReset().mockReturnValue({ landmarks: [] })
  state.close.mockReset()
  state.token.mockReset().mockResolvedValue("signed-jwt")
  TestSocket.instances = []
  vi.stubGlobal("WebSocket", TestSocket)
  nextFrame = undefined
  vi.stubGlobal(
    "requestAnimationFrame",
    vi.fn((cb) => {
      nextFrame = cb
      return 42
    })
  )
  vi.stubGlobal("cancelAnimationFrame", vi.fn())
  camera = installCamera()
  device = cameraStream()
  camera.getUserMedia.mockResolvedValue(device.stream)
})
afterEach(() => {
  vi.useRealTimers()
  vi.restoreAllMocks()
  vi.unstubAllGlobals()
})

const button = (name = "準備完成") => screen.getByRole("button", { name })
const video = () => document.querySelector("video")!
const analyze = () => TestSocket.instances.at(-1)!
const advance = (ms: number) => act(() => vi.advanceTimersByTime(ms))
const ack = () =>
  act(() => analyze().receive({ action: "reset", status: "ok" }))
const messages = (socket: TestSocket) =>
  socket.sent.map((value) => JSON.parse(value))
const resets = () => messages(analyze()).filter((msg) => msg.action === "reset")
const scores = (socket: TestSocket) =>
  messages(socket).filter((msg) => msg.type === "SCORE_UPDATE")
function tick() {
  advance(100)
  video().currentTime += 0.1
  act(() => nextFrame!(performance.now()))
  return messages(analyze()).at(-1)?.frame_id
}
function frame(values: Partial<ServerFrame> = {}) {
  const frame_id = tick()
  expect(frame_id).toBeGreaterThan(0)
  act(() =>
    analyze().receive(serverFrame({ frame_id, rep_count: 0, ...values }))
  )
  return frame_id
}
function warm() {
  expect(analyze().url).toContain("/ws/analyze/")
  act(() => analyze().open())
  frame({ tracking_state: "ACQUIRING", is_visible: false })
}
function start(socket: TestSocket) {
  fireEvent.click(button())
  act(() => socket.receive(startEvent()))
}
function begin(socket: TestSocket) {
  act(() => socket.receive(beginEvent()))
  expect(resets()).toHaveLength(1)
  ack()
}
async function joinRoom(exercise = "squat") {
  const user = userEvent.setup()
  const view = render(<PKPage />)
  fireEvent.change(screen.getByLabelText("對戰動作"), {
    target: { value: exercise },
  })
  await user.type(screen.getByLabelText("4 位數房號"), "1234")
  await user.click(button("加入"))
  await waitFor(() => expect(TestSocket.instances).toHaveLength(1))
  const socket = TestSocket.instances[0]
  await act(async () => socket.open())
  return { user, socket, ...view }
}
function startEvent() {
  return {
    type: "GAME_START",
    countdown_seconds: 10,
    duration_seconds: 60,
    server_time_ms: 1_000_000,
    starts_at_ms: 1_010_000,
    ends_at_ms: 1_070_000,
  }
}
function beginEvent() {
  return {
    type: "GAME_BEGIN",
    duration_seconds: 60,
    server_time_ms: 1_010_000,
    starts_at_ms: 1_010_000,
    ends_at_ms: 1_070_000,
  }
}
function room(socket: TestSocket, player_count = 2, opponent_ready = true) {
  act(() =>
    socket.receive({
      type: "ROOM_STATE",
      player_count,
      opponent_ready,
      opponent_score: 0,
      exercise_type: new URL(socket.url).searchParams.get("exercise_type"),
      phase: "waiting",
    })
  )
}

describe("PK page with the real WebSocket adapter", () => {
  it("validates room input, creates a four-digit room, and waits for two players", async () => {
    const user = userEvent.setup()
    render(<PKPage />)
    const input = screen.getByLabelText("4 位數房號")
    await user.type(input, "a12")
    expect(input).toHaveValue("12")
    expect(screen.getByRole("button", { name: "加入" })).toBeDisabled()
    await user.click(screen.getByRole("button", { name: "建立對戰房間" }))
    await waitFor(() => expect(TestSocket.instances).toHaveLength(1))
    const socket = TestSocket.instances[0]
    expect(new URL(socket.url).searchParams.get("room")).toMatch(
      /^[1-9][0-9]{3}$/
    )
    expect(socket.protocols).toEqual(["personai.v1", "signed-jwt"])
    await act(async () => socket.open())
    room(socket, 1, false)
    warm()
    expect(camera.getUserMedia).toHaveBeenCalledOnce()
    expect(screen.getByRole("button", { name: "準備完成" })).toBeDisabled()
    expect(screen.getByText("等待加入")).toBeVisible()
  })

  it("joins, toggles ready, starts, sends only confirmed ACTIVE reps, and leaves", async () => {
    const { user, socket, rerender } = await joinRoom()
    room(socket)
    warm()
    await user.click(screen.getByRole("button", { name: "準備完成" }))
    await user.click(screen.getByRole("button", { name: "取消準備" }))
    expect(socket.sent.map((value) => JSON.parse(value))).toEqual([
      { type: "READY", ready: true },
      { type: "READY", ready: false },
    ])
    const originalVideo = video()
    start(socket)
    expect(screen.getByText("準備開始！")).toBeVisible()
    frame({ rep_count: 2, tracking_state: "PAUSED" })
    expect(scores(socket)).toEqual([])
    begin(socket)
    expect(screen.getByText("你的分數")).toBeVisible()
    expect(video()).toBe(originalVideo)
    expect(video().srcObject).toBe(device.stream)
    expect(camera.getUserMedia).toHaveBeenCalledOnce()
    expect(state.create).toHaveBeenCalledOnce()
    expect(TestSocket.instances).toHaveLength(2)
    frame({ rep_count: 2, tracking_state: "PAUSED" })
    expect(scores(socket)).toEqual([])
    const id = frame({ rep_count: 2 })
    const expected = [
      { type: "SCORE_UPDATE", score: 1 },
      { type: "SCORE_UPDATE", score: 2 },
    ]
    expect(scores(socket)).toEqual(expected)
    rerender(<PKPage />)
    act(() => analyze().receive(serverFrame({ frame_id: id, rep_count: 99 })))
    frame({ rep_count: 2 })
    expect(scores(socket)).toEqual(expected)
    act(() => {
      for (let score = 1; score <= 7; score++)
        socket.receive({ type: "OPPONENT_SCORE", score })
      socket.receive({ type: "OPPONENT_SCORE", score: 2 })
    })
    expect(screen.getByText("7")).toBeVisible()
    await user.click(screen.getByRole("button", { name: "離開房間" }))
    expect(screen.getByRole("button", { name: "建立對戰房間" })).toBeVisible()
    expect(device.track.stop).toHaveBeenCalledOnce()
    expect(originalVideo.srcObject).toBeNull()
    expect(state.close).toHaveBeenCalledOnce()
    expect(analyze().closes).toHaveLength(1)
    expect(socket.closes).toContainEqual({
      code: 1000,
      reason: "User left room",
    })
    act(() => {
      socket.receive(startEvent())
      socket.receive({ type: "OPPONENT_SCORE", score: 99 })
    })
    expect(screen.queryByText("你的分數")).not.toBeInTheDocument()
  })

  it.each([
    [4401, "登入已失效，請重新登入。"],
    [4409, "房間已滿，或你已在另一個視窗加入此房間。"],
    [1006, "對戰連線已中斷，請重新加入。"],
  ])("handles disconnect %s and permits rejoining", async (code, message) => {
    const { user, socket } = await joinRoom()
    room(socket)
    warm()
    act(() => socket.close(code))
    expect(device.track.stop).toHaveBeenCalledOnce()
    expect(analyze().closes).toHaveLength(1)
    expect(screen.getByText(message)).toBeVisible()
    await user.click(screen.getByRole("button", { name: "加入" }))
    await waitFor(() => expect(TestSocket.instances).toHaveLength(3))
    expect(screen.queryByText(message)).not.toBeInTheDocument()
  })

  it("resets readiness when the opponent leaves and closes on unmount", async () => {
    const { user, socket, unmount } = await joinRoom()
    room(socket)
    warm()
    await user.click(screen.getByRole("button", { name: "準備完成" }))
    room(socket, 1, false)
    expect(screen.getByRole("button", { name: "準備完成" })).toBeDisabled()
    unmount()
    expect(socket.closes).toContainEqual({ code: 1000, reason: "Page closed" })
  })

  it("shows JWT failure without opening a room socket", async () => {
    state.token.mockRejectedValue(new Error("Expired"))
    const user = userEvent.setup()
    render(<PKPage />)
    await user.click(screen.getByRole("button", { name: "建立對戰房間" }))
    expect(
      await screen.findByText("無法取得登入憑證，請重新登入後再試。")
    ).toBeVisible()
    expect(TestSocket.instances).toHaveLength(0)
    expect(screen.getByRole("button", { name: "建立對戰房間" })).toBeEnabled()
  })
  it("uses server deadlines, ignores duplicate events, and waits for the final server result", async () => {
    const { socket, rerender, unmount } = await joinRoom()
    room(socket)
    warm()
    start(socket)
    act(() => socket.receive(startEvent()))
    expect(resets()).toHaveLength(0)
    advance(4000)
    expect(screen.getByText("6", { exact: true })).toBeVisible()
    advance(6000)
    expect(screen.getByRole("timer")).toHaveTextContent(/^0$/)
    expect(screen.queryByText("你的分數")).not.toBeInTheDocument()
    act(() => socket.receive(beginEvent()))
    expect(resets()).toHaveLength(1)
    expect(screen.getByText("01:00")).toBeVisible()
    advance(2000)
    ack()
    advance(57_000)
    expect(screen.getByText("00:01")).toBeVisible()
    act(() => socket.receive(beginEvent()))
    expect(resets()).toHaveLength(1)
    expect(screen.getByText("00:01")).toBeVisible()
    const late = tick()
    const analysis = analyze()
    advance(900)
    expect(screen.getByText("00:00")).toBeVisible()
    act(() => analysis.receive(serverFrame({ frame_id: late, rep_count: 3 })))
    rerender(<PKPage />)
    expect(scores(socket)).toEqual([])
    expect(screen.queryByText("平手")).not.toBeInTheDocument()
    act(() =>
      socket.receive({
        type: "GAME_END",
        score: 1,
        opponent_score: 2,
        result: "lose",
      })
    )
    expect(screen.getByText("對手獲勝")).toBeVisible()
    act(() => {
      socket.receive(beginEvent())
      socket.receive({
        type: "GAME_END",
        score: 99,
        opponent_score: 0,
        result: "win",
      })
    })
    expect(screen.getByText("對手獲勝")).toBeVisible()
    unmount()
    expect(vi.getTimerCount()).toBe(0)
    expect(device.track.stop).toHaveBeenCalledOnce()
    expect(analysis.closes).toHaveLength(1)
  })

  it.each(["countdown", "playing"])(
    "returns to the room when the opponent leaves during %s",
    async (phase) => {
      const { socket, rerender } = await joinRoom()
      room(socket)
      warm()
      const original = video()
      start(socket)
      if (phase === "playing") begin(socket)
      const old = tick()
      room(socket, 1, false)
      expect(
        screen.getByText("對手已離開，比賽取消。重新加入後請再次準備。")
      ).toBeVisible()
      expect(screen.getByRole("button", { name: "準備完成" })).toBeDisabled()
      act(() => analyze().receive(serverFrame({ frame_id: old, rep_count: 4 })))
      rerender(<PKPage />)
      expect(scores(socket)).toEqual([])
      expect(video()).toBe(original)
      expect(device.track.stop).not.toHaveBeenCalled()
      room(socket, 2, false)
      expect(screen.getByRole("button", { name: "準備完成" })).toBeEnabled()
    }
  )

  it("ignores a token response after unmount", async () => {
    let resolve!: (value: string) => void
    state.token.mockReturnValue(
      new Promise<string>((done) => {
        resolve = done
      })
    )
    const user = userEvent.setup()
    const { unmount } = render(<PKPage />)
    await user.click(screen.getByRole("button", { name: "建立對戰房間" }))
    unmount()
    await act(async () => resolve("late-jwt"))
    expect(TestSocket.instances).toHaveLength(0)
  })
})

describe("PK preparation and match boundaries", () => {
  it("releases both sockets at GAME_END and never accepts a late frame or a second result", async () => {
    const { socket } = await joinRoom()
    room(socket)
    warm()
    start(socket)
    begin(socket)
    frame({ rep_count: 1 })
    const late = tick()
    const analysis = analyze()
    act(() =>
      socket.receive({
        type: "GAME_END",
        score: 0,
        opponent_score: 0,
        result: "draw",
      })
    )
    expect(socket.closes).toHaveLength(1)
    expect(analysis.closes).toHaveLength(1)
    expect(device.track.stop).toHaveBeenCalledOnce()
    expect(state.close).toHaveBeenCalledOnce()
    act(() => {
      analysis.receive(serverFrame({ frame_id: late, rep_count: 2 }))
      socket.receive({
        type: "GAME_END",
        score: 1,
        opponent_score: 0,
        result: "win",
      })
    })
    expect(screen.getByText("平手")).toBeVisible()
    expect(screen.getByText("你的分數").parentElement).toHaveTextContent(
      "你的分數0"
    )
    expect(scores(socket)).toEqual([{ type: "SCORE_UPDATE", score: 1 }])
  })

  it("honors a shortened server deadline even if the start ACK is still pending", async () => {
    const { socket } = await joinRoom()
    room(socket)
    warm()
    start(socket)
    act(() => socket.receive({ ...beginEvent(), server_time_ms: 1_069_000 }))
    expect(resets()).toHaveLength(1)
    expect(screen.getByText("00:01")).toBeVisible()
    advance(1000)
    ack()
    expect(screen.getByText("00:00")).toBeVisible()
    expect(device.track.stop).toHaveBeenCalledOnce()
    expect(scores(socket)).toEqual([])
    expect(socket.closes).toHaveLength(0)
    act(() =>
      socket.receive({
        type: "GAME_END",
        score: 0,
        opponent_score: 1,
        result: "lose",
      })
    )
    expect(screen.getByText("對手獲勝")).toBeVisible()
  })

  it("waits for permission, model, inference and a usable server reply, never a human pose", async () => {
    const permission = deferred<typeof device.stream>()
    const model = deferred<unknown>()
    camera.getUserMedia.mockReturnValueOnce(permission.promise)
    state.create.mockReturnValueOnce(model.promise)
    const { socket } = await joinRoom()
    room(socket)
    advance(30000)
    expect(camera.getUserMedia).toHaveBeenCalledOnce()
    expect(camera.query).not.toHaveBeenCalled()
    expect(button()).toBeDisabled()
    expect(TestSocket.instances).toHaveLength(1)
    await act(async () => permission.resolve(device.stream))
    expect(video().srcObject).toBe(device.stream)
    act(() => analyze().open())
    advance(10000)
    expect(button()).toBeDisabled()
    await act(async () =>
      model.resolve({ detectForVideo: state.detect, close: state.close })
    )
    expect(button()).toBeDisabled()
    const id = tick()
    expect(state.detect).toHaveBeenCalledOnce()
    expect(messages(analyze())[0].kind).toBe("pose_missing")
    expect(button()).toBeDisabled()
    act(() => analyze().receive(serverFrame({ frame_id: id + 1 })))
    expect(button()).toBeDisabled()
    act(() =>
      analyze().receive(
        serverFrame({ frame_id: id, tracking_state: "LOST", is_visible: false })
      )
    )
    expect(button()).toBeEnabled()
    expect(socket.sent).toEqual([])
    device.track.enabled = false
    fireEvent.click(button())
    expect(socket.sent).toEqual([])
    expect(button()).toBeDisabled()
    expect(device.track.stop).toHaveBeenCalledOnce()
  })

  it.each(["permission", "model", "token", "socket"])(
    "can retry %s failure without a second room connection",
    async (kind) => {
      if (kind === "permission")
        camera.getUserMedia.mockRejectedValueOnce(
          new DOMException("Denied", "NotAllowedError")
        )
      if (kind === "model")
        state.create.mockRejectedValueOnce(new Error("model failed"))
      if (kind === "token")
        state.token
          .mockResolvedValueOnce("room")
          .mockRejectedValueOnce(new Error("token failed"))
      const { socket } = await joinRoom()
      room(socket)
      if (kind === "socket") act(() => analyze().close(4409))
      expect(button()).toBeDisabled()
      expect(screen.getByRole("alert")).toBeVisible()
      expect(socket.sent).toEqual([])
      if (kind !== "permission")
        expect(device.track.stop).toHaveBeenCalledOnce()
      if (kind === "model" || kind === "socket")
        expect(analyze().closes).toHaveLength(1)
      device = cameraStream()
      camera.getUserMedia.mockResolvedValue(device.stream)
      await act(async () => {
        fireEvent.click(button("重新啟用攝影機"))
      })
      warm()
      expect(button()).toBeEnabled()
      expect(socket.sent).toEqual([])
      expect(
        TestSocket.instances.filter((s) => s.readyState === TestSocket.OPEN)
      ).toEqual([socket, analyze()])
      expect(camera.getUserMedia).toHaveBeenCalledTimes(2)
    }
  )

  it.each(["camera", "connection", "inference"])(
    "withdraws Ready on %s loss, rejects a racing start",
    async (kind) => {
      const { socket } = await joinRoom()
      room(socket)
      warm()
      fireEvent.click(button())
      if (kind === "camera")
        act(() => {
          device.track.dispatchEvent(new Event("ended"))
        })
      if (kind === "connection") act(() => analyze().close(1006))
      if (kind === "inference") {
        state.detect.mockImplementationOnce(() => {
          throw new Error("lost inference")
        })
        tick()
      }
      expect(messages(socket)).toEqual([
        { type: "READY", ready: true },
        { type: "READY", ready: false },
      ])
      expect(button()).toBeDisabled()
      expect(socket.closes).toEqual([])
      expect(analyze().closes).toHaveLength(1)
      act(() => socket.receive(startEvent()))
      expect(socket.closes).toHaveLength(1)
      expect(button("加入")).toBeVisible()
      expect(state.close).toHaveBeenCalledOnce()
      expect(device.track.stop).toHaveBeenCalledOnce()
    }
  )

  it("keeps positioning hints, discards preparation stats and a squat crossing a delayed GAME_BEGIN", async () => {
    const { socket } = await joinRoom()
    room(socket)
    warm()
    const preview = video()
    start(socket)
    frame({
      tracking_hints: ["MOVE_LEFT"],
      tracking_state: "PAUSED",
      rep_count: 8,
      calories: 5.2,
    })
    expect(screen.getByText("請稍微向左移動")).toBeVisible()
    expect(screen.queryByText("5.2 kcal")).toBeNull()
    expect(screen.getByText("Reps").parentElement).toHaveTextContent("Reps0")
    advance(12000)
    expect(screen.getByRole("timer")).toHaveTextContent(/^0$/)
    frame({ state: "DESCENDING", rep_count: 8 })
    const old = tick()
    expect(video()).toBe(preview)
    expect(resets()).toHaveLength(0)
    expect(scores(socket)).toEqual([])
    act(() => socket.receive({ ...beginEvent(), server_time_ms: 1_009_999 }))
    expect(resets()).toHaveLength(0)
    act(() => socket.receive(beginEvent()))
    expect(screen.getByText("00:58")).toBeVisible()
    expect(resets()).toHaveLength(1)
    const sent = analyze().sent.length
    tick()
    expect(analyze().sent).toHaveLength(sent)
    const late = serverFrame({
      frame_id: old,
      state: "IDLE",
      rep_count: 9,
      calories: 7,
    })
    act(() => analyze().receive(late))
    ack()
    act(() => analyze().receive(late))
    expect(screen.queryByText("7.0 kcal")).toBeNull()
    // A reset squat FSM stays IDLE until it confirms standing again.
    expect(frame({ state: "IDLE" })).toBe(old + 1)
    frame({ state: "IDLE" })
    frame({ state: "DESCENDING" })
    frame({ state: "BOTTOM" })
    frame({ state: "ASCENDING" })
    expect(scores(socket)).toEqual([])
    frame({ state: "IDLE", rep_count: 1 })
    expect(scores(socket)).toEqual([{ type: "SCORE_UPDATE", score: 1 }])
    expect(screen.getByText("Reps").parentElement).toHaveTextContent("Reps1")
    expect(screen.getAllByText("未估算").length).toBeGreaterThan(0)
  })

  it("excludes a partial push-up and its calories, only resets once more and counts the first full movement", async () => {
    const { socket } = await joinRoom("pushup")
    room(socket)
    warm()
    start(socket)
    frame({ state: "BOTTOM", rep_count: 4 })
    begin(socket)
    const angles = { left_elbow: 170, right_elbow: 170 }
    frame({ state: "UP", tracking_state: "ACQUIRING", angles })
    frame({ state: "UP", angles: { left_elbow: 170 } })
    for (const state of ["DESCENDING", "BOTTOM", "ASCENDING"]) frame({ state })
    const first = frame({ state: "UP", angles, rep_count: 1, calories: 0.57 })
    expect(scores(socket)).toEqual([])
    expect(screen.queryByText("0.6 kcal")).toBeNull()
    expect(resets()).toHaveLength(2)
    ack()
    act(() =>
      analyze().receive(serverFrame({ frame_id: first, rep_count: 1, angles }))
    )
    expect(frame({ state: "UP", angles })).toBe(first + 1)
    for (const state of ["DESCENDING", "BOTTOM", "ASCENDING"]) frame({ state })
    expect(scores(socket)).toEqual([])
    frame({ state: "UP", angles, rep_count: 1, calories: 0.57 })
    expect(scores(socket)).toEqual([{ type: "SCORE_UPDATE", score: 1 }])
    expect(resets()).toHaveLength(2)
    expect(screen.getAllByText("0.6 kcal").length).toBeGreaterThan(0)
  })

  it("arms from a measured push-up top without an extra reset", async () => {
    const { socket } = await joinRoom("pushup")
    room(socket)
    warm()
    start(socket)
    begin(socket)
    const angles = { left_elbow: 170, right_elbow: 170 }
    frame({ state: "UP", angles })
    frame({ state: "DESCENDING" })
    frame({ state: "BOTTOM" })
    frame({ state: "ASCENDING" })
    frame({ state: "UP", angles, rep_count: 1 })
    expect(resets()).toHaveLength(1)
    expect(scores(socket)).toEqual([{ type: "SCORE_UPDATE", score: 1 }])
  })

  it.each(["reset", "unresponsive"])(
    "cancels on %s timeout without scoring",
    async (kind) => {
      const { socket } = await joinRoom()
      room(socket)
      vi.useFakeTimers()
      warm()
      start(socket)
      if (kind === "reset") {
        act(() => socket.receive(beginEvent()))
        act(() => analyze().receive({ action: "reset", status: "failed" }))
      } else {
        expect(tick()).toBe(2)
      }
      advance(4999)
      expect(socket.closes).toHaveLength(0)
      advance(1)
      expect(socket.closes).toHaveLength(1)
      expect(analyze().closes).toHaveLength(1)
      expect(device.track.stop).toHaveBeenCalledOnce()
      expect(button("加入")).toBeVisible()
      ack()
      expect(scores(socket)).toEqual([])
      expect(vi.getTimerCount()).toBe(0)
    }
  )

  it.each(["countdown", "playing"])(
    "leaves on analysis loss during %s",
    async (phase) => {
      const { socket } = await joinRoom()
      room(socket)
      warm()
      start(socket)
      if (phase === "playing") begin(socket)
      act(() => analyze().close(1006))
      expect(socket.closes).toHaveLength(1)
      expect(scores(socket)).toEqual([])
      expect(device.track.stop).toHaveBeenCalledOnce()
      expect(screen.queryByText("對戰結束")).toBeNull()
      expect(button("加入")).toBeVisible()
    }
  )

  it.each(["before ACK", "while scoring"])(
    "requires manual Ready on interruption %s and isolates same-room rematches",
    async (phase) => {
      const { socket } = await joinRoom()
      room(socket)
      warm()
      const preview = video()
      start(socket)
      act(() => socket.receive(beginEvent()))
      let old = 1
      if (phase === "while scoring") {
        ack()
        frame({ rep_count: 1 })
        old = tick()
        act(() => socket.receive({ type: "OPPONENT_SCORE", score: 1 }))
        expect(scores(socket)).toHaveLength(1)
      }
      room(socket, 1, false)
      room(socket, 2, true)
      if (phase === "before ACK") {
        expect(button()).toBeDisabled()
        ack()
      }
      expect(button()).toBeEnabled()
      expect(messages(socket).filter((m) => m.ready)).toHaveLength(1)
      expect(screen.getByText("Reps").parentElement).toHaveTextContent("Reps0")
      act(() => {
        socket.receive(beginEvent())
        socket.receive({
          type: "GAME_END",
          result: "win",
          score: 5,
          opponent_score: 1,
        })
      })
      fireEvent.click(button())
      act(() => socket.receive(startEvent()))
      expect(button("取消準備")).toBeVisible()
      const timing = { starts_at_ms: 1_045_000, ends_at_ms: 1_105_000 }
      act(() =>
        socket.receive({
          ...startEvent(),
          ...timing,
          server_time_ms: 1_035_000,
        })
      )
      act(() => socket.receive(beginEvent()))
      expect(screen.getByRole("timer")).toBeVisible()
      expect(resets()).toHaveLength(1)
      act(() =>
        socket.receive({
          ...beginEvent(),
          ...timing,
          server_time_ms: 1_045_000,
        })
      )
      expect(resets()).toHaveLength(2)
      ack()
      act(() => {
        socket.receive({ type: "OPPONENT_SCORE", score: 9 })
        analyze().receive(serverFrame({ frame_id: old, rep_count: 99 }))
      })
      expect(screen.getByText("對手分數").parentElement).toHaveTextContent(
        "對手分數0"
      )
      expect(screen.getByText("你的分數").parentElement).toHaveTextContent(
        "你的分數0"
      )
      expect(frame({ rep_count: 1 })).toBeGreaterThan(old)
      expect(scores(socket).map((m) => m.score)).toEqual(
        phase === "while scoring" ? [1, 1] : [1]
      )
      expect(video()).toBe(preview)
      expect(camera.getUserMedia).toHaveBeenCalledOnce()
      expect(TestSocket.instances).toHaveLength(2)
    }
  )

  it("drops old room callbacks and disposes a model resolving after a new join", async () => {
    const pending = deferred<unknown>()
    const close = vi.fn()
    state.create.mockReturnValueOnce(pending.promise)
    const { socket } = await joinRoom()
    room(socket)
    const old = analyze()
    const track = device.track
    fireEvent.click(button("離開房間"))
    expect(track.stop).toHaveBeenCalledOnce()
    expect(old.closes).toHaveLength(1)
    device = cameraStream()
    camera.getUserMedia.mockResolvedValue(device.stream)
    await act(async () => {
      fireEvent.click(button("加入"))
    })
    const next = analyze()
    await act(async () => next.open())
    room(next)
    warm()
    const scheduled = nextFrame
    await act(async () =>
      pending.resolve({ detectForVideo: state.detect, close })
    )
    act(() => {
      old.open()
      old.receive(serverFrame({ rep_count: 99 }))
      socket.receive(startEvent())
      socket.close(1006)
    })
    expect(close).toHaveBeenCalledOnce()
    expect(state.close).not.toHaveBeenCalled()
    expect(nextFrame).toBe(scheduled)
    expect(video().srcObject).toBe(device.stream)
    expect(button()).toBeEnabled()
    expect(next.sent).toEqual([])
  })

  it("guards a double join and releases delayed permission on rapid navigation", async () => {
    const permission = deferred<typeof device.stream>()
    camera.getUserMedia.mockReturnValueOnce(permission.promise)
    const { unmount } = render(
      <StrictMode>
        <PKPage />
      </StrictMode>
    )
    const create = button("建立對戰房間")
    await act(async () => {
      create.click()
      create.click()
    })
    expect(TestSocket.instances).toHaveLength(1)
    const socket = analyze()
    await act(async () => socket.open())
    expect(camera.getUserMedia).toHaveBeenCalledOnce()
    unmount()
    await act(async () => permission.resolve(device.stream))
    expect(socket.closes).toHaveLength(1)
    expect(device.track.stop).toHaveBeenCalledOnce()
    expect(TestSocket.instances).toHaveLength(1)
  })

  it("ignores an analysis JWT resolved after sign-out", async () => {
    const pending = deferred<string>()
    state.token
      .mockResolvedValueOnce("room-token")
      .mockReturnValueOnce(pending.promise)
    const { socket, rerender } = await joinRoom()
    expect(state.token).toHaveBeenCalledTimes(2)
    state.user = ""
    rerender(<PKPage />)
    await act(async () => pending.resolve("late-token"))
    expect(TestSocket.instances).toHaveLength(1)
    expect(socket.closes).toHaveLength(1)
    expect(device.track.stop).toHaveBeenCalledOnce()
    expect(state.close).toHaveBeenCalledOnce()
    expect(screen.getByText("登入後加入動作對戰")).toBeVisible()
  })

  it("stops the stream, connections, detector, timer and stale callbacks on user change", async () => {
    const { socket, rerender } = await joinRoom()
    room(socket)
    warm()
    start(socket)
    begin(socket)
    const old = tick()
    const stale = nextFrame!
    const previous = video()
    state.user = "next-user"
    rerender(<PKPage />)
    expect(vi.getTimerCount()).toBe(0)
    expect(cancelAnimationFrame).toHaveBeenCalledWith(42)
    expect(state.close).toHaveBeenCalledOnce()
    expect(device.track.stop).toHaveBeenCalledOnce()
    expect(previous.srcObject).toBeNull()
    expect(socket.closes).toHaveLength(1)
    expect(analyze().closes).toHaveLength(1)
    const calls = state.detect.mock.calls.length
    act(() => {
      stale(performance.now())
      analyze().receive(serverFrame({ frame_id: old, rep_count: 1 }))
    })
    expect(state.detect).toHaveBeenCalledTimes(calls)
    expect(scores(socket)).toEqual([])
    expect(button("建立對戰房間")).toBeVisible()
  })
})
