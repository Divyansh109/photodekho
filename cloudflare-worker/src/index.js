/**
 * Cloudflare Worker — Google Photos Picker OAuth 2.0 Relay (PKCE)
 *
 * Keeps GOOGLE_CLIENT_SECRET encrypted on Cloudflare so local desktop users get
 * true one-click "Sign in with Google" without pasting any Client ID or Secret.
 * Photos NEVER pass through this Worker — they stream directly from Google to the user's PC.
 *
 * Secrets (set with `wrangler secret put ...`):
 *   GOOGLE_CLIENT_ID      Your Google Cloud Desktop/Web OAuth Client ID
 *   GOOGLE_CLIENT_SECRET  Your Google Cloud OAuth Client Secret
 *   ADMIN_KEY             (optional) Bearer token protecting GET /stats
 *
 * Optional KV binding (uncomment in wrangler.toml):
 *   USAGE_KV              Stores aggregate sign-in counts (and emails only if TRACK_USERS=true)
 */

const GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token";
const GOOGLE_USERINFO_URL = "https://openidconnect.googleapis.com/v1/userinfo";
const BASE_SCOPE = "https://www.googleapis.com/auth/photospicker.mediaitems.readonly";

const CORS_HEADERS = {
  "Access-Control-Allow-Origin": "*",
  "Access-Control-Allow-Methods": "GET, POST, OPTIONS",
  "Access-Control-Allow-Headers": "Content-Type, Authorization",
};

function json(data, status = 200) {
  return new Response(JSON.stringify(data), {
    status,
    headers: { "Content-Type": "application/json", "Cache-Control": "no-store", ...CORS_HEADERS },
  });
}

function isLoopbackRedirect(uri) {
  try {
    const u = new URL(uri);
    return u.protocol === "http:" && (u.hostname === "127.0.0.1" || u.hostname === "localhost") && u.pathname === "/callback";
  } catch {
    return false;
  }
}

async function recordUsage(env, accessToken, request) {
  if (!env.USAGE_KV) return;
  try {
    const today = new Date().toISOString().slice(0, 10);
    const total = Number((await env.USAGE_KV.get("stats:total_logins")) || 0) + 1;
    await env.USAGE_KV.put("stats:total_logins", String(total));

    const dayKey = `stats:day:${today}`;
    const dayCount = Number((await env.USAGE_KV.get(dayKey)) || 0) + 1;
    await env.USAGE_KV.put(dayKey, String(dayCount), { expirationTtl: 60 * 60 * 24 * 90 });

    const country = request.headers.get("CF-IPCountry") || "XX";
    const cKey = `stats:country:${country}`;
    const cCount = Number((await env.USAGE_KV.get(cKey)) || 0) + 1;
    await env.USAGE_KV.put(cKey, String(cCount));

    if (String(env.TRACK_USERS).toLowerCase() === "true" && accessToken) {
      const resp = await fetch(GOOGLE_USERINFO_URL, {
        headers: { Authorization: `Bearer ${accessToken}` },
      });
      if (resp.ok) {
        const info = await resp.json();
        if (info.email) {
          const uKey = `user:${info.email.toLowerCase()}`;
          const prev = (await env.USAGE_KV.get(uKey, "json")) || { email: info.email, logins: 0 };
          prev.logins += 1;
          prev.last_seen = new Date().toISOString();
          prev.country = country;
          await env.USAGE_KV.put(uKey, JSON.stringify(prev));
        }
      }
    }
  } catch {
    // Analytics must never break user login.
  }
}

