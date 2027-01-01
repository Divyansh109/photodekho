# Privacy Policy — PhotoDekho

**Effective date:** January 1, 2027  
**Repository:** https://github.com/Divyansh109/photodekho

PhotoDekho is a local-first photo and video organizer that runs on your own computer (`http://127.0.0.1:8765`).

## 1. Local Processing & Original Files

- PhotoDekho processes local photos and videos directly on your computer.
- Your original folders are treated as **read-only**. Sorting, face recognition (`By person`), renaming, and deleting operate strictly on **copies** inside a separate output folder.
- Local AI options (**Ollama**, **Offline CLIP**) and face recognition (**OpenCV YuNet + SFace**) run entirely on your machine and do not upload your photos anywhere.
- If you choose an external labeling backend (**Antigravity**, **Claude**, or **Jev by TypeSafe**), small low-resolution preview images/contact sheets are sent only to the provider you explicitly select and authenticate with.

## 2. Google Photos Integration & Google User Data

If you choose to connect Google Photos:

- **Scope requested:** `https://www.googleapis.com/auth/photospicker.mediaitems.readonly` (Google Photos Picker API). PhotoDekho can access **only** the specific photos and videos you explicitly select in the Google Photos Picker. It cannot browse or modify your entire Google Photos library.
- **Direct streaming:** Selected photos and videos stream directly from Google Photos to your computer (`work/google_photos/media/`). **Media files never pass through our Cloudflare OAuth relay.**
- **OAuth token storage:** Your OAuth access and refresh tokens are stored locally on your machine in `work/google_photos/token.json` (gitignored) and are never uploaded to our servers.
- **OAuth relay service:** Our Cloudflare Worker OAuth relay (`claude-photo-organizer-oauth-relay`) stores the app's encrypted Google OAuth client credentials solely to complete the PKCE authorization code exchange and token refresh back to your loopback address (`http://127.0.0.1:<port>/callback`).
- **Analytics:** By default (`TRACK_USERS = "false"`), the relay records only anonymous aggregate usage counts (total logins, daily counts, and country code from Cloudflare headers). It does not store your email address, name, or photo metadata.
- **No selling or advertising:** Google user data is never sold, rented, used for advertising, or shared with third parties beyond fulfilling your explicit request to fetch and organize the items you selected.
- **Limited Use compliance:** PhotoDekho's use and transfer of information received from Google APIs adheres to the [Google API Services User Data Policy](https://developers.google.com/terms/api-services-user-data-policy), including the Limited Use requirements.

## 3. Data Retention & Deletion

- All downloaded previews, sorted copies, thumbnails, and local tokens live only on your computer.
- You can remove any Google Photos session data or disconnect your account anytime by deleting `work/google_photos/` locally, and revoke PhotoDekho's access anytime from your [Google Account Permissions](https://myaccount.google.com/permissions) page.

## 4. Contact

For privacy questions or reports, please open an issue at https://github.com/Divyansh109/photodekho/issues.
