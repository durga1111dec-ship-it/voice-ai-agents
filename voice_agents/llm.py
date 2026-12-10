"""Optional LLM fallback for answers the rule parsers can't understand.

Set OPENAI_API_KEY (and optionally OPENAI_MODEL) to turn it on. The LLM never
talks to the caller directly: it only rewrites a messy answer into a clean
value ("my kid's birthday is the 5th so after that" -> "1-3 months"), which then
goes through the same validated parsers. That keeps the agent on-script and
cheap, and a hallucinated value can't slip into the CRM.
"""
import json
import os

import httpx

SYSTEM = (
    "You extract one field from a caller's spoken answer for a phone agent. "
    "Reply with JSON only: {\"value\": <string or null>}. Use null if the answer "
    "does not contain the field. Never invent data."
)


def describe(slot):
    t = slot["type"]
    if t == "choice":
        return "one of: " + ", ".join(slot["options"].keys())
    if t == "yesno":
        return "'yes' or 'no'"
    if t == "phone":
        return "a phone number written as digits"
    if t == "money":
        return "an amount written as digits, e.g. 450000 or 2000 a month"
    if t == "name":
        return "the caller's name as 'my name is <name>'"
    return "a short free-text answer"


def make_openai_extractor(api_key=None, model=None, client=None):
    api_key = api_key or os.getenv("OPENAI_API_KEY")
    if not api_key:
        return None
    model = model or os.getenv("OPENAI_MODEL", "gpt-4o-mini")
    client = client or httpx.Client(timeout=6.0)

    def extract(slot, utterance):
        body = {
            "model": model,
            "temperature": 0,
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": SYSTEM},
                {"role": "user", "content": "Field '%s' (%s). Question asked: %s\nCaller said: %s"
                    % (slot["label"], describe(slot), slot["ask"], utterance)},
            ],
        }
        try:
            r = client.post("https://api.openai.com/v1/chat/completions",
                            headers={"Authorization": "Bearer " + api_key}, json=body)
            r.raise_for_status()
            content = r.json()["choices"][0]["message"]["content"]
            value = json.loads(content).get("value")
            return str(value) if value not in (None, "") else None
        except Exception:
            return None  # on any failure the call just continues with the normal reprompt

    return extract
