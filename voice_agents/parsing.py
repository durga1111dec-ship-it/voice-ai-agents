"""Speech-friendly parsers: names, choices, yes/no, phone numbers, money.

Speech-to-text output is messy ("five five five, one two three...", "half a
million", "uh I'm John"), so every parser works on normalised lowercase text.
The browser demo (web/engine.js) mirrors this file line for line; the parity
test in tests/ keeps the two in sync.
"""
import re

UNITS = {
    "zero": 0, "oh": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5,
    "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10, "eleven": 11,
    "twelve": 12, "thirteen": 13, "fourteen": 14, "fifteen": 15, "sixteen": 16,
    "seventeen": 17, "eighteen": 18, "nineteen": 19,
}
TENS = {"twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60,
        "seventy": 70, "eighty": 80, "ninety": 90}
SCALES = {"hundred": 100, "thousand": 1000, "k": 1000, "grand": 1000,
          "million": 1000000, "m": 1000000, "mil": 1000000}

YES_WORDS = ["yes", "yeah", "yep", "yup", "correct", "right", "sure", "absolutely",
             "that's right", "thats right", "it is", "i am", "we are", "affirmative", "definitely"]
NO_WORDS = ["no", "nope", "nah", "not", "negative", "wrong", "incorrect", "isn't", "isnt"]

NAME_STOP = {
    "looking", "calling", "interested", "trying", "going", "a", "an", "the", "not",
    "just", "here", "wanting", "selling", "buying", "renting", "hoping", "thinking",
    "in", "at", "from", "with", "so", "very", "really", "having", "getting", "fine",
    "good", "great", "okay", "ok", "urgent", "sure", "yes", "no", "and", "um", "uh",
    "well", "hi", "hello", "hey", "my", "is", "name", "it", "its", "this", "that",
    "afraid", "sorry", "wrong", "incorrect", "spelled", "misspelled", "actually", "ready", "glad", "happy", "about", "to", "of", "for", "on",
}
NAME_PATTERN = re.compile(
    r"\b(?:my name is|my name's|name is|this is|call me|i am|i'm|im)\s+([a-z]+)(?:\s+([a-z]+))?")
FILLER_PREFIX = re.compile(
    r"^(?:(?:um+|uh+|so|well|okay|ok|yeah|it's|its|it is|the address is|address is|"
    r"we're in|we are in|i'm in|im in|i live in|in|at|around|near)\s+)+")


def normalize(text):
    t = (text or "").lower().replace("’", "'")
    t = re.sub(r"[^a-z0-9$.,'\- ]", " ", t)
    t = re.sub(r"(?<=\d),(?=\d{3})", "", t)          # 450,000 -> 450000
    t = re.sub(r"[,]", " ", t)
    t = re.sub(r"\.(?!\d)", " ", t)                  # keep decimals like 2.5
    t = t.replace("a s a p", "asap")
    return re.sub(r"\s+", " ", t).strip()


def has_phrase(norm, phrase):
    return (" " + phrase + " ") in (" " + norm + " ")


def find_phrase(norm, phrase):
    i = (" " + norm + " ").find(" " + phrase + " ")
    return i


def title(word):
    return word[:1].upper() + word[1:]


def parse_name(norm, asked):
    m = NAME_PATTERN.search(norm)
    if m and m.group(1) not in NAME_STOP:
        parts = [m.group(1)]
        if m.group(2) and m.group(2) not in NAME_STOP:
            parts.append(m.group(2))
        return " ".join(title(p) for p in parts)
    if not asked:
        return None
    words = [w for w in re.sub(r"[^a-z' ]", " ", norm).split() if w not in NAME_STOP]
    if 1 <= len(words) <= 3 and len(words[0]) >= 2:
        return " ".join(title(w) for w in words[:2])
    return None


