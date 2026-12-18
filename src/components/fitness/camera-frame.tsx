"use client"

import {
  useEffect,
  useEffectEvent,
  useLayoutEffect,
  useRef,
  useState,
} from "react"
import {
  CameraOff,
  Camera as CameraIcon,
  CircleAlert,
  Loader,
} from "lucide-react"

import { Button } from "@/components/ui/button"
import { cn } from "@/lib/utils"

type Props = {
  active: boolean
  autoRequest?: boolean
  onFailure?: (message: string) => void
  className?: string
  children?: React.ReactNode
  onVideoReady?: (video: HTMLVideoElement | null) => void
}

type PermissionStatus =
  | "checking"
  | "prompt"
  | "granted"
  | "denied"
  | "no-device"
  | "unsupported"
  | "error"

export function CameraFrame({ active, className, children, ...props }: Props) {
  const inactive = useEffectEvent(() => props.onVideoReady?.(null))
  useEffect(() => {
    if (!active) inactive()
  }, [active])

  return (
    <div
      className={cn(
        "relative aspect-3/4 w-full overflow-hidden rounded-3xl bg-black md:aspect-video",
        className
      )}
    >
      {active ? (
        <CameraStream {...props} />
      ) : (
        <div className="flex h-full w-full items-center justify-center bg-linear-to-br from-zinc-900 via-zinc-800 to-zinc-900 text-zinc-300">
          <div className="flex flex-col items-center gap-3 px-6 text-center">
            <span className="grid h-12 w-12 place-items-center rounded-2xl bg-white/10">
              <CameraOff size={22} strokeWidth={1.6} />
            </span>
            <p className="text-sm font-medium">相機尚未啟動</p>
            <p className="max-w-xs text-xs text-zinc-400">
              啟用攝影機後，請先調整位置，讓全身清楚入鏡。
            </p>
          </div>
        </div>
      )}
      {children}
    </div>
  )
}

function CameraStream({
  autoRequest,
  onVideoReady,
  onFailure,
}: Omit<Props, "active">) {
  const videoRef = useRef<HTMLVideoElement>(null)
  const [attempt, setAttempt] = useState(0)
  const [status, setStatus] = useState<PermissionStatus>("checking")
  const [message, setMessage] = useState("")
  const reportVideo = useEffectEvent((video: HTMLVideoElement | null) =>
    onVideoReady?.(video)
  )
  const reportFailure = useEffectEvent((reason: string) => onFailure?.(reason))

  useLayoutEffect(() => {
    const video = videoRef.current!
    let disposed = false
    let stream: MediaStream | undefined

    function release() {
      if (disposed) return
      disposed = true
      video.removeEventListener("error", interrupted)
      video.removeEventListener("pause", interrupted)
      video.removeEventListener("ended", interrupted)
      stream?.getTracks().forEach((track) => {
        track.removeEventListener("ended", interrupted)
        track.stop()
      })
      video.srcObject = null
      reportVideo(null)
    }

    function fail(reason: string, kind: PermissionStatus = "error") {
      if (disposed) return
      release()
      setMessage(reason)
      setStatus(kind)
      reportFailure(reason)
    }

    function interrupted() {
      fail("攝影機已中斷，請重新啟用攝影機。")
    }

    async function start() {
      if (disposed) return
      if (!navigator.mediaDevices?.getUserMedia) {
        fail(
          "此瀏覽器不支援相機 API，請改用最新版的 Chrome/Safari/Firefox。",
          "unsupported"
        )
        return
      }

      // PK keeps its existing prompt unless permission was already granted.
      if (!autoRequest && !attempt) {
        let permission: PermissionState | undefined
        try {
          const result = await navigator.permissions?.query?.({
            name: "camera" as PermissionName,
          })
          permission = result?.state
        } catch {
          // Some browsers expose permissions.query but reject the camera name.
        }
        if (disposed) return
        if (permission !== "granted") {
          setStatus(permission === "denied" ? "denied" : "prompt")
          return
        }
      }

      try {
        const acquired = await navigator.mediaDevices.getUserMedia({
          video: { facingMode: "user" },
          audio: false,
        })
        if (disposed) {
          acquired.getTracks().forEach((track) => track.stop())
          return
        }
        stream = acquired
        const track = stream.getVideoTracks()[0]
        if (!track || track.readyState !== "live") return interrupted()
        track.addEventListener("ended", interrupted)
        video.addEventListener("error", interrupted)
        video.addEventListener("ended", interrupted)
        video.srcObject = stream
        await video.play()
        if (disposed) return
        if (video.paused || track.readyState !== "live") return interrupted()
        video.addEventListener("pause", interrupted)
        setStatus("granted")
        reportVideo(video)
      } catch (error) {
        const name =
          error instanceof Error || error instanceof DOMException
            ? error.name
            : ""
        if (name === "NotAllowedError" || name === "PermissionDeniedError") {
          fail(
            "瀏覽器已拒絕相機存取。請將相機權限改為「允許」後重試。",
            "denied"
          )
        } else if (
          name === "NotFoundError" ||
          name === "DevicesNotFoundError"
        ) {
          fail("找不到可用的相機裝置，請確認硬體已連接。", "no-device")
        } else if (name === "NotReadableError" || name === "TrackStartError") {
          fail("相機被其他應用程式占用，請關閉後再試。")
        } else {
          fail("無法啟動相機預覽，請重試。")
        }
      }
    }

    queueMicrotask(start)
    return release
  }, [autoRequest, attempt])

  return (
    <>
      <video
        ref={videoRef}
        muted
        playsInline
        autoPlay
        className="h-full w-full -scale-x-100 object-cover"
      />
      {status !== "granted" && (
        <PermissionPrompt
          status={status}
          message={message}
          onAllow={() => {
            setStatus("checking")
            setMessage("")
            setAttempt((value) => value + 1)
          }}
        />
      )}
    </>
  )
}

