"""Face finder for reframing and caption placement (optional: needs
`pip install opencv-python numpy`). Uses OpenCV's YuNet detector (MIT, model
downloaded once from the official opencv_zoo repo, ~230 KB) or the Haar
cascade that ships with OpenCV 4.x. Without OpenCV everything falls back to a
centered crop.
"""
import os
import subprocess
import urllib.request

YUNET = ("https://media.githubusercontent.com/media/opencv/opencv_zoo/main/models/"
         "face_detection_yunet/face_detection_yunet_2023mar.onnx")
CACHE = os.path.join(os.path.expanduser("~"), ".cache", "ai-video-editor")


def _detector(w, h):
    import cv2
    model = os.path.join(CACHE, "face_detection_yunet_2023mar.onnx")
    if hasattr(cv2, "FaceDetectorYN"):
        if not os.path.isfile(model):
            os.makedirs(CACHE, exist_ok=True)
            try:
                urllib.request.urlretrieve(YUNET, model + ".part")
                if os.path.getsize(model + ".part") > 100_000:
                    os.replace(model + ".part", model)
            except Exception:
                pass
        if os.path.isfile(model):
            det = cv2.FaceDetectorYN.create(model, "", (w, h), 0.7, 0.3, 50)
            det.setInputSize((w, h))

            def yunet(img):
                _, faces = det.detect(img)
                return [] if faces is None else [tuple(f[:4]) for f in faces]
            return yunet
    xml = os.path.join(getattr(getattr(cv2, "data", None), "haarcascades", ""), "haarcascade_frontalface_default.xml")
    if hasattr(cv2, "CascadeClassifier") and os.path.isfile(xml):
        casc = cv2.CascadeClassifier(xml)

        def haar(img):
            g = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
            return [tuple(r) for r in casc.detectMultiScale(g, 1.1, 5, minSize=(24, 24))]
        return haar
    return None


def track(path, W0, H0, step=0.5, width=320):
    """[(t, cx, cy, bottom)] normalized 0-1 for the largest face every `step` s.
    W0/H0 = displayed size (after rotation). None when OpenCV is missing,
    [] when no face was found."""
    try:
        import numpy as np
    except ImportError:
        return None
    w, h = width, int(round(width * H0 / W0 / 2)) * 2
    try:
        det = _detector(w, h)
    except ImportError:
        return None
    if det is None:
        return None
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", path, "-vf", f"fps=1/{step},scale={w}:{h}",
                          "-f", "rawvideo", "-pix_fmt", "bgr24", "-"], capture_output=True).stdout
    n = len(raw) // (w * h * 3)
    frames = np.frombuffer(raw[: n * w * h * 3], np.uint8).reshape(n, h, w, 3)
    out = []
    for i, img in enumerate(frames):
        faces = det(np.ascontiguousarray(img))
        if faces:
            x, y, fw, fh = (float(v) for v in max(faces, key=lambda f: f[2] * f[3]))
            out.append((round(i * step, 2), (x + fw / 2) / w, (y + fh / 2) / h, (y + fh) / h))
    return out


def median(vals):
    vals = sorted(vals)
    return vals[len(vals) // 2] if vals else None


def focus_x(tr, t0=None, t1=None):
    """Median face center x in [t0, t1), else for the whole clip, else None."""
    if not tr:
        return None
    part = [f[1] for f in tr if (t0 is None or f[0] >= t0) and (t1 is None or f[0] < t1)]
    return median(part) if part else median([f[1] for f in tr])


def caption_y(tr, lo=0.62, hi=0.75):
    """Caption line just under the face (chin + margin), inside the 9:16 safe zone."""
    b = median([f[3] for f in tr or []])
    return None if b is None else round(min(hi, max(lo, b + 0.1)), 3)
