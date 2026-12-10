"""Phone + web server for the voice agents.

Phone: point a Twilio number's "A call comes in" webhook at
    https://<your-host>/twilio/real_estate/voice      (or /home_services/voice)
Twilio does the speech-to-text (<Gather input="speech">) and text-to-speech
(<Say> with Amazon Polly neural voices), this server runs the dialog.

Web: open http://localhost:8000 for the in-browser voice demo, which talks to
/api/... (or runs fully client-side when hosted as a static page).

Every finished call is appended to leads.jsonl and, if LEAD_WEBHOOK_URL is set,
POSTed there as JSON (Zapier, Make, n8n, HubSpot workflow, Slack, etc.).
"""
import json
import os
import time
import uuid
from xml.sax.saxutils import escape

import httpx
from fastapi import FastAPI, Form, HTTPException, Request
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel

from voice_agents.engine import Session, list_agents, load_spec
from voice_agents.llm import make_openai_extractor

BASE = os.path.dirname(os.path.abspath(__file__))
LEADS_FILE = os.getenv("LEADS_FILE", os.path.join(BASE, "leads.jsonl"))
TRANSFER_NUMBER = os.getenv("TRANSFER_NUMBER")       # e.g. +15125550100, used for "talk to a human"
LEAD_WEBHOOK_URL = os.getenv("LEAD_WEBHOOK_URL")
MAX_SILENCES = 2

app = FastAPI(title="Voice AI Agents")
SESSIONS = {}   # call_sid / web session id -> {"session": Session, "silences": int}
LLM = make_openai_extractor()


def new_session(agent_id):
    if agent_id not in list_agents():
        raise HTTPException(404, "unknown agent")
    return Session(load_spec(agent_id), llm_extract=LLM)


def save_lead(session, call_id, channel):
    record = session.lead_record()
    record.update({"call_id": call_id, "channel": channel, "ts": int(time.time())})
    with open(LEADS_FILE, "a", encoding="utf-8") as f:
        f.write(json.dumps(record) + "\n")
    if LEAD_WEBHOOK_URL:
        try:
            httpx.post(LEAD_WEBHOOK_URL, json=record, timeout=5)
        except Exception:
            pass
    return record


# ---------------------------------------------------------------- Twilio ----
def twiml(session, text, agent_id, done=False, action=None):
    voice = session.spec["voice"]
    say = '<Say voice="%s" language="%s">%s</Say>' % (
        voice["twilio_voice"], voice["lang"], escape(text))
    if done:
        tail = ""
        if action == "transfer" and TRANSFER_NUMBER:
            tail = "<Dial>%s</Dial>" % escape(TRANSFER_NUMBER)
        return "<?xml version=\"1.0\" encoding=\"UTF-8\"?><Response>%s%s<Hangup/></Response>" % (say, tail)
    action_url = "/twilio/%s/gather" % agent_id
    return (
        "<?xml version=\"1.0\" encoding=\"UTF-8\"?><Response>"
        '<Gather input="speech" action="%s" method="POST" speechTimeout="auto" '
        'speechModel="phone_call" enhanced="true" language="%s">%s</Gather>'
        '<Redirect method="POST">%s?silence=1</Redirect></Response>'
    ) % (action_url, voice["lang"], say, action_url)


def xml(body):
    return Response(content=body, media_type="application/xml")


@app.post("/twilio/{agent_id}/voice")
async def twilio_voice(agent_id: str, CallSid: str = Form(...)):
    session = new_session(agent_id)
    SESSIONS[CallSid] = {"session": session, "silences": 0}
    r = session.start()
    return xml(twiml(session, r["reply"], agent_id))


@app.post("/twilio/{agent_id}/gather")
async def twilio_gather(agent_id: str, request: Request, silence: int = 0):
    form = await request.form()
    sid = form.get("CallSid")
    entry = SESSIONS.get(sid)
    if entry is None:                     # server restarted mid-call: start fresh
        return await twilio_voice(agent_id, CallSid=sid)
    session = entry["session"]
    speech = (form.get("SpeechResult") or "").strip()

    if silence or not speech:
        entry["silences"] += 1
        if entry["silences"] > MAX_SILENCES:
            session.action = "no_response"
            save_lead(session, sid, "phone")
            SESSIONS.pop(sid, None)
            return xml(twiml(session, "I'll let you go for now. Call back any time. Goodbye!", agent_id, done=True))
        return xml(twiml(session, "Are you still there? " + session.last_reply, agent_id))

    entry["silences"] = 0
    r = session.handle(speech)
    if r["done"]:
        save_lead(session, sid, "phone")
        SESSIONS.pop(sid, None)
    return xml(twiml(session, r["reply"], agent_id, done=r["done"], action=r["action"]))


@app.post("/twilio/status")
async def twilio_status(request: Request):
    """Optional status callback: saves partial leads when a caller hangs up early."""
    form = await request.form()
    entry = SESSIONS.pop(form.get("CallSid"), None)
    if entry and entry["session"].data:
        entry["session"].action = entry["session"].action or "caller_hung_up"
        save_lead(entry["session"], form.get("CallSid"), "phone")
    return {"ok": True}


# ------------------------------------------------------------------- Web ----
class Turn(BaseModel):
    session_id: str
    text: str


@app.get("/api/agents")
def api_agents():
    return [{k: load_spec(a)[k] for k in ("id", "agent_name", "business", "title", "tagline")} for a in list_agents()]


@app.post("/api/{agent_id}/start")
def api_start(agent_id: str):
    session = new_session(agent_id)
    sid = uuid.uuid4().hex
    SESSIONS[sid] = {"session": session, "silences": 0}
    return {"session_id": sid, **session.start()}


@app.post("/api/turn")
def api_turn(turn: Turn):
    entry = SESSIONS.get(turn.session_id)
    if entry is None:
        raise HTTPException(404, "session expired")
    r = entry["session"].handle(turn.text)
    if r["done"]:
        r["lead"] = save_lead(entry["session"], turn.session_id, "web")
        SESSIONS.pop(turn.session_id, None)
    return r


@app.get("/agents/{agent_id}.json")
def agent_spec(agent_id: str):
    return load_spec(agent_id)


@app.get("/")
def index():
    from build import build_html
    return Response(content=build_html(), media_type="text/html")


@app.get("/engine.js")
def engine_js():
    return FileResponse(os.path.join(BASE, "web", "engine.js"), media_type="application/javascript")


@app.get("/health")
def health():
    return {"ok": True, "agents": list_agents(), "llm_fallback": LLM is not None}