type PromptProps = {
  status: PermissionStatus
  message: string
  onAllow: () => void
}

function PermissionPrompt({ status, message, onAllow }: PromptProps) {
  const isError =
    status === "denied" || status === "no-device" || status === "error"
  const isUnsupported = status === "unsupported"
  const checking = status === "checking"

  let title = "需要相機權限"
  let description =
    "點擊下方按鈕，瀏覽器會跳出相機授權視窗，授權後即可開始即時動作分析。"
  if (checking) {
    title = "正在啟用攝影機"
    description = "若瀏覽器詢問權限，請允許使用相機。"
  } else if (status === "denied") {
    title = "相機權限被拒絕"
    description =
      message ||
      "瀏覽器已封鎖此網站的相機權限。請點選網址列旁的鎖頭圖示重新允許，或點擊下方按鈕再試一次。"
  } else if (status === "no-device") {
    title = "找不到相機"
    description = message || "請確認電腦或手機已連接可用的相機裝置。"
  } else if (status === "error") {
    title = "相機啟用失敗"
    description = message || "啟用相機時發生未知錯誤。"
  } else if (status === "unsupported") {
    title = "瀏覽器不支援"
    description =
      message ||
      "此瀏覽器不支援 getUserMedia，請改用最新版的 Chrome、Safari 或 Firefox。"
  }

  return (
    <div className="absolute inset-0 flex items-center justify-center bg-linear-to-br from-zinc-950/90 via-zinc-900/90 to-zinc-950/90 px-6 text-center text-zinc-100 backdrop-blur-sm">
      <div className="flex max-w-sm flex-col items-center gap-4">
        <span
          className={cn(
            "grid h-14 w-14 place-items-center rounded-3xl",
            isError
              ? "bg-destructive/20 text-destructive"
              : "bg-white/10 text-white"
          )}
        >
          {isError ? (
            <CircleAlert size={26} strokeWidth={1.6} />
          ) : (
            <CameraIcon size={26} strokeWidth={1.6} />
          )}
        </span>
        <div className="space-y-1.5">
          <p className="text-base font-medium text-white">{title}</p>
          <p className="text-sm text-zinc-300">{description}</p>
        </div>
        {!isUnsupported ? (
          <Button
            type="button"
            size="lg"
            onClick={onAllow}
            disabled={checking}
            className="bg-white text-zinc-900 hover:bg-white/90"
          >
            {checking ? (
              <Loader size={16} strokeWidth={2} className="animate-spin" />
            ) : (
              <CameraIcon size={16} strokeWidth={2} />
            )}
            {checking
              ? "授權中…"
              : status === "denied"
                ? "重新請求權限"
                : "授權使用相機"}
          </Button>
        ) : null}
      </div>
    </div>
  )
}
