import { useLayoutEffect, useRef, useState } from "react"

async function leaveFullscreen(stage: HTMLElement) {
  if (document.fullscreenElement !== stage) return
  try {
    await document.exitFullscreen()
  } catch {
    // The browser can retain fullscreen until Escape or stage removal.
  }
}

export function useCameraFocus(active: boolean) {
  const stageRef = useRef<HTMLElement>(null)
  const toggleRef = useRef<HTMLButtonElement>(null)
  const restoreFocus = useRef(false)
  const [focused, setFocused] = useState(false)
  if (focused && !active) setFocused(false)

  async function enter() {
    const stage = stageRef.current
    if (!stage) return
    setFocused(true)
    if (
      !stage.requestFullscreen ||
      !document.exitFullscreen ||
      document.fullscreenEnabled === false
    )
      return
    try {
      await stage.requestFullscreen()
      // A delayed permission grant can arrive after the user already left.
      if (!stage.matches('[aria-modal="true"]')) void leaveFullscreen(stage)
    } catch {
      // The viewport layout already works without browser fullscreen.
    }
  }

  function exit() {
    const stage = stageRef.current
    if (stage && document.fullscreenElement === stage) {
      // Keep the exit and stop controls accessible until fullscreenchange.
      void leaveFullscreen(stage)
    } else {
      setFocused(false)
    }
  }

  useLayoutEffect(() => {
    const stage = stageRef.current!
    if (!focused) {
      if (restoreFocus.current) {
        restoreFocus.current = false
        const target = toggleRef.current ?? stage
        target.focus({ preventScroll: true })
      }
      return
    }
    restoreFocus.current = true
    toggleRef.current?.focus({ preventScroll: true })
    const background: HTMLElement[] = []
    for (let node = stage; node.parentElement; node = node.parentElement) {
      for (const sibling of node.parentElement.children) {
        if (
          sibling !== node &&
          sibling instanceof HTMLElement &&
          !sibling.inert
        ) {
          background.push(sibling)
          sibling.inert = true
        }
      }
      if (node.parentElement === document.body) break
    }
    const root = document.documentElement
    const overflow = root.style.overflow
    root.style.overflow = "hidden"

    function handleChange() {
      if (document.fullscreenElement !== stage) setFocused(false)
    }
    function handleKey(event: KeyboardEvent) {
      if (event.key === "Escape") {
        event.preventDefault()
        exit()
      }
      if (event.key !== "Tab") return
      const buttons =
        stage.querySelectorAll<HTMLButtonElement>("button:enabled")
      const first = buttons[0]
      const last = buttons[buttons.length - 1]
      if (
        document.activeElement === (event.shiftKey ? first : last) ||
        !stage.contains(document.activeElement)
      ) {
        event.preventDefault()
        const target = event.shiftKey ? last : first
        target?.focus()
      }
    }
    document.addEventListener("fullscreenchange", handleChange)
    document.addEventListener("keydown", handleKey)
    return () => {
      document.removeEventListener("fullscreenchange", handleChange)
      document.removeEventListener("keydown", handleKey)
      root.style.overflow = overflow
      background.forEach((element) => {
        element.inert = false
      })
      void leaveFullscreen(stage)
    }
  }, [focused])

  return { stageRef, toggleRef, focused, enter, exit }
}
