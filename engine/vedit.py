#!/usr/bin/env python3
"""vedit - engine-agnostic footage toolkit for the ai-video-editor skill.

Stdlib only; needs ffmpeg + ffprobe on PATH. Every command prints JSON (or a
short status line) so an agent can read the result.

  vedit.py doctor
  vedit.py probe       IN
  vedit.py transcribe  IN [--lang tl|en|auto] [--model small] [-o transcript.json]
  vedit.py cuts        IN [--transcript t.json] [-o cuts.json]
  vedit.py render-cuts IN cuts.json OUT [--transcript t.json --transcript-out t2.json]
  vedit.py reframe     IN OUT --aspect 9:16 [--mode crop|blur] [--focus-x 0.5]
  vedit.py loudnorm    IN OUT [--lufs -14] [--tp -1.5]
  vedit.py export      IN OUT --preset tiktok|reels|shorts|youtube|square|x|linkedin
  vedit.py captions    transcript.json --to srt|vtt|remotion|hyperframes [-o FILE]
  vedit.py qa          IN [--aspect 9:16] [--sheet sheet.png]
  vedit.py reel        IN [--look bold|neon|comic|...] [--hook "A|B"] [--brand b.json]
                       one command: cut → shots + zooms → captions → SFX → end card → render
"""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import taglish  # noqa: E402

FILLERS = taglish.FILLERS  # pure fillers; soft ones ("eh", "ah") only when isolated

PRESETS = {
    # name: (width, height, max_fps, video_kbps, note)
    "tiktok":   (1080, 1920, 60, 12000, "9:16, <=10 min"),
    "reels":    (1080, 1920, 30, 10000, "9:16, <=90 s for Reels reach"),
    "shorts":   (1080, 1920, 60, 12000, "9:16, <=60 s (3 min allowed)"),
    "youtube":  (1920, 1080, 60, 16000, "16:9"),
    "square":   (1080, 1080, 30, 8000,  "1:1 feed"),
    "x":        (1280, 720,  60, 8000,  "16:9, <=2:20"),
    "linkedin": (1920, 1080, 30, 10000, "16:9 or 1:1, <=10 min"),
}


# ---------------------------------------------------------------- helpers

def die(msg, code=1):
    print(json.dumps({"ok": False, "error": msg}), file=sys.stderr)
    sys.exit(code)


def need(binary):
    if not shutil.which(binary):
        die(f"'{binary}' not found on PATH. Run: vedit.py doctor")


def run(cmd, check=True):
    p = subprocess.run(cmd, capture_output=True, text=True)
    if check and p.returncode != 0:
        tail = "\n".join(p.stderr.strip().splitlines()[-15:])
        die(f"command failed: {' '.join(cmd[:6])}...\n{tail}")
    return p


def out(obj):
    print(json.dumps(obj, indent=2, ensure_ascii=False))


def fmt_ts(t, sep=","):
    t = max(0.0, t)
    h, rem = divmod(t, 3600)
    m, s = divmod(rem, 60)
    ms = int(round((s - int(s)) * 1000))
    s = int(s)
    if ms == 1000:
        s, ms = s + 1, 0
    return f"{int(h):02d}:{int(m):02d}:{s:02d}{sep}{ms:03d}"


def norm_word(text):
    return re.sub(r"[^\w']", "", text.lower())


def load_words(path):
    """Accept HyperFrames ([{text,start,end}] or {words:[...]}), Remotion
    Caption[] ({text,startMs,endMs}) or whisper JSON (segments[].words[])."""
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    if isinstance(data, dict):
        if "words" in data:
            data = data["words"]
        elif "segments" in data:
            data = [w for seg in data["segments"] for w in seg.get("words", [])]
        else:
            die(f"{path}: unrecognised transcript shape")
    words = []
    for w in data:
        text = (w.get("text") or w.get("word") or "").strip()
        if "startMs" in w:
            start, end = w["startMs"] / 1000, w["endMs"] / 1000
        else:
            start, end = float(w["start"]), float(w["end"])
        if text:
            words.append({"text": text, "start": round(start, 3), "end": round(end, 3)})
    return words


