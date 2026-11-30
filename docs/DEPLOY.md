# Deploying Friday's website and accounts (free)

`friday.hamzadaniyal.com` hosts the account system: sign-up / login (email + password with email
confirmation, or Google), the onboarding questions, environments linked to the account, and the
installer download. Friday herself still runs on each user's PC.

**Free stack:** [Vercel](https://vercel.com) Hobby (website + API, no card needed) and
[Neon](https://neon.tech) Free (Postgres database). Code: `cloud/` (FastAPI + React).

> Keep secrets out of chat and out of git. You'll paste them straight into Vercel's settings.

## 1. Database (Neon, ~3 min)

1. Sign up at neon.tech → **New project** → name `friday`, region close to your users.
2. **Connection string** → copy the `postgresql://…?sslmode=require` URL. This is `DATABASE_URL`.

## 2. Gmail for confirmation emails (~3 min)

Gmail needs an **App Password** (your normal password won't work over SMTP):

1. Google Account → **Security** → turn on **2-Step Verification** (required for app passwords).
2. Google Account → search **App passwords** → create one named `Friday` → copy the 16 letters.
   - `SMTP_USER` = your Gmail address
   - `SMTP_PASSWORD` = the 16-letter app password
3. Gmail sends ~500 emails/day from a personal account; fine to start with.

## 3. Google sign-in (optional, ~5 min)

Use a **separate** Google Cloud project for sign-in (your existing "Friday" project is for the
calendar and stays in Testing):

1. console.cloud.google.com → New project `Friday Sign-in`.
2. **Google Auth Platform → Branding**: app name `Friday`, support email, home page
   `https://friday.hamzadaniyal.com`. **Audience**: External → **Publish app** (only basic
   scopes are used, so no Google review is needed).
3. **Clients → Create client → Web application**:
   - Authorized JavaScript origin: `https://friday.hamzadaniyal.com`
   - Authorized redirect URI: `https://friday.hamzadaniyal.com/api/auth/google/callback`
4. Copy the client ID and secret → `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`.

## 4. Deploy on Vercel (~5 min)

1. Push this repo to GitHub (private is fine).
2. vercel.com → **Add New → Project** → import the repo → **Root Directory: `cloud`**.
   Framework preset: *Other* (vercel.json sets the build).
3. **Environment Variables** (Production):

   | Name | Value |
   |---|---|
   | `PUBLIC_URL` | `https://friday.hamzadaniyal.com` |
   | `DATABASE_URL` | from Neon |
   | `SECRET_KEY` | a long random string (e.g. run `python -c "import secrets;print(secrets.token_urlsafe(48))"`) |
   | `SMTP_USER` / `SMTP_PASSWORD` | from step 2 |
   | `GOOGLE_CLIENT_ID` / `GOOGLE_CLIENT_SECRET` | from step 3 (optional) |
   | `INSTALLER_URL` | link to the installer (step 6) |
   | `GEMINI_API_KEY` | from aistudio.google.com → **Get API key** (optional: turns on the website's cloud chat and the desktop app's fallback when its local AI is off) |
   | `GEMINI_MODEL` | optional, default `gemini-flash-latest` |
   | `AI_DAILY_LIMIT` | optional, cloud messages per account per day (default 100; guests get a third) |

4. **Deploy**. Tables are created automatically on first request.

## 5. Your subdomain

Vercel → Project → **Settings → Domains** → add `friday.hamzadaniyal.com`. At your DNS provider
add the record Vercel shows (a `CNAME` `friday` → `cname.vercel-dns.com`). HTTPS is automatic.

## 6. The installer

```powershell
powershell -ExecutionPolicy Bypass -File scripts\build-installer.ps1 -Publish -Notes notes.md
```

`-Publish` creates the GitHub Release `v<version>` with the installer, its `.blockmap`,
`latest.yml` and a copy named `Friday-Setup.exe`. Set `INSTALLER_URL` once to
`https://github.com/MIAN-SAHAB/friday/releases/latest/download/Friday-Setup.exe`: it always
serves the newest release.

### Updates

Installed Friday (0.3.0 and later) updates itself from GitHub Releases: it checks on start and
every 4 hours, downloads in the background, then shows "Friday X is ready – Restart now" (also in
the tray menu and Settings → Updates). Personal data, Python and models stay. To ship an update:

1. Bump the version in `desktop/package.json` (and `frontend/package.json`,
   `backend/pyproject.toml`, `backend/friday/__init__.py`).
2. Run the build with `-Publish`. Installed copies pick it up within a few hours.

The log is `%LOCALAPPDATA%\Friday\data\logs\updates.log` (startup errors: `desktop.log`). For a
local test, serve a folder with a newer build's `.exe`, `.blockmap` and `latest.yml` and start
Friday with `FRIDAY_UPDATE_URL=http://127.0.0.1:<port>/` (`FRIDAY_UPDATE_TEST_INSTALL=1`
installs as soon as it's downloaded).

The installer isn't code-signed, so Windows SmartScreen shows "Windows protected your PC" →
**More info → Run anyway**. A code-signing certificate (~$100+/year) removes that.

## 7. Turn accounts on for your own Friday

In `config.yaml` set `account.enabled: true`. Next start, Friday shows the sign-in screen; your
existing chats, memory and environments move into your account's folder automatically.

## Test it

1. Open `https://friday.hamzadaniyal.com` → **Get Friday** → sign up → check the confirmation
   email → answer the questions.
2. Open Friday on your PC → **Sign in** → the browser opens, you're already signed in → Friday
   unlocks with your profile.

## Local development

```powershell
cd cloud; uv sync; uv run python run_local.py          # API + built site on http://localhost:8790
cd cloud\web; npm install; npm run build                 # rebuild the site
cd cloud; uv run --group dev pytest                      # tests
```

Without SMTP settings, emails are not sent: the confirmation link is printed in the server log.
To point a dev Friday at it: `FRIDAY_ACCOUNT__ENABLED=true FRIDAY_ACCOUNT__CLOUD_URL=http://localhost:8790`.
