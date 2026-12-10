<p align="center">
  <img src="docs/images/banner.svg" alt="Voice AI Agents" width="100%">
</p>

<p align="center">
  <a href="https://durga1111dec-ship-it.github.io/voice-ai-agents/"><img alt="Live demo" src="https://img.shields.io/badge/demo-live-2bc5b4?style=for-the-badge"></a>
  <a href="https://github.com/durga1111dec-ship-it/voice-ai-agents/actions/workflows/tests.yml"><img alt="Tests" src="https://img.shields.io/github/actions/workflow/status/durga1111dec-ship-it/voice-ai-agents/tests.yml?branch=main&label=tests&style=for-the-badge"></a>
  <img alt="Python" src="https://img.shields.io/badge/python-3.12-3776AB?style=for-the-badge&logo=python&logoColor=white">
  <img alt="FastAPI" src="https://img.shields.io/badge/FastAPI-009688?style=for-the-badge&logo=fastapi&logoColor=white">
  <img alt="Twilio" src="https://img.shields.io/badge/Twilio-Voice-F22F46?style=for-the-badge&logo=twilio&logoColor=white">
  <img alt="License" src="https://img.shields.io/badge/license-MIT-7c8cff?style=for-the-badge">
</p>

<p align="center">
  <b>Phone agents that answer every call, qualify the caller, book the job and push the lead to your CRM — 24/7.</b><br>
  <a href="https://durga1111dec-ship-it.github.io/voice-ai-agents/">Try the live demo</a> ·
  <a href="#-connect-a-real-phone-number-twilio">Connect a phone number</a> ·
  <a href="#-hire-me">Hire me</a>
</p>

---

## 🎙️ The agents

| | Agent | What it does |
|---|---|---|
| 🏠 | **Ava**, Real Estate Lead Qualifier<br><sub>Skyline Realty</sub> | Finds out if the caller wants to buy, sell or rent, then the area, budget or home value, timeline, financing and callback number. Scores the lead **hot / warm / cold** and promises the right follow-up (a 15-minute callback for hot leads). |
| 🔧 | **Max**, Home Services Receptionist<br><sub>BrightFlow Plumbing & HVAC</sub> | Works out the service needed, **spots emergencies** and dispatches right away, books a time slot, quotes a price range, and gives a safety script for gas leaks. |

<table>
  <tr>
    <td width="66%"><img src="docs/images/real-estate-call.png" alt="Ava qualifying a buyer"></td>
    <td width="34%"><img src="docs/images/mobile.png" alt="Mobile view"></td>
  </tr>
  <tr>
    <td colspan="2"><img src="docs/images/home-services-emergency.png" alt="Max handling a burst pipe emergency"></td>
  </tr>
</table>

## ✨ What makes them production-ready

- **Callers can give several details at once.** "Hi, I'm John and I want to buy in Austin" fills the name and goal together, and the agent skips questions it no longer needs.
- **Built for speech.** Understands "five one two, double five…", "four hundred fifty thousand", "half a million", "2.5 million", "$2,000 a month" and filler words.
- **Branching questions.** Sellers aren't asked about budget or mortgage pre-approval, and emergencies skip scheduling.
- **Read-back and corrections.** "No, the budget is 550k" fixes the value in one turn, and "the timeline is wrong" re-asks just that question.
- **Never gets stuck.** It rephrases once, then notes the field for a human and moves on.
- **Global intents.** "Talk to a human" transfers the call (`<Dial>`), plus repeat, goodbye and the gas-leak safety exit.
- **Optional LLM fallback** (OpenAI). The LLM only turns a messy answer into a candidate value, which the same parsers then validate, so made-up data can't reach the CRM.
- **Lead delivery.** Every call is saved to `leads.jsonl` and POSTed to `LEAD_WEBHOOK_URL` (HubSpot, Zapier, Make, n8n, Sheets, Slack) with the transcript, lead score and skipped fields. Callers who hang up partway are saved as partial leads.
- **New agent = one JSON file.** Copy `agents/real_estate.json`, change the questions, keywords, scoring and outcomes, and it works on the phone and on the web.

## 🧭 How a call flows

```mermaid
flowchart LR
    A[📞 Caller] --> B[Twilio number<br/>speech-to-text]
    B -->|webhook| C[FastAPI server]
    C --> D{Agent engine}
    D -->|understood| E[Fill fields<br/>+ volunteered info]
    D -->|unclear| F[LLM fallback<br/>validated]
    F --> E
    E --> G[Next question /<br/>read-back]
    G -->|neural voice| B
    D -->|emergency · human · gas| H[Transfer / safety script]
    G -->|confirmed| I[Lead score + outcome]
    I --> J[(CRM webhook<br/>leads.jsonl)]
```

## 🚀 Run it

```bash
pip install -r requirements.txt
uvicorn server:app --port 8000        # web demo at http://localhost:8000
```

Docker: `docker build -t voice-agents . && docker run -p 8000:8000 --env-file .env voice-agents`

### 📞 Connect a real phone number (Twilio)

1. Expose the server publicly, for example with `ngrok http 8000`.
2. In Twilio, go to **Phone Numbers → your number → Voice → "A call comes in"** and set a webhook (HTTP POST) to
   `https://<host>/twilio/real_estate/voice` or `https://<host>/twilio/home_services/voice`.
3. Optional: set the Status Callback URL to `https://<host>/twilio/status` so early hang-ups are saved as partial leads.
4. Set `TRANSFER_NUMBER` and `LEAD_WEBHOOK_URL` (see `.env.example`), then call the number.

Twilio handles speech-to-text (`<Gather input="speech">`) and Amazon Polly neural voices. The engine doesn't depend on the voice platform, so the same agents can run on **Vapi, Retell, LiveKit or OpenAI Realtime** by swapping the transport layer.

## ✅ Tests

```bash
pip install -r requirements-dev.txt && playwright install chromium
python -m pytest -q
```

**66 tests**, run on every push by GitHub Actions:

- **Parsers:** phone numbers, money, names, yes/no, and choices where the most specific keyword wins.
- **11 full call scenarios:** hot buyer, seller correction, renter, one-step fix, transfer, fallback skip, emergency, tune-up booking, time change, gas leak, and repeat → human.
- **Twilio server:** valid TwiML, XML escaping, silence handling, transfer `<Dial>`, status callback, webhook and web API.
- **Engine parity:** the browser (JS) engine must produce exactly the same calls as the Python engine.
- **Headless Chromium:** typed call, demo button, safety exit, end call, mobile layout, voice adapter, and no JS errors.

## 🗂️ Project layout

```
agents/            agent specs (JSON): questions, keywords, scoring, outcomes
voice_agents/      engine.py (dialog) · parsing.py (speech parsers) · llm.py (optional fallback)
server.py          FastAPI: Twilio webhooks + web API + demo page
web/               demo UI + engine.js (browser port of the engine)
build.py           builds the single-file demo page
docs/              GitHub Pages demo + images
tests/             pytest + Playwright
```

## 💼 Hire me

I'm **Durga Kishor**, an Agentic AI engineer (LangGraph, RAG, multi-agent systems, voice agents). I build custom voice and chat agents for real estate, home services, clinics, agencies and any business that misses calls or leads.

[![LinkedIn](https://img.shields.io/badge/LinkedIn-durga1111-0A66C2?style=for-the-badge&logo=linkedin&logoColor=white)](https://www.linkedin.com/in/durga1111)

---

<sub>MIT License © 2026 Durga Kishor</sub>