def probe(path):
    need("ffprobe")
    p = run(["ffprobe", "-v", "error", "-print_format", "json", "-show_format",
             "-show_streams", path])
    d = json.loads(p.stdout)
    v = next((s for s in d["streams"] if s["codec_type"] == "video"), None)
    a = next((s for s in d["streams"] if s["codec_type"] == "audio"), None)
    info = {"path": path, "duration": round(float(d["format"].get("duration", 0)), 3),
            "size_mb": round(int(d["format"].get("size", 0)) / 1e6, 2),
            "video": None, "audio": None}
    if v:
        num, den = (v.get("avg_frame_rate") or "0/1").split("/")
        fps = float(num) / float(den) if float(den) else 0
        rot = 0
        for sd in v.get("side_data_list", []):
            rot = int(sd.get("rotation", rot))
        rot = int(v.get("tags", {}).get("rotate", rot))
        w, h = v["width"], v["height"]
        if abs(rot) in (90, 270):
            w, h = h, w
        info["video"] = {"codec": v["codec_name"], "width": w, "height": h,
                         "fps": round(fps, 3), "rotation": rot,
                         "pix_fmt": v.get("pix_fmt"),
                         "aspect": aspect_name(w, h)}
    if a:
        info["audio"] = {"codec": a["codec_name"], "sample_rate": int(a["sample_rate"]),
                         "channels": a["channels"]}
    return info


def aspect_name(w, h):
    r = w / h
    for name, val in (("9:16", 9 / 16), ("4:5", 4 / 5), ("1:1", 1), ("16:9", 16 / 9),
                      ("4:3", 4 / 3), ("21:9", 21 / 9)):
        if abs(r - val) < 0.02:
            return name
    return f"{w}:{h}"


def parse_aspect(s):
    a, b = s.split(":")
    return int(a), int(b)


def even(n):
    return int(n) // 2 * 2


def silences(path, noise_db, min_dur):
    p = run(["ffmpeg", "-hide_banner", "-nostats", "-i", path, "-vn", "-af",
             f"silencedetect=noise={noise_db}dB:d={min_dur}", "-f", "null", "-"], check=False)
    spans, start = [], None
    for line in p.stderr.splitlines():
        m = re.search(r"silence_start: (-?[\d.]+)", line)
        if m:
            start = max(0.0, float(m.group(1)))
        m = re.search(r"silence_end: ([\d.]+)", line)
        if m and start is not None:
            spans.append((start, float(m.group(1))))
            start = None
    if start is not None:
        spans.append((start, None))
    return spans


