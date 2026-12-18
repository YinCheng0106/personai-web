"use client"

import { useEffect, useLayoutEffect, useRef, useState } from "react"
import { Maximize2, Minimize2, Play, RotateCcw, Square } from "lucide-react"

import { RequireAuth } from "@/components/auth/require-auth"
import { AngleDisplay } from "@/components/fitness/angle-display"
import { CalorieDisplay } from "@/components/fitness/calorie-display"
import { CameraFrame } from "@/components/fitness/camera-frame"
import { ErrorList } from "@/components/fitness/error-list"
import { ExerciseSelector } from "@/components/fitness/exercise-selector"
import styles from "@/components/fitness/training.module.css"
import { HUDOverlay } from "@/components/fitness/hud-overlay"
import { PageContainer } from "@/components/layout/page-container"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card"
import { useCameraFocus } from "@/hooks/use-camera-focus"
import { EMPTY_POSE, usePoseAnalysis } from "@/hooks/use-pose-analysis"
import { api } from "@/lib/api"
import { useSession } from "@/lib/auth-client"
import { formatDuration } from "@/lib/format"
import { cn } from "@/lib/utils"
import { EXERCISE_LABEL, type ExerciseType } from "@/types/pose"

const HIGHLIGHTS: Record<
  ExerciseType,
  Array<
    | "leftKnee"
    | "rightKnee"
    | "leftHip"
    | "rightHip"
    | "leftElbow"
    | "rightElbow"
  >
> = {
  squat: ["leftKnee", "rightKnee", "leftHip", "rightHip"],
  pushup: ["leftElbow", "rightElbow", "leftHip", "rightHip"],
}

type Phase =
  | "idle"
  | "preparing"
  | "countdown"
  | "starting"
  | "training"
  | "saving"
  | "completed"
  | "error"

export default function AnalyzePage() {
  const session = useSession()
  return (
    <RequireAuth
      title="登入後開始訓練"
      description="登入後才能儲存分析結果與訓練紀錄。"
    >
      {session.data && !session.isPending && (
        <Training key={session.data.session?.id ?? session.data.user.id} />
      )}
    </RequireAuth>
  )
}

