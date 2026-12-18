// @vitest-environment node
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"

const state = vi.hoisted(() => ({
  initialize: vi.fn(),
  handler: vi.fn<(request: Request) => Promise<Response>>(),
}))

describe("auth route initialization", () => {
  afterEach(() => {
    vi.unstubAllEnvs()
  })

  it.each(["", "invalid", "192.0.2.1, 192.0.2.2", "192.0.2.1", "2001:db8::1"])(
    "requires a single Cloudflare IP for public auth writes (%s)",
    async (ip) => {
      vi.stubEnv("PERSONAI_PUBLIC_TUNNEL", "1")
      const route = await import("@/app/api/auth/[...all]/route")
      const headers = new Headers({ "x-forwarded-for": "192.0.2.2" })
      if (ip) headers.set("cf-connecting-ip", ip)
      state.handler.mockResolvedValue(new Response("ok"))
      const request = new Request("https://example.com/api/auth/sign-up/email", {
        method: "POST",
        headers,
      })
      const valid = ip === "192.0.2.1" || ip === "2001:db8::1"
      expect((await route.POST(request)).status).toBe(valid ? 200 : 403)
      expect(state.handler).toHaveBeenCalledTimes(valid ? 1 : 0)
      if (valid) {
        const forwarded = state.handler.mock.calls[0][0]
        expect(forwarded.headers.get("x-forwarded-for")).toBe(ip)
      }
    }
  )

  beforeEach(() => {
    vi.resetModules()
    state.initialize.mockReset()
    state.handler.mockReset()
    vi.doMock("@/lib/auth", () => {
      state.initialize()
      return { auth: { handler: state.handler } }
    })
  })

  it("does not initialize auth when Next imports the route", async () => {
    const route = await import("@/app/api/auth/[...all]/route")
    expect(Object.keys(route).sort()).toEqual(["GET", "POST"])
    expect(state.initialize).not.toHaveBeenCalled()
    expect(state.handler).not.toHaveBeenCalled()
  })

  it.each([
    ["GET", "/api/auth/get-session"],
    ["GET", "/api/auth/jwks"],
    ["GET", "/api/auth/token"],
    ["POST", "/api/auth/sign-in/email"],
    ["POST", "/api/auth/sign-out"],
  ] as const)("forwards %s %s without changing request or response", async (method, path) => {
    const route = await import("@/app/api/auth/[...all]/route")
    const request = new Request(`https://example.com${path}`, {
      method,
      headers: { cookie: "session=opaque-test-cookie", origin: "https://example.com" },
      ...(method === "POST" ? { body: '{"email":"test@example.com"}' } : {}),
    })
    const response = new Response("opaque auth response", {
      status: 401,
      headers: { "set-cookie": "session=; Max-Age=0; HttpOnly; Secure; SameSite=Lax" },
    })
    state.handler.mockResolvedValue(response)

    expect(await route[method](request)).toBe(response)
    expect(state.initialize).toHaveBeenCalledTimes(1)
    expect(state.handler).toHaveBeenCalledExactlyOnceWith(request)
    if (method === "POST") expect(await request.text()).toBe('{"email":"test@example.com"}')
  })

  it("reuses the auth module across GET and POST requests", async () => {
    const route = await import("@/app/api/auth/[...all]/route")
    state.handler.mockImplementation(async () => new Response("ok"))
    await route.GET(new Request("https://example.com/api/auth/get-session"))
    await route.POST(new Request("https://example.com/api/auth/sign-out", { method: "POST" }))
    expect(state.initialize).toHaveBeenCalledTimes(1)
    expect(state.handler).toHaveBeenCalledTimes(2)
  })

  it.each(["GET", "POST"] as const)("propagates %s auth failure without a fallback response", async (method) => {
    const route = await import("@/app/api/auth/[...all]/route")
    const failure = new Error("auth context unavailable")
    state.handler.mockRejectedValue(failure)
    await expect(route[method](new Request("https://example.com/api/auth/get-session", { method }))).rejects.toBe(failure)
  })

  it("propagates an auth module initialization failure", async () => {
    const route = await import("@/app/api/auth/[...all]/route")
    const failure = new Error("runtime configuration unavailable")
    state.initialize.mockImplementationOnce(() => { throw failure })
    // Vitest wraps a failing module factory, retaining its original cause.
    await expect(route.GET(new Request("https://example.com/api/auth/get-session"))).rejects.toMatchObject({ cause: failure })
    expect(state.handler).not.toHaveBeenCalled()
  })
})
