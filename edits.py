"""Open finished automated edits (editor-skills / viral-editor engines) as normal timelines.

Reads the plan files the studio engines already write, and changes nothing in them:
  portfolio   reels/src/portfolio/plans.json + projects/*/work/<id>_audio.json
  product     reels/src/gluta/pf.json
  file        any JSON in the simple format described in README.md ("Open an edit from another engine")

Result: {name, aspect, dur, media: {key: path}, items: [...], notes: [...]}. Positions are in
1080-wide pixels in the plans; text sizes in AdStudio are for a 720-wide frame, hence K.
"""
import glob
import hashlib
import json
import os
import re
import subprocess

import numpy as np

SR = 48000
K = 720 / 1080
GOLD, FOREST, DEEP, MINT = "#F2B83B", "#243E36", "#172A23", "#F1F7ED"
TONES = {"forest": (FOREST, "#ffffff"), "mint": (MINT, FOREST), "gold": (GOLD, DEEP), "coral": ("#E07A5F", "#ffffff")}
GRADES = {"cold": dict(s=-45, b=-20, c=5, h=12), "warm": dict(s=15, b=4, c=4), "night": dict(s=10, b=-8, c=12),
          "bright": dict(s=18, b=4, c=6), "dull": dict(s=-75, b=-22, c=-22)}
# "x:" ones are the two-clip transitions in transitions.js
TRANS = {"whip": "x:whip", "push": "x:slideleft", "slide": "x:slideleft", "pushup": "x:slideup", "zoom": "zoom-out", "zoomthru": "x:crosszoom",
         "punch": "zoom-out", "spin": "x:spin", "glitch": "x:glitch", "mask": "x:blur", "fade": "fade", "leak": "x:lightleak", "burn": "x:lightleak",
         "stripes": "x:blinds", "portal": "x:circle"}
FLASH = {"flash", "glare"}


# ---------------------------------------------------------------- small helpers
def read(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def db(x):
    return 10 ** (x / 20)


def rms_db(x):
    return 20 * np.log10(np.sqrt(np.mean(x ** 2)) + 1e-12) if len(x) else -120.0


def pcm(path, start=0, dur=None):
    cmd = ["ffmpeg", "-v", "error", "-ss", str(start), *(["-t", str(dur)] if dur else []), "-i", path,
           "-vn", "-ac", "1", "-ar", str(SR), "-f", "f32le", "-"]
    return np.frombuffer(subprocess.run(cmd, capture_output=True, check=True).stdout, np.float32)


def sound(cache, path, start=0, dur=None):
    """Lossless copy of a sound: browsers cannot seek exactly inside an mp3."""
    st = os.stat(path)
    out = os.path.join(cache, hashlib.sha1(f"{path}|{st.st_mtime}|{start}|{dur}".encode()).hexdigest()[:16] + ".flac")
    if not os.path.exists(out):
        os.makedirs(cache, exist_ok=True)
        tmp = out[:-5] + ".tmp.flac"
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-ss", str(start), *(["-t", str(dur)] if dur else []), "-i", path,
                        "-vn", "-ac", "2", "-ar", str(SR), tmp], check=True)
        os.replace(tmp, out)
    return out


class Edit:
    def __init__(self, name, dur, aspect="9:16"):
        self.name, self.dur, self.aspect = name, dur, aspect
        self.media, self.items, self.notes = {}, [], []
        self.names = {}

    def use(self, path, name=None):
        """Media keys are stable, so the same file is loaded once."""
        key = "s" + hashlib.sha1(path.encode()).hexdigest()[:14]
        self.media[key] = path
        self.names[key] = name or os.path.basename(path)
        return key

    def clip(self, path, lane, t0, t1, origin, name=None, **kw):
        if t1 - t0 < .05:
            return
        if not os.path.isfile(path):
            return self.notes.append("missing file: " + os.path.basename(path))
        self.items.append(dict(media=self.use(path, name), lane=lane, start=round(t0, 4), dur=round(t1 - t0, 4), origin=origin, **kw))

    def text(self, s, top, px, t0, t1, origin, lane="t2", **kw):
        """top and px as in the engine (1080 wide)."""
        s = re.sub(r"\*(.+?)\*", r"\1", str(s or "")).strip()
        if not s or t1 - t0 < 0.05:
            return
        n = s.count("\n") + 1
        self.items.append(dict(text=s, lane=lane, start=round(t0, 4), dur=round(t1 - t0, 4), origin=origin,
                               **{**dict(size=round(px * K, 1), y=round((top + px * 1.18 * n / 2) / 1920, 4), maxW=.95, strokeW=0,
                                         font="Poppins", weight=900, animIn="pop", animOut="fade", animDur=.25), **kw}))

    def pill(self, s, top, px, t0, t1, origin, bg, fg, **kw):
        self.text(s, top + px * .2, px, t0, t1, origin, **{**dict(bg=True, bgColor=bg, bgOpacity=1, color=fg, shadow=False), **kw})

    def captions(self, groups, top, px, t_off, **kw):
        for g, end in groups:
            words = [re.sub(r"[.,!?…:]+$", "", w["w"]).replace(" ", "\u00a0") for w in g]
            t0 = max(0, g[0]["s"] - .04)
            if any(a <= g[0]["s"] < b for a, b in t_off):
                continue
            ws = [[round(max(0, w["s"] - t0), 3), round(w["e"] - t0, 3)] for w in g]
            self.text(" ".join(words), top, px, t0, end, "words", lane="t1", isCaption=True, words=ws, caps=True,
                      loop="karaoke", stroke="#000000", animDur=.12, animOut="none", **kw)

    def out(self):
        return dict(name=self.name, aspect=self.aspect, dur=self.dur, media=self.media, names=self.names, items=self.items,
                    notes=sorted(set(self.notes)))