def auto_silences(path, min_dur):
    """Pauses found from the clip's own loudness. Phone selfies, fans and AGC keep
    room tone near -30 dB peak, so ffmpeg silencedetect (per-sample peaks) at a
    fixed -35 dB finds nothing. Here: 30 ms RMS levels, Otsu split between room
    tone and speech, then runs below it of at least `min_dur` seconds."""
    import array
    import math
    pcm = subprocess.run(["ffmpeg", "-v", "error", "-i", path, "-vn", "-ac", "1", "-ar", "8000",
                          "-f", "s16le", "-"], capture_output=True).stdout
    s = array.array("h")
    s.frombytes(pcm[: len(pcm) // 2 * 2])
    win, hop = 240, 0.03
    lv = [max(-70.0, 10 * math.log10(sum(x * x for x in s[i:i + win]) / win / 32768 ** 2 + 1e-12))
          for i in range(0, len(s) - win, win)]
    if len(lv) < 20:
        return [], None, None, None
    srt = sorted(lv)
    floor, speech = srt[len(srt) // 10], srt[len(srt) * 9 // 10]
    bins = [0] * 141  # 0.5 dB bins from -70 to 0
    for x in lv:
        bins[min(140, int((x + 70) * 2))] += 1
    total, sum_all = len(lv), sum(i * b for i, b in enumerate(bins))
    wb = sb = 0
    best = (0.0, 0)
    for i, b in enumerate(bins):
        wb += b
        sb += i * b
        if 0 < wb < total:
            v = wb * (total - wb) * (sb / wb - (sum_all - sb) / (total - wb)) ** 2
            if v > best[0]:
                best = (v, i)
    thr = min(-70 + best[1] / 2, speech - 8)
    thr = max(thr, floor + 3)
    spans, start = [], None
    for k, x in enumerate(lv + [0.0]):
        if x < thr and start is None:
            start = k
        elif x >= thr and start is not None:
            if (k - start) * hop >= min_dur:
                spans.append((start * hop, None if k == len(lv) else k * hop))
            start = None
    return spans, round(thr, 1), round(floor, 1), round(speech, 1)


def loudness(path):
    p = run(["ffmpeg", "-hide_banner", "-nostats", "-i", path, "-vn", "-af",
             "ebur128=peak=true", "-f", "null", "-"], check=False)
    tail = p.stderr[p.stderr.rfind("Summary:"):]
    i = re.search(r"I:\s+(-?[\d.]+) LUFS", tail)
    tp = re.search(r"Peak:\s+(-?[\d.]+) dBFS", tail)
    return (float(i.group(1)) if i else None, float(tp.group(1)) if tp else None)


# ---------------------------------------------------------------- commands

def cmd_doctor(a):
    checks = {}
    for b in ("ffmpeg", "ffprobe", "node", "npx", "claude", "uvx"):
        checks[b] = shutil.which(b) is not None
    node_ok = False
    if checks["node"]:
        v = run(["node", "-v"], check=False).stdout.strip().lstrip("v")
        checks["node_version"] = v
        node_ok = int(v.split(".")[0] or 0) >= 22
    py = {}
    for mod in ("faster_whisper", "whisper"):
        try:
            __import__(mod)
            py[mod] = True
        except Exception:
            py[mod] = False
    checks["python_whisper"] = py
    checks["transcriber"] = ("faster-whisper (Taglish filler prompt)" if py["faster_whisper"]
                             else "hyperframes (npx, auto-installs whisper)" if checks["npx"] and node_ok
                             else "whisper" if py["whisper"] else None)
    try:
        import cv2  # noqa: F401
        checks["face_tracking"] = True
    except ImportError:
        checks["face_tracking"] = False
    import reel
    try:
        checks["istayle"] = reel.find_istayle()
        checks["istayle_engine"] = os.path.isdir(os.path.join(reel.engine_dir(), "node_modules"))
    except SystemExit:
        checks["istayle"] = None
    problems = []
    if not (checks["ffmpeg"] and checks["ffprobe"]):
        problems.append("Install FFmpeg (Windows: winget install Gyan.FFmpeg | mac: brew install ffmpeg | linux: apt install ffmpeg)")
    if not node_ok:
        problems.append("Install Node.js 22+ (https://nodejs.org) - HyperFrames and Remotion need it")
    if not checks["transcriber"]:
        problems.append("No transcriber: `pip install faster-whisper` (best for Taglish) or npx for HyperFrames transcribe")
    if not checks["istayle"]:
        problems.append("For `reel`: claude plugin marketplace add Reodelbasalan/adbertiser-istayle && "
                        "claude plugin install adbertiser-istayle@adbertiser-istayle")
    if not checks["face_tracking"]:
        checks["note"] = "optional: pip install opencv-python numpy (face-following crops, captions under the chin)"
    out({"ok": not problems, "checks": checks, "fix": problems})


def cmd_probe(a):
    out(probe(a.input))


def _cuda_dlls():
    """Windows: let CTranslate2 find cuBLAS/cuDNN from the nvidia-* pip wheels."""
    if os.name != "nt" or not hasattr(os, "add_dll_directory"):
        return
    import glob
    for d in glob.glob(os.path.join(sys.prefix, "Lib", "site-packages", "nvidia", "*", "bin")):
        os.add_dll_directory(d)
        os.environ["PATH"] = d + os.pathsep + os.environ["PATH"]


def cmd_transcribe(a):
    lang = None if a.lang == "auto" else a.lang
    model, guard = taglish.model_guard(a.model, lang)
    a.guard = guard
    dest = os.path.abspath(a.output)
    errors = []

    # 1) faster-whisper: takes a hotword prompt, so soft Taglish fillers get written down
    if a.engine in ("auto", "faster-whisper"):
        try:
            _cuda_dlls()
            from faster_whisper import WhisperModel
            import numpy as np
            try:
                m = WhisperModel(model, device="auto", compute_type="auto")
            except Exception:
                m = WhisperModel(model, device="cpu", compute_type="int8")
            # decode with ffmpeg ourselves: PyAV versions break faster-whisper's own decoder
            need("ffmpeg")
            pcm = subprocess.run(["ffmpeg", "-v", "error", "-i", a.input, "-vn", "-ac", "1",
                                  "-ar", "16000", "-f", "f32le", "-"], capture_output=True).stdout
            audio = np.frombuffer(pcm, dtype=np.float32)
            prompt = None if (lang == "en" or a.no_hotwords) else taglish.HOTWORDS_PROMPT
            segs, info = m.transcribe(audio, language=lang, word_timestamps=True,
                                      vad_filter=not a.no_vad, initial_prompt=prompt,
                                      condition_on_previous_text=False)
            words = [{"text": w.word.strip(), "start": round(w.start, 3), "end": round(w.end, 3)}
                     for s in segs for w in (s.words or []) if w.word.strip()]
            a.detected = getattr(info, "language", None)
            return finish_transcript(words, dest, "faster-whisper", a)
        except ImportError:
            errors.append("faster-whisper: not installed (pip install faster-whisper)")
        except Exception as e:
            errors.append(f"faster-whisper: {e}")

    # 2) HyperFrames CLI (bundles whisper, writes normalized word JSON)
    if a.engine in ("auto", "hyperframes") and shutil.which("npx"):
        with tempfile.TemporaryDirectory() as tmp:
            cmd = [shutil.which("npx"), "-y", "hyperframes", "transcribe", os.path.abspath(a.input),
                   "--model", model, "--dir", tmp, "--json"]
            if lang:
                cmd += ["--language", lang]
            p = subprocess.run(cmd, cwd=tmp, capture_output=True, text=True)
            produced = os.path.join(tmp, "transcript.json")
            if p.returncode == 0 and os.path.exists(produced):
                words = load_words(produced)
                return finish_transcript(words, dest, "hyperframes", a)
            errors.append("hyperframes: " + (p.stderr.strip().splitlines() or ["no output"])[-1])

    # 3) openai-whisper CLI
    if a.engine in ("auto", "whisper") and shutil.which("whisper"):
        with tempfile.TemporaryDirectory() as tmp:
            cmd = ["whisper", a.input, "--model", model, "--word_timestamps", "True",
                   "--output_format", "json", "--output_dir", tmp]
            if lang:
                cmd += ["--language", lang]
            p = subprocess.run(cmd, capture_output=True, text=True)
            produced = [os.path.join(tmp, f) for f in os.listdir(tmp) if f.endswith(".json")]
            if p.returncode == 0 and produced:
                return finish_transcript(load_words(produced[0]), dest, "whisper", a)
            errors.append("whisper: " + (p.stderr.strip().splitlines() or ["failed"])[-1])

    die("no transcriber worked:\n  " + "\n  ".join(errors or ["none available - run doctor"]))


def finish_transcript(words, dest, engine, a=None):
    fixed = 0
    if a is not None and not getattr(a, "no_fix", False):
        words, fixed = taglish.fix_words(words, taglish.parse_fixes(getattr(a, "fix", None)))
    for i, w in enumerate(words):
        w["id"] = f"w{i}"
    with open(dest, "w", encoding="utf-8") as f:
        json.dump(words, f, indent=1, ensure_ascii=False)
    preview = " ".join(w["text"] for w in words[:40])
    warn = [x for x in (getattr(a, "guard", None),
                        None if words else "No words found - silent audio or wrong language?") if x]
    res = {"ok": True, "engine": engine, "language": getattr(a, "detected", None),
           "words": len(words), "caption_fixes": fixed, "output": dest, "preview": preview,
           "warning": "; ".join(warn) or None}
    out(res)
    return res


def cmd_cuts(a):
    need("ffmpeg")
    info = probe(a.input)
    dur = info["duration"]
    if not info["audio"]:
        die("input has no audio track; nothing to cut on")
    removed = []
    floor = speech = None
    if str(a.noise) == "auto":
        spans, a.noise, floor, speech = auto_silences(a.input, a.min_silence)  # a.noise = RMS dB used
    else:
        a.noise = float(a.noise)
        spans = silences(a.input, a.noise, a.min_silence)
    for s, e in spans:
        e = dur if e is None else e
        # keep `pad` of breathing room on each side of the silence
        cs, ce = s + a.pad, e - a.pad
        if ce - cs >= 0.05:
            removed.append({"start": round(cs, 3), "end": round(ce, 3), "reason": "silence"})

    # soft words ("and", "po", a trailing "na") can sit under the silence threshold:
    # if a spoken word's middle falls inside a "silence", keep that word
    protected = 0
    if a.transcript:
        tw = load_words(a.transcript)
        mids = [(w["start"] + w["end"]) / 2 for w, f in zip(tw, taglish.filler_flags(tw))
                if not f and w["end"] - w["start"] < 1.2]
        split = []
        for r in removed:
            pieces = [(r["start"], r["end"])]
            for m in mids:
                lo, hi = m - 0.18, m + 0.18
                nxt = []
                for s, e in pieces:
                    if s < m + 0.1 and e > m - 0.1:
                        nxt += [(s, min(e, lo)), (max(s, hi), e)]
                        protected += 1
                    else:
                        nxt.append((s, e))
                pieces = [(s, e) for s, e in nxt if e - s >= 0.05]
            split += [{"start": round(s, 3), "end": round(e, 3), "reason": "silence"} for s, e in pieces]
        removed = split

    filler_count = skipped_fillers = 0
    if a.transcript and not a.keep_fillers:
        tw = load_words(a.transcript)
        for w, is_f in zip(tw, taglish.filler_flags(tw)):
            if is_f:
                # a real "um" is short; a long one means drifted ASR timing - cutting it
                # would eat neighbouring words, so leave it to the silence pass
                if w["end"] - w["start"] > 1.0:
                    skipped_fillers += 1
                    continue
                removed.append({"start": max(0, w["start"] - 0.03), "end": w["end"] + 0.03,
                                "reason": f"filler:{w['text']}"})
                filler_count += 1

    found = []
    if a.transcript and getattr(a, "retakes", False):
        import retakes
        tw = load_words(a.transcript)
        spoken = [w for w, f in zip(tw, taglish.filler_flags(tw)) if not f]
        found = retakes.find(spoken)
        removed += [{"start": f["start"], "end": f["end"], "reason": f["reason"]} for f in found]

    if a.head is not None:
        removed.append({"start": 0, "end": a.head, "reason": "trim-head"})
    if a.tail is not None:
        removed.append({"start": a.tail, "end": dur, "reason": "trim-tail"})

    # merge removed spans, then invert into keep segments
    removed.sort(key=lambda r: r["start"])
    merged = []
    for r in removed:
        if merged and r["start"] <= merged[-1]["end"] + 0.02:
            merged[-1]["end"] = max(merged[-1]["end"], r["end"])
            merged[-1]["reason"] += "+" + r["reason"]
        else:
            merged.append(dict(r))
    keep, t = [], 0.0
    for r in merged:
        if r["start"] - t >= a.min_keep:
            keep.append([round(t, 3), round(r["start"], 3)])
        t = max(t, r["end"])
    if dur - t >= a.min_keep:
        keep.append([round(t, 3), round(dur, 3)])
    new_dur = sum(e - s for s, e in keep)
    result = {"source": os.path.abspath(a.input), "source_duration": dur,
              "keep": keep, "removed": merged, "retakes": found,
              "stats": {"segments": len(keep), "fillers_removed": filler_count,
                        "retakes_removed": len(found), "soft_words_kept": protected,
                        "fillers_skipped_unreliable_timing": skipped_fillers,
                        "new_duration": round(new_dur, 3),
                        "saved_seconds": round(dur - new_dur, 3),
                        "saved_pct": round(100 * (dur - new_dur) / dur, 1) if dur else 0},
              "settings": {"noise_db": a.noise, "noise_floor_db": floor, "speech_db": speech,
                           "min_silence": a.min_silence, "pad": a.pad,
                           "keep_fillers": a.keep_fillers}}
    with open(a.output, "w") as f:
        json.dump(result, f, indent=1)
    out({"ok": True, "output": a.output, "noise_db": a.noise, **result["stats"]})


def cmd_render_cuts(a):
    need("ffmpeg")
    with open(a.cuts) as f:
        cuts = json.load(f)
    keep = cuts["keep"]
    if not keep:
        die("cuts.json has no keep segments")
    info = probe(a.input)
    has_audio = info["audio"] is not None
    fade = 0.012  # short audio fades at every splice kill clicks
    parts, labels = [], []
    for i, (s, e) in enumerate(keep):
        parts.append(f"[0:v]trim=start={s}:end={e},setpts=PTS-STARTPTS[v{i}]")
        labels.append(f"[v{i}]")
        if has_audio:
            d = e - s
            parts.append(f"[0:a]atrim=start={s}:end={e},asetpts=PTS-STARTPTS,"
                         f"afade=t=in:d={fade},afade=t=out:st={max(0, d - fade):.3f}:d={fade}[a{i}]")
            labels.append(f"[a{i}]")
    n = len(keep)
    parts.append("".join(labels) + f"concat=n={n}:v=1:a={1 if has_audio else 0}[v]" +
                 ("[a]" if has_audio else ""))
    with tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False) as fg:
        fg.write(";\n".join(parts))
        graph = fg.name
    tail = ["-map", "[v]"]
    if has_audio:
        tail += ["-map", "[a]", "-c:a", "aac", "-b:a", "192k", "-ar", "48000"]
    tail += ["-c:v", "libx264", "-preset", a.speed, "-crf", str(a.crf),
             "-pix_fmt", "yuv420p", "-movflags", "+faststart", a.output]
    head = ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-i", a.input]
    # ffmpeg 7+ reads a graph file with "-/filter_complex"; older builds need -filter_complex_script
    p = run(head + ["-/filter_complex", graph] + tail, check=False)
    if p.returncode:
        run(head + ["-filter_complex_script", graph] + tail)
    os.unlink(graph)
    res = {"ok": True, "output": a.output, "segments": n,
           "duration": probe(a.output)["duration"]}

    if a.transcript:
        words = load_words(a.transcript)
        flags = taglish.filler_flags(words)
        drop_fillers = not cuts.get("settings", {}).get("keep_fillers")
        remapped, offset = [], 0.0
        spoken = [w for w, f in zip(words, flags) if not f]
        for s, e in keep:
            for w, is_f in zip(words, flags):
                mid = (w["start"] + w["end"]) / 2
                if s <= mid < e and not (drop_fillers and is_f):
                    remapped.append({"text": w["text"],
                                     "start": round(offset + max(w["start"], s) - s, 3),
                                     "end": round(offset + min(w["end"], e) - s, 3)})
            offset += e - s
        for i, w in enumerate(remapped):
            w["id"] = f"w{i}"
        dest = a.transcript_out or re.sub(r"\.json$", "", a.transcript) + ".cut.json"
        with open(dest, "w", encoding="utf-8") as f:
            json.dump(remapped, f, indent=1, ensure_ascii=False)
        res["transcript_out"] = dest
        res["words"] = len(remapped)
        lost = len(spoken) - len(remapped)
        if lost > max(1, 0.05 * len(spoken)):
            res["warning"] = (f"{lost} of {len(spoken)} spoken words fell inside removed silence: "
                              "transcript timestamps have drifted. Re-transcribe the cut file "
                              f"(vedit.py transcribe {a.output}) before making captions.")
    out(res)


def cmd_reframe(a):
    need("ffmpeg")
    info = probe(a.input)
    if not info["video"]:
        die("no video stream")
    aw, ah = parse_aspect(a.aspect)
    # output size: long edge from --height or keep source short edge
    if aw < ah:
        H = a.height or 1920
        W = even(H * aw / ah)
    else:
        W = a.width or 1920
        H = even(W * ah / aw)
    found = None
    if str(a.focus_x) == "auto":  # center the crop on the speaker's face
        import face
        tr = face.track(a.input, info["video"]["width"], info["video"]["height"])
        found = None if tr is None else len(tr)
        cx = face.focus_x(tr) or 0.5
    else:
        cx = None
        fx = min(max(float(a.focus_x), 0.0), 1.0)
    fy = min(max(a.focus_y, 0.0), 1.0)
    if a.mode == "crop" and cx is not None:
        vf = (f"scale={W}:{H}:force_original_aspect_ratio=increase,"
              f"crop={W}:{H}:'max(0,min(iw-{W},{cx:.3f}*iw-{W}/2))':(ih-{H})*{fy},setsar=1")
    elif a.mode == "crop":
        vf = (f"scale={W}:{H}:force_original_aspect_ratio=increase,"
              f"crop={W}:{H}:(iw-{W})*{fx}:(ih-{H})*{fy},setsar=1")
    else:  # blur: fit whole frame, blurred fill behind
        vf = (f"split[bg][fg];[bg]scale={W}:{H}:force_original_aspect_ratio=increase,"
              f"crop={W}:{H},boxblur=30:5,eq=brightness=-0.06[b];"
              f"[fg]scale={W}:{H}:force_original_aspect_ratio=decrease[f];"
              f"[b][f]overlay=(W-w)/2:(H-h)/2,setsar=1")
    cmd = ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-i", a.input,
           "-filter_complex", f"[0:v]{vf}[v]", "-map", "[v]", "-map", "0:a?",
           "-c:v", "libx264", "-preset", a.speed, "-crf", str(a.crf),
           "-pix_fmt", "yuv420p", "-c:a", "copy", "-movflags", "+faststart", a.output]
    run(cmd)
    out({"ok": True, "output": a.output, "size": f"{W}x{H}", "mode": a.mode,
         **({"face_center_x": round(cx, 3), "face_samples": found} if cx is not None else {})})


def cmd_loudnorm(a):
    need("ffmpeg")
    before, _ = loudness(a.input)
    if before is None or before < -70:
        die("no measurable audio")
    # gain to target, then a true-peak limiter; speech hits the target where
    # linear loudnorm would stall below it because of a few loud peaks
    limit = f"{10 ** ((a.tp - 0.5) / 20):.4f}"
    gain, after, tp = a.lufs - before, None, None
    for _ in range(3):
        af = (f"volume={gain:.2f}dB,aresample=192000,alimiter=limit={limit}:level=false:"
              f"attack=1:release=60,aresample=48000")
        run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-i", a.input,
             "-af", af, "-c:v", "copy", "-c:a", "aac", "-b:a", "192k",
             "-movflags", "+faststart", a.output])
        after, tp = loudness(a.output)
        if after is None or abs(after - a.lufs) <= 0.5:
            break
        gain += a.lufs - after
    out({"ok": True, "output": a.output, "before_lufs": before, "after_lufs": after,
         "true_peak": tp, "gain_db": round(gain, 2)})