function Training() {
  const [exercise, setExercise] = useState<ExerciseType>("squat")
  const [phase, setPhase] = useState<Phase>("idle")
  const [video, setVideo] = useState<HTMLVideoElement | null>(null)
  const [seconds, setSeconds] = useState(3)
  const [duration, setDuration] = useState(0)
  const [summary, setSummary] = useState(EMPTY_POSE)
  const [message, setMessage] = useState("")
  const deadline = useRef(0)
  const startedAt = useRef<number | null>(null)
  const savingRequest = useRef<AbortController | null>(null)
  const running = phase === "training"
  const saving = phase === "saving"
  const active =
    phase === "preparing" ||
    phase === "countdown" ||
    phase === "starting" ||
    running

  const focus = useCameraFocus(active)

  function fail(reason: string, lastPose = analysis.pose) {
    if (startedAt.current !== null) {
      setDuration(Math.floor((performance.now() - startedAt.current) / 1000))
      setSummary(lastPose)
    }
    startedAt.current = null
    setMessage(reason)
    setVideo(null)
    setPhase("error")
  }

  const analysis = usePoseAnalysis({
    active,
    exercise,
    video,
    individual: true,
    onStarted(time) {
      startedAt.current = time
      setPhase("training")
    },
    onFailure: fail,
  })
  const { status, reset } = analysis
  const ready = phase === "preparing" && status === "live"
  const pose = running ? analysis.pose : summary

  useLayoutEffect(() => () => savingRequest.current?.abort(), [])

  useEffect(() => {
    if (phase !== "countdown") return
    const timer = setInterval(() => {
      const remaining = deadline.current - performance.now()
      if (remaining > 0) {
        setSeconds(Math.ceil(remaining / 1000))
        return
      }
      clearInterval(timer)
      setPhase("starting")
      reset()
    }, 100)
    return () => clearInterval(timer)
  }, [phase, reset])

  useEffect(() => {
    if (!running) return
    const timer = setInterval(() => {
      if (startedAt.current !== null)
        setDuration(Math.floor((performance.now() - startedAt.current) / 1000))
    }, 250)
    return () => clearInterval(timer)
  }, [running])

  function clearSummary() {
    setSummary(EMPTY_POSE)
    setMessage("")
    setDuration(0)
    startedAt.current = null
  }

  function handleReset() {
    clearSummary()
    if (running) {
      setPhase("starting")
      reset()
    } else {
      analysis.finish()
      setVideo(null)
      setPhase("idle")
    }
  }

  function startCountdown() {
    if (!ready) return
    if (!analysis.isReady()) {
      fail("攝影機或分析連線已中斷，請重新啟用攝影機。")
      return
    }
    deadline.current = performance.now() + 3000
    setSeconds(3)
    setPhase("countdown")
  }

  async function stopTraining() {
    const start = startedAt.current
    if (start === null || savingRequest.current) return
    startedAt.current = null
    const durationSec = Math.floor((performance.now() - start) / 1000)
    const final = analysis.finish()
    if (!final) return
    setSummary(final.pose)
    setDuration(durationSec)
    setVideo(null)
    if (durationSec <= 0) {
      setPhase("completed")
      setMessage("訓練未滿一秒，未儲存紀錄。")
      return
    }
    const controller = new AbortController()
    savingRequest.current = controller
    setPhase("saving")
    try {
      await api.postWorkoutRecord(
        {
          exercise,
          reps: final.pose.reps,
          durationSec,
          calories: final.pose.calories,
          errorsCount: final.errorsCount,
        },
        controller.signal
      )
      if (!controller.signal.aborted) setMessage("本次訓練已儲存。")
    } catch (cause) {
      if (!controller.signal.aborted)
        setMessage(
          cause instanceof Error ? cause.message : "訓練紀錄儲存失敗。"
        )
    } finally {
      if (!controller.signal.aborted) {
        savingRequest.current = null
        setPhase("completed")
      }
    }
  }

  const label = {
    idle: "尚未開始",
    preparing: ready
      ? "已就緒，請調整位置，讓全身入鏡。"
      : !video
        ? "正在啟用攝影機…"
        : status === "connecting"
          ? "連線分析伺服器中…"
          : "載入姿勢模型並測試辨識中…",
    countdown: "請就定位，倒數結束後開始訓練。",
    starting: "正在重設分析…",
    training: analysis.waitingForUp
      ? "請先撐起身體，雙手伸直後再開始計次。"
      : "即時分析中",
    saving: "正在儲存訓練紀錄…",
    completed: "訓練結束",
    error: "",
  }[phase]

  const controls = (
    <div className="flex flex-wrap items-center justify-center gap-2">
      {active && video && (
        <Button
          ref={focus.toggleRef}
          variant="outline"
          size="sm"
          aria-haspopup={focus.focused ? undefined : "dialog"}
          onClick={focus.focused ? focus.exit : focus.enter}
        >
          {focus.focused ? <Minimize2 /> : <Maximize2 />}
          {focus.focused ? "退出專注模式" : "專注模式"}
        </Button>
      )}
      {phase !== "countdown" && !(focus.focused && running) && (
        <Button
          variant="outline"
          size="sm"
          onClick={handleReset}
          disabled={saving}
        >
          <RotateCcw size={14} />
          {active && !running ? "取消準備" : "重置"}
        </Button>
      )}
      {!active && !saving && (
        <Button
          size="sm"
          onClick={() => {
            clearSummary()
            setPhase("preparing")
          }}
        >
          啟用攝影機
        </Button>
      )}
      {phase === "countdown" ? (
        <Button size="sm" onClick={() => setPhase("preparing")}>
          取消倒數
        </Button>
      ) : (
        <Button
          size="sm"
          onClick={running ? stopTraining : startCountdown}
          variant={running ? "destructive" : "default"}
          disabled={!ready && !running}
        >
          {running ? <Square size={14} /> : <Play size={14} />}
          {saving ? "儲存中…" : running ? "停止並儲存" : "開始訓練"}
        </Button>
      )}
    </div>
  )

  return (
    <PageContainer
      className={styles.training}
      title="即時分析"
      description="相機影像只在瀏覽器內處理，後端僅接收 33 個人體關鍵點。"
      action={focus.focused ? null : controls}
    >
      <div className="grid gap-6 lg:grid-cols-[minmax(0,1.6fr)_minmax(0,1fr)]">
        <div className="space-y-4">
          {/* Detach the fullscreen target on session end even if exitFullscreen fails. */}
          <section
            key={active ? "live" : "inactive"}
            ref={focus.stageRef}
            tabIndex={-1}
            role={focus.focused ? "dialog" : undefined}
            aria-modal={focus.focused || undefined}
            aria-label="訓練相機"
            className={cn(
              focus.focused &&
                "fixed inset-0 z-50 flex h-screen flex-col bg-black pt-[env(safe-area-inset-top)] pr-[env(safe-area-inset-right)] pb-[env(safe-area-inset-bottom)] pl-[env(safe-area-inset-left)] supports-[height:100dvh]:h-dvh"
            )}
          >
            <CameraFrame
              className={
                focus.focused
                  ? "aspect-auto min-h-0 flex-1 rounded-none md:aspect-auto [&>video]:object-contain"
                  : undefined
              }
              active={active}
              autoRequest
              onVideoReady={setVideo}
              onFailure={fail}
            >
              {focus.focused && !running && (
                <div className="absolute inset-x-3 top-3 flex items-start justify-between gap-3 text-sm font-semibold text-white md:text-lg">
                  <span className="shrink-0 rounded-full bg-black/70 px-3 py-1">
                    {EXERCISE_LABEL[exercise]}
                  </span>
                  <span className="rounded-xl bg-black/70 px-3 py-1">
                    {label}
                  </span>
                </div>
              )}
              {phase === "countdown" && (
                <div
                  role="status"
                  className="pointer-events-none absolute inset-0 grid place-items-center text-6xl font-bold text-white drop-shadow-lg"
                >
                  <span className="grid size-24 place-items-center rounded-full bg-black/70">
                    {seconds}
                  </span>
                </div>
              )}
              {running ? (
                <HUDOverlay pose={pose} exerciseLabel={exercise} />
              ) : null}
            </CameraFrame>
            {focus.focused && (
              <div className="flex flex-wrap items-center justify-evenly gap-2 bg-background px-2 py-2 text-foreground [&_button]:h-11">
                {running && (
                  <div className="flex items-center gap-2 font-semibold tabular-nums">
                    <span className="sr-only">計時</span>
                    {formatDuration(duration)}
                  </div>
                )}
                {running && analysis.waitingForUp && (
                  <span className="text-sm">{label}</span>
                )}
                {controls}
              </div>
            )}
          </section>
          <Card>
            <CardHeader>
              <CardTitle>訓練設定</CardTitle>
            </CardHeader>
            <CardContent className="space-y-4">
              <ExerciseSelector
                value={exercise}
                onChange={setExercise}
                disabled={active || saving}
              />
              <p className="text-xs text-muted-foreground">
                熱量會依已儲存的基本資料估算；未提供體重仍可照常進行分析與儲存訓練。
              </p>
              <div className="text-xs text-muted-foreground">
                {label}
                {phase === "error" ? (
                  <span className="ml-2 text-destructive" role="alert">
                    {message}
                  </span>
                ) : null}
                {phase === "completed" && message ? (
                  <span className="ml-2 text-primary" role="status">
                    {message}
                  </span>
                ) : null}
              </div>
            </CardContent>
          </Card>
        </div>
        <div className="space-y-4">
          <CalorieDisplay
            reps={pose.reps}
            calories={pose.calories}
            durationSec={duration}
            confidence={pose.confidence}
          />
          <AngleDisplay angles={pose.angles} highlight={HIGHLIGHTS[exercise]} />
          <ErrorList
            errors={pose.formErrors}
            isAnalyzing={pose.trackingState === "ACTIVE"}
          />
        </div>
      </div>
    </PageContainer>
  )
}
