"use client"

import { useEffect, useLayoutEffect, useRef, useState } from "react"
import { DoorOpen, Loader, Swords, Timer, Trophy } from "lucide-react"

import { RequireAuth } from "@/components/auth/require-auth"
import { CalorieDisplay } from "@/components/fitness/calorie-display"
import { CameraFrame } from "@/components/fitness/camera-frame"
import { ErrorList } from "@/components/fitness/error-list"
import styles from "@/components/fitness/training.module.css"
import { HUDOverlay } from "@/components/fitness/hud-overlay"
import { PageContainer } from "@/components/layout/page-container"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card"
import { usePoseAnalysis } from "@/hooks/use-pose-analysis"
import { getAccessToken, useSession } from "@/lib/auth-client"
import { connectPKSocket, type PKGameResult } from "@/lib/socket"
import { cn } from "@/lib/utils"
import type { ExerciseType } from "@/types/pose"

type GameState = "lobby" | "room" | "countdown" | "playing" | "finished"

type ConnectionState = "offline" | "connecting" | "connected"

const PREPARE_SECONDS = 10
const MATCH_SECONDS = 60

const CLOSE_MESSAGE: Record<number, string> = {
  4400: "房間資訊或對戰訊息格式不正確。",
  4401: "登入已失效，請重新登入。",
  4403: "目前的網站來源不允許連線。",
  4409: "房間已滿，或你已在另一個視窗加入此房間。",
  4429: "訊息傳送過於頻繁，請稍後再試。",
}

function createRoomCode() {
  const value = new Uint32Array(1)
  crypto.getRandomValues(value)
  return String(1000 + (value[0] % 9000))
}

function formatTime(seconds: number) {
  const safeSeconds = Math.max(0, seconds)
  const minutes = Math.floor(safeSeconds / 60)
  const remainingSeconds = safeSeconds % 60

  return `${String(minutes).padStart(2, "0")}:${String(
    remainingSeconds
  ).padStart(2, "0")}`
}

type Match = {
  startsAtMs: number
  endsAtMs: number
  deadline: number
  playing: boolean
  score: number
  opponentScore: number
}

type Room = {
  socket: WebSocket | null
  playerCount: number
  ready: boolean
  lastStart: number
  match: Match | null
}

export default function GamePKPage() {
  const session = useSession()
  return (
    <RequireAuth
      title="登入後加入動作對戰"
      description="對戰使用與即時分析相同的安全登入憑證與姿勢辨識流程。"
    >
      {session.data && !session.isPending && (
        <PK key={session.data.session?.id ?? session.data.user.id} />
      )}
    </RequireAuth>
  )
}

