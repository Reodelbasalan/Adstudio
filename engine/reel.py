"""reel: raw talking-head clip → finished, styled reel in one command.

transcribe (Taglish-aware) → cut dead air + fillers → reframe → split into
3–5 s shots with zoom changes and punch-ins → hook title or look card →
word-timed captions → Adbertiser SFX on cuts/punches → end card → render with
the Adbertiser Istayle engine (Remotion) → -14 LUFS → QA sheet.

Called through `vedit.py reel`; `V` is the vedit module.
"""
import argparse
import contextlib
import glob
import io
import json
import os
import re
import shutil
import subprocess
import sys
import time

import elements
import face
import sfxpack
import taglish

FPS = 30

# look → Istayle style IDs: captions, hook card, card→footage transition, end card, end transition
LOOKS = {
    "bold":       dict(captions="G1",  card="J1",  trans="H7",  end="K7",  end_in="H12", overlays={}),
    "neon":       dict(captions="G13", card="B12", trans="H17", end="K9",  end_in="H17", overlays={"vignette": True}),
    "glass":      dict(captions="G14", card="B17", trans="H18", end="K10", end_in="H18", overlays={}),
    "whiteboard": dict(captions="G15", card="B31", trans="H19", end="K11", end_in="H19", overlays={}),
    "comic":      dict(captions="G16", card="B35", trans="H20", end="K12", end_in="H20", overlays={}),
    "cinematic":  dict(captions="G17", card="B38", trans="H5",  end="K13", end_in="H5",  overlays={"grain": 0.08, "vignette": True}),
    "retro":      dict(captions="G18", card="B13", trans="H22", end="K15", end_in="H22", overlays={"vhs": True}),
    "minimal":    dict(captions="G19", card="B15", trans="H23", end="K16", end_in="H23", overlays={}),
}
SIZES = {"9:16": (1080, 1920), "16:9": (1920, 1080), "1:1": (1080, 1080), "4:5": (1080, 1350)}
ZOOMS = ["in", "none", "out", "none"]  # "none" shots get a punch-in on their key word


def log(msg):
    print(f"[reel] {msg}", file=sys.stderr, flush=True)


def call(fn, **kw):
    """Run a vedit command quietly and return its JSON result."""
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        res = fn(argparse.Namespace(**kw))
    if isinstance(res, dict):
        return res
    txt = buf.getvalue().strip()
    try:
        return json.loads(txt)
    except ValueError:
        return {"raw": txt}


def ff(*args):
    p = subprocess.run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", *args],
                       capture_output=True, text=True)
    if p.returncode:
        raise SystemExit(f"ffmpeg failed: {p.stderr.strip()[-600:]}")


# ------------------------------------------------------------ Istayle bridge

def find_istayle(arg=None):
    home = os.path.expanduser("~")
    cands = [arg, os.environ.get("ISTAYLE_SKILL")]
    for pat in (".claude/plugins/cache/*/adbertiser-istayle/*/skills/adbertiser-istayle",
                ".claude/plugins/marketplaces/*/skills/adbertiser-istayle",
                ".claude/skills/adbertiser-istayle"):
        cands += sorted(glob.glob(os.path.join(home, pat)), key=os.path.getmtime, reverse=True)
    for c in cands:
        if c and os.path.isfile(os.path.join(c, "scripts", "render.mjs")):
            return os.path.abspath(c)
    raise SystemExit(
        "Adbertiser Istayle not found (the style engine for reels). Install it once:\n"
        "  claude plugin marketplace add Reodelbasalan/adbertiser-istayle\n"
        "  claude plugin install adbertiser-istayle@adbertiser-istayle\n"
        "or point --istayle / $ISTAYLE_SKILL at its skills/adbertiser-istayle folder.")


def engine_dir():
    return os.environ.get("ISTAYLE_ENGINE") or os.path.join(os.path.expanduser("~"), ".adbertiser-istayle", "engine")


