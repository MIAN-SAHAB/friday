# Connecting Google Calendar

Friday talks to Google Calendar through Google's official API using **your own** OAuth client.
No third-party service is involved, and your token stays in `secrets/` on this PC (gitignored).
This takes about 10 minutes, once.

## 1. Create a Google Cloud project

1. Open <https://console.cloud.google.com/> and sign in with the Google account whose calendar
   Friday should use.
2. Top bar → project picker → **New project** → name it `Friday` → **Create**, then select it.

## 2. Enable the Calendar API

**APIs & Services → Library** → search **Google Calendar API** → **Enable**.

## 3. Configure the consent screen

**APIs & Services → OAuth consent screen** (may be called **Google Auth Platform**):

1. User type: **External** → Create.
2. App name `Friday`, your email as support and developer contact → Save.
3. **Scopes**: you can skip adding scopes here; Friday requests them at sign-in.
4. **Test users / Audience**: add **your own Gmail address**. While the app is in *Testing*
   status, only listed test users can sign in. (Leave it in Testing; there's no need to publish.)

## 4. Create the OAuth client

**APIs & Services → Credentials → Create credentials → OAuth client ID**

- Application type: **Desktop app**
- Name: `Friday desktop`
- **Create** → **Download JSON**

Rename the downloaded file to `credentials.json` and move it to:

```
D:\Friday\secrets\credentials.json
```

Never commit or share this file. It's already in `.gitignore`.

## 5. Connect

In the HUD's **CALENDAR** panel, click **CONNECT GOOGLE CALENDAR**. Your browser opens
Google's sign-in page:

1. Choose your account.
2. Google warns **"Google hasn't verified this app"**. That's expected for your own
   unpublished app: click **Continue**.
3. Allow the two permissions:
   - *See, edit, share, and permanently delete all the calendars you can access* is how Google
     words `calendar.events` (create/move/delete events). Friday asks before moving or deleting.
   - *See and download any calendar you can access* (`calendar.readonly`, used to read events).
4. The tab says "Friday is now connected". Close it.

`secrets/token.json` is created, and Friday's calendar tools appear immediately.

## Using it

- "What's on my calendar today?" / "How does my week look?"
- "Schedule a dentist appointment Friday at 3pm for 30 minutes"
- "Find me a free hour tomorrow"
- "Move the dentist to 5pm" / "Cancel the team sync" (both ask for confirmation)

Friday also analyses your schedule (conflicts, back-to-back meetings, days without focus time),
and includes it in reflections and the daily briefing. Working hours and thresholds are in
`config.yaml` under `calendar:`.

## Troubleshooting

| Problem | Fix |
|---|---|
| `Access blocked: … has not completed the Google verification process` | Add your Gmail as a **test user** (step 3.4). |
| `redirect_uri_mismatch` | The client must be type **Desktop app**, not Web application. |
| "Google sign-in expired or was revoked" | Click **CONNECT** again. Refresh tokens of apps in *Testing* status expire after 7 days; that's Google's rule. |
| Disconnect | `POST /api/calendar/disconnect` or delete `secrets/token.json`. To fully revoke, visit <https://myaccount.google.com/permissions>. |
