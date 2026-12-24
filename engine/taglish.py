"""Taglish brain: filler rules, caption fixes and Whisper settings for
Filipino, Taglish and English speech. Stdlib only.

Fillers are cut only when they are pure noise ("ahm", "uhm"). Words like
"ano", "parang", "so", "okay", "ayan" carry meaning too often, so they are
never cut automatically.
"""
import re

FILLERS_EN = {"um", "umm", "uh", "uhh", "uhm", "uhmm", "erm", "hmm", "hm", "hmmm", "mm", "mmm", "mhm"}
FILLERS_TL = {"ahm", "ahmm", "ahmmm", "ehm", "ehmm", "emm", "amm"}
FILLERS = FILLERS_EN | FILLERS_TL
# Particles that are fillers only when said alone between pauses
# ("ahh... so" yes; "Ayaw ko eh." / "Ganun ah!" no).
SOFT = {"ah", "ahh", "eh", "ehh", "er"}
SOFT_GAP = 0.25

# Whisper drops soft fillers unless it is told they exist. A short prompt in the
# same mix of languages makes it write them, so the cut pass can remove them.
HOTWORDS_PROMPT = "Ahm, uhm, ahh, eh, hmm. So ayun, Taglish ito: Tagalog at English."

# Brand and tool names Whisper usually gets wrong in Taglish captions.
# Key = lowercase spoken form (one or two words), value = caption text.
NAMES = {
    "chatgpt": "ChatGPT", "chat gpt": "ChatGPT", "gpt": "GPT",
    "ai": "AI", "a.i.": "AI", "capcut": "CapCut", "cap cut": "CapCut",
    "tiktok": "TikTok", "tik tok": "TikTok", "youtube": "YouTube", "facebook": "Facebook",
    "fb": "FB", "instagram": "Instagram", "ig": "IG", "reels": "Reels", "shorts": "Shorts",
    "gcash": "GCash", "g cash": "GCash", "maya": "Maya", "shopee": "Shopee", "lazada": "Lazada",
    "canva": "Canva", "claude": "Claude", "gemini": "Gemini", "midjourney": "Midjourney",
    "eleven labs": "ElevenLabs", "elevenlabs": "ElevenLabs", "veo": "Veo", "kling": "Kling",
    "remotion": "Remotion", "ugc": "UGC", "cta": "CTA", "roi": "ROI", "roas": "ROAS",
}

CURRENCY_WORDS = {"pesos", "peso", "piso", "php"}
_NUM = re.compile(r"^\d[\d,]*(\.\d+)?$")
_PREFIXED = re.compile(r"^(?:php|p)\s?(\d[\d,]*(?:\.\d+)?)$", re.I)


def norm(text):
    return re.sub(r"[^\w'.]", "", text.lower()).strip(".")


def bare(text):
    return re.sub(r"[^\w']", "", text.lower())


def is_filler(text, gap_before=0.0, gap_after=0.0):
    b = bare(text)
    if b in FILLERS:
        return True
    return b in SOFT and gap_before >= SOFT_GAP and gap_after >= SOFT_GAP


def filler_flags(words):
    """One bool per word: True = safe to cut."""
    flags = []
    for i, w in enumerate(words):
        gb = w["start"] - words[i - 1]["end"] if i else 9.0
        ga = words[i + 1]["start"] - w["end"] if i + 1 < len(words) else 9.0
        flags.append(is_filler(w["text"], gb, ga))
    return flags


def model_guard(model, lang):
    """`.en` Whisper models translate Tagalog into English. Swap to the
    multilingual model of the same size and say so."""
    if model.endswith(".en") and lang not in ("en",):
        return model[:-3], f"'{model}' translates Tagalog/Taglish into English; using '{model[:-3]}' instead"
    return model, None


def _split_punct(text):
    m = re.match(r"^(\W*)(.*?)(\W*)$", text, re.S)
    return m.group(1), m.group(2), m.group(3)


def parse_fixes(spec):
    """'wrong=right,two words=Right' → {'wrong': 'right', ...} (keys lowercased)."""
    fixes = {}
    for part in (spec or "").split(","):
        if "=" in part:
            k, v = part.split("=", 1)
            if k.strip():
                fixes[k.strip().lower()] = v.strip()
    return fixes


def fix_words(words, extra=None, names=True):
    """Caption fixes on a word list [{text,start,end}]. Returns (words, n_fixed).
    - '2,299 pesos' / 'P2,299' / 'Php 2,299' → '₱2,299'
    - brand/tool names (ChatGPT, CapCut, GCash...) incl. two-word forms
    - user fixes (`extra`, one or two words → replacement)"""
    table = dict(NAMES) if names else {}
    table.update({k.lower(): v for k, v in (extra or {}).items()})
    out, n, i = [], 0, 0
    while i < len(words):
        w = dict(words[i])
        nxt = words[i + 1] if i + 1 < len(words) else None
        # Whisper splits Taglish affixes: "i" "-input" → "i-input", "mag" "-post" → "mag-post"
        if w["text"].startswith("-") and out and w["start"] - out[-1]["end"] < 0.3:
            out[-1] = {**out[-1], "text": out[-1]["text"] + w["text"], "end": w["end"]}
            n += 1
            i += 1
            continue
        pre, core, post = _split_punct(w["text"])
        # two-word forms first ("chat gpt", "2,299 pesos", "php 500")
        if nxt is not None:
            npre, ncore, npost = _split_punct(nxt["text"])
            pair = f"{core} {ncore}".lower()
            if pair in table and not post.strip():
                out.append({**w, "text": pre + table[pair] + npost, "end": nxt["end"]})
                n += 1
                i += 2
                continue
            if _NUM.match(core) and bare(ncore) in CURRENCY_WORDS and not post.strip():
                out.append({**w, "text": pre + "₱" + core + npost, "end": nxt["end"]})
                n += 1
                i += 2
                continue
            if core.lower() in ("php", "p") and _NUM.match(ncore) and not post.strip():
                out.append({**w, "text": pre + "₱" + ncore + npost, "end": nxt["end"]})
                n += 1
                i += 2
                continue
        m = _PREFIXED.match(core)
        if m and core[:1] in "Pp":
            w["text"] = pre + "₱" + m.group(1) + post
            n += 1
        elif core.lower() in table:
            new = pre + table[core.lower()] + post
            if new != w["text"]:
                w["text"] = new
                n += 1
        out.append(w)
        i += 1
    return out, n