def cmd_export(a):
    need("ffmpeg")
    W, H, max_fps, kbps, note = PRESETS[a.preset]
    info = probe(a.input)
    fps = min(info["video"]["fps"] or 30, max_fps)
    vf = (f"scale={W}:{H}:force_original_aspect_ratio=decrease,"
          f"pad={W}:{H}:(ow-iw)/2:(oh-ih)/2:color=black,setsar=1,fps={fps}")
    run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-i", a.input, "-vf", vf,
         "-map", "0:v:0", "-map", "0:a:0?",
         "-c:v", "libx264", "-profile:v", "high", "-preset", a.speed,
         "-b:v", f"{kbps}k", "-maxrate", f"{int(kbps * 1.5)}k", "-bufsize", f"{kbps * 2}k",
         "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k", "-ar", "48000",
         "-movflags", "+faststart", a.output])
    src_aspect = info["video"]["aspect"]
    warn = None
    if aspect_name(W, H) != src_aspect:
        warn = f"source is {src_aspect}, preset is {aspect_name(W, H)} - letterboxed. Run reframe first."
    out({"ok": True, "output": a.output, "preset": a.preset, "size": f"{W}x{H}",
         "fps": fps, "note": note, "warning": warn})


def group_words(words, max_words, max_chars, max_gap):
    pages, cur = [], []
    for w in words:
        text = " ".join(x["text"] for x in cur + [w])
        gap = w["start"] - cur[-1]["end"] if cur else 0
        if cur and (len(cur) >= max_words or len(text) > max_chars or gap > max_gap
                    or re.search(r"[.!?]$", cur[-1]["text"])):
            pages.append(cur)
            cur = []
        cur.append(w)
    if cur:
        pages.append(cur)
    return pages


