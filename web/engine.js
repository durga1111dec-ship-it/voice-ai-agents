/* Browser/Node port of voice_agents/parsing.py + engine.py.
 * Same agent specs, same behaviour — tests/test_parity.py runs identical calls
 * through both and requires identical transcripts. */
(function (root) {
  "use strict";

  const UNITS = { zero: 0, oh: 0, one: 1, two: 2, three: 3, four: 4, five: 5, six: 6, seven: 7, eight: 8, nine: 9, ten: 10, eleven: 11, twelve: 12, thirteen: 13, fourteen: 14, fifteen: 15, sixteen: 16, seventeen: 17, eighteen: 18, nineteen: 19 };
  const TENS = { twenty: 20, thirty: 30, forty: 40, fifty: 50, sixty: 60, seventy: 70, eighty: 80, ninety: 90 };
  const SCALES = { hundred: 100, thousand: 1000, k: 1000, grand: 1000, million: 1000000, m: 1000000, mil: 1000000 };
  const YES_WORDS = ["yes", "yeah", "yep", "yup", "correct", "right", "sure", "absolutely", "that's right", "thats right", "it is", "i am", "we are", "affirmative", "definitely"];
  const NO_WORDS = ["no", "nope", "nah", "not", "negative", "wrong", "incorrect", "isn't", "isnt"];
  const NAME_STOP = new Set(["looking", "calling", "interested", "trying", "going", "a", "an", "the", "not", "just", "here", "wanting", "selling", "buying", "renting", "hoping", "thinking", "in", "at", "from", "with", "so", "very", "really", "having", "getting", "fine", "good", "great", "okay", "ok", "urgent", "sure", "yes", "no", "and", "um", "uh", "well", "hi", "hello", "hey", "my", "is", "name", "it", "its", "this", "that", "afraid", "sorry", "wrong", "incorrect", "spelled", "misspelled", "actually", "ready", "glad", "happy", "about", "to", "of", "for", "on"]);
  const NAME_PATTERN = /\b(?:my name is|my name's|name is|this is|call me|i am|i'm|im)\s+([a-z]+)(?:\s+([a-z]+))?/;
  const FILLER_PREFIX = /^(?:(?:um+|uh+|so|well|okay|ok|yeah|it's|its|it is|the address is|address is|we're in|we are in|i'm in|im in|i live in|in|at|around|near)\s+)+/;
  const REPEAT_PHRASES = ["repeat that", "say that again", "come again", "pardon", "what did you say", "sorry what"];
  const isDigits = (s) => /^\d+$/.test(s);

  function normalize(text) {
    let t = (text || "").toLowerCase().replace(/’/g, "'");
    t = t.replace(/[^a-z0-9$.,'\- ]/g, " ");
    t = t.replace(/(?<=\d),(?=\d{3})/g, "");
    t = t.replace(/,/g, " ");
    t = t.replace(/\.(?!\d)/g, " ");
    t = t.split("a s a p").join("asap");
    return t.replace(/\s+/g, " ").trim();
  }
  const findPhrase = (norm, p) => (" " + norm + " ").indexOf(" " + p + " ");
  const hasPhrase = (norm, p) => findPhrase(norm, p) >= 0;
  const title = (w) => w.slice(0, 1).toUpperCase() + w.slice(1);

  function parseName(norm, asked) {
    const m = norm.match(NAME_PATTERN);
    if (m && !NAME_STOP.has(m[1])) {
      const parts = [m[1]];
      if (m[2] && !NAME_STOP.has(m[2])) parts.push(m[2]);
      return parts.map(title).join(" ");
    }
    if (!asked) return null;
    const words = norm.replace(/[^a-z' ]/g, " ").split(/\s+/).filter((w) => w && !NAME_STOP.has(w));
    if (words.length >= 1 && words.length <= 3 && words[0].length >= 2) return words.slice(0, 2).map(title).join(" ");
    return null;
  }

  function parseChoice(norm, options) {
    let best = null;
    for (const key of Object.keys(options)) {
      const phrases = options[key].slice().sort((a, b) => b.length - a.length);
      for (const phrase of phrases) {
        const pos = findPhrase(norm, phrase);
        if (pos >= 0) {
          const cand = [-phrase.length, pos, key];
          if (best === null || cand[0] < best[0] || (cand[0] === best[0] && (cand[1] < best[1] || (cand[1] === best[1] && cand[2] < best[2])))) best = cand;
        }
      }
    }
    return best ? best[2] : null;
  }

  function parseYesNo(norm, asked, yesExtra, noExtra) {
    for (const p of noExtra || []) if (hasPhrase(norm, p)) return false;
    for (const p of yesExtra || []) if (hasPhrase(norm, p)) return true;
    if (!asked) return null;
    const first = (words) => { const hits = words.map((w) => findPhrase(norm, w)).filter((i) => i >= 0); return hits.length ? Math.min(...hits) : -1; };
    const fy = first(YES_WORDS), fn = first(NO_WORDS);
    if (fy >= 0 && (fn < 0 || fy < fn)) return true;
    if (fn >= 0) return false;
    return null;
  }

  function parsePhone(norm) {
    const tokens = norm.replace(/-/g, " ").split(" ").filter(Boolean);
    let digits = "";
    let i = 0;
    while (i < tokens.length) {
      const tok = tokens[i];
      if ((tok === "double" || tok === "triple") && i + 1 < tokens.length) {
        const nxt = tokens[i + 1];
        const d = nxt in UNITS && UNITS[nxt] < 10 ? String(UNITS[nxt]) : (isDigits(nxt) && nxt.length === 1 ? nxt : null);
        if (d !== null) { digits += d.repeat(tok === "double" ? 2 : 3); i += 2; continue; }
      }
      if (tok in UNITS && UNITS[tok] < 10) digits += String(UNITS[tok]);
      else if (isDigits(tok)) digits += tok;
      i += 1;
    }
    if (digits.length === 11 && digits.startsWith("1")) digits = digits.slice(1);
    if (digits.length === 10) return "(" + digits.slice(0, 3) + ") " + digits.slice(3, 6) + "-" + digits.slice(6);
    if (digits.length >= 11 && digits.length <= 13) return "+" + digits;
    return null;
  }

  function wordsToNumber(tokens) {
    let total = 0, current = 0, seen = false;
    for (const tok of tokens) {
      if (tok in UNITS) { current += UNITS[tok]; seen = true; }
      else if (tok in TENS) { current += TENS[tok]; seen = true; }
      else if (tok === "hundred" && seen) current = (current || 1) * 100;
      else if ((tok === "thousand" || tok === "million") && seen) { total += (current || 1) * SCALES[tok]; current = 0; }
      else if (tok === "and") continue;
      else break;
    }
    return seen ? total + current : null;
  }

  const MIN_MONEY = 100;
  function parseMoney(norm) {
    const v = _parseMoney(norm);
    return v !== null && v >= MIN_MONEY ? v : null;
  }
  function _parseMoney(norm) {
    let t = norm.split("$").join(" $ ");
    t = t.split("half a million").join("500000").split("a million").join("1000000").split("a quarter million").join("250000");
    const m = t.match(/(\d+(?:\.\d+)?)\s*(k|m|mil|million|thousand|grand)?\b/);
    if (m) {
      let value = parseFloat(m[1]);
      if (m[2]) value *= SCALES[m[2]];
      return Math.round(value);
    }
    const tokens = t.split(" ").filter(Boolean);
    for (let i = 0; i < tokens.length; i++) {
      if (tokens[i] in UNITS || tokens[i] in TENS) {
        const n = wordsToNumber(tokens.slice(i));
        if (n) return n;
      }
    }
    return null;
  }

  function cleanText(utterance) {
    let raw = (utterance || "").trim().replace(/^[.!?,]+|[.!?,]+$/g, "");
    const m = raw.toLowerCase().match(FILLER_PREFIX);
    if (m) raw = raw.slice(m[0].length);
    raw = raw.trim();
    return raw.length >= 2 ? raw.slice(0, 1).toUpperCase() + raw.slice(1) : null;
  }

  function formatMoney(v) {
    if (v === null || v === undefined) return "unknown";
    const s = "$" + v.toLocaleString("en-US");
    return v < 20000 ? s + " per month" : s;
  }

  class Session {
    constructor(spec, llmExtract) {
      this.spec = spec; this.llmExtract = llmExtract || null;
      this.data = {}; this.skipped = new Set(); this.fails = {};
      this.state = "slots"; this.current = null; this.lastReply = "";
      this.done = false; this.action = null; this.outcome = null; this.transcript = [];
    }
    start() { this.current = this._nextSlot(); return this._say(this.spec.greeting + " " + this._ask(this.current)); }

    handle(utterance) {
      if (this.done) return this._result(this.lastReply);
      this.transcript.push({ role: "caller", text: utterance });
      const norm = normalize(utterance);
      for (const trig of this.spec.triggers || []) {
        if (trig.keywords.some((k) => hasPhrase(norm, k))) {
          this.done = trig.end !== undefined ? trig.end : true;
          this.action = trig.action || null;
          if (this.done) this.state = "done";
          return this._say(trig.say);
        }
      }
      if (REPEAT_PHRASES.some((p) => hasPhrase(norm, p))) return this._say(this.lastReply);
      if (this.state === "confirm") return this._handleConfirm(utterance, norm);
      if (this.state === "fix") return this._handleFix(utterance, norm);
      return this._handleSlots(utterance, norm);
    }

    _handleSlots(utterance, norm) {
      const slot = this.current;
      let got = this._extract(slot, utterance, norm, true);
      if (got === null && this.llmExtract) {
        const raw = this.llmExtract(slot, utterance);
        if (raw) {
          const keys = {}; Object.keys(slot.options || {}).forEach((k) => (keys[k.toLowerCase()] = k));
          got = keys[raw.trim().toLowerCase()] || this._extract(slot, raw, normalize(raw), true);
        }
      }
      if (got !== null) this.data[slot.key] = got;
      this._opportunistic(utterance, norm, slot.key);
      let prefix = "";
      if (got === null) {
        const n = (this.fails[slot.key] || 0) + 1;
        this.fails[slot.key] = n;
        if (n < (this.spec.fallback_after || 2)) return this._say(this._fill(slot.reprompt || slot.ask));
        this.skipped.add(slot.key);
        prefix = (this.spec.fallback_say || "") + " ";
      }
      return this._advance(prefix);
    }

    _handleConfirm(utterance, norm) {
      const yes = parseYesNo(norm, true);
      const target = this._slotNamed(norm);
      if (yes === true && target === null) return this._finish();
      if (target !== null) {
        delete this.data[target.key];
        this.skipped.delete(target.key);
        const asked = target.type === "money" || target.type === "phone";
        const got = this._extract(target, utterance, norm, asked);
        if (got !== null && target.type !== "text") { this.data[target.key] = got; return this._advance("Updated. "); }
        this.current = target; this.state = "slots";
        const parts = this._fill(target.ask).split(". ");
        return this._say("Sure. " + this._fill(target.fix_ask || parts[parts.length - 1]));
      }
      if (yes === false) {
        this.state = "fix";
        return this._say(this._fill(this.spec.fix_prompt, { labels: this._activeSlots().map((s) => s.label).join(", ") }));
      }
      return this._say("Sorry, is everything correct? Please say yes or no.");
    }

    _handleFix(utterance, norm) {
      const target = this._slotNamed(norm);
      if (target === null) {
        if (parseYesNo(norm, true) === true) return this._finish();
        return this._say("Which one: " + this._activeSlots().map((s) => s.label).join(", ") + "?");
      }
      this.state = "confirm";
      return this._handleConfirm(utterance, norm);
    }

    _advance(prefix) {
      prefix = prefix || "";
      const nxt = this._nextSlot();
      if (nxt === null) {
        this.state = "confirm"; this.current = null;
        return this._say(prefix + this._fill(this.spec.confirm, { summary: this._summary() }));
      }
      this.current = nxt; this.state = "slots";
      return this._say(prefix + this._ask(nxt));
    }

    _finish() {
      this.state = "done"; this.done = true; this.action = "completed";
      this.outcome = this._outcome();
      return this._say(this._fill(this.spec.outcomes[this.outcome.key]));
    }

    _extract(slot, utterance, norm, asked) {
      switch (slot.type) {
        case "name": return parseName(norm, asked);
        case "choice": return parseChoice(norm, slot.options);
        case "yesno": return parseYesNo(norm, asked, slot.yes_extra, slot.no_extra);
        case "phone": return asked ? parsePhone(norm) : null;
        case "money": return asked ? parseMoney(norm) : null;
        case "text": return asked ? cleanText(utterance) : null;
      }
      throw new Error("unknown slot type " + slot.type);
    }

    _opportunistic(utterance, norm, exclude) {
      for (const s of this.spec.slots) {
        if (s.key === exclude || s.key in this.data || this.skipped.has(s.key)) continue;
        if (!this._isActive(s)) continue;
        const got = this._extract(s, utterance, norm, false);
        if (got !== null) this.data[s.key] = got;
      }
    }

    _isActive(slot) {
      for (const [key, allowed] of Object.entries(slot.when || {})) {
        if (!(key in this.data)) return false;
        if (!allowed.includes(this.data[key])) return false;
      }
      return true;
    }
    _activeSlots() { return this.spec.slots.filter((s) => this._isActive(s)); }
    _nextSlot() {
      for (const s of this.spec.slots) {
        if (s.key in this.data || this.skipped.has(s.key)) continue;
        if (this._isActive(s)) return s;
      }
      return null;
    }
    _slotNamed(norm) {
      for (const s of this._activeSlots()) {
        const names = new Set([s.label, s.key.replace(/_/g, " ")]);
        s.label.split(" ").filter((w) => w.length > 3).forEach((w) => names.add(w));
        if (s.type === "phone") { names.add("number"); names.add("phone"); }
        if (s.type === "money" && (s.key === "budget" || s.key === "price")) names.add(s.key);
        for (const n of names) if (hasPhrase(norm, n)) return s;
      }
      return null;
    }
    display(key) {
      const slot = this.spec.slots.find((s) => s.key === key);
      if (!(key in this.data)) return "not provided";
      const v = this.data[key];
      if (slot.type === "choice") return (slot.display || {})[v] || v.replace(/_/g, " ");
      if (slot.type === "yesno") return v ? (slot.yes_label || "yes") : (slot.no_label || "no");
      if (slot.type === "money") return formatMoney(v);
      return String(v);
    }
    _summary() {
      const parts = [];
      for (const key of this.spec.summary_fields) {
        const slot = this.spec.slots.find((s) => s.key === key);
        if (!this._isActive(slot) || !(key in this.data)) continue;
        parts.push(this.display(key));
      }
      return parts.join(", ");
    }
    _outcome() {
      const rule = this.spec.outcome_rule || { type: "score" };
      if (rule.type === "score") {
        let score = 0;
        for (const r of this.spec.scoring.rules) {
          const v = this.data[r.slot];
          if (v === undefined || v === null) continue;
          if ("equals" in r && v !== r.equals) continue;
          if ("gte" in r && !(typeof v === "number" && v >= r.gte)) continue;
          if ("lt" in r && !(typeof v === "number" && v < r.lt)) continue;
          score += r.points;
        }
        const tier = this.spec.scoring.tiers.find((t) => score >= t.min).tier;
        return { key: tier, score: score, tier: tier };
      }
      const v = this.data[rule.slot];
      const vals = Object.values(rule.map);
      return { key: v !== undefined && v !== null ? rule.map[String(v).toLowerCase()] : vals[vals.length - 1] };
    }
    _fill(template, extra) {
      const values = {};
      for (const s of this.spec.slots) values[s.key] = this.display(s.key);
      values.first_name = String(this.data.name !== undefined ? this.data.name : "there").split(" ")[0];
      if (this.spec.pricing) values.price = this.spec.pricing[this.data.service] || "quoted on site";
      Object.assign(values, extra || {});
      return template.replace(/\{(\w+)\}/g, (m, k) => (k in values ? String(values[k]) : m));
    }
    _ask(slot) { return this._fill(slot.ask); }
    _say(reply) {
      reply = reply.replace(/\s+/g, " ").trim();
      this.lastReply = reply;
      this.transcript.push({ role: "agent", text: reply });
      return this._result(reply);
    }
    _result(reply) {
      const data = {};
      for (const k of Object.keys(this.data)) data[k] = this.display(k);
      return { reply: reply, done: this.done, action: this.action, state: this.state, data: data, raw: Object.assign({}, this.data), outcome: this.outcome };
    }
  }

  const api = { Session, normalize, parseName, parseChoice, parseYesNo, parsePhone, parseMoney, cleanText, formatMoney };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else root.VoiceAgentEngine = api;
})(typeof window !== "undefined" ? window : globalThis);
