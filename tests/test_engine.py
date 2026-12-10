import json
import os

import pytest

from voice_agents import parsing as P
from voice_agents.engine import Session, load_spec

HERE = os.path.dirname(__file__)
SCENARIOS = json.load(open(os.path.join(HERE, "scenarios.json")))


def run(agent, turns, llm=None):
    s = Session(load_spec(agent), llm_extract=llm)
    s.start()
    r = None
    for t in turns:
        r = s.handle(t)
    return s, r


# ---------------------------------------------------------------- parsers ----
@pytest.mark.parametrize("text,expected", [
    ("five one two five five five zero one nine eight", "(512) 555-0198"),
    ("512-555-0198", "(512) 555-0198"),
    ("1 512 555 0198", "(512) 555-0198"),
    ("double two one five five five oh one two three", "(221) 555-0123"),
    ("my number is 2 1 4, 5 5 5, 7 7 8 8", "(214) 555-7788"),
    ("44 20 7946 0958", "+442079460958"),
    ("call me later", None),
    ("555 1234", None),
])
def test_phone(text, expected):
    assert P.parse_phone(P.normalize(text)) == expected


@pytest.mark.parametrize("text,expected", [
    ("about four hundred fifty thousand", 450000),
    ("$450,000", 450000),
    ("450k", 450000),
    ("maybe 2.5 million", 2500000),
    ("half a million", 500000),
    ("around 2000 a month", 2000),
    ("one point", None),
    ("twelve hundred a month", 1200),
    ("not sure", None),
])
def test_money(text, expected):
    assert P.parse_money(P.normalize(text)) == expected


@pytest.mark.parametrize("text,asked,expected", [
    ("Hi, I'm John Carter and I want to buy", False, "John Carter"),
    ("this is Kevin", False, "Kevin"),
    ("my name is Anna Kim", False, "Anna Kim"),
    ("I'm looking to buy a house", False, None),
    ("uh Priya", True, "Priya"),
    ("I am calling about a house", False, None),
    ("this is urgent", False, None),
])
def test_name(text, asked, expected):
    assert P.parse_name(P.normalize(text), asked) == expected


def test_choice_prefers_most_specific_keyword():
    opts = load_spec("home_services")["slots"][0]["options"]
    assert P.parse_choice(P.normalize("I need an AC tune-up"), opts) == "maintenance"
    assert P.parse_choice(P.normalize("my AC is blowing warm air"), opts) == "ac_repair"
    assert P.parse_choice(P.normalize("the sink is clogged"), opts) == "drain"


def test_yesno():
    assert P.parse_yesno(P.normalize("yeah that's right"), True) is True
    assert P.parse_yesno(P.normalize("no not yet"), True) is False
    assert P.parse_yesno(P.normalize("it's not urgent"), True, ["urgent"], ["not urgent"]) is False
    assert P.parse_yesno(P.normalize("water everywhere"), False, ["everywhere"]) is True
    assert P.parse_yesno(P.normalize("blue"), True) is None


# -------------------------------------------------------------- scenarios ----
@pytest.mark.parametrize("sc", SCENARIOS, ids=[s["id"] for s in SCENARIOS])
def test_scenario(sc):
    s, r = run(sc["agent"], sc["turns"])
    exp = sc["expect"]
    assert r["done"], "call should have ended: " + r["reply"]
    assert r["action"] == exp["action"]
    if "outcome" in exp:
        assert r["outcome"]["key"] == exp["outcome"]
    for k, v in exp.get("fields", {}).items():
        assert r["data"].get(k) == v, (k, r["data"])
    if "skipped" in exp:
        assert sorted(s.skipped) == exp["skipped"]


def test_volunteered_info_skips_questions():
    s = Session(load_spec("real_estate"))
    s.start()
    r = s.handle("Hi, I'm John and I want to buy")
    assert r["data"] == {"name": "John", "intent": "buying"}
    assert "city or neighborhood" in r["reply"]


def test_emergency_detected_without_asking():
    s = Session(load_spec("home_services"))
    s.start()
    r = s.handle("water is everywhere, a pipe burst")
    assert r["data"]["emergency"] == "emergency"
    assert "name" in r["reply"].lower()
    # emergencies skip the appointment-time question entirely
    for t in ["Joe", "1 Main St", "2145550199"]:
        r = s.handle(t)
    assert r["state"] == "confirm" and "Friday" not in r["reply"]


def test_reprompt_then_fallback():
    s = Session(load_spec("real_estate"))
    s.start()
    s.handle("Ben"); s.handle("buy"); s.handle("Boston")
    r1 = s.handle("hmm")
    assert "rough number" in r1["reply"]
    r2 = s.handle("no idea")
    assert r2["reply"].startswith("I'm having trouble")
    assert "timeline" in r2["reply"]


def test_seller_is_not_asked_budget_or_financing():
    s, r = run("real_estate", ["Ana", "sell", "Tampa", "700k", "asap", "8135550100"])
    assert r["state"] == "confirm"
    asked = " ".join(t["text"] for t in s.transcript if t["role"] == "agent")
    assert "budget" not in asked and "pre-approved" not in asked


def test_lead_score_tiers():
    _, hot = run("real_estate", SCENARIOS[0]["turns"])
    assert hot["outcome"] == {"key": "hot", "score": 90, "tier": "hot"}


def test_done_session_ignores_more_input():
    s, r = run("home_services", ["I smell gas"])
    assert s.handle("hello?")["reply"] == r["reply"]


def test_llm_fallback_is_validated():
    calls = []

    def fake_llm(slot, utterance):
        calls.append((slot["key"], utterance))
        return {"timeline": "1-3 months", "budget": "650000"}.get(slot["key"])

    s, r = run("real_estate",
               ["Mia", "buy", "Austin", "whatever the bank gives me, I think six fifty",
                "after my kid finishes school in spring", "yes", "5125550123", "yes"], llm=fake_llm)
    assert r["data"]["timeline"] == "within 3 months"
    assert ("timeline", "after my kid finishes school in spring") in calls


def test_llm_garbage_is_rejected():
    s = Session(load_spec("real_estate"), llm_extract=lambda slot, u: "banana")
    s.start(); s.handle("Mia"); s.handle("buy"); s.handle("Austin"); s.handle("400k")
    r = s.handle("after my kid finishes school")
    assert "timeline" not in r["data"]


def test_lead_record_has_transcript():
    s, _ = run("home_services", SCENARIOS[6]["turns"])
    rec = s.lead_record()
    assert rec["business"] == "BrightFlow Plumbing & HVAC"
    assert rec["transcript"][0]["role"] == "agent"
    assert len(rec["transcript"]) == 2 * len(SCENARIOS[6]["turns"]) + 1