def cmd_captions(a):
    words = load_words(a.transcript)
    if not words:
        die("transcript has no words")
    if a.to == "hyperframes":
        data = [dict(w, id=f"w{i}") for i, w in enumerate(words)]
        text = json.dumps(data, indent=1, ensure_ascii=False)
    elif a.to == "remotion":
        pages = group_words(words, a.max_words, a.max_chars, a.max_gap)
        data = []
        for page in pages:
            for j, w in enumerate(page):
                data.append({"text": (" " if data else "") + w["text"],
                             "startMs": int(w["start"] * 1000), "endMs": int(w["end"] * 1000),
                             "timestampMs": int((w["start"] + w["end"]) * 500),
                             "confidence": None,
                             **({"pageBreakAfter": True} if j == len(page) - 1 else {})})
        text = json.dumps(data, indent=1, ensure_ascii=False)
    else:
        pages = group_words(words, a.max_words, a.max_chars, a.max_gap)
        sep = "," if a.to == "srt" else "."
        lines = ["WEBVTT", ""] if a.to == "vtt" else []
        for i, page in enumerate(pages, 1):
            if a.to == "srt":
                lines.append(str(i))
            end = page[-1]["end"]
            if i < len(pages):
                end = min(end + 0.25, pages[i][0]["start"])  # hold briefly, never overlap
            lines.append(f"{fmt_ts(page[0]['start'], sep)} --> {fmt_ts(end, sep)}")
            caption = " ".join(w["text"] for w in page)
            lines.append(caption.upper() if a.upper else caption)
            lines.append("")
        text = "\n".join(lines)
    dest = a.output or re.sub(r"\.json$", "", a.transcript) + {
        "srt": ".srt", "vtt": ".vtt", "remotion": ".remotion.json",
        "hyperframes": ".hf.json"}[a.to]
    with open(dest, "w", encoding="utf-8") as f:
        f.write(text)
    out({"ok": True, "output": dest, "format": a.to, "words": len(words)})


