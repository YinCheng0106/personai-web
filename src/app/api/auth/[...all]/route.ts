import { toNextJsHandler } from "better-auth/next-js"
import { isIP } from "node:net"

export const { GET, POST } = toNextJsHandler(async (request: Request) => {
  if (process.env.PERSONAI_PUBLIC_TUNNEL === "1") {
    // Better Auth 1.6.9 uses the first forwarded address for its rate limits.
    // Only internal reads (JWKS and health probes) may lack a tunnel address.
    const ip = request.headers.get("cf-connecting-ip") ?? ""
    if (request.method === "POST" && !isIP(ip)) {
      return new Response(null, { status: 403 })
    }
    request.headers.set("x-forwarded-for", isIP(ip) ? ip : "127.0.0.1")
  }
  // Route discovery during builds must not initialize the runtime auth context.
  const { auth } = await import("@/lib/auth")
  return auth.handler(request)
})