function PK() {
  const [gameState, setGameState] = useState<GameState>("lobby")
  const [connection, setConnection] = useState<ConnectionState>("offline")
  const [roomId, setRoomId] = useState("")
  const [inputRoomId, setInputRoomId] = useState("")
  const [exercise, setExercise] = useState<ExerciseType>("squat")
  const [isReady, setIsReady] = useState(false)
  const [opponentReady, setOpponentReady] = useState(false)
  const [playerCount, setPlayerCount] = useState(0)
  const [score, setScore] = useState(0)
  const [opponentScore, setOpponentScore] = useState(0)
  const [countdown, setCountdown] = useState(PREPARE_SECONDS)
  const [deadline, setDeadline] = useState(0)
  const [remainingTime, setRemainingTime] = useState(MATCH_SECONDS)
  const [result, setResult] = useState<PKGameResult | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [cameraError, setCameraError] = useState<string | null>(null)
  const [video, setVideo] = useState<HTMLVideoElement | null>(null)
  const roomRef = useRef<Room | null>(null)
  const inRoom =
    gameState === "room" || gameState === "countdown" || gameState === "playing"
  const active = inRoom && !cameraError && remainingTime > 0

  const {
    pose,
    status,
    isReady: analysisReady,
    setMatch,
    finish,
    waitingForUp,
  } = usePoseAnalysis({
    active,
    exercise,
    video,
    pk: true,
    onFailure: failPreparation,
  })

  function leaveRoom(message: string | null = null) {
    const room = roomRef.current
    roomRef.current = null
    room?.socket?.close(1000, "User left room")
    finish()
    setVideo(null)
    setConnection("offline")
    setGameState("lobby")
    setRoomId("")
    setIsReady(false)
    setPlayerCount(0)
    setOpponentReady(false)
    setResult(null)
    setScore(0)
    setOpponentScore(0)
    setRemainingTime(MATCH_SECONDS)
    setCameraError(null)
    setError(message)
  }

  useLayoutEffect(() => {
    return () => {
      const room = roomRef.current
      roomRef.current = null
      room?.socket?.close(1000, "Page closed")
    }
  }, [])

  function sendReady(room: Room, ready: boolean) {
    if (room.socket?.readyState !== WebSocket.OPEN) return
    room.ready = ready
    setIsReady(ready)
    try {
      room.socket.send(JSON.stringify({ type: "READY", ready }))
    } catch {
      leaveRoom("對戰連線已中斷，請重新加入。")
    }
  }

  function failPreparation(message: string) {
    const room = roomRef.current
    if (!room) return
    const reason = message || "姿勢分析中斷，請重新啟用攝影機。"
    if (room.match) {
      // A failure after expiry must not discard a pending server result.
      if (performance.now() < room.match.deadline) leaveRoom(reason)
      return
    }
    finish()
    setCameraError(reason)
    setVideo(null)
    if (room.ready) sendReady(room, false)
  }

  const canReady =
    gameState === "room" &&
    playerCount === 2 &&
    connection === "connected" &&
    active &&
    !!video &&
    status === "live"

  function toggleReady() {
    const room = roomRef.current
    if (
      !room ||
      room.match ||
      room.playerCount !== 2 ||
      room.socket?.readyState !== WebSocket.OPEN
    )
      return
    if (!room.ready) {
      if (!canReady) return
      if (!analysisReady())
        return failPreparation("攝影機或分析連線已中斷，請重新啟用攝影機。")
    }
    sendReady(room, !room.ready)
  }

  async function connectToRoom(targetRoomId: string) {
    if (roomRef.current) return
    if (!/^[0-9]{4}$/.test(targetRoomId)) {
      setError("請輸入 4 位數房號。")
      return
    }
    // Reserve this attempt before fetching the JWT. A later join, even with
    // the same four-digit code, always has a different owner.
    const room: Room = {
      socket: null,
      playerCount: 0,
      ready: false,
      lastStart: 0,
      match: null,
    }
    roomRef.current = room
    setConnection("connecting")
    setError(null)
    const current = () => roomRef.current === room

    try {
      const token = await getAccessToken()
      if (!current()) return
      const socket = connectPKSocket(targetRoomId, exercise, token, {
        onOpen() {
          if (!current()) return
          setConnection("connected")
          setRoomId(targetRoomId)
          setGameState("room")
        },
        onRoomState(state) {
          if (!current() || state.exercise !== exercise) return
          if (room.match && state.phase !== "waiting") return
          room.playerCount = state.playerCount
          setPlayerCount(state.playerCount)
          setOpponentReady(state.opponentReady)
          if (room.match || state.playerCount < 2) {
            room.ready = false
            setIsReady(false)
          }
          if (room.match) {
            room.match = null
            setMatch(null)
            setScore(0)
            setOpponentScore(0)
            setRemainingTime(MATCH_SECONDS)
            setGameState("room")
            setError("對手已離開，比賽取消。重新加入後請再次準備。")
          }
        },
        onGameStart(countdownSeconds, durationSeconds, timing) {
          if (
            !current() ||
            room.match ||
            room.playerCount !== 2 ||
            timing.startsAtMs <= room.lastStart ||
            Math.round(timing.endsAtMs - timing.startsAtMs) !==
              durationSeconds * 1000
          )
            return
          // READY(false) can race the peer's READY(true). Once the server
          // locks the countdown, leaving is the only supported cancellation.
          if (!room.ready || !analysisReady()) {
            leaveRoom("尚未準備完成，對戰已取消，請重新加入。")
            return
          }
          const now = performance.now()
          const prepareLeft = Math.min(
            countdownSeconds * 1000,
            Math.max(0, timing.startsAtMs - timing.serverTimeMs)
          )
          room.lastStart = timing.startsAtMs
          room.match = {
            startsAtMs: timing.startsAtMs,
            endsAtMs: timing.endsAtMs,
            deadline: now + Math.max(0, timing.endsAtMs - timing.serverTimeMs),
            playing: false,
            score: 0,
            opponentScore: 0,
          }
          setDeadline(now + prepareLeft)
          setCountdown(Math.ceil(prepareLeft / 1000))
          setRemainingTime(durationSeconds)
          setError(null)
          setGameState("countdown")
        },
        onGameBegin(_, timing) {
          const match = room.match
          if (
            !current() ||
            !match ||
            match.playing ||
            match.startsAtMs !== timing.startsAtMs ||
            match.endsAtMs !== timing.endsAtMs ||
            timing.serverTimeMs < match.startsAtMs
          )
            return
          const now = performance.now()
          match.playing = true
          match.deadline = Math.min(
            match.deadline,
            now + Math.max(0, timing.endsAtMs - timing.serverTimeMs)
          )
          setDeadline(match.deadline)
          setRemainingTime(
            Math.max(0, Math.ceil((match.deadline - now) / 1000))
          )
          setGameState("playing")
          if (now >= match.deadline) return
          if (!analysisReady()) return leaveRoom("分析連線已中斷，對戰已取消。")
          // Only post-ACK, ACTIVE results reach this match's callback. Never
          // replay a rendered pose as a new score after a phase transition.
          setMatch((reps) => {
            if (!current() || room.match !== match || reps > 10_000) return
            try {
              while (match.score < reps) {
                if (
                  performance.now() >= match.deadline ||
                  socket.readyState !== WebSocket.OPEN
                )
                  return
                socket.send(
                  JSON.stringify({
                    type: "SCORE_UPDATE",
                    score: match.score + 1,
                  })
                )
                match.score++
                setScore(match.score)
              }
            } catch {
              leaveRoom("對戰連線已中斷，請重新加入。")
            }
          })
        },
        onOpponentScore(value) {
          const match = room.match
          if (
            !current() ||
            !match?.playing ||
            performance.now() >= match.deadline ||
            value !== match.opponentScore + 1
          )
            return
          match.opponentScore = value
          setOpponentScore(value)
        },
        onGameEnd(final) {
          if (!current() || !room.match) return
          roomRef.current = null
          finish()
          setVideo(null)
          setResult(final)
          setGameState("finished")
          setConnection("offline")
          socket.close(1000, "Match finished")
        },
        onError() {
          if (current()) leaveRoom("無法連線至對戰服務，請確認後端是否已啟動。")
        },
        onClose(event) {
          if (!current()) return
          room.socket = null
          leaveRoom(CLOSE_MESSAGE[event.code] ?? "對戰連線已中斷，請重新加入。")
        },
      })
      room.socket = socket
    } catch {
      if (current()) leaveRoom("無法取得登入憑證，請重新登入後再試。")
    }
  }

  useEffect(() => {
    if (gameState !== "countdown" && gameState !== "playing") return
    const match = roomRef.current?.match
    if (!match) return
    const timer = window.setInterval(() => {
      if (roomRef.current?.match !== match) return
      const now = performance.now()
      const left = Math.max(0, Math.ceil((deadline - now) / 1000))
      if (gameState === "countdown") setCountdown(left)
      else setRemainingTime(left)
      if (now >= match.deadline) {
        setRemainingTime(0)
        window.clearInterval(timer)
      }
    }, 100)
    return () => window.clearInterval(timer)
  }, [gameState, deadline])

  const connectionLabel =
    gameState === "finished"
      ? `房號 ${roomId} · 已結算`
      : connection === "connected"
        ? `已連線 · 房號 ${roomId}`
        : connection === "connecting"
          ? "連線中…"
          : "尚未加入房間"

  const resultLabel =
    result?.result === "win"
      ? "你贏了！"
      : result?.result === "lose"
        ? "對手獲勝"
        : "平手"

  return (
    <PageContainer
      className={inRoom ? styles.training : undefined}
      title="1v1 動作對戰"
      description="雙方各自在瀏覽器辨識姿勢，伺服器交換房間狀態與動作次數。"
      action={
        inRoom || connection === "connecting" ? (
          <Button variant="outline" size="sm" onClick={() => leaveRoom()}>
            <DoorOpen size={14} />
            離開房間
          </Button>
        ) : undefined
      }
    >
      <div className="mx-auto max-w-5xl space-y-4">
        <div
          className="flex items-center justify-between gap-3 text-sm"
          aria-live="polite"
        >
          <span
            className={cn(
              "rounded-full border px-3 py-1 font-medium",
              connection === "connected"
                ? ["border-success/30 bg-success/10", styles.success]
                : "border-border bg-muted text-muted-foreground"
            )}
          >
            {connectionLabel}
          </span>

          {error ? <span className="text-destructive">{error}</span> : null}
        </div>

        {gameState === "lobby" ? (
          <Card className="mx-auto max-w-lg">
            <CardHeader>
              <CardTitle className="flex items-center gap-2">
                <Swords size={18} />
                建立或加入房間
              </CardTitle>
            </CardHeader>

            <CardContent className="space-y-5">
              <label className="block space-y-1.5 text-sm">
                <span className="text-muted-foreground">對戰動作</span>
                <select
                  disabled={connection === "connecting"}
                  value={exercise}
                  onChange={(event) =>
                    setExercise(event.target.value as ExerciseType)
                  }
                  className="h-10 w-full rounded-xl border border-border bg-background px-3"
                >
                  <option value="squat">深蹲</option>
                  <option value="pushup">伏地挺身</option>
                </select>
              </label>

              <p className="text-xs text-muted-foreground">
                未提供體重仍可正常對戰；只有熱量估算會顯示為未估算。
              </p>

              <Button
                className="w-full"
                disabled={connection === "connecting"}
                onClick={() => void connectToRoom(createRoomCode())}
              >
                {connection === "connecting" ? (
                  <Loader className="animate-spin" size={16} />
                ) : (
                  <Swords size={16} />
                )}
                建立對戰房間
              </Button>

              <div className="flex gap-2 border-t border-border pt-5">
                <label className="sr-only" htmlFor="room-code">
                  4 位數房號
                </label>

                <input
                  id="room-code"
                  inputMode="numeric"
                  maxLength={4}
                  placeholder="輸入 4 位數房號"
                  value={inputRoomId}
                  onChange={(event) =>
                    setInputRoomId(
                      event.target.value.replace(/\D/g, "").slice(0, 4)
                    )
                  }
                  className="h-10 min-w-0 flex-1 rounded-xl border border-border bg-background px-3 text-center tabular-nums"
                />

                <Button
                  variant="outline"
                  disabled={
                    connection === "connecting" || inputRoomId.length !== 4
                  }
                  onClick={() => void connectToRoom(inputRoomId)}
                >
                  加入
                </Button>
              </div>
            </CardContent>
          </Card>
        ) : null}

        {gameState === "playing" ? (
          <Card>
            <CardContent className="py-5 text-center">
              <p className="text-sm text-muted-foreground">剩餘比賽時間</p>

              <p
                className={cn(
                  "mt-1 text-5xl font-bold tabular-nums",
                  remainingTime <= 10 ? "text-destructive" : "text-primary"
                )}
              >
                {formatTime(remainingTime)}
              </p>
            </CardContent>
          </Card>
        ) : null}
        {inRoom && (
          <div className="grid gap-4 lg:grid-cols-[minmax(0,1.6fr)_minmax(16rem,1fr)]">
            <div className="space-y-4">
              {gameState === "playing" && (
                <div className="grid grid-cols-3 items-center rounded-2xl border border-border bg-card p-4 text-center">
                  <div>
                    <p className="text-xs text-muted-foreground">你的分數</p>
                    <p className="text-3xl font-semibold text-primary tabular-nums">
                      {score}
                    </p>
                  </div>

                  <strong className="text-muted-foreground">VS</strong>

                  <div>
                    <p className="text-xs text-muted-foreground">對手分數</p>
                    <p className="text-3xl font-semibold tabular-nums">
                      {opponentScore}
                    </p>
                  </div>
                </div>
              )}
              <CameraFrame
                active={active}
                autoRequest
                onVideoReady={setVideo}
                onFailure={failPreparation}
                className="border border-border"
              >
                {active && video && status === "live" && (
                  <HUDOverlay
                    pose={{ ...pose, reps: score }}
                    exerciseLabel={exercise}
                  />
                )}
              </CameraFrame>
              {gameState !== "playing" &&
                (cameraError ? (
                  <div className="space-y-2">
                    <p role="alert" className="text-sm text-destructive">
                      {cameraError}
                    </p>
                    <Button onClick={() => setCameraError(null)}>
                      重新啟用攝影機
                    </Button>
                  </div>
                ) : (
                  <p role="status" className="text-sm text-muted-foreground">
                    {!video
                      ? "正在啟用攝影機…"
                      : status === "loading-model"
                        ? "載入姿勢模型並測試辨識中…"
                        : status !== "live"
                          ? "等待姿勢分析連線…"
                          : exercise === "squat"
                            ? "請先站直，讓全身和腳踝入鏡。"
                            : "請讓全身入鏡，先伸直雙手撐起身體。"}
                  </p>
                ))}
            </div>
            {gameState === "room" ? (
              <Card className="w-full">
                <CardHeader>
                  <CardTitle>房間 {roomId}</CardTitle>
                </CardHeader>

                <CardContent className="space-y-5">
                  <p className="text-sm text-muted-foreground">
                    {exercise === "squat" ? "深蹲" : "伏地挺身"}對戰 ·
                    雙方準備完成後，先倒數 10 秒，再正式比賽 60 秒。
                  </p>

                  <div className="grid grid-cols-2 gap-3 text-center">
                    <div className="rounded-2xl border border-border bg-muted/40 p-4">
                      <p className="text-xs text-muted-foreground">你</p>
                      <p
                        className={cn(
                          "mt-1 font-medium",
                          isReady && styles.success
                        )}
                      >
                        {isReady ? "已準備" : "尚未準備"}
                      </p>
                    </div>

                    <div className="rounded-2xl border border-border bg-muted/40 p-4">
                      <p className="text-xs text-muted-foreground">對手</p>
                      <p
                        className={cn(
                          "mt-1 font-medium",
                          opponentReady && styles.success
                        )}
                      >
                        {playerCount < 2
                          ? "等待加入"
                          : opponentReady
                            ? "已準備"
                            : "尚未準備"}
                      </p>
                    </div>
                  </div>

                  <Button
                    className="w-full"
                    variant={isReady ? "outline" : "default"}
                    disabled={!canReady}
                    onClick={toggleReady}
                  >
                    {isReady ? "取消準備" : "準備完成"}
                  </Button>
                </CardContent>
              </Card>
            ) : null}

            {gameState === "countdown" ? (
              <Card className="w-full text-center">
                <CardContent className="space-y-5 py-6">
                  <Timer className="mx-auto" size={36} />

                  <p className="text-lg font-medium">準備開始！</p>

                  <p
                    role="timer"
                    className="text-8xl font-bold text-primary tabular-nums"
                  >
                    {countdown}
                  </p>

                  <p className="text-muted-foreground">
                    {countdown > 0
                      ? "請讓全身入鏡，準備期間不計分。"
                      : "等待伺服器開始比賽…"}
                  </p>

                  <p className="text-sm text-muted-foreground">
                    正式比賽時間：{MATCH_SECONDS} 秒
                  </p>
                </CardContent>
              </Card>
            ) : null}

            {gameState === "playing" && (
              <div className="space-y-4">
                <CalorieDisplay
                  reps={score}
                  calories={pose.calories}
                  durationSec={MATCH_SECONDS - remainingTime}
                  confidence={pose.confidence}
                />

                <Card>
                  <CardHeader>
                    <CardTitle>分析狀態</CardTitle>
                  </CardHeader>

                  <CardContent className="text-sm text-muted-foreground">
                    {remainingTime === 0
                      ? "等待伺服器結算…"
                      : status !== "live"
                        ? "正在重設分析…"
                        : waitingForUp
                          ? "請先撐起身體，雙手伸直後再開始計次。"
                          : "即時姿勢辨識中"}
                  </CardContent>
                </Card>

                <ErrorList
                  errors={pose.formErrors}
                  isAnalyzing={pose.trackingState === "ACTIVE"}
                />
              </div>
            )}
          </div>
        )}
        {gameState === "finished" && result ? (
          <Card className="mx-auto max-w-xl">
            <CardHeader>
              <CardTitle className="flex items-center justify-center gap-2">
                <Trophy size={22} />
                對戰結束
              </CardTitle>
            </CardHeader>

            <CardContent className="space-y-6 text-center">
              <p className="text-3xl font-bold">{resultLabel}</p>

              <div className="grid grid-cols-2 gap-4">
                <div className="rounded-2xl border border-border bg-muted/40 p-5">
                  <p className="text-sm text-muted-foreground">你的分數</p>
                  <p className="mt-2 text-4xl font-bold text-primary tabular-nums">
                    {result.score}
                  </p>
                </div>

                <div className="rounded-2xl border border-border bg-muted/40 p-5">
                  <p className="text-sm text-muted-foreground">對手分數</p>
                  <p className="mt-2 text-4xl font-bold tabular-nums">
                    {result.opponentScore}
                  </p>
                </div>
              </div>

              <p className="text-sm text-muted-foreground">
                本場對戰時間已結束，分數以伺服器紀錄為準。
              </p>

              <Button className="w-full" onClick={() => leaveRoom()}>
                返回 PK 大廳
              </Button>
            </CardContent>
          </Card>
        ) : null}
      </div>
    </PageContainer>
  )
}
