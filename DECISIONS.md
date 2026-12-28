Design Decisions

Who uses this

Aria has two kinds of users. The first is Aura Skincare shoppers, who call in from the browser without logging in. They want to check an order, ask about returns or shipping, cancel something, or get a human. Most of them mix English, Hindi, and Hinglish without thinking about it, so Aria has to cope with pauses and mid-call language switches.

The second is support managers. They change Aria's voice, tone, speed, and promo notes (even mid-call), read the structured call record after a hang-up, and use the Manager Dashboard to find calls that were escalated or never resolved.

Key choices and what I rejected

1. My own Deepgram + Groq + Cartesia pipeline, not an all-in-one voice platform
I looked at Vapi and OpenAI's Realtime API and decided against both. They're quicker to set up, but I wanted control over Hinglish turn detection, latency timings for each hop, and tool guards written in Python. So I connected Deepgram Nova-3, Groq (`openai/gpt-oss-120b`, falling back to `openai/gpt-oss-20b`), and Cartesia (`sonic-3.6`) over a FastAPI WebSocket.

Cartesia wasn't my first pick for TTS. I started with Sarvam (`bulbul:v4-flash`) because it's built for Indian languages, but two separate keys from my account kept returning `403 invalid_api_key_error`. It happened on `v4-flash`, `v3`, `v2`, and even their translate endpoint, and I got the same response when I sent no key at all. I didn't want to spend assignment time waiting on support, so I moved to Cartesia `sonic-3.6` on `/tts/bytes`. First audio comes back in roughly 60 to 180 ms, and it handles English, Hindi, and Hinglish cleanly across four Indian voices.

Turn detection needed work too. Deepgram's built-in 400 ms endpointing didn't fire reliably on Hindi or on long utterances. One Hindi test turn took 2.34 s, and 1.62 s of that was just waiting on Deepgram. Longer sentences took 2.3 to 2.7 s. I added a server-side check that sends Deepgram's `Finalize` message after 0.5 s of silence and uses word timestamps to drop late duplicate finals. Tested turns came down to 1.10 to 1.48 s. The catch is that I tuned the thresholds mostly on clean synthetic audio, so a noisy room might need `ENDPOINT_MIN_RMS` or `LOCAL_ENDPOINT_MS` raised a little.

2. Changing speed in the browser, not with Cartesia's speed control
The slider runs from 0.7x to 1.3x, and you should be able to hear the difference. I wired it to Cartesia's API first and checked that the value really was going out in the request. It barely mattered: on full sentences, `sonic-3.6` came out only about 3% shorter at 1.3x and 8% longer at 0.7x.

So Cartesia now always runs at `1.0`, and the browser changes the speed using `HTMLAudioElement` with `preservesPitch = true`. At `1.0x`, raw PCM still streams straight away with no added delay. At any other speed, the browser buffers each finished sentence into a WAV clip and then plays it. The speed change is now obvious and Aria's pitch stays the same, but the first word arrives roughly 0.3 s later at those settings. That wait happens in the browser, so the server's latency number doesn't include it.

3. Rules enforced in Python and SQLite, not just in the prompt

I don't trust a prompt alone to protect account changes, so all the order and verification rules live in `backend/app/tools.py`:
- `get_order_details` checks `phone_last4` in code before it returns anything. It also normalizes spoken order IDs ("o r d one zero three", Hindi number words, Devanagari digits) and locks an order after 3 wrong attempts in the same call.
- `cancel_order` checks the phone digits and requires `customer_confirmed=True`. It then checks that Aria's previous reply actually repeated the order ID and that the caller gave a clear yes in English, Hindi, or Hinglish. The order must also have `status == "Processing"`, which is checked in Python and again in the SQLite `UPDATE` query.
- Post-call JSON records follow the same idea. `tools_used`, `handed_off_to_human`, `customer_verified`, `voice_settings`, and the `ESCALATED` status come straight from session state. Groq only fills in intent, order ID, language, sentiment, summary, and `RESOLVED`/`UNRESOLVED`, and there are deterministic fallbacks if the API fails. Extraction tries `gpt-oss-20b` first so it doesn't use up the main model's rate limit.

What broke and how I caught it

The worst bug turned the whole app into a blank white screen in Chrome. The Vite build and ESLint both passed, so neither gave me any warning. I only found it because I'd opened the Manager Dashboard in headless Chrome to check the chart layout and saw `destroy is not a function` in the console. The cause was an auto-scroll `useEffect` in `Transcript.jsx` that directly returned the result of `scrollIntoView()`. In that Chrome version the result was a Promise, and React tried to call it as a cleanup function. Putting braces around the call fixed all three tabs.

Early scripted conversations also showed the LLM doing three things it shouldn't. Aria told a caller "We currently ship only within India", which isn't in the policies. It answered a Hindi question in English after a tool lookup. And it handed a caller to a human unprompted, right after correctly refusing a return. I tightened those rules in the prompt and added romanized Hinglish checks, and the re-runs came back clean.

One small quirk to know about: Deepgram once heard a caller's "Hi" as "Hai", so an English call was saved with the language tagged as Hinglish.

What breaks first at 50 concurrent calls

-Cartesia's concurrency cap: My current plan allows 2 TTS requests at a time. A third parallel request got a 429 in testing, so I capped concurrency at 2 with a brief retry. With 50 calls at once, speech would stall or fail immediately unless the plan is upgraded.

-Groq's free-tier token limit: Each turn sends around 1,350 tokens of system prompt and tool definitions, and a turn that uses a tool makes two LLM calls back to back. The free cap is 8,000 tokens per minute per model, and just a few automated test calls in a row used up both models in under a minute. A real demo or a load spike needs the paid tier, plus tighter prompt caching and trimming.

-SQLite and local state: With 50 calls saving records and updating orders together, a single SQLite file would hit write locks. On Render's free tier, the local DB file also resets on every redeploy unless it's on a persistent disk. Next I'd move to Postgres and take session state out of the server process, since right now one Uvicorn worker holds all the open audio and WebSocket state.