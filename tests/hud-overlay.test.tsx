import { act, render, screen, within } from "@testing-library/react"
import { describe, expect, it, vi } from "vitest"

import { ErrorList } from "@/components/fitness/error-list"
import { HUDOverlay } from "@/components/fitness/hud-overlay"
import { FORM_ERROR_LABEL, TRACKING_HINT_LABEL } from "@/lib/constants"
import { normalizeFrame } from "@/lib/socket"
import { serverFrame } from "./helpers/fixtures"

describe("camera feedback", () => {
  it.each([
    [
      "squat",
      "SQUAT_KNEE_VALGUS",
      "SQUAT_TORSO_LEAN",
      "SQUAT_DEPTH_INSUFFICIENT",
    ],
    [
      "pushup",
      "PUSHUP_HIP_SAG",
      "PUSHUP_HIP_PIKE",
      "PUSHUP_DEPTH_INSUFFICIENT",
    ],
  ] as const)(
    "prioritizes %s corrections without changing the detailed list",
    (exercise, first, second, third) => {
      const draw = (errors: string[]) => {
        const pose = normalizeFrame(serverFrame({ form_errors: errors }))
        return (
          <>
            <HUDOverlay pose={pose} exerciseLabel={exercise} />
            <ErrorList errors={pose.formErrors} />
          </>
        )
      }
      const errors = [third, first, second]
      const { rerender } = render(draw(errors))
      const status = screen.getByRole("status")
      expect(status.textContent).toBe("姿勢提醒" + FORM_ERROR_LABEL[first])
      expect(
        screen.getAllByRole("listitem").map((item) => item.textContent)
      ).toEqual([third, first, second].map((code) => FORM_ERROR_LABEL[code]))
      rerender(draw([second, third, first]))
      expect(status.textContent).toBe("姿勢提醒" + FORM_ERROR_LABEL[first])
      rerender(draw([third, second]))
      expect(status.textContent).toBe("姿勢提醒" + FORM_ERROR_LABEL[second])
      rerender(draw([third]))
      expect(status.textContent).toBe("姿勢提醒" + FORM_ERROR_LABEL[third])
    }
  )

  it.each(["ACQUIRING", "PAUSED", "LOST", "ACTIVE"] as const)(
    "keeps %s positioning separate from form errors",
    (tracking_state) => {
      const pose = normalizeFrame(
        serverFrame({
          tracking_state,
          is_visible: tracking_state === "ACTIVE",
          tracking_hints: ["MOVE_LEFT"],
          form_errors: ["SQUAT_KNEE_VALGUS"],
        })
      )
      const { rerender } = render(
        <HUDOverlay pose={pose} exerciseLabel="squat" />
      )
      const status = screen.getByRole("status")
      expect(status).toHaveTextContent("追蹤提示")
      expect(
        within(status).getByText(TRACKING_HINT_LABEL.MOVE_LEFT)
      ).toBeVisible()
      expect(status).not.toHaveTextContent("膝蓋")
      rerender(
        <HUDOverlay
          pose={{ ...pose, trackingHints: [] }}
          exerciseLabel="squat"
        />
      )
      expect(status).toHaveTextContent(
        {
          ACTIVE: "膝蓋內扣",
          PAUSED: "追蹤暫停",
          ACQUIRING: "正在偵測姿勢",
          LOST: "目前無法偵測到人物",
        }[tracking_state]
      )
    }
  )

  it("shows changes immediately but keeps the live region busy during rapid updates", () => {
    vi.useFakeTimers()
    try {
      const pose = normalizeFrame(
        serverFrame({ form_errors: ["SQUAT_TORSO_LEAN"] })
      )
      const { rerender } = render(
        <HUDOverlay pose={pose} exerciseLabel="squat" />
      )
      const status = screen.getByRole("status")
      expect(status).toHaveTextContent("軀幹過度前傾")
      act(() => vi.advanceTimersByTime(300))
      rerender(
        <HUDOverlay
          pose={{ ...pose, trackingHints: ["MOVE_LEFT"] }}
          exerciseLabel="squat"
        />
      )
      expect(status).toHaveTextContent("向左移動")
      act(() => vi.advanceTimersByTime(300))
      expect(status).toHaveAttribute("aria-busy", "true")
      act(() => vi.advanceTimersByTime(100))
      expect(status).toHaveAttribute("aria-busy", "false")
    } finally {
      vi.useRealTimers()
    }
  })

  it("keeps confidence and zero calories in the frame but shows no confidence or success banner", () => {
    const pose = normalizeFrame(serverFrame({ confidence: 0.87, calories: 0 }))
    render(<HUDOverlay pose={pose} exerciseLabel="pushup" />)
    expect(pose.confidence).toBe(0.87)
    expect(screen.queryByText(/Confidence|信心度|87%/i)).toBeNull()
    expect(screen.getByText("0.0 kcal")).toBeVisible()
    expect(screen.getByRole("status")).toBeEmptyDOMElement()
  })
})
