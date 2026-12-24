"""Element planner: reads the transcript and picks on-screen elements that
appear on the word that names them (a price slams in when the price is said,
a list pops beside the head as it is listed). Every element is an Istayle
template that plays over the speaker's own footage, so the face and voice
stay in sync. One big element at a time, a few seconds apart.

Kinds → Istayle style:
  raw       "raw / before / dati"         J11 raw vs edited (grey raw take vs the edit)
  price     ₱2,299                         G11 3D title slam
  list      "text, animation, transition"  B21 checklist stickers beside the head
  number    "3 tips", "50%"                G11 3D title slam
  tool      AI, ChatGPT, CapCut…           B21 icons around the head (orbit)
  screen    video / content / app / reels  D5 phone mockup with the speaker on screen
  question  "...ba?"                        B36 speech bubble
  hype      "complete package", "libre"    B48 headline bands
  tip       "tip / tandaan / important"     B11 ring around the face
  intro     --speaker "Name|Role"           G10 lower-third name tag
"""
import re

import taglish

# templates whose first frames are empty by design (J11 wipes both halves in from black):
# enter them with a transition so the previous shot covers those frames
ENTER = {"J11": "H10"}
DUR = {"raw": 3.0, "price": 2.2, "list": 2.8, "number": 2.2, "tool": 2.4, "screen": 3.0,
       "question": 2.4, "hype": 2.2, "tip": 2.4, "intro": 2.6}
PRIORITY = ["raw", "price", "list", "intro", "number", "tool", "screen", "question", "tip", "hype"]
MAX_PER_KIND = {"list": 2, "price": 2, "number": 2, "tool": 1, "screen": 2, "question": 1,
                "hype": 2, "tip": 1, "raw": 1, "intro": 1}
ICONS = {"AI": "🤖", "ChatGPT": "💬", "Claude": "✨", "CapCut": "✂️", "TikTok": "🎵", "YouTube": "▶️",
         "Facebook": "👍", "Instagram": "📸", "GCash": "💸", "Maya": "💳", "Canva": "🎨", "Gemini": "💎",
         "Shopee": "🛒", "Lazada": "🛍️", "Veo": "🎬", "Kling": "🎬", "ElevenLabs": "🎙️", "Reels": "🎞️"}
NUM_WORDS = {"one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "hundred",
             "thousand", "isa", "dalawa", "tatlo", "apat", "lima", "anim", "pito", "walo", "siyam", "sampu"}
SCREEN = {"video", "videos", "content", "reels", "reel", "app", "phone", "cellphone", "tiktok", "post", "ads", "ad"}
HYPE = [r"complete package", r"kayang[- ]kaya", r"\blibre\b", r"\bfree\b", r"game ?changer", r"\bgrabe\b",
        r"\bsobrang \w+", r"\bsecret\b", r"\bpanalo\b", r"\bsulit\b", r"\bmadali\b", r"\beasy\b"]
TIP = [r"\btips?\b", r"\btandaan\b", r"\bimportant(e)?\b", r"\bremember\b", r"\bmistake\b", r"\bwag\b"]
RAW = [r"\braw\b", r"\bbefore\b", r"\bdati\b"]


def _clean(t):
    return re.sub(r"[^\w₱%'’-]+", "", t)


def _short(text, limit=16):
    """Trim to whole words within `limit` characters (never 'OUTP')."""
    out = ""
    for w in text.split():
        if len(out) + len(w) + (1 if out else 0) > limit:
            break
        out = f"{out} {w}".strip()
    return out or text[:limit]


def _phrase(words, i, n=4):
    out = []
    for w in words[i:i + n]:
        out.append(_clean(w["text"]))
        if re.search(r"[.?!,]$", w["text"]):
            break
    return " ".join(x for x in out if x)