def fit(text, w, big):
    return min(big, int(w / (0.68 * max(1, len(text)))))


def words_of(x):
    """All readable words inside a designed card, in order."""
    got = []
    for k in ("kicker", "title", "head", "big", "text", "label", "lines", "labels", "sub", "code"):
        v = x.get(k)
        for s in v if isinstance(v, list) else [v]:
            if isinstance(s, dict):
                s = s.get("text")
            if isinstance(s, str) and s.strip():
                got.append(s.strip())
    return got


# ---------------------------------------------------------------- portfolio engine (viral-editor default)
def phrases(words):
    res, cur = [], []
    for w in words:
        cur.append(w)
        if re.search(r"[.,!?…:]$", w["w"]) or len(cur) == 4 or len(" ".join(x["w"] for x in cur)) > 20:
            res.append(cur)
            cur = []
    res += [cur] if cur else []
    return [(g, min(g[-1]["e"] + .12, res[i + 1][0]["s"] - .04 if i + 1 < len(res) else 1e9)) for i, g in enumerate(res)]


def head_font(th):
    f = (th.get("head") or "").lower()
    if "bebas" in f:
        return dict(font="Bebas Neue", weight=400)
    if "abril" in f:
        return dict(font="Playfair Display", weight=900)
    return dict(font="Poppins", weight=900) if "poppins" in f or not f else dict(font="Anton", weight=400)


