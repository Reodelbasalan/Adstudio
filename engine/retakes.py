"""Retake killer: finds stutters and false starts in a word transcript so the
first, broken take is cut and the clean one stays.

  stutter     a 1-4 word run said twice in a row: "ito ito", "pwede tayo pwede tayo"
  false start a phrase the speaker restarts: "Ang ads mo, ang ads mo ay hindi..."

Lists like "kung paano mag-generate, kung paano mag-prompt" are NOT retakes:
a false start needs at least 80% of its words repeated at the start of the
next phrase. Always read the returned `text` before trusting a cut.
"""
import re

SKIP_SINGLE = {"na", "ng", "sa", "ang", "yung", "is", "the", "a", "and", "so", "ay", "mga", "to", "po"}


def _n(text):
    return re.sub(r"[^\w]", "", text.lower())


def _phrases(words, gap=0.35):
    out, cur = [], []
    for i, w in enumerate(words):
        cur.append(i)
        nxt = words[i + 1] if i + 1 < len(words) else None
        if nxt is None or nxt["start"] - w["end"] > gap or re.search(r"[.?!,;:]$", w["text"]):
            out.append(cur)
            cur = []
    return out


def find(words, max_gap=1.2):
    found = []
    # 1) stutters
    i = 0
    while i < len(words):
        hit = None
        for k in (4, 3, 2, 1):
            a, b = words[i:i + k], words[i + k:i + 2 * k]
            if len(b) < k or not all(_n(x["text"]) for x in a):
                continue
            if [_n(x["text"]) for x in a] == [_n(x["text"]) for x in b] and b[0]["start"] - a[-1]["end"] < max_gap:
                if k == 1 and _n(a[0]["text"]) in SKIP_SINGLE:
                    continue
                hit = k
                break
        if hit:
            a, b = words[i:i + hit], words[i + hit:i + 2 * hit]
            found.append({"start": a[0]["start"], "end": b[0]["start"], "reason": "stutter",
                          "text": " ".join(x["text"] for x in a + b)})
            i += hit
        else:
            i += 1
    # 2) false starts (phrase restarted by the next phrase)
    ph = _phrases(words)
    for p, q in zip(ph, ph[1:]):
        A = [_n(words[i]["text"]) for i in p]
        B = [_n(words[i]["text"]) for i in q]
        if len(A) < 2 or len(B) <= len(A) - 1:
            continue
        k = 0
        while k < min(len(A), len(B)) and A[k] == B[k]:
            k += 1
        if k >= 2 and k >= 0.8 * len(A) and words[q[0]]["start"] - words[p[-1]]["end"] < 2.5:
            s, e = words[p[0]]["start"], words[q[0]]["start"]
            if not any(f["start"] <= s < f["end"] for f in found):
                found.append({"start": s, "end": e, "reason": "false start",
                              "text": " ".join(words[i]["text"] for i in p) + " → " +
                                      " ".join(words[i]["text"] for i in q[:len(p) + 2]) + "…"})
    found.sort(key=lambda f: f["start"])
    for f in found:
        f["start"], f["end"] = round(f["start"], 3), round(max(f["start"], f["end"] - 0.02), 3)
    return found