def candidates(words, speaker=None):
    c = []
    text_at = [re.sub(r"[^\w'\-₱%]", "", w["text"].lower()) for w in words]
    joined = " ".join(text_at)
    # word index for each char offset of `joined`
    starts, pos = [], 0
    for t in text_at:
        starts.append(pos)
        pos += len(t) + 1

    def idx_at(char):
        k = 0
        while k + 1 < len(starts) and starts[k + 1] <= char:
            k += 1
        return k

    for i, w in enumerate(words):
        core, b = _clean(w["text"]), text_at[i]
        if "₱" in core:
            c.append(dict(kind="price", i=i, title=core))
        elif re.search(r"\d", core) or b.strip("-") in NUM_WORDS:
            nxt = _clean(words[i + 1]["text"]) if i + 1 < len(words) else ""
            c.append(dict(kind="number", i=i, title=f"{core} {nxt}".strip().upper()))
        name = taglish.NAMES.get(b.strip("-")) or (core if core in ICONS else None)
        if name:
            c.append(dict(kind="tool", i=i, name=name))
        if b.strip("-") in SCREEN:
            c.append(dict(kind="screen", i=i, title=_phrase(words, max(0, i - 1), 3).upper()))
        if w["text"].endswith("?") and w["start"] > 3:
            j = i
            while j > 0 and i - j < 5 and not re.search(r"[.?!]$", words[j - 1]["text"]):
                j -= 1
            c.append(dict(kind="question", i=j, say=" ".join(_clean(x["text"]) for x in words[j:i + 1]) + "?"))
    for kind, pats in (("hype", HYPE), ("tip", TIP), ("raw", RAW)):
        for p in pats:
            for m in re.finditer(p, joined):
                i = idx_at(m.start())
                c.append(dict(kind=kind, i=i, title=_phrase(words, i, 3).upper()))
    # lists: 3+ short comma-separated items ("text, animation, transition, and ...")
    chunks, cur = [], []
    for i, w in enumerate(words):
        cur.append(i)
        if re.search(r"[,.?!]$", w["text"]) or i == len(words) - 1:
            chunks.append((cur, w["text"][-1:] == ","))
            cur = []
    run, prev = [], None
    for idxs, comma in chunks + [([], False)]:
        if comma and len(idxs) <= 2:
            if not run and prev and prev[1]:  # "some text, animation, ..." → "text" is item 1
                run.append(prev[0][-1:])
            run.append(idxs)
            prev = (idxs, comma)
            continue
        prev = (idxs, comma)
        if len(run) >= 2:
            items = [" ".join(_clean(words[k]["text"]) for k in r) for r in run]
            if idxs and len(idxs) <= 3 and taglish.bare(words[idxs[0]]["text"]) not in ("and", "at", "or", "o"):
                items.append(" ".join(_clean(words[k]["text"]) for k in idxs))
            if len(items) >= 3:
                c.append(dict(kind="list", i=run[0][0], items=[_short(x) for x in items[:4]]))
        run = []
    # repeated lead-ins: "kung paano X, kung paano Y" / "how to X, how to Y" / "step one…"
    for lead_in in (("kung", "paano"), ("how", "to"), ("paano",), ("step",)):
        n = len(lead_in)
        hits = [i for i in range(len(words) - n) if tuple(text_at[i:i + n]) == lead_in
                and not (n == 1 and i and text_at[i - 1] == "kung")]
        groups, g = [], []
        for i in hits:
            if g and words[i]["start"] - words[g[-1]]["start"] > 6:
                groups.append(g)
                g = []
            g.append(i)
        groups.append(g)
        for g in groups:
            if len(g) >= 2:
                stop = {"ng", "sa", "ang", "na", "yung", "the", "of", "and", "at", "a", "to", "mo", "ko"}
                items = []
                for i in g:
                    item = []
                    for j in range(i + n, min(i + n + 2, len(words))):
                        if text_at[j] in lead_in or (item and text_at[j] in stop):
                            break
                        item.append(_clean(words[j]["text"]))
                        if re.search(r"[.?!,]$", words[j]["text"]):
                            break
                    items.append(" ".join(item))
                c.append(dict(kind="list", i=g[0], items=[_short(x) for x in items[:4] if x]))
    if speaker:
        name, _, role = speaker.partition("|")
        intro = next((i for i, t in enumerate(text_at) if t in ("ako", "im", "i'm")), None)
        c.append(dict(kind="intro", i=intro if intro is not None else -1, name=name.strip(), role=role.strip()))
    return c


