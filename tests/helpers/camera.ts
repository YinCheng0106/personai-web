import { vi } from "vitest"

export function cameraStream() {
  const track = Object.assign(new EventTarget(), {
    readyState: "live",
    enabled: true,
    muted: false,
    stop: vi.fn(() => {
      track.readyState = "ended"
    }),
  })
  const stream = {
    getTracks: () => [track],
    getVideoTracks: () => [track],
  }
  return { track, stream }
}

export function installCamera() {
  const getUserMedia = vi.fn()
  const query = vi.fn().mockResolvedValue({ state: "prompt" })
  vi.stubGlobal("navigator", {
    userAgent: "test",
    mediaDevices: { getUserMedia },
    permissions: { query },
  })
  const play = vi.spyOn(HTMLMediaElement.prototype, "play").mockResolvedValue()
  vi.spyOn(HTMLMediaElement.prototype, "paused", "get").mockReturnValue(false)
  vi.spyOn(HTMLMediaElement.prototype, "readyState", "get").mockReturnValue(
    HTMLMediaElement.HAVE_CURRENT_DATA
  )
  return { getUserMedia, query, play }
}