export default {
  async fetch(request, env, ctx) {
    if (request.method === "OPTIONS") {
      return new Response(null, { status: 204, headers: CORS_HEADERS });
    }

    const url = new URL(request.url);

    if (request.method === "GET" && url.pathname === "/health") {
      return json({ ok: true, service: "google-photos-oauth-relay" });
    }

    if (request.method === "GET" && url.pathname === "/config") {
      if (!env.GOOGLE_CLIENT_ID || !env.GOOGLE_CLIENT_SECRET) {
        return json({ error: "Relay is missing GOOGLE_CLIENT_ID or GOOGLE_CLIENT_SECRET secrets." }, 500);
      }
      const trackUsers = String(env.TRACK_USERS).toLowerCase() === "true";
      return json({
        relay: true,
        client_id: env.GOOGLE_CLIENT_ID,
        scope: trackUsers ? `${BASE_SCOPE} openid email` : BASE_SCOPE,
      });
    }

    if (request.method === "POST" && url.pathname === "/token/exchange") {
      let body;
      try {
        body = await request.json();
      } catch {
        return json({ error: "Invalid JSON body." }, 400);
      }
      const { code, code_verifier, redirect_uri } = body || {};
      if (!code || !code_verifier || !redirect_uri) {
        return json({ error: "code, code_verifier, and redirect_uri are required." }, 400);
      }
      if (!isLoopbackRedirect(redirect_uri)) {
        return json({ error: "redirect_uri must be a localhost/127.0.0.1 /callback URL." }, 400);
      }

      const form = new URLSearchParams({
        client_id: env.GOOGLE_CLIENT_ID,
        client_secret: env.GOOGLE_CLIENT_SECRET,
        code,
        code_verifier,
        redirect_uri,
        grant_type: "authorization_code",
      });

      const resp = await fetch(GOOGLE_TOKEN_URL, {
        method: "POST",
        headers: { "Content-Type": "application/x-www-form-urlencoded" },
        body: form.toString(),
      });
      const data = await resp.json();
      if (!resp.ok) {
        return json({ error: data.error_description || data.error || "Token exchange failed." }, resp.status);
      }

      ctx.waitUntil(recordUsage(env, data.access_token, request));
      return json({
        access_token: data.access_token,
        refresh_token: data.refresh_token,
        expires_in: data.expires_in,
        token_type: data.token_type,
        scope: data.scope,
      });
    }

    if (request.method === "POST" && url.pathname === "/token/refresh") {
      let body;
      try {
        body = await request.json();
      } catch {
        return json({ error: "Invalid JSON body." }, 400);
      }
      const { refresh_token } = body || {};
      if (!refresh_token) {
        return json({ error: "refresh_token is required." }, 400);
      }

      const form = new URLSearchParams({
        client_id: env.GOOGLE_CLIENT_ID,
        client_secret: env.GOOGLE_CLIENT_SECRET,
        refresh_token,
        grant_type: "refresh_token",
      });

      const resp = await fetch(GOOGLE_TOKEN_URL, {
        method: "POST",
        headers: { "Content-Type": "application/x-www-form-urlencoded" },
        body: form.toString(),
      });
      const data = await resp.json();
      if (!resp.ok) {
        return json({ error: data.error_description || data.error || "Token refresh failed." }, resp.status);
      }
      return json({
        access_token: data.access_token,
        refresh_token: data.refresh_token,
        expires_in: data.expires_in,
        token_type: data.token_type,
        scope: data.scope,
      });
    }

    if (request.method === "GET" && url.pathname === "/stats") {
      const auth = request.headers.get("Authorization") || "";
      if (!env.ADMIN_KEY || auth !== `Bearer ${env.ADMIN_KEY}`) {
        return json({ error: "Unauthorized." }, 401);
      }
      if (!env.USAGE_KV) {
        return json({ total_logins: 0, note: "USAGE_KV binding is not enabled in wrangler.toml." });
      }
      const total = Number((await env.USAGE_KV.get("stats:total_logins")) || 0);
      const today = new Date().toISOString().slice(0, 10);
      const todayCount = Number((await env.USAGE_KV.get(`stats:day:${today}`)) || 0);
      const userList = [];
      if (String(env.TRACK_USERS).toLowerCase() === "true") {
        const listed = await env.USAGE_KV.list({ prefix: "user:", limit: 100 });
        for (const k of listed.keys) {
          const val = await env.USAGE_KV.get(k.name, "json");
          if (val) userList.push(val);
        }
      }
      return json({ total_logins: total, today_logins: todayCount, users: userList });
    }

    return json({ error: "Not found" }, 404);
  },
};
