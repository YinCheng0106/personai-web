"use client"

import {
  useCallback,
  useEffectEvent,
  useLayoutEffect,
  useRef,
  useState,
} from "react"
import { FilesetResolver, PoseLandmarker } from "@mediapipe/tasks-vision"

import { connectAnalyzeSocket } from "@/lib/socket"
import { getAccessToken } from "@/lib/auth-client"
import { createPoseObservation } from "@/lib/pose-messages"
import type { ExerciseType, PoseData } from "@/types/pose"

const WASM_BASE =
  process.env.NEXT_PUBLIC_MEDIAPIPE_WASM_BASE ??
  "https://cdn.jsdelivr.net/npm/@mediapipe/tasks-vision@0.10.35/wasm"
const MODEL_PATH =
  process.env.NEXT_PUBLIC_POSE_MODEL_PATH ??
  "https://storage.googleapis.com/mediapipe-models/pose_landmarker/pose_landmarker_lite/float16/1/pose_landmarker_lite.task"
const FRAME_INTERVAL_MS = 1000 / 12

export const EMPTY_POSE: PoseData = {
  frameId: 0,
  processingMs: 0,
  reps: 0,
  state: "idle",
  angles: {
    leftKnee: null,
    rightKnee: null,
    leftHip: null,
    rightHip: null,
    leftElbow: null,
    rightElbow: null,
  },
  formErrors: [],
  trackingHints: [],
  trackingState: "ACQUIRING",
  confidence: 0,
  isVisible: false,
  calories: null,
}

export type PoseAnalysisStatus =
  | "idle"
  | "loading-model"
  | "connecting"
  | "live"
  | "error"

type Options = {
  active: boolean
  exercise: ExerciseType
  video: HTMLVideoElement | null
  individual?: boolean
  pk?: boolean
  onStarted?: (time: number) => void
  onFailure?: (message: string, lastPose: PoseData) => void
}

type MatchReporter = (reps: number) => void

type AnalysisSession = {
  ready: () => boolean
  reset: () => void
  setMatch: (report: MatchReporter | null) => void
  finish: () => { pose: PoseData; errorsCount: number }
}

function playing(video: HTMLVideoElement) {
  const track = (video.srcObject as MediaStream | null)?.getVideoTracks()[0]
  return (
    track?.readyState === "live" &&
    track.enabled &&
    !track.muted &&
    !video.paused &&
    !video.ended &&
    video.readyState >= HTMLMediaElement.HAVE_CURRENT_DATA
  )
}

