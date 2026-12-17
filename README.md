# DevPilot

A personal business operating system for one freelance developer: find leads, research them, draft outreach,
handle replies safely, price work, deliver projects and track money.

**Rule the whole app is built around:** DevPilot may research, draft, organise and recommend.
You decide prices, scope, deadlines, contracts, discounts and payments. Nothing is sent or promised without you,
except routine replies you have explicitly allowed, and only after they pass every safety check.

## Run it locally (Windows)

You need Python 3.12+ and Node 20+.

**1. Backend** (FastAPI on port 8000)

```powershell
cd backend
py -3.13 -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
copy .env.example .env      # then put a long random value in DEVPILOT_SECRET_KEY
.venv\Scripts\python -m uvicorn app.main:app --port 8000
```

**2. Frontend** (Next.js on port 3000)

```powershell
cd frontend
npm install
npm run dev
```

Open http://localhost:3000. The first visit asks you to create your owner account.

Or double-click `start-devpilot.cmd` to launch both.

## What's where

| Page | What it does |
|---|---|
| Overview | What needs you, the four numbers that matter, weekly activity, pipeline, recent events |
| Needs you | Every draft email, escalated reply and quote waiting for your decision |
| Leads | Add or import (CSV), check websites, explainable 0–100 score, draft first email |
| Outreach | All first emails and follow-ups by stage; copy and mark sent if Gmail isn't connected |
| Conversations | Threads with the AI's classification, safety checks and suggested reply |
| Pricing | Brief, then line items with hours, then competitive / recommended / premium; you approve the price |
| Projects | Requirements, build plan, quality and launch; invoices per project |
| Money | Invoices (draft, sent, paid) and expenses |
| Analytics | Funnel, reply and win rates, paid vs spent, reply types, AI spend |
| Settings | AI provider switch (Off / OpenAI / Gemini), reply rules, Gmail, Telegram, 2FA, backups |

## Find clients (Autopilot)

**Find clients** runs the whole pipeline: find, research, score, draft. You approve the drafts.

Sources, all free and public:

- **DefiLlama:** crypto protocols listed recently, filtered by maximum TVL
- **Hacker News "Who is hiring":** this month's posts matching your keywords (crypto, web3, solidity…)
- **Show HN:** recent launches mentioning a waitlist or early access
- **DEX Screener:** new tokens and meme coins whose teams just paid for a token profile or a boost, so they have a
  marketing budget. Tokens with no website, or a weak one, are pitched a landing page, dapp or bot. Tokens below your
  minimum liquidity (default $10,000) are skipped.
- **Job boards:** Remote OK, Remotive and We Work Remotely posts matching your **job keywords**. By default only
  contract or freelance roles and crypto/web3 jobs are kept. Each job gets a drafted application and a link to the
  post; you apply on their page.
- **Local businesses:** see below
- **Pasted websites:** for example from X searches like "join the waitlist"

**Find everything** runs every source at once. **Ticked sources only** runs the ones you ticked.

How it works:

- Research spots waitlists without referral loops, crypto projects without an app or docs, and the usual site problems.
- It finds a contact email on the Contact or About pages and picks up X, Telegram and Discord links.
- Qualified leads with an email get a first-email draft. **Needs you, Approve all** sends them in one tap, within your daily send cap.
- Leads with no email get a **Write a DM** button. You send DMs yourself, because X and Telegram ban automated DMs.
- Job leads get a **Job application** draft and an **Open the job post** button.
- Switch on **Run automatically** and choose once, twice or four times a day (UTC). A summary goes to Notifications and
  Telegram.
- Sources take turns filling the "new leads per run" limit, so one big source can't crowd out the others.

### Local businesses on the map

On **Find clients, Local businesses on the map**, pick a business type and an area, for example
"Restaurants, Lekki, Lagos". The crosshair button fills in your current location.

- **Automatic:** list your areas (one per line) and tick business types under **Search automatically**. Every
  Autopilot run searches the next few area and type pairs, so over a few days it covers all of them without you typing.
- **Busy servers:** the free OpenStreetMap servers are often busy, especially from cloud hosts. DevPilot tries four
  servers, then a smaller circle, before giving up. For reliable results, add a Google Places key.

- **Data source:** OpenStreetMap is free with no key. If you save a **Google Places API key**, DevPilot uses Google Maps
  data instead, with ratings and review counts. Google needs a billing account; check Google's pricing page for the
  free monthly allowance.
- **What it does with results:** businesses with **no website** come first and score highest, with a bonus for many
  Google reviews. Those with a website get the normal site check.
- **Reaching them:** each lead shows its phone number, address and map link. **Reach them directly** writes a
  **call script**, a **WhatsApp or text message**, or a **social DM**, which you call or send yourself.
- **Rules:** DevPilot never scrapes Google Maps pages; it only uses the official APIs.

## How replies stay safe

