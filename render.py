"""Finish an export: mix the timeline's sound exactly and put it on the rendered picture.

The browser sends video.h264 (one encoded picture per timeline frame), the media files that
make sound (m0, m1...) and items.json. Usage: python render.py <folder>
"""
import argparse
import contextlib
import json
import os
import subprocess
import sys

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "engine"))
import vedit  # noqa: E402

SR = 48000


def ff(*args, data=None):
    p = subprocess.run(["ffmpeg", "-y", "-v", "error", *map(str, args)], input=data, capture_output=True)
    if p.returncode:
        raise RuntimeError((p.stderr.decode("utf-8", "replace").strip().splitlines() or ["ffmpeg failed"])[-1])
    return p.stdout


RAW = ["-f", "f32le", "-ac", 2, "-ar", SR]


def pcm(raw):
    return np.frombuffer(raw, dtype=np.float32).reshape(-1, 2)


def ramp(x, n, at_end=False):
    n = min(n, len(x))
    if n > 0:
        r = np.linspace(0, 1, n, endpoint=False, dtype=np.float32)[:, None]
        if at_end:
            x[-n:] *= r[::-1]
        else:
            x[:n] *= r


def mix(items, total, folder):
    out = np.zeros((round(total * SR), 2), dtype=np.float32)
    files = {}
    for it in items:
        name = it["file"]
        if name not in files:
            path = os.path.join(folder, name)
            has_sound = vedit.probe(path)["audio"]  # a silent screen recording is fine
            files[name] = pcm(ff("-i", path, "-vn", *RAW, "-") if has_sound else b"")
        a = round(it["trimIn"] * SR)
        x = files[name][a:a + round(it["dur"] * it["speed"] * SR)].copy()
        if abs(it["speed"] - 1) > 1e-3 and len(x):  # same pitch, new speed
            s, chain = it["speed"], []
            while s < 0.5:
                chain.append("atempo=0.5")
                s /= 0.5
            chain.append(f"atempo={s:.5f}")
            x = pcm(ff(*RAW, "-i", "-", "-af", ",".join(chain), *RAW, "-", data=x.tobytes())).copy()
        start = round(it["start"] * SR)
        x = x[:min(round(it["dur"] * SR), max(0, len(out) - start))] * it["volume"]
        if it.get("curve"):  # music that dips while someone talks: one gain value every 20 ms
            x *= np.interp(np.arange(len(x)) / SR, np.arange(len(it["curve"])) * .02, it["curve"])[:, None].astype(np.float32)
        # 5 ms edges stop clicks where a cut lands mid-wave; joined pieces stay untouched
        ramp(x, round((it["fadeIn"] or (0 if it.get("joinIn") else 0.005)) * SR))
        ramp(x, round((it["fadeOut"] or (0 if it.get("joinOut") else 0.005)) * SR), True)
        out[start:start + len(x)] += x
    return out


def main(folder):
    W = lambda n: os.path.join(folder, n)  # noqa: E731
    with open(W("items.json"), encoding="utf-8") as f:
        d = json.load(f)
    sound = mix(d["items"], d["total"], folder)
    video = ["-r", d["fps"], "-f", "h264", "-i", W("video.h264")]
    if len(sound) and np.abs(sound).max() > 1e-4:
        with open(W("mix.f32"), "wb") as f:
            f.write(sound.tobytes())
        ff("-f", "f32le", "-ac", 2, "-ar", SR, "-i", W("mix.f32"), "-c:a", "pcm_f32le", W("mix.wav"))
        ff(*video, "-i", W("mix.wav"), "-c:v", "copy", "-c:a", "aac", "-b:a", "256k", "-movflags", "+faststart",
           W("joined.mp4"))
        with contextlib.redirect_stdout(sys.stderr):
            vedit.cmd_loudnorm(argparse.Namespace(input=W("joined.mp4"), output=W("out.mp4"), lufs=-14, tp=-2.5))
    else:
        ff(*video, "-c:v", "copy", "-movflags", "+faststart", W("out.mp4"))


if __name__ == "__main__":
    main(sys.argv[1])