def cmd_qa(a):
    need("ffmpeg")
    info = probe(a.input)
    issues, passes = [], []
    v, au, dur = info["video"], info["audio"], info["duration"]
    if not v:
        issues.append("no video stream")
    else:
        if a.aspect and v["aspect"] != a.aspect:
            issues.append(f"aspect is {v['aspect']}, expected {a.aspect}")
        else:
            passes.append(f"aspect {v['aspect']} {v['width']}x{v['height']}")
        if v["pix_fmt"] != "yuv420p":
            issues.append(f"pix_fmt {v['pix_fmt']} - some phones/socials reject it; use yuv420p")
        if min(v["width"], v["height"]) < 720:
            issues.append(f"low resolution {v['width']}x{v['height']}")
        p = run(["ffmpeg", "-hide_banner", "-nostats", "-i", a.input, "-vf",
                 "blackdetect=d=0.4:pix_th=0.08", "-an", "-f", "null", "-"], check=False)
        blacks = re.findall(r"black_start:([\d.]+) black_end:([\d.]+)", p.stderr)
        for s, e in blacks:
            issues.append(f"black frames {float(s):.2f}s-{float(e):.2f}s")
        if not blacks:
            passes.append("no black gaps")
    if not au:
        issues.append("no audio stream")
    else:
        i, tp = loudness(a.input)
        if i is not None:
            if abs(i - a.lufs) > 2:
                issues.append(f"loudness {i} LUFS (target {a.lufs}) - run loudnorm")
            else:
                passes.append(f"loudness {i} LUFS")
        if tp is not None and tp > -1.0:
            issues.append(f"true peak {tp} dBFS may clip after platform transcode")
        for s, e in silences(a.input, -40, 1.5):
            e = dur if e is None else e
            issues.append(f"dead air {s:.2f}s-{e:.2f}s ({e - s:.1f}s)")
    if a.sheet and v:
        n = 12
        step = max(dur / n, 0.1)
        run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-i", a.input, "-vf",
             f"fps=1/{step:.3f},scale=320:-2,tile=4x3:padding=6:color=white",
             "-frames:v", "1", a.sheet])
    out({"ok": not issues, "duration": dur, "pass": passes, "issues": issues,
         "contact_sheet": a.sheet if a.sheet and v else None})