def plan(words, t0, t1, every=3.2, lead=0.3, speaker=None):
    """Non-overlapping element windows [{kind, start, end, ...}] inside (t0, t1),
    at least `every` seconds between element starts, one big element at a time."""
    if not words:
        return []
    picked, count = [], {}
    cands = candidates(words, speaker)
    cands.sort(key=lambda x: (PRIORITY.index(x["kind"]), words[max(0, x["i"])]["start"]))
    def free(start, end, kind):
        return (end <= t1 - 0.8
                and not any(start < p["end"] + 0.5 and end > p["start"] - 0.5 for p in picked)
                and not any(abs(start - p["start"]) < every for p in picked)
                and not any(p["kind"] == kind and abs(start - p["start"]) < 9 for p in picked))

    for c in cands:
        if count.get(c["kind"], 0) >= MAX_PER_KIND[c["kind"]]:
            continue
        if c["i"] >= 0:
            tries = [max(words[c["i"]]["start"] - lead, t0 + 0.3)]
        else:  # name tag: the first free slot after the hook
            tries = [t0 + 0.3 + 0.5 * k for k in range(int(max(0, t1 - t0) * 2))]
        for start in tries:
            end = start + DUR[c["kind"]]
            if free(start, end, c["kind"]):
                picked.append({**c, "start": start, "end": end})
                count[c["kind"]] = count.get(c["kind"], 0) + 1
                break
    return sorted(picked, key=lambda p: p["start"])


def scene(el, media, face, look, brand, raw_media=None, cap_y=0.75):
    """Istayle scene (style + props) for one planned element. `face` = (cx, cy, bottom)
    in output-frame fractions or None. Stickers stay above the caption line `cap_y`."""
    top = cap_y - 0.12
    cx, cy, bottom = face or (0.5, 0.4, 0.55)
    away = 0.24 if cx > 0.5 else 0.76  # the side of the frame without the face
    k = el["kind"]
    if k == "raw" and raw_media:
        return "J11", {"oldMedia": raw_media, "newMedia": media, "oldText": "Raw take",
                       "newText": "Auto-edited", "labels": ["RAW", "EDITED"]}
    if k in ("price", "number"):
        return "G11", {"media": media, "title": el["title"], "position": "top", "titleAt": 0.25}
    if k == "list":
        def sx(t, n):  # long labels move in from the edge so the whole sticker stays on screen
            half = min(0.45, 0.015 * (len(t) + 3)) + 0.02  # sticker half-width + margin
            return min(1 - half, max(half, away + (0.03 if n % 2 else -0.03)))
        st = [{"text": f"✓ {t.upper()}", "x": round(sx(t, n), 3), "y": min(top, 0.19 + 0.14 * n)}
              for n, t in enumerate(el["items"])]
        return "B21", {"media": media, "stickers": st}
    if k == "tool":
        icon = ICONS.get(el["name"], "⚡")
        ring = [(cx - 0.3, cy - 0.12), (cx + 0.3, cy - 0.16), (cx - 0.33, cy + 0.03), (cx + 0.33, cy + 0.05)]
        st = [{"text": el["name"], "x": min(0.82, max(0.18, ring[0][0])), "y": max(0.18, ring[0][1])}]
        st += [{"emoji": e, "x": min(0.86, max(0.14, x)), "y": min(top, max(0.16, y))}
               for e, (x, y) in zip([icon, "⚡", "✨"], ring[1:])]
        return "B21", {"media": media, "stickers": st}
    if k == "screen":
        return "D5", {"media": media, "title": el["title"][:28], "side": "right"}
    if k == "question":
        return "B36", {"media": media, "say": el["say"][:40], "side": "left" if cx > 0.5 else "right"}
    if k == "hype":
        return "B48", {"media": media, "text": el["title"][:22], "text2": (brand.get("handle") or el["title"])[:22]}
    if k == "tip":
        fh = max(0.12, 2 * (bottom - cy))
        mark = {"type": "circle", "x": cx, "y": cy, "w": min(0.85, fh * 1.25 * 16 / 9 * 0.62), "h": fh * 1.35,
                "at": 0.3, "label": el["title"].split()[0] + "!", "color": brand.get("primary", "#FF3B30")}
        return "B11", {"media": media, "marks": [mark]}
    if k == "intro":
        return "G10", {"media": media, "name": el["name"], "role": el["role"]}
    return "U1", {"media": media}