export function usePoseAnalysis({
  active,
  exercise,
  video,
  individual = false,
  pk = false,
  onStarted,
  onFailure,
}: Options) {
  const [pose, setPose] = useState<PoseData>(EMPTY_POSE)
  const [status, setStatus] = useState<PoseAnalysisStatus>("idle")
  const [error, setError] = useState<string | null>(null)
  const [waitingForUp, setWaitingForUp] = useState(false)
  const session = useRef<AnalysisSession | null>(null)
  const started = useEffectEvent((time: number) => onStarted?.(time))
  const failed = useEffectEvent((message: string, lastPose: PoseData) =>
    onFailure?.(message, lastPose)
  )

  const reset = useCallback(() => {
    setPose(EMPTY_POSE)
    session.current?.reset()
  }, [])
  const isReady = useCallback(() => session.current?.ready() ?? false, [])
  const setMatch = useCallback(
    (report: MatchReporter | null) => session.current?.setMatch(report),
    []
  )
  const finish = useCallback(() => session.current?.finish(), [])

  useLayoutEffect(() => {
    if (!active || !video) return
    const source = video
    let disposed = false
    let socket: WebSocket | undefined
    let model: PoseLandmarker | undefined
    let animation: number | undefined
    let warmed = false
    let connected = false
    let responsive = !pk
    let reportReps: MatchReporter | null = null
    let responseTimeout: ReturnType<typeof setTimeout> | undefined
    let lastVideoTime = -1
    let lastSentAt = -Infinity
    let sentId = 0
    let receivedId = 0
    let streaming = !individual
    let pending: "start" | "baseline" | "reset" | null = null
    let timeout: ReturnType<typeof setTimeout> | undefined
    let needsUp = false
    let latest = EMPTY_POSE
    let errorsCount = 0
    let hadErrors = false

    function dispose() {
      if (disposed) return
      disposed = true
      session.current = null
      clearTimeout(timeout)
      clearTimeout(responseTimeout)
      if (animation !== undefined) cancelAnimationFrame(animation)
      if (
        socket?.readyState === WebSocket.OPEN ||
        socket?.readyState === WebSocket.CONNECTING
      )
        socket.close()
      model?.close()
    }

    function fail(message: string) {
      if (disposed) return
      dispose()
      setError(message)
      setStatus("error")
      failed(message, latest)
    }

    function ready() {
      return (
        !disposed &&
        connected &&
        socket?.readyState === WebSocket.OPEN &&
        responsive &&
        warmed &&
        playing(source)
      )
    }

    function requestReset(
      reason: NonNullable<typeof pending>,
      calories = latest.calories
    ) {
      if (disposed) return
      // The protocol has no request ID. Keep at most one outstanding reset.
      if (pending) {
        if (reason === "start") pending = "start"
        return
      }
      if (!socket || !ready()) {
        if (individual || pk) fail("攝影機或分析連線已中斷，請重新啟用攝影機。")
        return
      }
      pending = reason
      clearTimeout(responseTimeout)
      responseTimeout = undefined
      if (pk) setStatus("connecting")
      // The backend resets its FSM, but keeps the connection's last frame ID.
      receivedId = Math.max(receivedId, sentId)
      // Weight is fixed for this connection. Keep a known zero while awaiting ACK.
      latest =
        (individual || pk) && calories !== null
          ? { ...EMPTY_POSE, calories: 0 }
          : EMPTY_POSE
      errorsCount = 0
      hadErrors = false
      setPose(latest)
      timeout = setTimeout(
        () => fail("等待分析重設逾時，請重新啟用攝影機。"),
        5000
      )
      try {
        socket.send(JSON.stringify({ action: "reset" }))
      } catch {
        fail("分析重設失敗，請重新啟用攝影機。")
      }
    }

    function acknowledge() {
      if (disposed || !pending) return
      if (!ready()) return fail("攝影機或分析連線已中斷，請重新啟用攝影機。")
      clearTimeout(timeout)
      const reason = pending
      pending = null
      streaming = true
      // A PK baseline reset is sent only after a measured UP. That position
      // already arms the first complete cycle, so never reset it a second time.
      needsUp =
        exercise === "pushup" &&
        (individual || (reportReps !== null && reason === "start"))
      if (pk) setStatus("live")
      setWaitingForUp(needsUp)
      // Never submit a buffered preview frame as the first training observation.
      lastVideoTime = source.currentTime
      if (individual && reason === "start") started(performance.now())
    }

    function watchResponse() {
      if (!pk || responseTimeout !== undefined) return
      responseTimeout = setTimeout(
        () => fail("姿勢分析未回應，請重新啟用攝影機。"),
        5000
      )
    }

    function receive(frame: PoseData) {
      if (
        disposed ||
        pending ||
        !streaming ||
        !Number.isSafeInteger(frame.frameId) ||
        frame.frameId <= receivedId ||
        frame.frameId > sentId ||
        !Number.isSafeInteger(frame.reps) ||
        frame.reps < 0
      )
        return
      receivedId = frame.frameId
      if (pk) {
        clearTimeout(responseTimeout)
        responseTimeout = undefined
        if (receivedId < sentId) watchResponse()
        if (!responsive) {
          responsive = true
          if (ready()) setStatus("live")
        }
        if (!reportReps) {
          // Preparation supplies tracking and positioning only.
          latest = {
            ...frame,
            reps: 0,
            calories: frame.calories === null ? null : 0,
            formErrors: [],
          }
          setPose(latest)
          return
        }
      } else if (!individual) {
        setPose(frame)
        return
      }

      if (needsUp) {
        // The push-up FSM defaults to UP even when no valid angle was measured.
        // Discard any partial first cycle including the server's rounded calories.
        const atTop =
          frame.trackingState === "ACTIVE" &&
          frame.state === "up" &&
          Number.isFinite(frame.angles.leftElbow) &&
          Number.isFinite(frame.angles.rightElbow)
        if (atTop && frame.reps > 0) {
          requestReset("baseline", frame.calories)
          return
        }
        if (atTop) {
          needsUp = false
          setWaitingForUp(false)
        }
        latest = {
          ...frame,
          reps: 0,
          calories: frame.calories === null ? null : 0,
          formErrors: [],
        }
      } else if (frame.trackingState !== "ACTIVE") {
        latest = {
          ...frame,
          reps: latest.reps,
          calories: latest.calories ?? (frame.calories === null ? null : 0),
          formErrors: [],
        }
      } else {
        const hasErrors = frame.formErrors.length > 0
        if (hasErrors && !hadErrors) errorsCount++
        hadErrors = hasErrors
        latest = frame
        if (frame.reps > 0 && ready()) reportReps?.(frame.reps)
      }
      setPose(latest)
    }

    session.current = {
      ready: () => ready() && !pending,
      reset: () => requestReset(individual ? "start" : "reset"),
      setMatch: (report) => {
        if (!pk || disposed) return
        reportReps = report
        if (report) {
          requestReset("start")
          return
        }
        // Drain an outstanding ACK before allowing another Ready. The wire
        // protocol has no reset identifier, so it must never arm a rematch.
        if (pending) pending = "reset"
        receivedId = sentId
        clearTimeout(responseTimeout)
        responseTimeout = undefined
        needsUp = false
        setWaitingForUp(false)
        latest = EMPTY_POSE
        setPose(latest)
      },
      finish: () => {
        dispose()
        return { pose: latest, errorsCount }
      },
    }

    function analyze() {
      if (disposed || !model) return
      const now = performance.now()
      if (!playing(source)) {
        if (warmed) return fail("攝影機已中斷，請重新啟用攝影機。")
      } else if (
        source.currentTime !== lastVideoTime &&
        now - lastSentAt >= FRAME_INTERVAL_MS
      ) {
        try {
          const result = model.detectForVideo(source, now)
          lastVideoTime = source.currentTime
          lastSentAt = now
          if (!warmed) {
            warmed = true
            setStatus(connected && responsive ? "live" : "connecting")
          }
          if (streaming && !pending && socket?.readyState === WebSocket.OPEN) {
            socket.send(
              JSON.stringify(
                createPoseObservation(++sentId, now / 1000, result.landmarks[0])
              )
            )
            watchResponse()
          }
        } catch (cause) {
          return fail(
            cause instanceof Error ? cause.message : "姿勢模型執行失敗。"
          )
        }
      }
      animation = requestAnimationFrame(analyze)
    }

    async function loadModel() {
      try {
        const vision = await FilesetResolver.forVisionTasks(WASM_BASE)
        if (disposed) return
        // One VIDEO detector per consumer: tracking history and close() never cross sessions.
        const detector = await PoseLandmarker.createFromOptions(vision, {
          baseOptions: { modelAssetPath: MODEL_PATH },
          runningMode: "VIDEO",
          numPoses: 1,
          minPoseDetectionConfidence: 0.5,
          minPosePresenceConfidence: 0.5,
          minTrackingConfidence: 0.5,
          outputSegmentationMasks: false,
        })
        if (disposed) {
          detector.close()
          return
        }
        model = detector
        animation = requestAnimationFrame(analyze)
      } catch (cause) {
        fail(cause instanceof Error ? cause.message : "無法載入姿勢模型。")
      }
    }

    async function connect() {
      try {
        const token = await getAccessToken()
        if (disposed) return
        socket = connectAnalyzeSocket(exercise, token, {
          onOpen() {
            if (disposed) return
            connected = true
            if (warmed && responsive && playing(source)) setStatus("live")
          },
          onClose: () => fail("姿勢分析連線已中斷。"),
          onError: () => fail("無法連線至姿勢分析伺服器。"),
          onServerError: fail,
          onReset: acknowledge,
          onFrame: receive,
        })
      } catch (cause) {
        fail(cause instanceof Error ? cause.message : "無法取得登入憑證。")
      }
    }

    queueMicrotask(() => {
      if (disposed) return
      setError(null)
      setStatus("loading-model")
      setPose(EMPTY_POSE)
      setWaitingForUp(false)
      void connect()
      void loadModel()
    })
    return () => {
      dispose()
      setStatus("idle")
    }
  }, [active, exercise, video, individual, pk])

  return {
    pose,
    status: active && video ? status : "idle",
    error,
    isReady,
    setMatch,
    reset,
    finish,
    waitingForUp,
  }
}
