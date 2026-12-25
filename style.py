"""Reads the editing style of a sample video: how fast it cuts, how its captions look, its title and its colours.

  python style.py sample.mp4        prints the style as JSON (nothing from the sample itself is kept)

Reading captions needs: pip install rapidocr-onnxruntime opencv-python
"""
import collections
import json
import re
import subprocess
import sys

import cv2
import numpy as np


def scene_cuts(path, dur):
    """Cuts, punch-ins included: one frame that jumps far more than the frames around it."""
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", path, "-an", "-vf", "fps=15,scale=48:84,format=gray", "-f", "rawvideo", "-"],
                         capture_output=True).stdout
    f = np.frombuffer(raw[:len(raw) // 4032 * 4032], np.uint8).reshape(-1, 84, 48).astype("float32") / 255
    f = f[:, :62]   # the caption band changes all the time, so it is left out
    d = np.abs(np.diff(f, axis=0)).mean((1, 2))
    out = []
    for i in range(3, len(d) - 3):
        near = np.r_[d[max(0, i - 7):i - 1], d[i + 2:i + 8]]
        t = (i + 1) / 15
        if d[i] > .022 and d[i] == d[i - 2:i + 3].max() and d[i] > 3.2 * (np.median(near) + .002) and t < dur - .3 and (not out or t - out[-1] > .35):
            out.append(t)
    return out


def text_colours(img, box):
    """Fill colour and outline colour of the letters inside one text box."""
    x0, y0, x1, y1 = [int(v) for v in box]
    crop = img[max(0, y0):y1, max(0, x0):x1]
    if crop.size < 300:
        return None
    px = crop.reshape(-1, 3).astype("float32")
    _, lab, cen = cv2.kmeans(px, 4, None, (3, 12, 1.0), 2, cv2.KMEANS_PP_CENTERS)
    share = np.bincount(lab.ravel(), minlength=4) / len(px)
    hsv = cv2.cvtColor(cen.astype("uint8")[None], cv2.COLOR_BGR2HSV)[0].astype(float)
    # letters are the strong, clean colour: white or saturated and bright
    punch = [(max(h[1] / 255 * h[2] / 255 * 1.15, (1 - h[1] / 255) * (h[2] / 255) ** 3)) * min(1, s / .12) for h, s in zip(hsv, share)]
    k = int(np.argmax(punch))
    dark = [i for i in range(4) if i != k and cen[i].max() < 60 and share[i] > .1]
    return cen[k][::-1], cen[dark[0]][::-1] if dark else None


def hexa(c):
    c = np.clip(np.asarray(c, float), 0, 255)
    if c.min() > 215:
        return "#ffffff"
    if c.max() < 40:
        return "#000000"
    return "#%02x%02x%02x" % tuple(int(round(v)) for v in c)


def hue(c):
    h, s, v = cv2.cvtColor(np.uint8([[c]]), cv2.COLOR_RGB2HSV)[0][0]
    return "white" if s < 60 and v > 170 else "dark" if v < 70 else int(h) // 12


def main_colour(cs):
    """The most common kind of colour, and the second one when it is used often too (the highlighted word)."""
    groups = collections.defaultdict(list)
    for c in cs:
        groups[hue(c)].append(c)
    groups.pop("dark", None)
    top = sorted(groups.values(), key=len, reverse=True)
    if not top:
        return None, None
    second = top[1] if len(top) > 1 and len(top[1]) >= max(3, .2 * len(cs)) else None
    one, two = hexa(np.median(top[0], 0)), hexa(np.median(second, 0)) if second else None
    return (two, one) if two == "#ffffff" else (one, two)   # white words with one coloured word, not the other way round


def look(frames):
    """Average brightness, contrast, saturation and warmth (0 to 1)."""
    a = np.stack([cv2.resize(f, (48, 84)) for f in frames]).astype("float32") / 255
    y = a @ np.float32([.114, .587, .299])
    mx, mn = a.max(-1), a.min(-1)
    return dict(bright=float(y.mean()), contrast=float(np.mean([f.std() for f in y])),
                sat=float(((mx - mn) / (mx + 1e-3)).mean()), warm=float((a[..., 2] - a[..., 0]).mean()))


def read(path):
    cap = cv2.VideoCapture(path)
    cv2.setNumThreads(4)
    fps, n = cap.get(cv2.CAP_PROP_FPS) or 30, cap.get(cv2.CAP_PROP_FRAME_COUNT)
    w, h = int(cap.get(3)), int(cap.get(4))
    dur = n / fps
    if not w or dur < 1:
        raise ValueError("This sample could not be read as a video")
    cuts = scene_cuts(path, dur)
    edges = [0, *cuts, dur]
    gaps = sorted(b - a for a, b in zip(edges, edges[1:]))
    out = dict(duration=round(dur, 2), aspect="16:9" if w > h * 1.2 else "9:16" if h > w * 1.5 else "4:5" if h > w * 1.1 else "1:1",
               cuts=len(cuts), shot=round(float(np.median(gaps)), 2), first_cut=round(edges[1], 2))
    try:
        from rapidocr_onnxruntime import RapidOCR
        ocr = RapidOCR(intra_op_num_threads=4, det_limit_side_len=640, det_limit_type="max")
    except ImportError:
        ocr = None
    many = int(min(14, max(8, dur)))
    times = sorted({round(t, 2) for t in [.4, 1.0, 1.6, 2.4, *np.linspace(.8, dur - .6, many)] if t < dur})
    frames, seen, W = [], [], 540
    for t in times:
        cap.set(cv2.CAP_PROP_POS_MSEC, t * 1000)
        ok, f = cap.read()
        if not ok:
            continue
        f = cv2.resize(f, (W, round(h * W / w)))
        frames.append(f)
        H = f.shape[0]
        for pts, text, conf in ((ocr(f, use_cls=False)[0] or []) if ocr else []):
            p = np.array(pts)
            box = [*p.min(0), *p.max(0)]
            if float(conf) > .6 and re.search(r"[A-Za-z0-9]", text) and (box[3] - box[1]) / H > .012:
                seen.append(dict(t=t, text=text, y=(box[1] + box[3]) / 2 / H, x=(box[0] + box[2]) / 2 / W, h=(box[3] - box[1]) / H, box=box, f=len(frames) - 1))
    out["look"] = {k: round(v, 3) for k, v in look(frames).items()}
    # a logo or a watermark stays the same; captions sit in one band and keep changing
    fixed = {k for k, c in collections.Counter(s["text"].lower() for s in seen).items() if c > max(3, .3 * len(frames))}
    moving = [s for s in seen if s["text"].lower() not in fixed]
    band, best = None, 0
    for y in np.arange(.1, .95, .02):
        hit = [s for s in moving if abs(s["y"] - y) < .055 and .25 < s["x"] < .75]
        n_f, uniq = len({s["f"] for s in hit}), len({s["text"].lower() for s in hit})
        if uniq >= 4 and n_f * min(1, uniq / max(1, n_f)) > best:
            band, best = hit, n_f * min(1, uniq / n_f)
    if band and best >= .22 * len(frames):
        by = collections.defaultdict(list)
        for s in band:
            by[s["f"]].append(s)
        cols, outl = [], 0
        for s in band:
            c = text_colours(frames[s["f"]], s["box"])
            if c:
                cols.append(c[0])
                outl += c[1] is not None
        colour, second = main_colour(cols)
        words = [sum(len(s["text"].split()) for s in v) for v in by.values()]
        letters = "".join(s["text"] for s in band)
        up = sum(c.isupper() for c in letters) / max(1, sum(c.isalpha() for c in letters))
        out["captions"] = dict(y=round(float(np.median([np.mean([s["y"] for s in v]) for v in by.values()])), 3),
                               height=round(float(np.median([s["h"] for s in band])), 4), color=colour or "#ffffff", highlight=second,
                               outline=outl > .5 * len(cols), words=int(np.median(words)), caps=up > .8)
    ids = {id(s) for s in band or []}
    head = [s for s in moving if s["t"] <= 2.5 and id(s) not in ids and .05 < s["y"] < .75 and s["h"] > .022]
    if head:
        big = max(s["h"] for s in head)
        head = [s for s in head if s["h"] > .6 * big]
        cols = [c[0] for c in (text_colours(frames[s["f"]], s["box"]) for s in head) if c]
        out["title"] = dict(y=round(float(np.median([s["y"] for s in head])), 3), height=round(big, 4), color=main_colour(cols)[0] or "#ffffff")
    return out


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    try:
        print(json.dumps(read(sys.argv[1]), ensure_ascii=False))
    except Exception as e:
        print(json.dumps({"error": str(e)}))