# ---------------------------------------------------------------- cli

def main():
    for stream in (sys.stdout, sys.stderr):  # Windows consoles default to cp1252: ₱ and → would crash
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(prog="vedit", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)

    sub.add_parser("doctor").set_defaults(fn=cmd_doctor)

    p = sub.add_parser("probe"); p.add_argument("input"); p.set_defaults(fn=cmd_probe)

    p = sub.add_parser("transcribe")
    p.add_argument("input")
    p.add_argument("--lang", default="auto", help="tl, en, auto (default). Taglish: auto or tl")
    p.add_argument("--model", default="small")
    p.add_argument("--engine", default="auto",
                   choices=["auto", "hyperframes", "faster-whisper", "whisper"])
    p.add_argument("--fix", help="caption fixes 'wrong=Right,two words=Right' (on top of built-in names + ₱)")
    p.add_argument("--no-fix", action="store_true", help="keep Whisper's raw text")
    p.add_argument("--no-hotwords", action="store_true", help="no filler prompt (pure English talk)")
    p.add_argument("--no-vad", action="store_true", help="also catch very soft ahm/uhm (slower, may add noise words)")
    p.add_argument("-o", "--output", default="transcript.json")
    p.set_defaults(fn=cmd_transcribe)

    p = sub.add_parser("cuts")
    p.add_argument("input")
    p.add_argument("--transcript")
    p.add_argument("--noise", default="auto", help="silence threshold dB, or auto (default: measured from the clip)")
    p.add_argument("--min-silence", type=float, default=0.45)
    p.add_argument("--pad", type=float, default=0.12, help="breath kept around speech")
    p.add_argument("--min-keep", type=float, default=0.25)
    p.add_argument("--keep-fillers", action="store_true")
    p.add_argument("--retakes", action="store_true", help="also cut stutters and false starts (keeps the last take)")
    p.add_argument("--head", type=float, help="drop everything before this second")
    p.add_argument("--tail", type=float, help="drop everything after this second")
    p.add_argument("-o", "--output", default="cuts.json")
    p.set_defaults(fn=cmd_cuts)

    p = sub.add_parser("render-cuts")
    p.add_argument("input"); p.add_argument("cuts"); p.add_argument("output")
    p.add_argument("--transcript"); p.add_argument("--transcript-out")
    p.add_argument("--crf", type=int, default=18)
    p.add_argument("--speed", default="medium")
    p.set_defaults(fn=cmd_render_cuts)

    p = sub.add_parser("reframe")
    p.add_argument("input"); p.add_argument("output")
    p.add_argument("--aspect", default="9:16")
    p.add_argument("--mode", choices=["crop", "blur"], default="crop")
    p.add_argument("--focus-x", default="0.5", help="0=left 0.5=center 1=right, or auto (follow the face; needs opencv-python)")
    p.add_argument("--focus-y", type=float, default=0.5)
    p.add_argument("--width", type=int); p.add_argument("--height", type=int)
    p.add_argument("--crf", type=int, default=18)
    p.add_argument("--speed", default="medium")
    p.set_defaults(fn=cmd_reframe)

    p = sub.add_parser("loudnorm")
    p.add_argument("input"); p.add_argument("output")
    p.add_argument("--lufs", type=float, default=-14)
    p.add_argument("--tp", type=float, default=-1.5)
    p.set_defaults(fn=cmd_loudnorm)

    p = sub.add_parser("export")
    p.add_argument("input"); p.add_argument("output")
    p.add_argument("--preset", choices=sorted(PRESETS), required=True)
    p.add_argument("--speed", default="slow")
    p.set_defaults(fn=cmd_export)

    p = sub.add_parser("captions")
    p.add_argument("transcript")
    p.add_argument("--to", choices=["srt", "vtt", "remotion", "hyperframes"], required=True)
    p.add_argument("--max-words", type=int, default=3)
    p.add_argument("--max-chars", type=int, default=22)
    p.add_argument("--max-gap", type=float, default=0.6)
    p.add_argument("--upper", action="store_true")
    p.add_argument("-o", "--output")
    p.set_defaults(fn=cmd_captions)

    p = sub.add_parser("qa")
    p.add_argument("input")
    p.add_argument("--aspect")
    p.add_argument("--lufs", type=float, default=-14)
    p.add_argument("--sheet", help="write a 4x3 contact sheet PNG here")
    p.set_defaults(fn=cmd_qa)

    import reel
    reel.add_parser(sub).set_defaults(fn=lambda a: reel.run(a, sys.modules[__name__]))

    a = ap.parse_args()
    a.fn(a)


if __name__ == "__main__":
    main()
