# Aria: Aura Skincare AI Voice Support Agent

**Live app:** _coming soon (add the deployed link here)_

Aria is a real-time voice support agent for **Aura Skincare**. Customers talk to her in the
browser in **English, Hindi or Hinglish**, with no push-to-talk. She answers strictly from
Aura's policies, looks up and cancels orders after verifying the caller, hands difficult cases
to a human, and writes a structured record of every call for the support manager.

## What it does

- **Hands-free voice calls** over a WebSocket. Typical turn: about 1.1–1.5 s from the end of
  the caller's speech to Aria's first audio.
- **Barge-in:** talk over Aria and she stops immediately. Quiet background noise is ignored.
- **Silence handling:** after 12 s of silence Aria checks in once; after another 12 s she ends
  the call politely.
- **Verified tools:** `get_order_details`, `cancel_order` and `transfer_to_human`. Order rules
  are enforced in Python, not just in the prompt:
  - phone last-4 must match;
  - only *Processing* orders can be cancelled;
  - cancelling needs Aria to repeat the order ID and the customer to say a clear yes.
- **Brand guardrails:**
  - policy-only answers;
  - off-topic questions are redirected;
  - no medical advice;
  - policies always override the manager's Custom Instructions.
- **Voice Control Panel:** speed, tone, voice (with preview), language, reply length and
  Custom Instructions. All of them apply mid-call from Aria's next reply.
- **Post-call records:** a structured JSON record, full transcript and tool log, saved to SQLite.
- **Call History** and a **Manager Dashboard** (see below).

## Try it

1. Open the app and click **Start Call** (allow the microphone; headphones work best).
2. Pick an order from the **Test Helper** panel below the call. It lists all mock orders with
   the phone digits needed to verify:

   | Order | Customer | Phone last 4 | Status | Good test |
   |---|---|---|---|---|
   | ORD-101 | Priya Sharma | 4321 | Out for Delivery | Track it ("where is my order?") |
   | ORD-102 | Rahul Verma | 8890 | Delivered 14 days ago | Return request: refused (past 7 days) |
   | ORD-103 | Ananya Patel | 1177 | Processing | Cancel it: Aria confirms, then cancels |
   | ORD-104 | Karan Mehta | 5602 | Delivered 3 days ago | Try wrong digits: no details shared |
   | ORD-105 | Sneha Iyer | 7345 | Shipped | Cancel: refused, can refuse at the door |
   | ORD-106 | Imran Khan | 2468 | Delivered yesterday | "It arrived broken": human handoff |

3. Also try:
   - an off-topic question ("What's the capital of France?");
   - Hindi or Hinglish;
   - interrupting Aria mid-sentence;
   - changing tone or speed during the call.
4. End the call to see its **Call Record**, then open **Call History** and **Manager Dashboard**.
   **Reset Demo Data** restores the six orders. It never deletes call history.

## Architecture

```mermaid
flowchart LR
    subgraph Browser["Browser (React + Vite)"]
        Mic["Mic → AudioWorklet<br/>16 kHz PCM"]
        Spk["Speaker<br/>audio queue"]
        UI["Live Call · Call History<br/>Manager Dashboard"]
    end
    subgraph Server["FastAPI backend"]
        WS["/ws/call<br/>CallSession"]
        REST["REST /api/*"]
        Tools["Tools<br/>(rules in code)"]
    end
    DG["Deepgram Nova-3<br/>streaming STT"]
    GQ["Groq gpt-oss-120b<br/>(fallback 20b)"]
    CA["Cartesia Sonic 3.6<br/>TTS"]
    DB[("SQLite<br/>orders · calls")]

    Mic -- "PCM over WebSocket" --> WS
    WS -- "audio chunks + events" --> Spk
    UI <--> REST
    WS <--> DG
    WS <--> GQ
    WS <--> CA
    WS --> Tools --> DB
    REST <--> DB
```

