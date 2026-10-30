import { toNextJsHandler } from "better-auth/next-js"

export const { GET, POST } = toNextJsHandler(async (request: Request) => {
  // Route discovery during builds must not initialize the runtime auth context.
  const { auth } = await import("@/lib/auth")
  return auth.handler(request)
})
