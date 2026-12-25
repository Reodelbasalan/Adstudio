"""One AI edit, run by adstudio.py as its own process (so Cancel frees the GPU).

raw clip -> proxy + thumbnails -> transcript -> cuts -> plan.json
Every step prints one JSON line on stdout; the browser shows them live.
All times in the plan are SOURCE seconds: the timeline works out where they land.
"""
import argparse
import contextlib
import json
import os
import re
import subprocess
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "engine"))
import reel  # noqa: E402
import sfxpack  # noqa: E402
import taglish  # noqa: E402
import vedit  # noqa: E402

OUT = sys.stdout


def emit(type_, **kw):
    OUT.write(json.dumps({"type": type_, **kw}, ensure_ascii=False) + "\n")
    OUT.flush()


def quiet(fn, **kw):
    """vedit commands print their own report; keep it out of the event stream."""
    with contextlib.redirect_stdout(sys.stderr):
        return fn(argparse.Namespace(**kw))


def ffmpeg(*args):
    p = subprocess.run(["ffmpeg", "-y", "-v", "error", *map(str, args)], capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    if p.returncode:
        raise RuntimeError("ffmpeg: " + (p.stderr.strip().splitlines() or ["failed"])[-1])


def pick_model():
    """Best Whisper model already on this PC, else `small` (downloaded once)."""
    if os.environ.get("ADSTUDIO_MODEL"):
        return os.environ["ADSTUDIO_MODEL"]
    hub = os.path.join(os.path.expanduser("~"), ".cache", "huggingface", "hub")
    for name in ("large-v3-turbo", "medium", "small"):
        if os.path.isdir(hub) and any(d.endswith("faster-whisper-" + name) for d in os.listdir(hub)):
            return name
    return "small"


def transcribe(src, dest, lang, dur):
    import numpy as np
    vedit._cuda_dlls()
    from faster_whisper import WhisperModel
    model = pick_model()
    emit("step", step="listen", label=f"Listening to every word ({model})")
    try:
        m = WhisperModel(model, device="auto", compute_type="auto")
    except Exception:
        m = WhisperModel(model, device="cpu", compute_type="int8")
    pcm = subprocess.run(["ffmpeg", "-v", "error", "-i", src, "-vn", "-ac", "1", "-ar", "16000",
                          "-f", "f32le", "-"], capture_output=True).stdout
    segs, _ = m.transcribe(np.frombuffer(pcm, dtype=np.float32), language=lang, word_timestamps=True,
                           vad_filter=True, initial_prompt=None if lang == "en" else taglish.HOTWORDS_PROMPT,
                           condition_on_previous_text=False)
    words = []
    for s in segs:
        words += [{"text": w.word.strip(), "start": round(w.start, 3), "end": round(w.end, 3)}
                  for w in (s.words or []) if w.word.strip()]
        emit("heard", text=s.text.strip(), start=round(s.start, 2), end=round(s.end, 2),
             progress=round(min(1, s.end / max(dur, 0.1)), 3))
    words, _ = taglish.fix_words(words)
    with open(dest, "w", encoding="utf-8") as f:
        json.dump(words, f, ensure_ascii=False, indent=1)
    return words


def snap_words(words, pauses):
    """Whisper stretches a word back over the pause before it. Move such words onto
    the part that is really spoken, so captions pop on the voice, not in the gap."""
    for w in words:
        for s, e in pauses:
            if w["start"] < e and w["end"] > s:
                before, after = s - w["start"], w["end"] - e
                if max(before, after) < 0.08:
                    continue
                if after >= before:
                    w["start"] = round(e, 3)
                else:
                    w["end"] = round(s, 3)


def cut_kind(reason):
    if "stutter" in reason or "false start" in reason:
        return "retake"
    return "filler" if "filler:" in reason else "pause"


def group(words, max_words=3, max_chars=20, gap=0.5):
    out, cur = [], []
    for w in words:
        if cur and (len(cur) >= max_words or w["start"] - cur[-1]["end"] > gap
                    or sum(len(x["text"]) + 1 for x in cur) + len(w["text"]) > max_chars
                    or re.search(r"[.!?]$", cur[-1]["text"])):
            out.append(cur)
            cur = []
        cur.append(w)
    return out + ([cur] if cur else [])


def captions(words, spans):
    """Caption groups that never run across a cut, so each belongs to one take."""
    caps = []
    for s, e in spans:
        groups = group([w for w in words if s <= (w["start"] + w["end"]) / 2 < e])
        for i, g in enumerate(groups):
            a = max(s, g[0]["start"])
            nxt = groups[i + 1][0]["start"] if i + 1 < len(groups) else e
            b = min(e, nxt, g[-1]["end"] + 0.35)
            if b - a < 0.08:
                continue
            caps.append({"start": round(a, 3), "end": round(b, 3), "text": " ".join(w["text"] for w in g),
                         "words": [[round(max(0, w["start"] - a), 3), round(w["end"] - a, 3)] for w in g]})
    return caps


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("src")
    ap.add_argument("dir")
    ap.add_argument("--opts", default="{}")
    a = ap.parse_args()
    o = json.loads(a.opts)
    W = lambda n: os.path.join(a.dir, n)  # noqa: E731

    emit("step", step="read", label="Reading your raw clip")
    info = vedit.probe(a.src)
    dur = info["duration"]
    if not info["audio"]:
        raise RuntimeError("This clip has no sound. The AI cuts by listening, so it needs a talking video.")
    # Short GOP: the timeline jumps between cuts, so every seek must be quick.
    ffmpeg("-i", a.src, "-map", "0:v:0", "-map", "0:a:0", "-vf",
           "scale='if(gt(iw,ih),min(1920,iw),min(1080,iw))':-2:out_range=tv:out_color_matrix=bt709,fps=30,format=yuv420p",
           "-color_range", "tv", "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709",
           "-c:v", "libx264", "-preset", "veryfast", "-crf", 18, "-g", 15, "-c:a", "aac", "-b:a", "192k",
           "-ar", 48000, "-movflags", "+faststart", W("proxy.mp4"))
    p = vedit.probe(W("proxy.mp4"))
    dur = p["duration"]
    step = max(0.5, dur / 200)
    n = max(1, int(dur / step))
    rows = -(-n // 20)
    ffmpeg("-i", W("proxy.mp4"), "-vf", f"fps=1/{step},scale=-2:200,tile=20x{rows}", "-frames:v", 1, "-q:v", 4,
           W("thumbs.jpg"))
    emit("source", duration=dur, width=p["video"]["width"], height=p["video"]["height"],
         thumbs={"step": step, "count": n, "cols": 20, "rows": rows})

    lang = o.get("lang") or None
    words = transcribe(W("proxy.mp4"), W("transcript.json"), None if lang == "auto" else lang, dur)
    if not words:
        raise RuntimeError("No words were heard in this clip. Is the mic audio there?")

    emit("step", step="plan", label="Planning the cuts")
    quiet(vedit.cmd_cuts, input=W("proxy.mp4"), transcript=W("transcript.json"), noise="auto",
          min_silence=0.45, pad=0.12, min_keep=0.25, keep_fillers=not o.get("fillers", True),
          retakes=o.get("retakes", True), head=None, tail=None, output=W("cuts.json"))
    with open(W("cuts.json"), encoding="utf-8") as f:
        c = json.load(f)
    keep = c["keep"]
    if not keep:
        raise RuntimeError("Everything would be cut. The audio may be too quiet or too noisy.")

    # A 0.1 s trim saves nothing and only adds a jump: join takes that close together.
    joined = [keep[0]]
    for s, e in keep[1:]:
        gap = [r for r in c["removed"] if r["start"] < s and r["end"] > joined[-1][1]]
        if s - joined[-1][1] < 0.2 and all(cut_kind(r["reason"]) == "pause" for r in gap):
            joined[-1] = [joined[-1][0], e]
        else:
            joined.append([s, e])
    keep = joined
    snap_words(words, [(r["start"], r["end"]) for r in c["removed"] if cut_kind(r["reason"]) == "pause"])

    # What is really gone = the gaps between keeps (tiny leftovers are dropped too).
    cuts, t = [], 0.0
    for s, e in keep + [[dur, dur]]:
        if s - t > 0.02:
            hits = [r for r in c["removed"] if r["start"] < s and r["end"] > t]
            kinds = [cut_kind(r["reason"]) for r in hits]
            kind = next((k for k in ("retake", "filler", "pause") if k in kinds), "pause")
            said = " ".join(w["text"] for w in words if t <= (w["start"] + w["end"]) / 2 < s)
            cuts.append({"start": round(t, 3), "end": round(s, 3), "kind": kind, "text": said})
        t = e

    # Fresh angles: long takes are split on real pauses and every other shot punches in.
    shots, zoom, splits = [], False, 0
    for s, e in keep:
        marks = [s, e]
        if o.get("zooms", True):
            inside = [w for w in words if s <= w["start"] and w["end"] <= e]
            marks = [f / reel.FPS for f in reel.shot_bounds(inside, s, e, 3.2, 1.6, 4.5)]
            marks[0], marks[-1] = s, e
        for i, (x, y) in enumerate(zip(marks, marks[1:])):
            if i:
                splits += 1
            punch = bool(o.get("zooms", True)) and zoom
            shots.append({"start": round(x, 3), "end": round(y, 3), "split": i > 0, "zoom": 1.14 if punch else 1})
            zoom = not zoom

    sfx, files = [], {}
    if o.get("sfx", True):
        os.makedirs(W("sfx"), exist_ok=True)

        def sound(role, i):
            keys = sfxpack.ROLES[role]
            key = keys[i % len(keys)]
            path = sfxpack.fetch(key)
            if not path:
                return None
            name = key.split("/")[-1] + ".wav"
            if name not in files:
                with open(path, "rb") as r, open(W("sfx/" + name), "wb") as w:
                    w.write(r.read())
                files[name] = round(vedit.probe(path)["duration"], 3)
            return name
        last, k, played = -9.0, 0, 0.0
        for sh in shots:
            if played and sh["zoom"] > 1 and played - last >= 2.2:
                name = sound("punch" if sh["split"] else "cut", k)
                if name:
                    sfx.append({"at": sh["start"], "file": name, "dur": files[name], "volume": 0.3})
                    last, k = played, k + 1
            played += sh["end"] - sh["start"]

    spans = sorted(keep + [[x["start"], x["end"]] for x in cuts])
    clean = [w for w, f in zip(words, taglish.filler_flags(words)) if not f]
    spoken = [w for w in clean if any(s <= (w["start"] + w["end"]) / 2 < e for s, e in keep)]
    plan = {"duration": dur, "shots": shots, "cuts": cuts, "sfx": sfx,
            "captions": captions(clean, spans) if o.get("captions", True) else [],
            "hook": (o.get("hook") or "").strip() or (reel.auto_hook(spoken) if spoken else ""),
            "stats": {"saved": round(sum(x["end"] - x["start"] for x in cuts), 2), "splits": splits}}
    with open(W("plan.json"), "w", encoding="utf-8") as f:
        json.dump(plan, f, ensure_ascii=False, indent=1)
    emit("plan", plan=plan)


if __name__ == "__main__":
    OUT.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    try:
        main()
    except SystemExit as e:
        emit("error", message=str(e) or "The AI editor stopped.")
    except Exception as e:
        emit("error", message=str(e))
        raise
