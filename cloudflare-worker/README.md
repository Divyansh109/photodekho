# Cloudflare Worker — Google Photos OAuth Relay

A tiny **free-tier** Cloudflare Worker (`$0/month`, 100,000 requests/day, commercial use allowed) that holds your Google OAuth `client_secret` so end users get **one-click "Sign in with Google"** without pasting any Client ID or Secret.

> **Privacy:** Photos and videos **never** pass through this Worker. They stream directly from Google Photos to the user's computer.

## Deploy in 3 Minutes

### 1. Create ONE free Google Cloud OAuth App
1. Open [Google Cloud Console](https://console.cloud.google.com/) → create/pick a project.
2. Enable **Google Photos Picker API**.
3. Configure **OAuth consent screen** (add your test emails while in Testing mode).
4. Create **Credentials → OAuth client ID → Desktop app** and copy the **Client ID** and **Client Secret**.

### 2. Deploy the Worker
```powershell
cd cloudflare-worker
npx wrangler login

npx wrangler secret put GOOGLE_CLIENT_ID
npx wrangler secret put GOOGLE_CLIENT_SECRET

# Optional: protect GET /stats if you enable USAGE_KV
npx wrangler secret put ADMIN_KEY

npx wrangler deploy
```

Wrangler prints your live URL, e.g.:
```text
https://claude-photo-organizer-oauth-relay.<your-subdomain>.workers.dev
```

### 3. Connect the Dashboard
- Paste that Worker URL into **Dashboard → `+ New sort` → Google Photos → Cloudflare Relay**, **or**
- Set the environment variable:
  ```powershell
  $env:GPHOTOS_RELAY_URL = "https://claude-photo-organizer-oauth-relay.<your-subdomain>.workers.dev"
  ```

Users can now click **Sign in with Google** with zero API key or credential setup!

## Optional Usage Analytics
1. Run `npx wrangler kv namespace create USAGE_KV`.
2. Uncomment the `[[kv_namespaces]]` block in `wrangler.toml` and paste your KV namespace ID.
3. Keep `TRACK_USERS = "false"` for aggregate-only counts (total logins, daily counts, countries), or set `TRACK_USERS = "true"` only after adding a Privacy Policy disclosing email collection.
4. Query stats anytime:
   ```powershell
   curl.exe -H "Authorization: Bearer YOUR_ADMIN_KEY" https://<worker-url>/stats
   ```
