import { useEffect, useState } from "react"
import { HugeiconsIcon } from "@hugeicons/react"
import { ScanLine, TriangleAlert } from "lucide-react"
import { RepCounter } from "./rep-counter"
import { FsmStateIndicator } from "./fsm-state-indicator"
import {
  EXERCISE_LABEL,
  EXERCISE_ICONS,
  type ExerciseType,
  type PoseData,
} from "@/types/pose"
import { formatCalories } from "@/lib/format"
import { FORM_ERROR_LABEL, TRACKING_HINT_LABEL } from "@/lib/constants"
import { cn } from "@/lib/utils"

// Presentation order only. Keep the full error list and event counts intact.
const priority: Record<ExerciseType, string[]> = {
  squat: ["SQUAT_KNEE_VALGUS", "SQUAT_TORSO_LEAN", "SQUAT_DEPTH_INSUFFICIENT"],
  pushup: ["PUSHUP_HIP_SAG", "PUSHUP_HIP_PIKE", "PUSHUP_DEPTH_INSUFFICIENT"],
}

function feedback(pose: PoseData, exercise: ExerciseType) {
  const hint = pose.trackingHints[0]
  if (hint)
    return { tracking: true, message: TRACKING_HINT_LABEL[hint] ?? hint }
  if (pose.trackingState !== "ACTIVE") {
    const message = {
      ACQUIRING: "正在偵測姿勢，請保持全身入鏡",
      PAUSED: "追蹤暫停，請保持全身入鏡",
      LOST: TRACKING_HINT_LABEL.POSE_NOT_FOUND,
    }[pose.trackingState]
    return { tracking: true, message }
  }
  if (!pose.formErrors.length) return null
  const error =
    priority[exercise].find((code) => pose.formErrors.includes(code)) ??
    [...pose.formErrors].sort()[0]
  return { tracking: false, message: FORM_ERROR_LABEL[error] ?? error }
}

type Props = {
  pose: PoseData
  exerciseLabel: ExerciseType
}

export function HUDOverlay({ pose, exerciseLabel }: Props) {
  const notice = feedback(pose, exerciseLabel)
  const Icon = notice?.tracking ? ScanLine : TriangleAlert

  // Show corrections immediately, but wait for stable text before announcing it.
  const message = notice?.message
  const [announced, setAnnounced] = useState<string>()
  useEffect(() => {
    const timer = setTimeout(() => setAnnounced(message), 400)
    return () => clearTimeout(timer)
  }, [message])

  return (
    <div className="pointer-events-none absolute inset-0 flex flex-col justify-between gap-2 p-3 text-white md:p-5">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="inline-flex items-center gap-1.5 rounded-full bg-black/70 px-3 py-1.5 text-sm font-semibold backdrop-blur-md">
          <HugeiconsIcon icon={EXERCISE_ICONS[exerciseLabel]} size={16} />
          {EXERCISE_LABEL[exerciseLabel]}
        </div>
        <div className="rounded-full bg-background">
          <FsmStateIndicator state={pose.state} />
        </div>
        <div className="rounded-xl bg-black/70 px-3 py-1.5 text-right text-sm font-semibold tabular-nums backdrop-blur-md md:text-lg">
          <span className="sr-only">熱量</span>
          {formatCalories(pose.calories)}
        </div>
      </div>
      <div className="flex items-end gap-2 md:gap-4">
        <RepCounter
          reps={pose.reps}
          className="shrink-0 bg-black/80 px-3 py-2 md:px-5 md:py-3"
        />
        <div
          role="status"
          aria-atomic="true"
          aria-busy={!!message && message !== announced}
          className="min-w-0"
        >
          {notice && (
            <div
              className={cn(
                "flex max-w-2xl items-center gap-2 rounded-2xl px-3 py-2.5 text-lg leading-snug font-bold text-balance wrap-anywhere backdrop-blur-md md:gap-3 md:px-5 md:py-3 md:text-2xl",
                notice.tracking
                  ? "bg-black/80 text-white"
                  : "bg-warning text-warning-foreground"
              )}
            >
              <Icon
                aria-hidden
                className={cn(
                  "size-6 shrink-0 md:size-8",
                  notice.tracking && "text-info"
                )}
              />
              <span className="sr-only">
                {notice.tracking ? "追蹤提示" : "姿勢提醒"}
              </span>
              <span>{notice.message}</span>
            </div>
          )}
        </div>
      </div>
    </div>
  )
}
