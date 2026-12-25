"""Finds the finished render of an automated edit, so My edits can show the full design.

First by file name (PF-<ID>.mp4 in reels/out), then by ear: a delivered video with the same length and
the same voice-over (or, without a voice, the same shots). Results are remembered in jobs/_cache.
"""
import json
import os
import re
import subprocess
import threading
from concurrent.futures import ThreadPoolExecutor

W, H = 36, 64
# Browsers show full-range video too dark, so every copy made for the timeline is standard range.
STANDARD = "scale=out_range=tv:out_color_matrix=bt709,format=yuv420p"
TAGS = ["-color_range", "tv", "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709"]
lock = threading.Lock()


def probe(path):
    p = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                        "stream=width,height:format=duration", "-of", "json", path], capture_output=True, text=True)
    try:
        d = json.loads(p.stdout)
        s = d["streams"][0]
        return [float(d["format"]["duration"]), s["width"], s["height"]]
    except (ValueError, KeyError, IndexError):
        return [0, 0, 0]


def picture(path, t):
    import numpy as np
    seek = [] if path.lower().endswith((".jpg", ".jpeg", ".png", ".webp")) else ["-ss", f"{max(0, t):.3f}"]
    p = subprocess.run(["ffmpeg", "-v", "error", *seek, "-i", path, "-frames:v", "1", "-vf",
                        f"scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},gblur=1", "-f", "rawvideo",
                        "-pix_fmt", "gray", "-"], capture_output=True).stdout
    if len(p) != W * H:
        return None
    a = np.frombuffer(p, np.uint8).astype("float32")
    return (a - a.mean()) / (a.std() + 1e-3)


def score(edit, path):
    """How much the video looks like this edit's shots: about 0 = another video, near 1 = the same."""
    import numpy as np
    shots = sorted((i for i in edit["items"] if i["lane"] == "main" and "media" in i), key=lambda i: -i["dur"])[:7]
    got = []
    for i in shots:
        mid = i["dur"] / 2
        a = picture(edit["media"][i["media"]], (i.get("trimIn") or 0) + mid * (i.get("speed") or 1))
        b = picture(path, i["start"] + mid)
        if a is not None and b is not None:
            got.append(float((a * b).mean()))
    return float(np.median(got)) if len(got) > 2 else 0.0


def loud(path, start, dur):
    """Loudness curve, 25 points a second."""
    import numpy as np
    p = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{max(0, start):.3f}", "-t", f"{dur:.3f}", "-i", path, "-vn", "-ac", "1",
                        "-ar", "8000", "-f", "s16le", "-"], capture_output=True).stdout
    a = np.frombuffer(p[:len(p) // 640 * 640], np.int16).astype("float32").reshape(-1, 320)
    return np.log1p(np.sqrt((a * a).mean(1)))


def voice_curve(edit):
    """The whole voice-over as it plays in the edit, put together from its pieces."""
    import numpy as np
    out = np.zeros(int(edit["dur"] * 25) + 2, "float32")
    for i in edit["items"]:
        if i.get("voice") and "media" in i:
            x = loud(edit["media"][i["media"]], i.get("trimIn") or 0, i["dur"] * (i.get("speed") or 1))
            n = int(round(i["start"] * 25))
            x = x[:len(out) - n]
            out[n:n + len(x)] = np.maximum(out[n:n + len(x)], x)
    return out


def same_voice(curve, path):
    """Is this voice-over in that video, at the same seconds? About 0 = no, above .6 = yes."""
    import numpy as np
    b, best = loud(path, 0, len(curve) / 25), 0.0
    for off in range(-3, 4):
        x, y = curve[max(0, off):], b[max(0, -off):]
        n = min(len(x), len(y))
        on = x[:n] > 0   # only where the voice is on, so music in the gaps does not count
        if on.sum() > 75 and x[:n][on].std() > 0 and y[:n][on].std() > 0:
            best = max(best, float(np.corrcoef(x[:n][on], y[:n][on])[0, 1]))
    return best


class Finder:
    def __init__(self, root, cache):
        self.root, self.file = root, os.path.join(cache, "renders.json")
        os.makedirs(cache, exist_ok=True)
        try:
            with open(self.file, encoding="utf-8") as f:
                self.mem = json.load(f)
        except (OSError, ValueError):
            self.mem = {"probe": {}, "look": {}}

    def save(self):
        with open(self.file + ".tmp", "w", encoding="utf-8") as f:
            json.dump(self.mem, f)
        os.replace(self.file + ".tmp", self.file)

    def lengths(self, paths):
        def key(p):
            s = os.stat(p)
            return f"{p}|{s.st_size}|{int(s.st_mtime)}"
        keys = {p: key(p) for p in paths}
        new = [p for p in paths if keys[p] not in self.mem["probe"]]
        with ThreadPoolExecutor(8) as ex:
            for p, d in zip(new, ex.map(probe, new)):
                self.mem["probe"][keys[p]] = d
        return {p: self.mem["probe"][keys[p]] for p in paths}

    def by_name(self, id_, dur):
        out = os.path.join(self.root, "reels", "out")
        for pre in ("PF-", "PORT-", "WEBAD-"):
            for end in (".mp4", ".raw.mp4"):
                p = os.path.join(out, pre + id_ + end)
                if os.path.isfile(p) and abs(self.lengths([p])[p][0] - dur) < .4:
                    return p
        return None

    def delivered(self):
        got = []
        for d, ds, fs in os.walk(os.path.join(self.root, "FINAL OUTPUTS")):
            ds[:] = [x for x in ds if x != "node_modules"]
            got += [os.path.join(d, f) for f in fs if f.lower().endswith(".mp4") and "preview" not in f.lower()]
        return got

    def by_look(self, edit):
        ln = self.lengths(self.delivered())
        near = [p for p, (d, w, h) in ln.items() if abs(d - edit["dur"]) < .35 and h > w]
        if not near:
            return None
        curve = voice_curve(edit)
        voiced = curve.std() > 0
        with ThreadPoolExecutor(6) as ex:
            sc = dict(zip(near, ex.map((lambda p: same_voice(curve, p)) if voiced else (lambda p: score(edit, p)), near)))
        good = [p for p in near if sc[p] > (.6 if voiced else .55)]
        # the same edit is often delivered as v1, v2...: take the newest
        return max(good, key=lambda p: ("_old versions" not in p, os.path.getmtime(p)), default=None)

    def find(self, key, edit):
        with lock:
            p = self.by_name(key.split("/", 1)[1], edit["dur"])
            if not p:
                p = self.mem["look"].get(key)
                if p is None or (p and not os.path.isfile(p)):
                    p = self.mem["look"][key] = self.by_look(edit) or ""
            self.save()
            return p or None


def smooth(path, cache):
    """A copy with a key frame every half second, so the timeline can jump anywhere in it at once."""
    import hashlib
    s = os.stat(path)
    out = os.path.join(cache, "full_" + hashlib.sha1(f"2|{path}|{s.st_size}|{s.st_mtime}".encode()).hexdigest()[:14] + ".mp4")
    if not os.path.isfile(out):
        tmp = out[:-4] + ".part.mp4"
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", path, "-an", "-vf", "fps=30," + STANDARD, *TAGS, "-c:v", "libx264", "-preset",
                        "veryfast", "-crf", "16", "-g", "15", "-movflags", "+faststart", tmp], check=True)
        os.replace(tmp, out)
    return out
