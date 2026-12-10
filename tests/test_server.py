import json
import xml.etree.ElementTree as ET

import pytest
from fastapi.testclient import TestClient

import server


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(server, "LEADS_FILE", str(tmp_path / "leads.jsonl"))
    monkeypatch.setattr(server, "LLM", None)
    server.SESSIONS.clear()
    return TestClient(server.app)


def parse(resp):
    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith("application/xml")
    return ET.fromstring(resp.text)


def say_text(root):
    return " ".join(e.text or "" for e in root.iter("Say"))


def call(client, agent, sid, turns):
    root = parse(client.post("/twilio/%s/voice" % agent, data={"CallSid": sid}))
    out = [root]
    for t in turns:
        root = parse(client.post("/twilio/%s/gather" % agent, data={"CallSid": sid, "SpeechResult": t}))
        out.append(root)
    return out


def test_twilio_greeting_is_valid_twiml(client):
    root = parse(client.post("/twilio/real_estate/voice", data={"CallSid": "CA1"}))
    g = root.find("Gather")
    assert g is not None and g.get("input") == "speech"
    assert g.get("action") == "/twilio/real_estate/gather"
    assert g.find("Say").get("voice") == "Polly.Joanna-Neural"
    assert "Skyline Realty" in say_text(root)
    assert root.find("Redirect") is not None


def test_full_phone_call_saves_lead(client):
    turns = ["Hi, I'm John Carter and I'm looking to buy a house", "Austin", "450k", "asap",
             "yes", "5125550198", "yes"]
    roots = call(client, "real_estate", "CA2", turns)
    last = roots[-1]
    assert last.find("Hangup") is not None and last.find("Gather") is None
    assert "priority" in say_text(last)
    lead = json.loads(open(server.LEADS_FILE).read().strip())
    assert lead["call_id"] == "CA2" and lead["channel"] == "phone"
    assert lead["outcome"]["tier"] == "hot"
    assert lead["fields"]["phone"] == "(512) 555-0198"
    assert "CA2" not in server.SESSIONS


def test_xml_escaping(client):
    roots = call(client, "home_services", "CA3", ["drain clogged", "no", "Tom & Jerry <test>"])
    assert "Tom" in say_text(roots[-1])          # parsed fine, no broken XML


def test_silence_reprompts_then_hangs_up(client):
    call(client, "home_services", "CA4", [])
    for i in range(2):
        root = parse(client.post("/twilio/home_services/gather?silence=1", data={"CallSid": "CA4"}))
        assert "still there" in say_text(root)
    root = parse(client.post("/twilio/home_services/gather?silence=1", data={"CallSid": "CA4"}))
    assert root.find("Hangup") is not None
    assert json.loads(open(server.LEADS_FILE).read())["action"] == "no_response"


def test_transfer_dials_human(client, monkeypatch):
    monkeypatch.setattr(server, "TRANSFER_NUMBER", "+15125550100")
    roots = call(client, "home_services", "CA5", ["can I talk to a real person"])
    assert roots[-1].find("Dial").text == "+15125550100"


def test_gas_emergency_hangs_up_with_safety_message(client):
    roots = call(client, "home_services", "CA6", ["I smell gas"])
    assert "911" in say_text(roots[-1]) and roots[-1].find("Hangup") is not None


def test_unknown_call_restarts(client):
    root = parse(client.post("/twilio/real_estate/gather", data={"CallSid": "NEW", "SpeechResult": "hello"}))
    assert "Skyline Realty" in say_text(root)


def test_status_callback_saves_partial_lead(client):
    call(client, "real_estate", "CA7", ["I'm Dana and I want to sell"])
    client.post("/twilio/status", data={"CallSid": "CA7", "CallStatus": "completed"})
    lead = json.loads(open(server.LEADS_FILE).read())
    assert lead["action"] == "caller_hung_up" and lead["fields"]["intent"] == "selling"


def test_unknown_agent_404(client):
    assert client.post("/twilio/nope/voice", data={"CallSid": "X"}).status_code == 404


def test_webhook_receives_lead(client, monkeypatch):
    sent = []
    monkeypatch.setattr(server, "LEAD_WEBHOOK_URL", "https://hooks.example.com/lead")
    monkeypatch.setattr(server.httpx, "post", lambda url, json, timeout: sent.append((url, json)))
    call(client, "home_services", "CA8", ["pipe burst", "Maria", "42 Elm St", "2145557788", "yes"])
    assert sent and sent[0][0] == "https://hooks.example.com/lead"
    assert sent[0][1]["outcome"]["key"] == "emergency"


def test_web_api_roundtrip(client):
    agents = client.get("/api/agents").json()
    assert {a["id"] for a in agents} == {"real_estate", "home_services"}
    start = client.post("/api/home_services/start").json()
    sid = start["session_id"]
    for t in ["AC tune-up", "no rush", "Tom", "10 Oak Ave", "friday", "2145550000"]:
        r = client.post("/api/turn", json={"session_id": sid, "text": t}).json()
    assert r["state"] == "confirm"
    r = client.post("/api/turn", json={"session_id": sid, "text": "yes"}).json()
    assert r["done"] and r["lead"]["channel"] == "web"
    assert client.post("/api/turn", json={"session_id": sid, "text": "hi"}).status_code == 404


def test_index_and_health(client):
    html = client.get("/").text
    assert "VoiceAgentEngine" in html and "/*SPECS*/" not in html
    assert client.get("/health").json()["agents"] == ["home_services", "real_estate"]