**One turn:**
1. Mic audio streams to Deepgram.
2. The end of speech is detected by Deepgram's endpointing, plus a local check after 0.5 s
   of quiet, which sends Deepgram `Finalize`.
3. Groq streams the reply, calling tools if needed.
4. Each sentence goes to Cartesia as soon as it's complete.
5. PCM audio streams back to the browser.

API keys stay on the server, and the browser only talks to FastAPI.

## Run locally

Requirements: Python 3.12+, Node 22+, and API keys for **Deepgram**, **Groq** and **Cartesia**.

```bash
# 1. Secrets (project root)
cp .env.example .env          # then fill in DEEPGRAM_API_KEY, GROQ_API_KEY, CARTESIA_API_KEY

# 2. Backend
cd backend
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/uvicorn app.main:app --reload --port 8000

# 3. Frontend (new terminal)
cd frontend
npm install
npm run dev                   # http://localhost:5173 (proxies /api and /ws to :8000)
```

The SQLite database (`backend/aura.db`) is created and seeded with the six orders on first start.
Check `http://localhost:8000/api/health`: `missing_keys` should be empty.

## Deploy

**Backend (Render):** *New → Blueprint* and pick this repo. `render.yaml` builds `backend/Dockerfile`.
- Set `DEEPGRAM_API_KEY`, `GROQ_API_KEY`, `CARTESIA_API_KEY` and `ALLOWED_ORIGINS` (your
  frontend URL) in the dashboard.
- On Railway, use `backend/` as the root directory; the Dockerfile and `Procfile` both serve
  on `$PORT`.

**Frontend (Vercel or Netlify):** use `frontend/` as the root directory, build with
`npm run build`, and serve `dist/`. Set these at build time (see `frontend/.env.example`):

```
VITE_API_URL=https://your-backend.onrender.com
VITE_WS_URL=wss://your-backend.onrender.com     # optional, derived from VITE_API_URL
```

`ALLOWED_ORIGINS` defaults to `*`. Set it in production: it controls CORS **and** which sites
may open voice calls, so other websites can't spend your API credits.

## Option A: Manager Dashboard

The dashboard is built for **Aura Skincare support managers**. It shows:
- resolution rate and human-handoff rate;
- average response latency;
- top call reasons, plus language and sentiment breakdowns;
- a **Calls Needing Follow-Up** queue of every escalated or unresolved call, each opening the
  full record and transcript.

We chose it because a voice agent is only trustworthy if someone can see what it did. This
turns hundreds of individual calls into a short list of what needs a human today. It's also
built on the structured call records the agent already produces.

## Configuration

| Variable | Where | Purpose |
|---|---|---|
| `DEEPGRAM_API_KEY`, `GROQ_API_KEY`, `CARTESIA_API_KEY` | backend | Provider keys (required) |
| `ALLOWED_ORIGINS` | backend | Comma-separated frontend origins (default `*`) |
| `DATABASE_PATH` | backend | SQLite file location (default `backend/aura.db`) |
| `VITE_API_URL`, `VITE_WS_URL` | frontend build | Backend URLs in production |

Optional tuning variables (silence timeout, barge-in sensitivity, endpointing) are listed in `.env.example`.

## Known limitations

- **Groq free tier:** limited to 8,000 tokens per minute per model. Very fast back-and-forth
  can hit the limit; Aria waits and retries briefly, then apologises. Use Groq's Dev tier for
  busy demos.
- **Render free plan:** its filesystem is temporary, so call history resets on each deploy.
  Attach a disk and set `DATABASE_PATH` to keep it.
- **Speed setting:** applied in the browser with pitch-preserving playback, because Cartesia's
  own speed control is barely audible. At speeds other than 1.0×, each reply starts about
  0.3 s later.
- **Speakers:** use headphones. With speakers, Aria can hear herself, although echo
  cancellation and the barge-in noise filter reduce this.