def parse_choice(norm, options):
    """Most specific (longest) matching keyword wins; earliest position breaks ties.
    "AC tune-up" -> maintenance, not ac_repair."""
    best = None
    for key, phrases in options.items():
        for phrase in sorted(phrases, key=len, reverse=True):
            pos = find_phrase(norm, phrase)
            if pos >= 0:
                cand = (-len(phrase), pos, key)
                if best is None or cand < best:
                    best = cand
    return best[2] if best else None


def parse_yesno(norm, asked, yes_extra=None, no_extra=None):
    for p in no_extra or []:
        if has_phrase(norm, p):
            return False
    for p in yes_extra or []:
        if has_phrase(norm, p):
            return True
    if not asked:
        return None
    first_yes = min([find_phrase(norm, w) for w in YES_WORDS if find_phrase(norm, w) >= 0], default=-1)
    first_no = min([find_phrase(norm, w) for w in NO_WORDS if find_phrase(norm, w) >= 0], default=-1)
    if first_yes >= 0 and (first_no < 0 or first_yes < first_no):
        return True
    if first_no >= 0:
        return False
    return None


def parse_phone(norm):
    tokens = norm.replace("-", " ").split()
    digits = ""
    i = 0
    while i < len(tokens):
        tok = tokens[i]
        if tok in ("double", "triple") and i + 1 < len(tokens):
            nxt = tokens[i + 1]
            d = str(UNITS[nxt]) if nxt in UNITS and UNITS[nxt] < 10 else (nxt if nxt.isdigit() and len(nxt) == 1 else None)
            if d is not None:
                digits += d * (2 if tok == "double" else 3)
                i += 2
                continue
        if tok in UNITS and UNITS[tok] < 10:
            digits += str(UNITS[tok])
        elif tok.isdigit():
            digits += tok
        elif tok.startswith("+") and tok[1:].isdigit():
            digits += tok[1:]
        i += 1
    if len(digits) == 11 and digits.startswith("1"):
        digits = digits[1:]
    if len(digits) == 10:
        return "(%s) %s-%s" % (digits[:3], digits[3:6], digits[6:])
    if 11 <= len(digits) <= 13:
        return "+" + digits
    return None


def words_to_number(tokens):
    """['four','hundred','fifty','thousand'] -> 450000. Returns None if no number words."""
    total, current, seen = 0, 0, False
    for tok in tokens:
        if tok in UNITS:
            current += UNITS[tok]; seen = True
        elif tok in TENS:
            current += TENS[tok]; seen = True
        elif tok == "hundred" and seen:
            current = (current or 1) * 100
        elif tok in ("thousand", "million") and seen:
            total += (current or 1) * SCALES[tok]; current = 0
        elif tok == "and":
            continue
        else:
            break
    return total + current if seen else None


MIN_MONEY = 100   # "one" or "2" on its own is a mishearing, not a budget


def parse_money(norm):
    value = _parse_money(norm)
    return value if value is not None and value >= MIN_MONEY else None


def _parse_money(norm):
    t = norm.replace("$", " $ ")
    t = t.replace("half a million", "500000").replace("a million", "1000000")
    t = t.replace("a quarter million", "250000")
    m = re.search(r"(\d+(?:\.\d+)?)\s*(k|m|mil|million|thousand|grand)?\b", t)
    if m:
        value = float(m.group(1))
        if m.group(2):
            value *= SCALES[m.group(2)]
        return int(round(value))
    tokens = t.split()
    for i, tok in enumerate(tokens):
        if tok in UNITS or tok in TENS:
            n = words_to_number(tokens[i:])
            if n:
                return n
    return None


def clean_text(utterance):
    raw = (utterance or "").strip().strip(".!?,")
    low = raw.lower()
    m = FILLER_PREFIX.match(low)
    if m:
        raw = raw[m.end():]
    raw = raw.strip()
    return raw[:1].upper() + raw[1:] if len(raw) >= 2 else None


def format_money(value):
    if value is None:
        return "unknown"
    if value < 20000:
        return "${:,} per month".format(value)
    return "${:,}".format(value)