The AI only **classifies** an incoming email and **drafts** a reply. Plain code in
`backend/app/services/policy.py` decides whether it can be sent automatically. A reply goes out on its own only if
**all** of these pass:

- auto-send is switched on in Settings
- the reply type is on your routine list (acknowledgement, thank-you, portfolio request, call booking)
- it is not a hard-stop topic: pricing, scope, deadlines, contracts, payment or "other"
- the AI's confidence is above your threshold
- the client's email doesn't mention money, dates, contracts, NDAs or urgency
- the draft contains no prices, durations, dates or promises
- every link in the draft is one of your portfolio links or your booking link
- the email has no attachments
- there haven't already been two automatic replies in a row

Unsubscribe requests add the address to a suppression list. DevPilot will never email it again.
Emails and web pages are wrapped as untrusted data before any AI sees them.

## AI providers

Set up in **Settings, AI provider**. Paste an OpenAI and/or Gemini key, click **Save and test**, and pick which one is
active. Model names and per-token prices are editable, so copy the current values from each provider's pricing page.
Daily and monthly spend caps stop AI calls when reached; everything keeps working on templates and keyword rules.

## Gmail

Settings, Gmail walks you through creating an OAuth client. Important: set the consent screen's publishing status
to **In production**. In "Testing" mode Google expires the connection every 7 days. The redirect URI is
`http://localhost:3000/api/gmail/callback`.

Background jobs (reply sync every 5 minutes, follow-up drafts hourly, held-back sends every 15 minutes) run only
while the backend is running.

## Deploy (always-on, use it from any device)

DevPilot ships as one Docker container. Next.js serves the app on the public port and proxies `/api` to FastAPI
inside the container. The database, the generated secret key and the daily backups live on a volume mounted at `/data`.

**Free: Render + Neon** (no credit card)

Render's free web service has no persistent disk, so the data goes in a free Neon PostgreSQL database.

1. On neon.tech, sign up with GitHub and create a project. Copy the **connection string**
   (`postgresql://...neon.tech/neondb?sslmode=require`).
2. On render.com, sign up with GitHub, then choose New, Blueprint and pick this repository. Render reads `render.yaml`
   and asks for:
   - `DEVPILOT_DATABASE_URL`: the Neon connection string
   - `DEVPILOT_SETUP_CODE`: any long random text; the setup page asks for it
3. Wait for the first build (5 to 15 minutes). Open `https://<name>.onrender.com`, enter the setup code and create your account.

Free-tier limits: the service sleeps after 15 minutes without visits and takes about a minute to wake. While it's asleep,
Gmail sync and follow-ups don't run. To keep it awake, add a free monitor on cron-job.org or UptimeRobot that opens
`https://<name>.onrender.com/api/health` every 10 minutes. The free 750 hours a month covers one service running all
the time. Backups come from Neon (Branches, restore), not from the in-app backup button.

**Railway** (paid, about $5/month: persistent volume, never sleeps)

1. Put this folder in a **private** GitHub repository.
2. On railway.com: New Project, then Deploy from GitHub repo, then pick the repo. It finds `Dockerfile` and `railway.json`.
3. In the service, open **Settings, Networking, Generate Domain**. The start script reads `RAILWAY_PUBLIC_DOMAIN`, so
   cookies, CORS and the Gmail callback use that address automatically.
4. Right-click the service, choose **Attach Volume**, and set the mount path to `/data`. Without it, data is lost on
   every redeploy.
5. In **Variables**, add `DEVPILOT_SETUP_CODE` with a long random value. The setup page asks for it, so only you can create
   the owner account. Then open the domain and set up your account.

Optional variables: `DEVPILOT_SECRET_KEY` (otherwise one is generated and stored in `/data/.secret_key`),
`DEVPILOT_PUBLIC_URL` (if you add a custom domain), and `DEVPILOT_DATABASE_URL` (a `postgres://` URL from Railway Postgres;
otherwise SQLite on the volume, which is plenty for one owner).

After deploying, set the Gmail OAuth redirect URI to `https://<your-domain>/api/gmail/callback`.

**Operations**

- Health: `GET /api/health` checks the database and the scheduler. Railway restarts the container if it fails.
- Backups: automatic every day at 03:00 UTC (14 kept), plus **Settings, Backups** on demand. All are stored in `/data/backups`.
- Background job failures appear as warnings in Notifications, and on Telegram if it's connected.
- The API is rate-limited per client: 600 reads and 120 writes per minute. Login also locks out after 5 wrong passwords.
- Every consequential action (sends, approvals, price decisions, change requests) is in the audit log.

## Tests

```powershell
cd backend
.venv\Scripts\python -m pytest -q
```

The suite covers the v1 acceptance criteria: sign-in and lockout, 2FA, profile and portfolio, lead dedupe and
research, approval before outreach, opt-out suppression, reply escalation rules, quote approval to project, notifications,
the AI provider switch and budget caps, and backups.
