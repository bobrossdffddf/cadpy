"""Turns Whisper transcripts of radio traffic into structured CAD commands.

"seven adam twelve ten eight" -> {"type": "status", "callsign": "7-ADAM-12", "code": "10-8"}
"""
import re

import config

ONES = {"zero": 0, "oh": 0, "one": 1, "two": 2, "three": 3, "four": 4,
        "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9}
TEENS = {"ten": 10, "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14,
         "fifteen": 15, "sixteen": 16, "seventeen": 17, "eighteen": 18, "nineteen": 19}
TENS = {"twenty": 20, "thirty": 30, "forty": 40, "fifty": 50,
        "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90}

# LAPD + NATO phonetic alphabets (both common in ERLC communities)
PHONETIC = {
    "adam", "boy", "charles", "david", "edward", "frank", "george", "henry", "ida",
    "john", "king", "lincoln", "mary", "nora", "ocean", "paul", "queen", "robert",
    "sam", "tom", "union", "victor", "william", "xray", "young", "zebra",
    "alpha", "bravo", "charlie", "delta", "echo", "foxtrot", "golf", "hotel",
    "india", "juliet", "kilo", "lima", "mike", "november", "oscar", "papa",
    "quebec", "romeo", "sierra", "tango", "uniform", "whiskey", "yankee", "zulu",
}

PHRASE_CODES = [
    (re.compile(r"^on scene"), "10-23"),
    (re.compile(r"^en ?route|^responding"), "10-97"),
    (re.compile(r"^code 4|^code four"), "10-8"),
    (re.compile(r"^traffic stop"), "10-11"),
    (re.compile(r"^in custody|^suspect in custody"), "10-15"),
]


def _words_to_tokens(text: str) -> list[str]:
    words = text.split()
    out = []
    i = 0
    while i < len(words):
        w = words[i]
        if w in TENS:
            nxt = words[i + 1] if i + 1 < len(words) else None
            if nxt in ONES and ONES[nxt] != 0:
                out.append(str(TENS[w] + ONES[nxt]))
                i += 1
            else:
                out.append(str(TENS[w]))
        elif w in TEENS:
            out.append(str(TEENS[w]))
        elif w in ONES:
            out.append(str(ONES[w]))
        else:
            out.append(w)
        i += 1
    return out


def _join_ten_codes(tokens: list[str]) -> list[str]:
    out = []
    i = 0
    while i < len(tokens):
        a = tokens[i]
        j = i + 1
        if j < len(tokens) and tokens[j] == "dash":
            j += 1
        b = tokens[j] if j < len(tokens) else None
        if a in ("10", "11") and b and re.fullmatch(r"\d{1,2}", b) and f"{a}-{b}" in config.TEN_CODES:
            out.append(f"{a}-{b}")
            i = j
        else:
            out.append(a)
        i += 1
    return out


def normalize(raw: str) -> str:
    text = raw.lower()
    text = text.replace("x-ray", "xray")
    text = re.sub(r"[^a-z0-9\s-]", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    # Split hyphenated tokens unless they're a known ten-code ("7-adam-12" -> "7 adam 12")
    pre = []
    for tok in text.split(" "):
        if "-" in tok and tok not in config.TEN_CODES:
            pre.extend(p for p in tok.split("-") if p)
        else:
            pre.append(tok)
    return " ".join(_join_ten_codes(_words_to_tokens(" ".join(pre))))


def _read_callsign(tokens: list[str]):
    parts = []
    i = 0
    while i < len(tokens):
        t = tokens[i]
        if t in config.TEN_CODES:
            break
        if re.fullmatch(r"\d{1,3}", t) or t in PHONETIC:
            parts.append(t)
            i += 1
        else:
            break
    if not parts:
        return None
    return {"callsign": "-".join(p.upper() for p in parts), "rest": tokens[i:]}


def parse(raw: str):
    """Returns a command dict, or None if the wake word is absent."""
    text = normalize(raw)
    tokens = text.split()
    if config.WAKE_WORD not in tokens:
        return None
    rest = tokens[tokens.index(config.WAKE_WORD) + 1:]
    if rest[:2] == ["this", "is"]:
        rest = rest[2:]
    rest_str = " ".join(rest)

    m = re.fullmatch(r"new call(?: priority (\d))? (.+?)(?: at (.+))?", rest_str)
    if m:
        return {"type": "new_call", "priority": int(m.group(1)) if m.group(1) else 3,
                "description": m.group(2), "location": m.group(3)}

    m = re.fullmatch(r"(?:attach|assign) (.+?) to call (\d+)", rest_str)
    if m:
        cs = _read_callsign(m.group(1).split())
        if cs:
            return {"type": "attach", "callsign": cs["callsign"], "call_id": int(m.group(2))}

    m = re.fullmatch(r"(?:clear|close) call (\d+)", rest_str)
    if m:
        return {"type": "close_call", "call_id": int(m.group(1))}

    m = re.fullmatch(r"bolo (.+)", rest_str)
    if m:
        return {"type": "bolo", "description": m.group(1)}

    m = re.fullmatch(r"link me as (.+)", rest_str)
    if m:
        cs = _read_callsign(m.group(1).split())
        if cs:
            return {"type": "link", "callsign": cs["callsign"]}

    # status forms
    cs = _read_callsign(rest)
    after = cs["rest"] if cs else rest
    after_str = re.sub(r"^(?:is |show me |showing |show |status )", "", " ".join(after))

    for pattern, code in PHRASE_CODES:
        if pattern.search(after_str):
            return {"type": "status", "callsign": cs["callsign"] if cs else None, "code": code}

    m = re.match(r"^(\d{2}-\d{1,2})", after_str)
    if m and m.group(1) in config.TEN_CODES:
        return {"type": "status", "callsign": cs["callsign"] if cs else None, "code": m.group(1)}

    return {"type": "unknown", "text": rest_str}