def portfolio(root, id_, cache):
    p = read(os.path.join(root, "reels", "src", "portfolio", "plans.json"))[id_]
    pub = os.path.join(root, "reels", "public")
    F = lambda s: os.path.join(pub, "portfolio", id_, s)  # noqa: E731
    th, D = p["theme"], p["dur"]
    acc, ink, hf, hs = th["accent"], th.get("ink") or "#111111", head_font(th), th.get("headScale") or 1
    up = th.get("upper") is not False
    e = Edit(id_, D)
    for i, s in enumerate(p["shots"]):
        kw = dict(fit="cover", kenburns=False, volume=0)
        if s.get("grade") in GRADES:
            kw["adj"] = GRADES[s["grade"]]
        tr = s.get("trans")
        if tr and i:
            kw.update(transIn="flash" if tr in FLASH else TRANS.get(tr, "fade"), transDur=.28)
        z, a = s.get("zoom") or .1, s.get("amp") or 1
        kw["cam"] = dict(k=s.get("move") or "in", z=round(z * a, 3))
        f = s.get("fit")
        if f == "wide":
            kw.update(box=[24, 700, 1032, 581], mask="rounded", cam=None)
        elif f == "phone":
            kw.update(box=[326, 610, 428, 761], mask="rounded", cam=None)
        elif f == "band":
            kw.update(fit="contain", scale=1.333)
        elif f in ("site", "laptop"):
            kw["cam"] = dict(k="scroll", a=s.get("scrollFrom") or 0, b=(s.get("scrollFrom") or 0) + (s.get("scroll") or .55))
            e.notes.append("website shots scroll full screen, without the phone or laptop frame")
        if s.get("matte") or s.get("split"):
            e.notes.append("cut-out and split-screen shots show the plain clip")
        e.clip(F(s["src"]), "main", s["t0"], s["t1"], f"shots[{i}]", **kw)

    cards = p.get("cards") or []
    big = [(c["t0"], c["t1"]) for c in cards]
    for i, x in enumerate(p.get("supers") or []):
        o, t0, t1, y = f"supers[{i}]", x["t0"], x["t1"], x.get("y") or 520
        kind = x["kind"]
        if kind in ("hook", "title"):
            lines = x["lines"]
            px = min(170 if kind == "hook" else 120, 980 / (max(map(len, lines)) * .62) * hs)
            if x.get("kicker"):
                e.pill(x["kicker"], y, 30, t0, t1, o + ".kicker", acc, ink)
                y += 64
            e.text("\n".join(lines), y, px, t0, t1, o, caps=up, **{**hf, "animIn": "slide-up"})
        elif kind == "label":
            e.text(x["lines"][0], y, 64, t0, t1, o, **hf)
        elif kind == "check":
            for j, it in enumerate(x["items"]):
                e.pill("✓  " + it["text"], y + j * 132 + 20, 50, it["t"], t1, f"{o}.items[{j}]", "#08141a", "#ffffff", bgOpacity=.7, animIn="slide-up")
        elif kind == "chips":
            rows, w = [[]], 0
            for j, it in enumerate(x["items"]):
                n = len(it["text"]) * 26 + 70
                if rows[-1] and w + n > 980:
                    rows, w = rows + [[]], 0
                rows[-1].append((j, it, n))
                w += n
            for r, row in enumerate(rows):
                x0 = 540 - sum(n for *_, n in row) / 2
                for j, it, n in row:
                    e.pill(it["text"], y + r * 90, 40, it["t"], t1, f"{o}.items[{j}]", acc, ink, x=round((x0 + n / 2) / 1080, 4))
                    x0 += n
        else:  # words
            for j, it in enumerate(x["items"]):
                e.text(it["text"], y + j * 168 * hs, 168 * hs, it["t"], t1, f"{o}.items[{j}]", caps=up, **hf)

    logo, badge = th.get("logo"), th.get("badge")
    end = min([c["t0"] for c in cards if c["kind"] == "end"] + [D])
    if logo:
        e.clip(os.path.join(pub, logo), "ov", min(.6, end / 2), end, "theme.logo", box=[60, 150, 260, 96], align="left", kenburns=False)
    else:
        e.text(p.get("brand"), 150, 52 * hs, min(.6, end / 2), end, "brand", x=.06, align="left", anchor="left", caps=up, animIn="fade", **hf)
    for i, c in enumerate(cards):
        o, t0, t1, kind = f"cards[{i}]", c["t0"], c["t1"], c["kind"]
        if c.get("bg"):
            e.clip(F(c["bg"]), "ov", t0, t1, o + ".bg", fit="cover", scale=1.15, x=.5, y=.5, adj=dict(b=-55, blur=14), kenburns=False)
        if kind in ("end", "logo"):
            if badge:
                e.clip(os.path.join(pub, badge), "ov", t0, t1, o + ".badge", box=[240, 380, 600, 600], mask="circle", kenburns=False, transIn="zoom-in", transDur=.35)
            else:
                e.text(p.get("brand"), 620, 150 * hs, t0, t1, o + ".brand", caps=up, **hf)
            y = 1060
            if c.get("cta"):
                e.pill(c["cta"], y, min(56, fit(c["cta"], 900, 56)), t0 + .4, t1, o + ".cta", acc, ink, loop="pulse")
                y += 130
            if c.get("sub"):
                e.text(c["sub"], y, 36, t0 + .5, t1, o + ".sub", weight=800, animIn="fade")
            continue
        e.notes.append(f"{kind} cards are plain text boxes here")
        if c.get("product"):
            e.clip(F(c["product"]), "ov", t0, t1, o + ".product", box=[330, c.get("productY") or 420, 420, 546], kenburns=False, transIn="zoom-in", transDur=.3)
        y = c.get("y") or 560
        if c.get("kicker"):
            e.text(c["kicker"], y, 32, t0, t1, o + ".kicker", color=acc)
            y += 60
        if c.get("title"):
            e.pill("\n".join(c["title"]), y, 120 * hs, t0, t1, o + ".title", "#0a0a0c", "#ffffff", bgOpacity=.78, **hf)
            y += 150 * hs * len(c["title"]) + 40
        if c.get("lines"):
            e.text("\n".join(c["lines"]), y, 44, t0 + .4, t1, o + ".lines", animIn="fade")
        if c.get("badge"):
            e.pill(c["badge"], (c.get("y") or 560) - 70, 70 * hs, t0 + .45, t1, o + ".badge", acc, ink, x=.8, rot=10, **hf)
        cols = c.get("cols") or 2
        for j, it in enumerate(c.get("items") or []):
            io = f"{o}.items[{j}]"
            if kind == "grid":
                w, h = (300, c.get("tileH") or 360) if cols == 3 else (440, c.get("tileH") or 360)
                x0, y0 = 540 - cols * (w + 20) / 2 + 10 + (j % cols) * (w + 20), y + (j // cols) * (h + 22)
                if it.get("img"):
                    e.clip(F(it["img"]), "ov", it["t"], t1, io + ".img", box=[x0, y0, w, h], mask="rounded", kenburns=False)
                e.pill(it["text"], y0 + h - 70, 30, it["t"], t1, io, "#0a0318", "#ffffff", bgOpacity=.8, x=round((x0 + w / 2) / 1080, 4), maxW=.4)
            elif kind == "chat":
                me = it.get("from") == "me"
                e.pill(it["text"], 600 + j * 120, 36, it["t"], t1, io, "#1E7BFF" if me else "#E9EEF0", "#ffffff" if me else "#1b1b1b", x=.6 if me else .4, maxW=.6)
            else:
                e.pill(f"{j + 1}  " + it["text"], y + j * 130, 46, it["t"], t1, io, "#0a0a0c", "#ffffff", bgOpacity=.78)

    for i, s in enumerate(p.get("stickers") or []):
        o, kind, t0, t1 = f"stickers[{i}]", s["kind"], s["t0"], s["t1"]
        pos = dict(x=round(s.get("x", 540) / 1080, 4), y=round(s.get("y", 960) / 1920, 4), rot=s.get("rot", 0))
        txt = s.get("text") or ""
        if kind == "emoji":
            e.text(txt, 0, 170, t0, t1, o, loop="float", **pos)
        elif kind in ("arrow", "circle"):
            e.text("👇" if kind == "arrow" else "◯", 0, 150 if kind == "arrow" else 420, t0, t1, o, loop="float", color=acc, **{**pos, "weight": 400 if kind == "circle" else 900})
        elif kind in ("ui", "counter"):
            v = f"{s.get('prefix', '')}{s.get('value', '')}{s.get('suffix', '')}"
            e.pill("\n".join(filter(None, [v, txt, s.get("sub")])), 0, 54, t0, t1, o, "#ffffff", "#1b1b1b", **pos)
        elif kind in ("notif", "bubble"):
            e.pill("\n".join(filter(None, [txt, s.get("sub")])), 0, 38, t0, t1, o, "#ffffff", "#1b1b1b", **{**pos, "weight": 800})
        else:
            e.pill({"x": "✕ ", "check": "✓ ", "warn": "⚠️ "}.get(kind, "") + txt, 0, 46, t0, t1, o,
                   {"x": "#E5484D", "warn": "#E5484D", "check": "#2EA56A"}.get(kind, acc), ink if kind == "badge" else "#ffffff", **pos)
    for i, m in enumerate(p.get("motion") or []):
        o, t0, t1 = f"motion[{i}]", m["t0"], m["t1"]
        txt = m.get("text") or ("\n".join(m["labels"]) if m.get("labels") and all(isinstance(s, str) for s in m["labels"]) else "")
        if m["kind"] == "counter":
            txt = f"{m.get('to', '')}\n{txt}"
        if not txt:
            e.notes.append("wordless motion graphics (trackers, bursts, frames) are not on this timeline")
            continue
        if m["kind"] not in ("kinetic", "float3d", "wordpop", "typechip"):
            e.notes.append("designed motion graphics show only their words")
        px = min(m.get("size") or 84, 980 / (max(len(s) for s in txt.split("\n")) * .6))
        y = m.get("y") or 640
        if m["kind"] != "kinetic":
            y -= px * .6
        mix = m.get("color") in ("brand", "brandMix")
        kw = dict(x=round(m["x"] / 1080, 4)) if m.get("x") and len(txt) < 14 else {}
        e.text(txt, y, px, t0, t1, o, color=acc if mix else "#ffffff", **{**hf, **kw})
        if m.get("sub"):
            e.text(m["sub"], y + px * 1.25 * (txt.count("\n") + 1), 44, t0 + .15, t1, o + ".sub", weight=800)

    e.captions(phrases(p.get("words") or []), 1330, 54, p.get("capOff") or big, hl=acc, strokeW=3, shadow=True)
    audio(root, id_, e, cache)
    return e


def audio_file(root, id_):
    got = glob.glob(os.path.join(root, "projects", "*", "work", glob.escape(id_) + "_audio.json"))
    return max(got, key=os.path.getmtime) if got else None


def audio(root, id_, e, cache):
    """Same levels as the engine's mix.py; music dips through AdStudio's own ducking, so it follows your changes."""
    path = audio_file(root, id_)
    if not path:
        return e.notes.append("no sound plan found for this edit")
    A, D = read(path), e.dur
    MX, vr, vpk = A.get("mix") or {}, -13.0, 7.0
    if A.get("vo"):
        v = A["vo"] if os.path.isfile(A["vo"]) else os.path.join(os.path.dirname(os.path.dirname(path)), "vo", re.split(r"[\\/]", A["vo"])[-1])
        if os.path.isfile(v):
            raw = pcm(v)
            act = np.zeros(len(raw), bool)
            pieces = [(a, len(raw) / SR if b is None else b, d) for a, b, d in A.get("pieces") or [[0, None, 0]]]
            for a, b, d in pieces:
                for w in A["words"]:
                    act[max(0, int((w["s"] - .1 - d + a) * SR)):max(0, int((min(w["e"] + .15 - d + a, b)) * SR))] = True
            vr, vpk = rms_db(raw[act]), 20 * np.log10(np.abs(raw).max() + 1e-9)
            f = sound(cache, v)
            for j, (a, b, d) in enumerate(pieces):
                e.clip(f, "a1", d, min(D, d + b - a), f"audio.pieces[{j}]", trimIn=round(a, 4), voice=True, name="Voice-over.flac")
        else:
            e.notes.append("missing file: " + os.path.basename(v))
    m = A.get("music")
    if m:
        f = os.path.join(root, "assets", "music", "mixkit", m["file"])
        if os.path.isfile(f):
            f = sound(cache, f, m.get("start") or 0, D + 1)
            under, gap = MX.get("musUnder", 16), MX.get("musGap", 7)
            e.clip(f, "a2", 0, D, "audio.music", volume=round(float(db(vr - gap - rms_db(pcm(f)))), 4), duck=round(db(gap - under), 3), fadeIn=.15, fadeOut=.4, name="Music.flac")
    kit = os.path.join(root, "reels", "public", "sfx", "kit")
    peaks = {}
    for j, s in enumerate(A.get("sfx") or []):
        f = os.path.join(kit, s["name"] + ".wav")
        if os.path.isfile(f) and s["t"] < D:
            if f not in peaks:
                x = pcm(f)
                peaks[f] = (np.abs(x).max() + 1e-9, len(x) / SR)
            pk, n = peaks[f]
            e.clip(f, "fx", max(0, s["t"]), min(D, s["t"] + n), f"audio.sfx[{j}]", volume=round(float(db(vpk - MX.get("sfxUnder", 19) + s["db"]) / pk), 4))
    for j, s in enumerate(A.get("foley") or []):
        f = os.path.normpath(os.path.join(root, "assets", "sfx", s["file"]))
        if os.path.isfile(f) and s["t"] < D:
            x = pcm(f, 0, s["dur"])
            g = min(db(vr + s["db"] - rms_db(x)), db(vpk - 3) / (np.abs(x).max() + 1e-9))
            e.clip(f, "fx", s["t"], min(D, s["t"] + min(s["dur"], len(x) / SR)), f"audio.foley[{j}]", volume=round(float(g), 4), fadeIn=s.get("fade", 0), fadeOut=s.get("fade", 0))


# ---------------------------------------------------------------- product engine (shop creatives)
def product(root, id_, cache):
    v = read(os.path.join(root, "reels", "src", "gluta", "pf.json"))[id_]
    pub, T, D = os.path.join(root, "reels", "public"), v["end"], v["frames"] / 30
    F = lambda s: os.path.join(pub, s)  # noqa: E731
    e = Edit(id_, D)
    cues, k = [], v.get("sfxk") or .3
    cue = lambda t, s, vol: cues.append((max(0, t), s, vol * k))  # noqa: E731
    auto = ["whip", "zoomthru", "glare", "slide", "leak", "mask"]
    TS = {"glare": [(-.12, "whoosh_soft", .55), (0, "sparkle", .35)], "zoomthru": [(-.15, "whoosh_big", .45)], "slide": [(-.1, "whoosh", .5)],
          "whip": [(-.12, "whoosh_fast", .6)], "leak": [(-.1, "whoosh_soft", .5), (.05, "sparkle", .3)],
          "mask": [(-.08, "whoosh_soft", .5), (.1, "pop_clean", .35)], "flash": [(-.03, "camera_click", .6)]}

    def layer(s, lane, t0, t1, o, box=None, **kw):
        """crop = [x, y, w, h] inside the source, shown filling the frame (or the box)."""
        if not s.get("src"):
            return
        w, h = s.get("w") or 1080, s.get("h") or 1920
        if box:
            kw.update(box=box, mask="rounded")
        else:
            cx, cy, cw, ch = s.get("crop") or [0, 0, w, h]
            q = max(1080 / cw, 1920 / ch)
            kw.update(fit="cover", scale=round(q / max(1080 / w, 1920 / h) * (s.get("z") or 1), 4),
                      x=round(((1080 - cw * q) / 2 - cx * q + w * q / 2) / 1080, 4), y=round(((1920 - ch * q) / 2 - cy * q + h * q / 2) / 1920, 4))
        if s.get("kind") == "video":
            kw.update(trimIn=s.get("from") or 0, speed=s.get("rate") or 1, volume=0)
        e.clip(F(s["src"]), lane, t0, t1, o, **{"kenburns": False, **kw})

    prev = None
    for i, s in enumerate(v["shots"]):
        o, t0, t1 = f"shots[{i}]", s["t0"], s["t1"]
        tr = s.get("tin") or ("none" if i == 0 else "cut" if prev < .9 else auto[(i - 1) % 6])
        prev = t1 - t0
        for d, n, vol in TS.get(tr, []):
            cue(t0 + d, n, vol)
        for p in (s.get("punch") or []) + ((s.get("a") or {}).get("punch") or []) + ((s.get("b") or {}).get("punch") or []):
            cue(p, "hit_bass", .4)
        kw = dict(cam=dict(k="in", z=.06))
        if tr not in ("none", "cut"):
            kw.update(transIn="flash" if tr in FLASH else TRANS.get(tr, "fade"), transDur=.27)
        kind = s["kind"]
        if kind in ("video", "image"):
            layer(s, "main", t0, t1, o, [(1080 - s["cw"]) / 2, s.get("top") or 470, s["cw"], 900] if s.get("mode") and s.get("cw") else None, **kw)
            continue
        tiles = s.get("tiles") or (s["cards"] if isinstance(s.get("cards"), list) else None) or [x for x in (s.get("a"), s.get("b")) if x]
        if kind != "bg":
            e.notes.append("grid and split shots are separate pictures on the overlay track")
        n = max(1, len(tiles))
        cols = 1 if n <= 2 else 2
        rows = -(-n // cols)
        for j, g in enumerate(tiles):
            layer(g, "ov", max(t0, g.get("at") or t0), t1, f"{o}.tiles[{j}]", [20 + (j % cols) * 1040 / cols, 300 + (j // cols) * 1200 / rows, 1040 / cols - 12, 1200 / rows - 12])

    for i, x in enumerate(v["overlays"]):
        o, kind, t0, t1 = f"overlays[{i}]", x["type"], x["t0"], x["t1"]
        at, top = x.get("at") if x.get("at") is not None else t0, x.get("top") or 470
        if kind == "title":
            y = top
            for j, l in enumerate(x["lines"]):
                a = l["at"] if l.get("at") is not None else t0 + j * 5 / 30
                px = fit(l["text"], 960, l.get("size") or 84)
                e.pill(l["text"], y, px, a, t1, f"{o}.lines[{j}]", GOLD if l.get("hi") else FOREST, DEEP if l.get("hi") else "#ffffff", rot=1.4 if j % 2 else -1.4)
                y += px * 1.18 + 44
                cue(a, (v.get("titleHit") or "hit_bass") if j else "whoosh_fast", .55 if j else .6)
        elif kind == "chip":
            bg, fg = TONES.get(x.get("tone") or "forest", TONES["forest"])
            e.pill(x["text"], x.get("top") or 1100, fit(x["text"], 900, x.get("size") or 54), at, t1, o, bg, fg, rot=x.get("rot", -2), loop="float")
            cue(at, "pop_clean", .75)
        elif kind == "label":
            e.pill(x["text"], top, fit(x["text"], 900, 64), at, t1, o, DEEP, "#ffffff", bgOpacity=.9, animIn="fade")
            if x.get("sub"):
                e.text(x["sub"], top + 110, 32, at + .25, t1, o + ".sub", weight=800, color=GOLD, animIn="fade")
            cue(at, "whoosh", .45)
            cue(at + .15, "pop_clean", .5)
        elif kind == "note":
            e.text(x["text"], x.get("top") or 1440, 25, t0, t1, o, weight=800, animIn="none", animOut="none")
        elif kind == "cta":
            y, tap = x.get("top") or 1130, x["tap"] if x.get("tap") is not None else at + .47
            e.pill(x.get("btn") or "SHOP NOW", y, 76, at, t1, o + ".btn", GOLD, DEEP, loop="pulse")
            if x.get("sub"):
                e.pill(x["sub"], y + 160, fit(x["sub"], 900, 40), at + .27, t1, o + ".sub", DEEP, "#ffffff")
            for q in ((at, "whoosh_fast", .5), (tap, "click_button", .8), (tap + .08, "ding", .45)):
                cue(*q)
        elif kind == "speed":
            cue(t0, "whoosh_big", .4)
        else:
            e.notes.append(f"{kind} cards are plain text boxes here")
            y = top
            head = words_of(x)
            if head:
                e.pill("\n".join(head), y, min(fit(max(head, key=len), 900, 60), 60), at, t1, o, DEEP, "#ffffff", bgOpacity=.9)
                y += 80 * len(head) + 40
                cue(at, "whoosh_soft", .5)
            sub = x.get("items") or x.get("rows") or x.get("msgs") or [d for d in (x.get("a"), x.get("b")) if isinstance(d, dict)]
            pics = [it for it in sub if it.get("src")]
            for j, it in enumerate(sub):
                a = next((it[q] for q in ("t", "at") if it.get(q) is not None), at)
                if it.get("src"):
                    w = 1000 / len(pics)
                    e.clip(F(it["src"]), "ov", a, t1, f"{o}.items[{j}].src", box=[40 + j * w, y, w - 16, 760], kenburns=False, transIn="zoom-in", transDur=.25)
                    e.pill("\n".join(words_of(it)), y + 780, 30, a, t1, f"{o}.items[{j}]", DEEP, "#ffffff", x=round((40 + j * w + w / 2) / 1080, 4), maxW=.4)
                else:
                    s = "\n".join(words_of(it))
                    if s:
                        e.pill(s, y, fit(max(s.split("\n"), key=len), 900, 46), a, t1, f"{o}.items[{j}]", MINT, FOREST)
                        y += 62 * (s.count("\n") + 1) + 40
                cue(a, "pop_clean", .5)

    im = v.get("endImg")
    if im and D > T:
        H = round(820 * im["ratio"])
        e.clip(F(im["src"]), "main", T, D, "end", fit="cover", adj=dict(b=-50, blur=16), scale=1.15, kenburns=False)
        e.clip(F(im["src"]), "ov", T, D, "endImg", box=[130, 470, 820, H], mask="rounded", kenburns=False, transIn="zoom-in", transDur=.4)
        e.text(v.get("endSub"), 500 + H, fit(v.get("endSub") or "", 960, 46), T + .25, D, "endSub", color=MINT, animIn="fade")
        e.pill(v.get("btn") or "SHOP NOW", 590 + H, 70, T + .33, D, "btn", GOLD, DEEP, loop="pulse")
    for q in ((T - .05, "whoosh_big", .5), (T + .4, "pop_clean", .6), (T + .8, "click_button", .6)):
        cue(*q)

    cs, cur = [], []
    for w in v["words"]:
        cur.append(w)
        if len(cur) >= 3 or len(" ".join(q["w"] for q in cur)) > 15 or re.search(r"[.,!?:]$", w["w"]):
            cs.append(cur)
            cur = []
    cs += [cur] if cur else []
    cta = next((x["at"] for x in v["overlays"] if x["type"] == "cta"), T)
    lim = min(cta, T)
    e.captions([(g, min(g[-1]["e"] + .35, cs[i + 1][0]["s"] - .04 if i + 1 < len(cs) else 1e9, lim)) for i, g in enumerate(cs)],
               v.get("capTop") or 1250, 64, [(lim, 1e9)], hl=DEEP, hlBg=GOLD, strokeW=0, shadow=True)

    if v.get("vo") and os.path.isfile(F(v["vo"])):
        f = sound(cache, F(v["vo"]))
        e.clip(f, "a1", 0, min(D, len(pcm(f)) / SR), "vo", voice=True, name="Voice-over.flac")
    if v.get("music") and os.path.isfile(F(v["music"])):
        f, solo = sound(cache, F(v["music"]), v.get("musicFrom") or 0, D + 1), v.get("musicVol")
        e.clip(f, "a2", 0, D, "music", volume=solo or .16, fadeIn=.3, fadeOut=.7, name="Music.flac", **({} if solo else dict(duck=.375)))
    kit = os.path.join(pub, "sfx", "kit")
    for j, (t, n, vol) in enumerate(cues):
        f = os.path.join(kit, n + ".wav")
        if os.path.isfile(f) and t < D:
            e.clip(f, "fx", t, min(D, t + 2), f"sfx[{j}]", volume=round(vol, 4), clampDur=True)
    return e


# ---------------------------------------------------------------- any other engine
def from_file(path):
    d, base = read(path), os.path.dirname(os.path.abspath(path))
    e = Edit(d.get("name") or os.path.splitext(os.path.basename(path))[0], d.get("dur") or 0, d.get("aspect") or "9:16")
    media = {k: os.path.normpath(os.path.join(base, p)) for k, p in (d.get("media") or {}).items()}
    lanes = {"main", "ov", "t1", "t2", "a1", "a2", "fx"}
    for i, it in enumerate(d.get("items") or []):
        it = dict(it, origin=it.get("origin") or f"items[{i}]")
        if it.get("lane") not in lanes or not isinstance(it.get("start"), (int, float)) or not isinstance(it.get("dur"), (int, float)):
            raise ValueError(f"items[{i}] needs lane ({', '.join(sorted(lanes))}), start and dur")
        if "text" not in it:
            p = media.get(it.get("media"))
            if not p or not os.path.isfile(p):
                raise ValueError(f"items[{i}]: media file not found: {p or it.get('media')}")
            it["media"] = e.use(p)
        e.items.append(it)
    e.dur = e.dur or max([i["start"] + i["dur"] for i in e.items] + [0])
    return e


# ---------------------------------------------------------------- the list
ENGINES = {"portfolio": (("reels", "src", "portfolio", "plans.json"), portfolio), "product": (("reels", "src", "gluta", "pf.json"), product)}


def music(root):
    """Music on this computer: assets/music/<pack>/catalog.json, or the bare files."""
    got = {}
    for c in glob.glob(os.path.join(root, "assets", "music", "*", "catalog.json")):
        try:
            for x in read(c):
                f = os.path.join(os.path.dirname(c), *re.split(r"[\\/]", x["file"]))
                if x.get("kind", "music") == "music" and os.path.isfile(f):
                    got[os.path.normpath(f)] = dict(name=x["name"], tag=x.get("category") or "", dur=x.get("seconds"))
        except (OSError, ValueError, KeyError, TypeError):
            continue
    for f in glob.glob(os.path.join(root, "assets", "music", "**", "*.mp3"), recursive=True):
        f = os.path.normpath(f)
        if f not in got:
            n = re.sub(r"^mixkit-\d+-", "", os.path.splitext(os.path.basename(f))[0]).replace("-", " ").strip().capitalize()
            got.setdefault(f, dict(name=n, tag=os.path.basename(os.path.dirname(f)), dur=None))
    return got


def is_studio(root):
    return any(os.path.isfile(os.path.join(root, *p)) for p, _ in ENGINES.values())


def find_studio(saved=None):
    home = os.path.expanduser("~")
    for r in [os.environ.get("ADSTUDIO_STUDIO"), saved, *sorted(glob.glob(os.path.join(home, "Desktop", "*"))), *sorted(glob.glob(os.path.join(home, "Documents", "*")))]:
        if r and is_studio(r):
            return r
    return None


def listing(root):
    got = []
    for eng, (rel, _) in ENGINES.items():
        path = os.path.join(root, *rel)
        if not os.path.isfile(path):
            continue
        times = {}
        if eng == "portfolio":
            for f in glob.glob(os.path.join(root, "projects", "*", "work", "*_audio.json")):
                k = os.path.basename(f)[:-11]
                times[k] = max(times.get(k, 0), os.path.getmtime(f))
        for id_, p in read(path).items():
            if eng == "portfolio":
                name = next((" ".join(s["lines"]) for s in p.get("supers") or [] if s.get("lines")), "")
                brand, dur, when = p.get("brand") or "", p["dur"], times.get(id_, 0)
            else:
                name = next((" ".join(q["text"] for q in o["lines"]) for o in p["overlays"] if o["type"] == "title"), "")
                vo = os.path.join(root, "reels", "public", p.get("vo") or "")
                brand, dur, when = p.get("endSub") or "", p["frames"] / 30, os.path.getmtime(vo) if os.path.isfile(vo) else 0
            got.append(dict(key=f"{eng}/{id_}", id=id_, name=name or id_, brand=brand, dur=round(dur, 1), when=int(when)))
    return sorted(got, key=lambda x: -x["when"])


def load(root, key, cache):
    eng, id_ = key.split("/", 1)
    return ENGINES[eng][1](root, id_, cache).out()


def thumb(root, key, cache):
    out = os.path.join(cache, "p_" + re.sub(r"\W", "_", key) + ".jpg")
    if not os.path.exists(out):
        eng, id_ = key.split("/", 1)
        p = read(os.path.join(root, *ENGINES[eng][0]))[id_]
        s = next((s for s in p["shots"] if s.get("src")), None)
        if not s:
            return None
        base = os.path.join(root, "reels", "public", *(["portfolio", id_] if eng == "portfolio" else []))
        os.makedirs(cache, exist_ok=True)
        seek = ["-ss", str((s.get("from") or 0) + .4)] if s.get("kind") in ("vid", "video") else []
        subprocess.run(["ffmpeg", "-y", "-v", "error", *seek, "-i", os.path.join(base, s["src"]), "-frames:v", "1",
                        "-vf", "scale=240:360:force_original_aspect_ratio=increase,crop=240:360", out], capture_output=True)
    return out if os.path.exists(out) else None
