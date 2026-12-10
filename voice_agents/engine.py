"""Spec-driven voice agent dialog engine.

One engine runs any agent defined in agents/*.json. Each caller turn:
  1. safety / transfer / goodbye triggers
  2. "repeat that" handling
  3. fill the slot that was asked, plus any other slots the caller volunteered
     ("I'm John and I want to buy in Austin" fills name and goal at once)
  4. optional LLM fallback when rules can't understand the answer
  5. ask the next slot, then read back a summary and confirm, then finish
"""
import json
import os
import re

from . import parsing as P

AGENTS_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "agents")
REPEAT_PHRASES = ["repeat that", "say that again", "come again", "pardon", "what did you say", "sorry what"]


def load_spec(agent_id):
    with open(os.path.join(AGENTS_DIR, agent_id + ".json"), encoding="utf-8") as f:
        return json.load(f)


def list_agents():
    return sorted(f[:-5] for f in os.listdir(AGENTS_DIR) if f.endswith(".json"))


class Session:
    def __init__(self, spec, llm_extract=None):
        self.spec = spec
        self.llm_extract = llm_extract  # callable(slot, utterance) -> raw string or None
        self.data = {}
        self.skipped = set()
        self.fails = {}
        self.state = "slots"      # slots | confirm | fix | done
        self.current = None
        self.last_reply = ""
        self.done = False
        self.action = None
        self.outcome = None
        self.transcript = []

    # ---------- public API ----------
    def start(self):
        self.current = self._next_slot()
        reply = self.spec["greeting"] + " " + self._ask(self.current)
        return self._say(reply)

    def handle(self, utterance):
        if self.done:
            return self._result(self.last_reply)
        self.transcript.append({"role": "caller", "text": utterance})
        norm = P.normalize(utterance)

        for trig in self.spec.get("triggers", []):
            if any(P.has_phrase(norm, k) for k in trig["keywords"]):
                self.done = trig.get("end", True)
                self.action = trig.get("action")
                self.state = "done" if self.done else self.state
                return self._say(trig["say"])

        if any(P.has_phrase(norm, p) for p in REPEAT_PHRASES):
            return self._say(self.last_reply)

        if self.state == "confirm":
            return self._handle_confirm(utterance, norm)
        if self.state == "fix":
            return self._handle_fix(utterance, norm)
        return self._handle_slots(utterance, norm)

    # ---------- dialog states ----------
    def _handle_slots(self, utterance, norm):
        slot = self.current
        got = self._extract(slot, utterance, norm, asked=True)
        if got is None and self.llm_extract:
            raw = self.llm_extract(slot, utterance)
            if raw:
                keys = {k.lower(): k for k in slot.get("options", {})}
                got = keys.get(raw.strip().lower()) or self._extract(slot, raw, P.normalize(raw), asked=True)
        if got is not None:
            self.data[slot["key"]] = got
        self._opportunistic(utterance, norm, exclude=slot["key"])

        prefix = ""
        if got is None:
            n = self.fails.get(slot["key"], 0) + 1
            self.fails[slot["key"]] = n
            if n < self.spec.get("fallback_after", 2):
                return self._say(self._fill(slot.get("reprompt", slot["ask"])))
            self.skipped.add(slot["key"])
            prefix = self.spec.get("fallback_say", "") + " "
        return self._advance(prefix)

    def _handle_confirm(self, utterance, norm):
        yes = P.parse_yesno(norm, asked=True)
        target = self._slot_named(norm)
        if yes is True and target is None:
            return self._finish()
        if target is not None:
            self.data.pop(target["key"], None)
            self.skipped.discard(target["key"])
            # "no, the budget is 550k" -> fix it in one go; otherwise re-ask that field
            asked = target["type"] in ("money", "phone")
            got = self._extract(target, utterance, norm, asked=asked)
            if got is not None and target["type"] != "text":
                self.data[target["key"]] = got
                return self._advance("Updated. ")
            self.current = target
            self.state = "slots"
            question = target.get("fix_ask") or self._fill(target["ask"]).split(". ")[-1]
            return self._say("Sure. " + self._fill(question))
        if yes is False:
            self.state = "fix"
            labels = ", ".join(s["label"] for s in self._active_slots())
            return self._say(self._fill(self.spec["fix_prompt"], labels=labels))
        return self._say("Sorry, is everything correct? Please say yes or no.")

    def _handle_fix(self, utterance, norm):
        target = self._slot_named(norm)
        if target is None:
            if P.parse_yesno(norm, asked=True) is True:
                return self._finish()
            labels = ", ".join(s["label"] for s in self._active_slots())
            return self._say("Which one: " + labels + "?")
        self.state = "confirm"
        return self._handle_confirm(utterance, norm)

    def _advance(self, prefix=""):
        nxt = self._next_slot()
        if nxt is None:
            self.state = "confirm"
            self.current = None
            return self._say(prefix + self._fill(self.spec["confirm"], summary=self._summary()))
        self.current = nxt
        self.state = "slots"
        return self._say(prefix + self._ask(nxt))

    def _finish(self):
        self.state = "done"
        self.done = True
        self.action = "completed"
        self.outcome = self._outcome()
        template = self.spec["outcomes"][self.outcome["key"]]
        return self._say(self._fill(template))

    # ---------- extraction ----------
    def _extract(self, slot, utterance, norm, asked):
        t = slot["type"]
        if t == "name":
            return P.parse_name(norm, asked)
        if t == "choice":
            return P.parse_choice(norm, slot["options"])
        if t == "yesno":
            return P.parse_yesno(norm, asked, slot.get("yes_extra"), slot.get("no_extra"))
        if t == "phone":
            return P.parse_phone(norm) if asked else None
        if t == "money":
            return P.parse_money(norm) if asked else None
        if t == "text":
            return P.clean_text(utterance) if asked else None
        raise ValueError("unknown slot type " + t)

    def _opportunistic(self, utterance, norm, exclude):
        for s in self.spec["slots"]:
            if s["key"] == exclude or s["key"] in self.data or s["key"] in self.skipped:
                continue
            if not self._is_active(s, allow_unknown=False):
                continue
            got = self._extract(s, utterance, norm, asked=False)
            if got is not None:
                self.data[s["key"]] = got

    # ---------- helpers ----------
    def _is_active(self, slot, allow_unknown=True):
        for key, allowed in slot.get("when", {}).items():
            if key not in self.data:
                return False
            if self.data[key] not in allowed:
                return False
        return True

    def _active_slots(self):
        return [s for s in self.spec["slots"] if self._is_active(s)]

    def _next_slot(self):
        for s in self.spec["slots"]:
            if s["key"] in self.data or s["key"] in self.skipped:
                continue
            if self._is_active(s):
                return s
        return None

    def _slot_named(self, norm):
        for s in self._active_slots():
            names = {s["label"], s["key"].replace("_", " ")}
            names |= {w for w in s["label"].split() if len(w) > 3}
            if s["type"] == "phone":
                names |= {"number", "phone"}
            if s["type"] == "money":
                names |= {"budget", "price"} & {s["key"]}
            if any(P.has_phrase(norm, n) for n in names):
                return s
        return None

    def display(self, key):
        slot = next(s for s in self.spec["slots"] if s["key"] == key)
        if key not in self.data:
            return "not provided"
        v = self.data[key]
        t = slot["type"]
        if t == "choice":
            return slot.get("display", {}).get(v, v.replace("_", " "))
        if t == "yesno":
            return slot.get("yes_label", "yes") if v else slot.get("no_label", "no")
        if t == "money":
            return P.format_money(v)
        return str(v)

    def _summary(self):
        parts = []
        for key in self.spec["summary_fields"]:
            slot = next(s for s in self.spec["slots"] if s["key"] == key)
            if not self._is_active(slot) or key not in self.data:
                continue
            parts.append(self.display(key))
        return ", ".join(parts)

    def _outcome(self):
        rule = self.spec.get("outcome_rule", {"type": "score"})
        if rule["type"] == "score":
            score = 0
            for r in self.spec["scoring"]["rules"]:
                v = self.data.get(r["slot"])
                if v is None:
                    continue
                if "equals" in r and v != r["equals"]:
                    continue
                if "gte" in r and not (isinstance(v, (int, float)) and v >= r["gte"]):
                    continue
                if "lt" in r and not (isinstance(v, (int, float)) and v < r["lt"]):
                    continue
                score += r["points"]
            tier = next(t["tier"] for t in self.spec["scoring"]["tiers"] if score >= t["min"])
            return {"key": tier, "score": score, "tier": tier}
        v = self.data.get(rule["slot"])
        key = rule["map"][str(v).lower()] if v is not None else list(rule["map"].values())[-1]
        return {"key": key}

    def _fill(self, template, **extra):
        values = {s["key"]: self.display(s["key"]) for s in self.spec["slots"]}
        values["first_name"] = str(self.data.get("name", "there")).split(" ")[0]
        if "pricing" in self.spec:
            values["price"] = self.spec["pricing"].get(self.data.get("service"), "quoted on site")
        values.update(extra)
        return re.sub(r"\{(\w+)\}", lambda m: str(values.get(m.group(1), m.group(0))), template)

    def _ask(self, slot):
        return self._fill(slot["ask"])

    def _say(self, reply):
        reply = re.sub(r"\s+", " ", reply).strip()
        self.last_reply = reply
        self.transcript.append({"role": "agent", "text": reply})
        return self._result(reply)

    def _result(self, reply):
        return {
            "reply": reply,
            "done": self.done,
            "action": self.action,
            "state": self.state,
            "data": {k: self.display(k) for k in self.data},
            "raw": dict(self.data),
            "outcome": self.outcome,
        }

    def lead_record(self):
        return {
            "agent": self.spec["id"],
            "business": self.spec["business"],
            "action": self.action,
            "outcome": self.outcome,
            "fields": {k: self.display(k) for k in self.data},
            "raw": dict(self.data),
            "skipped": sorted(self.skipped),
            "transcript": self.transcript,
        }