def ensure_engine(skill):
    cli = os.path.join(engine_dir(), "node_modules", "@remotion", "cli", "remotion-cli.js")
    if os.path.isfile(cli):
        return
    log("first run: installing the Istayle engine (Remotion), a few minutes...")
    p = subprocess.run(["node", os.path.join(skill, "scripts", "setup.mjs")], capture_output=True, text=True)
    if p.returncode or not os.path.isfile(cli):
        raise SystemExit("Istayle setup failed:\n" + (p.stdout + p.stderr)[-1200:])


def stills(skill, job, times):
    """Istayle's render.mjs --stills: stages the job, bundles the engine, writes a contact sheet."""
    p = subprocess.run(["node", os.path.join(skill, "scripts", "render.mjs"), job, "--stills", times],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    if p.returncode:
        raise SystemExit("Istayle stills failed:\n" + (p.stdout + p.stderr)[-1500:])


CHUNK = 600  # frames per render pass (20 s)


def slug(s):
    """Same as Istayle's slug(): output and staging folder names."""
    return re.sub(r"[^a-z0-9]+", "-", str(s or "job").lower()).strip("-") or "job"


def render_full(job_path, dest, conc=None):
    """Render the job staged by stills() straight from the engine bundle, in 20 s
    chunks. Remotion's "No frame found" is flaky under memory pressure (the same
    frames render fine on their own), so each chunk retries with fewer tabs.
    Video chunks join losslessly; audio renders once and is mastered to -14 LUFS."""
    eng = engine_dir()
    cli = os.path.join(eng, "node_modules", "@remotion", "cli", "remotion-cli.js")
    with open(job_path, encoding="utf-8") as f:
        job = json.load(f)
    fps = job.get("fps", FPS)
    name = slug(job.get("name"))
    props = os.path.join(eng, "public", "jobs", name, "props.json")
    build = os.path.join(eng, "build")
    total = sum(max(1, round(s["dur"] * fps)) for s in job["scenes"])
    tmp = dest + ".parts"
    shutil.rmtree(tmp, ignore_errors=True)
    os.makedirs(tmp)
    flags = [f"--props={props}", "--log=error", "--offthreadvideo-cache-size-in-bytes=1000000000"]

    def remotion(out, *extra):
        return subprocess.run(["node", cli, "render", build, "Istayle", out, *flags, *extra], cwd=eng,
                              capture_output=True, text=True, encoding="utf-8", errors="replace")

    first = str(conc or max(1, min(4, (os.cpu_count() or 4) // 2)))
    parts = []
    for a in range(0, total, CHUNK):
        b = min(total, a + CHUNK) - 1
        part = os.path.join(tmp, f"p{a:06d}.mp4")
        for c in dict.fromkeys([first, "2", "1"]):
            p = remotion(part, f"--frames={a}-{b}", "--muted", f"--concurrency={c}")
            if p.returncode == 0 and os.path.isfile(part):
                break
            log(f"  frames {a}-{b} failed at concurrency {c}, retrying...")
        else:
            err = re.findall(r"Error[^\n]{0,240}", p.stdout + p.stderr)
            raise SystemExit("render failed:\n" + "\n".join(err[:3]))
        parts.append(part)
    wav = os.path.join(tmp, "audio.wav")
    for c in dict.fromkeys([first, "2", "1"]):  # the audio pass also walks every frame
        p = remotion(wav, "--codec=wav", f"--concurrency={c}")
        if p.returncode == 0 and os.path.isfile(wav):
            break
        log(f"  audio pass failed at concurrency {c}, retrying...")
    else:
        err = re.findall(r"Error[^\n]{0,240}", p.stdout + p.stderr)
        raise SystemExit("audio render failed:\n" + "\n".join(err[:3]))
    lst = os.path.join(tmp, "parts.txt")
    with open(lst, "w", encoding="utf-8") as f:
        f.writelines(f"file '{os.path.basename(x)}'\n" for x in parts)
    # Remotion writes full-range yuvj420p; phones and socials want tv-range yuv420p.
    # TP -1.5 leaves room for the AAC encoder so the true peak stays under -1 dBTP.
    ff("-f", "concat", "-safe", "0", "-i", lst, "-i", wav, "-map", "0:v", "-map", "1:a",
       "-vf", "scale=in_range=pc:out_range=tv,format=yuv420p", "-c:v", "libx264", "-preset", "medium",
       "-crf", "18", "-af", "loudnorm=I=-14:TP=-1.5:LRA=11", "-c:a", "aac", "-b:a", "192k", "-ar", "48000",
       "-shortest", "-movflags", "+faststart", dest)
    shutil.rmtree(tmp, ignore_errors=True)


# ------------------------------------------------------------ edit logic

def snap(t):
    return round(t * FPS) / FPS


def shot_bounds(words, t0, dur, target, lo, hi):
    """Cut points for 3–5 s shots, preferring sentence ends and real pauses."""
    cands = []
    for a, b in zip(words, words[1:]):
        t = (a["end"] + b["start"]) / 2
        if t <= t0 + lo or t >= dur - lo:
            continue
        punct = 2.0 if re.search(r"[.!?]$", a["text"]) else 1.0 if re.search(r"[,;:]$", a["text"]) else 0.0
        cands.append((t, b["start"] - a["end"], punct))
    bounds, s = [t0], t0
    while dur - s > hi:
        best = None
        for t, gap, punct in cands:
            if s + lo <= t <= s + hi:
                score = punct + 2 * min(gap, 0.5) - 0.6 * abs(t - (s + target))
                if best is None or score > best[0]:
                    best = (score, t)
        s = best[1] if best else s + target
        bounds.append(s)
    if len(bounds) > 1 and dur - bounds[-1] < lo:
        bounds.pop()
    end = round(dur * FPS)
    out = [round(bounds[0] * FPS)]
    for f in (round(b * FPS) for b in bounds[1:]):
        if f - out[-1] >= FPS // 2 and end - f >= FPS // 2:
            out.append(f)
    return out + [end]


def key_word(words, s, e):
    """Word worth a punch-in: numbers/prices, brand names, long words."""
    names = set(taglish.NAMES.values())
    best = None
    for w in words:
        mid = (w["start"] + w["end"]) / 2
        if not (s + 0.35 <= w["start"] and w["end"] <= e - 0.3 and s <= mid < e):
            continue
        core = re.sub(r"[^\w₱']", "", w["text"])
        score = (5 if re.search(r"[\d₱]", core) else 4 if core in names
                 else 2 if len(core) >= 7 else len(core) / 10)
        if best is None or score > best[0]:
            best = (score, w)
    return best[1] if best else None


def lost_words(raw, cut, retakes=()):
    """Words in the raw transcript that the edit no longer says (fillers and cut
    retakes excluded). Whisper hears a few words differently each pass, so only
    runs of deleted words are reported, with their raw time for a quick listen."""
    import difflib

    def n(w):
        return re.sub(r"[^\w]", "", w["text"].lower())
    keep = [w for w, f in zip(raw, taglish.filler_flags(raw)) if not f and n(w)
            and not any(r["start"] <= w["start"] < r["end"] + 0.05 for r in retakes)]
    a, b = [n(w) for w in keep], [n(w) for w in cut if n(w)]
    out = []
    for op, i1, i2, j1, j2 in difflib.SequenceMatcher(a=a, b=b, autojunk=False).get_opcodes():
        if op == "delete" or (op == "replace" and i2 - i1 > j2 - j1 + 1):
            out.append(f"{keep[i1]['start']:.1f}s: " + " ".join(w["text"] for w in keep[i1:i2]))
    return out


def auto_hook(words):
    first = []
    for w in words:
        first.append(w["text"])
        if re.search(r"[.!?]$", w["text"]) or len(first) >= 6:
            break
    return re.sub(r"[.,!]+$", "", " ".join(first))


def two_lines(text):
    w = text.split()
    if len(w) < 3:
        return text
    k = (len(w) + 1) // 2
    return " ".join(w[:k]) + "|" + " ".join(w[k:])


# ------------------------------------------------------------ main

def run(a, V):
    t_start = time.time()
    if not os.path.isfile(a.input):
        V.die(f"no such file: {a.input}")
    V.need("ffmpeg")
    look = dict(LOOKS[a.look])
    for part in (a.styles or "").split(","):  # e.g. "captions=G16,card=B35,end=K12"
        if "=" in part:
            k, v = part.split("=", 1)
            look[k.strip()] = v.strip()
    brand = {}
    if a.brand:
        with open(a.brand, encoding="utf-8") as f:
            brand = json.load(f)
    fixes = {**brand.pop("words", {}), **taglish.parse_fixes(a.fix)}
    skill = find_istayle(a.istayle)

    stem = re.sub(r"[^\w-]+", "-", os.path.splitext(os.path.basename(a.input))[0]).strip("-").lower() or "reel"
    work = os.path.abspath(a.work or os.path.join("work", stem))
    os.makedirs(os.path.join(work, "chunks"), exist_ok=True)
    output = os.path.abspath(a.output or os.path.join("exports", f"{stem}_reel.mp4"))
    os.makedirs(os.path.dirname(output), exist_ok=True)
    W = lambda name: os.path.join(work, name)  # noqa: E731
    tx = dict(lang=a.lang, model=a.model, engine="auto", fix=None, no_fix=True,
              no_hotwords=False, no_vad=False)

    # 1. transcript of the raw clip (fillers included, so they can be cut)
    if not os.path.isfile(W("transcript.json")) or a.fresh:
        log("transcribing...")
        r = call(V.cmd_transcribe, input=a.input, output=W("transcript.json"), **tx)
        log(f"  {r.get('words')} words, language {r.get('language')}")

    # 2. cut silence + fillers; optional story ranges (source seconds, in play order)
    log("cutting dead air and fillers...")
    cr = call(V.cmd_cuts, input=a.input, transcript=W("transcript.json"), noise=a.noise,
              min_silence=a.min_silence, pad=a.pad, min_keep=0.25, keep_fillers=False,
              retakes=not a.keep_retakes, head=None, tail=None, output=W("cuts.json"))
    log(f"  silence threshold {cr.get('noise_db')} dB, {cr.get('fillers_removed')} fillers, "
        f"{cr.get('retakes_removed')} retakes")
    with open(W("cuts.json")) as f:
        cuts = json.load(f)
    if a.keep:
        ranges = [tuple(map(float, r.split("-"))) for r in a.keep.split(",") if "-" in r]
        cuts["keep"] = [[max(s, rs), min(e, re_)] for rs, re_ in ranges
                        for s, e in cuts["keep"] if min(e, re_) - max(s, rs) >= 0.25]
        with open(W("cuts.json"), "w") as f:
            json.dump(cuts, f, indent=1)
    r = call(V.cmd_render_cuts, input=a.input, cuts=W("cuts.json"), output=W("cut.mp4"),
             transcript=W("transcript.json"), transcript_out=W("transcript.remap.json"),
             crf=18, speed="veryfast")
    saved = cuts["stats"]["saved_seconds"] if not a.keep else round(
        cuts["source_duration"] - sum(e - s for s, e in cuts["keep"]), 2)
    log(f"  cut: {r.get('duration')} s (removed {saved} s)")

    # 3. accurate caption timing: re-transcribe the cut (no silences left to drift over)
    # cached: a re-run that only changes the hook, look or elements reuses it
    key = json.dumps([cuts["keep"], a.model, a.lang])
    meta = W("transcript.cut.key")
    cached = os.path.isfile(meta) and open(meta, encoding="utf-8").read() == key
    if not a.fast and (a.fresh or not cached):
        log("re-transcribing the cut for frame-accurate captions...")
        call(V.cmd_transcribe, input=W("cut.mp4"), output=W("transcript.cut.json"), **tx)
        with open(meta, "w", encoding="utf-8") as f:
            f.write(key)
    elif cached:
        log("  cut unchanged: reusing its transcript")
    words = V.load_words(W("transcript.remap.json" if a.fast else "transcript.cut.json"))
    words = [w for w, f in zip(words, taglish.filler_flags(words)) if not f]
    words, n_fix = taglish.fix_words(words, fixes)
    lost = [] if a.fast else lost_words(V.load_words(W("transcript.json")), words, cuts.get("retakes", []))
    if lost:
        log(f"  check: {len(lost)} spoken words may be missing from the edit: {lost[:5]}")

    # 4. faces (optional OpenCV): per-shot crop that follows the speaker + captions under the chin
    src = V.probe(W("cut.mp4"))
    dur = src["duration"]
    OW, OH = SIZES[a.aspect]
    reframe = src["video"]["aspect"] != a.aspect
    tr = None
    if (reframe and a.focus == "face") or (a.caption_y is None and a.mode == "crop"):
        tr = face.track(W("cut.mp4"), src["video"]["width"], src["video"]["height"])
        log(f"  faces: {'OpenCV not installed' if tr is None else f'{len(tr)} samples with a face'}")
    cap_y = a.caption_y or (face.caption_y(tr) if a.mode == "crop" else None) or 0.70
    footage, crop_at = W("cut.mp4"), None
    if reframe and a.mode == "blur":
        log(f"reframing {src['video']['aspect']} → {a.aspect} (blur fill)...")
        call(V.cmd_reframe, input=W("cut.mp4"), output=W("framed.mp4"), aspect=a.aspect, mode="blur",
             focus_x=0.5, focus_y=0.5, width=OW, height=OH, crf=18, speed="veryfast")
        footage = W("framed.mp4")
    elif reframe:  # crop each shot around the face seen in that shot (or the center)
        def crop_at(s, e):
            fx = (face.focus_x(tr, s, e) if a.focus == "face" else None) or 0.5
            return (f"scale={OW}:{OH}:force_original_aspect_ratio=increase,"
                    f"crop={OW}:{OH}:'max(0,min(iw-{OW},{fx:.3f}*iw-{OW}/2))':'(ih-{OH})/2',setsar=1,")

    # 5. voice track at -16 LUFS so SFX and music sit at known levels under it
    ff("-i", W("cut.mp4"), "-vn", "-ac", "2", "-ar", "48000",
       "-af", "loudnorm=I=-16:TP=-1.5:LRA=11", W("vo.wav"))
    with open(W("words.json"), "w", encoding="utf-8") as f:
        json.dump([{"w": w["text"], "s": w["start"], "e": w["end"]} for w in words], f, ensure_ascii=False)

    hooks = [h.strip() for h in (a.hook or "").split("|") if h.strip()] or [auto_hook(words)]
    card = look["card"] if (a.card == "on" or (a.card == "auto" and a.look != "bold")) else None
    hook_end = 0.0
    if card:  # card plays over the first words, footage starts after it
        ends = [w["end"] for w in words if 1.2 <= w["end"] <= 2.6]
        hook_end = min(ends, key=lambda t: abs(t - 1.8)) if ends else 1.8

    # 6. elements on the words that name them, plain shots (zooms, punch-ins) between them
    lo, hi = max(1.8, a.shot - 1.5), a.shot + 1.8
    els = [] if a.elements == "off" else elements.plan(
        words, snap(hook_end) + (1.0 if card else 1.8), dur, every=a.every, speaker=a.speaker)
    if a.mode == "blur" and reframe:
        els = [e for e in els if e["kind"] != "raw"]
    segs, cur, end_f = [], round(hook_end * FPS), round(dur * FPS)
    for el in els:
        es, ee = max(round(el["start"] * FPS), cur), round(el["end"] * FPS)
        if es - cur >= FPS:
            b = shot_bounds(words, cur / FPS, es / FPS, a.shot, lo, hi)
            segs += [(x, y, None) for x, y in zip(b, b[1:])]
        else:
            es = cur  # too short for a shot of its own: the element starts a little earlier
        segs.append((es, ee, el))
        cur = ee
    if end_f - cur < FPS and segs:
        segs[-1] = (segs[-1][0], end_f, segs[-1][2])
    else:
        b = shot_bounds(words, cur / FPS, end_f / FPS, a.shot, lo, hi)
        segs += [(x, y, None) for x, y in zip(b, b[1:])]

    def cut_chunk(src, start, frames, path, pre):
        # +18 frames: a transition shows the outgoing shot a little longer (last shot: frozen frame).
        # No B-frames + frame-exact timestamps, or Remotion reports "No frame found".
        ff("-ss", f"{start:.4f}", "-i", src, "-frames:v", str(frames + 18), "-an",
           "-vf", f"{pre}fps={FPS},setpts=N/{FPS}/TB,tpad=stop_mode=clone:stop_duration=1",
           "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-bf", "0", "-pix_fmt", "yuv420p", path)

    def src_time(t):  # cut timeline → raw source time
        acc = 0.0
        for s0, e0 in cuts["keep"]:
            if t < acc + (e0 - s0):
                return s0 + (t - acc)
            acc += e0 - s0
        return cuts["keep"][-1][1]

    def face_at(s, e):  # face in output-frame fractions for element placement
        if not tr:
            return None
        part = [f for f in tr if s <= f[0] < e] or tr
        cx = 0.5 if reframe else face.median([f[1] for f in part])
        return cx, face.median([f[2] for f in part]), face.median([f[3] for f in part])

    shots = []
    for i, (fs, fe, el) in enumerate(segs):
        s, e = fs / FPS, fe / FPS
        pre = crop_at(s, e) if crop_at else ""
        path = os.path.join(work, "chunks", f"s{i:02d}.mp4")
        cut_chunk(footage, s, fe - fs, path, pre)
        raw = None
        if el and el["kind"] == "raw":
            raw = os.path.join(work, "chunks", f"s{i:02d}_raw.mp4")
            raw_pre = pre or (f"scale={OW}:{OH}:force_original_aspect_ratio=increase,crop={OW}:{OH}," if reframe else "")
            cut_chunk(a.input, src_time(s), fe - fs, raw, raw_pre)
        shots.append((s, e, path, el, raw))
    log(f"  {len(shots)} shots, {len(els)} elements: " + ", ".join(f"{x['kind']}@{x['start']:.1f}s" for x in els))

    # 7. sound design from the Adbertiser SFX pack
    pick = (lambda role: None)
    if not a.no_sfx:
        ready, missing = sfxpack.install(engine_dir())
        pick = sfxpack.Picker(ready)
        if missing:
            log(f"  {len(missing)} SFX unavailable (offline?): built-in kit still plays")

    def sfx(role, at, vol):
        name = pick(role)
        return [{"at": round(at, 2), "name": name, "volume": vol}] if name else []

    if brand.get("logo") and not os.path.isabs(brand["logo"]):
        brand["logo"] = os.path.relpath(os.path.join(os.path.dirname(os.path.abspath(a.brand)), brand["logo"]), work)
    cta = a.cta or brand.get("cta") or "FOLLOW FOR MORE"
    end_text = a.end or "Follow for part 2"
    headline = end_text
    if a.name or brand.get("name"):
        brand["name"] = a.name or brand["name"]
    else:  # no brand: the end text takes the brand-name line (K7 shows name + headline)
        brand["name"] = end_text
        if look["end"] == "K7":
            headline = " "
    start_scale = {"in": 1.0, "out": 1.12, "none": 1.0}
    results = []
    for k, hook in enumerate(hooks):
        tag = "" if len(hooks) == 1 else f"_{chr(65 + k)}"
        scenes = []
        if card:
            scenes.append({"style": card, "dur": round(snap(hook_end), 4),
                           "props": {"text": two_lines(hook) if card != "J1" else hook,
                                     "title": two_lines(hook), "highlight": hook.split()[-1]},
                           "sfx": sfx("hook", 0, 0.7)})
        prev_end_scale, n_plain = None, 0
        rel = lambda p: os.path.relpath(p, work).replace(os.sep, "/")  # noqa: E731
        for i, (s, e, path, el, raw) in enumerate(shots):
            if el:
                style, props = elements.scene(el, rel(path), face_at(s, e), look, brand,
                                              rel(raw) if raw else None, cap_y)
                ev = sfx("riser", e - s - 0.9, 0.5) if i == len(shots) - 1 and e - s > 1.2 else []
                scenes.append({"style": style, "dur": round(e - s, 4), "props": props, "sfx": ev,
                               **({"transition": elements.ENTER[style]} if style in elements.ENTER and scenes else {})})
                prev_end_scale = None
                continue
            zoom = ZOOMS[n_plain % len(ZOOMS)]
            n_plain += 1
            props = {"media": rel(path), "zoom": zoom}
            ev = []
            if i == 0 and not card:
                props.update(title=hook, titleAt=0.15)
                ev += sfx("hook", 0, 0.6)
            if zoom == "none":
                kw = key_word(words, s, e)
                if kw:
                    props["punchAt"] = round(kw["start"] - s, 2)
                    ev += sfx("punch", max(0, kw["start"] - s - 0.05), 0.6)
            if prev_end_scale is not None and abs(prev_end_scale - start_scale[zoom]) > 0.05:
                ev += sfx("cut", 0, 0.45)  # visible zoom jump → whoosh
            prev_end_scale = {"in": 1.12, "out": 1.0}.get(zoom, 1.12 if "punchAt" in props else 1.0)
            if i == len(shots) - 1 and e - s > 1.2:
                ev += sfx("riser", e - s - 0.9, 0.5)
            scene = {"style": "U1", "dur": round(e - s, 4), "props": props, "sfx": ev}
            if i == 0 and card:
                scene["transition"] = look["trans"]
            scenes.append(scene)
        if a.keyword:  # V5 CTA: one comment keyword, typed into a comment box
            scenes.append({"style": "K2", "dur": max(a.end_dur, 3.0), "transition": look["end_in"],
                           "props": {"keyword": a.keyword.upper(), "text": "Comment",
                                     "sub": a.end or "at isesend ko sa'yo"},
                           "sfx": sfx("end", 0.25, 0.4)})
        else:
            scenes.append({"style": look["end"], "dur": a.end_dur, "transition": look["end_in"],
                           "props": {"headline": headline, "title": end_text, "cta": cta,
                                     **({"logo": brand["logo"]} if brand.get("logo") else {})},
                           "sfx": sfx("end", 0.25, 0.5)})
        job = {"name": stem + tag.lower(), "size": a.aspect, "fps": FPS, "brand": brand,
               "audio": {"vo": "vo.wav"},
               "captions": {"style": look["captions"], "file": "words.json", "y": cap_y},
               "overlays": {**look["overlays"], "watermark": bool(brand.get("logo"))},
               "sfx": not a.no_sfx, "sfxVolume": 0.5, "scenes": scenes}
        if a.music:
            shutil.copyfile(a.music, W("music" + os.path.splitext(a.music)[1]))
            job["audio"]["music"] = "music" + os.path.splitext(a.music)[1]
            if a.music_volume is not None:
                job["audio"]["musicVolume"] = a.music_volume
        job_path = W(f"job{tag}.json")
        with open(job_path, "w", encoding="utf-8") as f:
            json.dump(job, f, indent=1, ensure_ascii=False)
        results.append((hook, job_path, tag))

    # 8. render: stills first (cheap check), then the video
    ensure_engine(skill)
    with open(results[0][1], encoding="utf-8") as f:
        total = sum(sc["dur"] for sc in json.load(f)["scenes"])
    report = {"ok": True, "look": a.look, "styles": look, "cut_seconds": round(dur, 2),
              "removed_seconds": saved, "retakes_cut": [f["text"] for f in cuts.get("retakes", [])],
              "caption_y": cap_y, "shots": len(shots), "caption_fixes": n_fix,
              "elements": [f"{x['kind']} @{x['start']:.1f}s" for x in els],
              "lost_words": lost,
              "words": len(words), "work": work, "outputs": []}
    for hook, job_path, tag in results:
        end_len = json.load(open(job_path, encoding="utf-8"))["scenes"][-1]["dur"]
        times = sorted({0.6, round(hook_end + 1.2, 1), round(total - end_len - 1.0, 1), round(total - end_len / 2, 1)}
                       | {round((x["start"] + x["end"]) / 2, 1) for x in els})  # one still per element
        log(f"stills{tag or ''}...")
        stills(skill, job_path, ",".join(f"{t:g}" for t in times))
        with open(job_path, encoding="utf-8") as f:
            name = slug(json.load(f)["name"])  # Istayle names its outputs by this slug
        item = {"hook": hook, "job": job_path, "sheet": W(os.path.join("out", f"{name}_sheet.jpg"))}
        if not a.preview:
            dest = output if not tag else re.sub(r"(\.\w+)$", tag + r"\1", output)
            log(f"rendering {os.path.basename(dest)} (Remotion)...")
            render_full(job_path, dest, a.concurrency)
            qa = call(V.cmd_qa, input=dest, aspect=a.aspect, lufs=-14.0, sheet=W(f"qa{tag}.png"))
            item.update(output=dest, duration=qa.get("duration"), qa_pass=qa.get("pass"),
                        qa_issues=qa.get("issues"), qa_sheet=W(f"qa{tag}.png"))
        report["outputs"].append(item)
    report["seconds"] = round(time.time() - t_start)
    V.out(report)
    return report


def add_parser(sub):
    p = sub.add_parser("reel", help="raw clip → finished styled reel in one command")
    p.add_argument("input")
    p.add_argument("-o", "--output", help="default exports/<name>_reel.mp4")
    p.add_argument("--work", help="work folder (default work/<name>)")
    p.add_argument("--look", choices=sorted(LOOKS), default="bold")
    p.add_argument("--styles", help="override style IDs: 'captions=G16,card=B35,trans=H20,end=K12,end_in=H20'")
    p.add_argument("--hook", help="on-screen hook, <=6 words. 'A|B|C' renders one ad per hook (A/B test)")
    p.add_argument("--card", choices=["auto", "on", "off"], default="auto",
                   help="full-screen hook card over the first words (auto: on for looks other than bold)")
    p.add_argument("--elements", choices=["auto", "off"], default="auto",
                   help="on-screen elements on the words that name them (prices, lists, tools, raw vs edited...)")
    p.add_argument("--every", type=float, default=3.2, help="min seconds between elements")
    p.add_argument("--speaker", help="lower-third name tag 'Name|Role'")
    p.add_argument("--keyword", help="end on a comment-keyword CTA: Comment <KEYWORD>")
    p.add_argument("--end", help="end card headline (default 'Follow for part 2')")
    p.add_argument("--cta", help="end card button (default brand.cta or FOLLOW FOR MORE)")
    p.add_argument("--end-dur", type=float, default=2.5)
    p.add_argument("--brand", help="Istayle brand JSON (colors, fonts, logo, cta; 'words' = caption fixes)")
    p.add_argument("--fix", help="caption fixes 'wrong=Right,...'")
    p.add_argument("--keep", help="story ranges in source seconds, play order: '30.5-41,2-29'")
    p.add_argument("--aspect", choices=sorted(SIZES), default="9:16")
    p.add_argument("--mode", choices=["crop", "blur"], default="crop")
    p.add_argument("--focus", choices=["center", "face"], default="center")
    p.add_argument("--shot", type=float, default=3.6, help="average shot length in seconds")
    p.add_argument("--music", help="your own licensed track")
    p.add_argument("--music-volume", type=float)
    p.add_argument("--no-sfx", action="store_true")
    p.add_argument("--caption-y", type=float, help="0-1 of frame height (default: under the face, else 0.70)")
    p.add_argument("--keep-retakes", action="store_true", help="don't cut stutters and false starts")
    p.add_argument("--lang", default="auto")
    p.add_argument("--model", default="small", help="Whisper model (GPU: large-v3-turbo)")
    p.add_argument("--noise", default="auto", help="silence threshold dB or auto")
    p.add_argument("--name", help="page/brand name on the end card (default brand.name)")
    p.add_argument("--min-silence", type=float, default=0.35)
    p.add_argument("--pad", type=float, default=0.08)
    p.add_argument("--fast", action="store_true", help="skip re-transcribing the cut")
    p.add_argument("--fresh", action="store_true", help="transcribe again even if work/transcript.json exists")
    p.add_argument("--preview", action="store_true", help="stills + contact sheet only, no video")
    p.add_argument("--concurrency", type=int)
    p.add_argument("--istayle", help="path to Istayle's skills/adbertiser-istayle folder")
    return p
