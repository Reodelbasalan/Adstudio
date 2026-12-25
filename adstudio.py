"""AdStudio local server: the editor plus the AI that edits on its timeline.

  python adstudio.py                     open the editor (http://127.0.0.1:4310)
  python adstudio.py edits [word]        list the finished automated edits
  python adstudio.py open startnow2      open one on the timeline (ID, or a .json file)
  python adstudio.py changes             what was revised since it was opened
  python adstudio.py icon                put an AdStudio icon on the desktop
  python adstudio.py brain               set up the free AI chat (a 3.3 GB model, once)
  python adstudio.py style sample.mp4    copy the style of a sample video onto the open edit
  python adstudio.py export              export the open timeline and save it
  python adstudio.py tool get_project    read the open timeline   (for Claude Code)
  python adstudio.py tool add_text '{"text":"Hi","start":0,"duration":2}'

Only this computer can reach it. Clips stay in ./jobs and are never uploaded.
"""
import hashlib
import json
import math
import os
import queue
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
import uuid
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, unquote, urlparse

import brain
import edits
import renders

ROOT = os.path.dirname(os.path.abspath(__file__))
# From the desktop icon (pythonw) there is no console: keep FFmpeg and the workers from flashing black windows.
PY = re.sub(r"pythonw\.exe$", "python.exe", sys.executable, flags=re.I)
if os.name == "nt" and sys.stdout is None:
    _start = subprocess.Popen.__init__
    subprocess.Popen.__init__ = lambda self, *a, **k: _start(self, *a, **{"creationflags": subprocess.CREATE_NO_WINDOW, **k})
JOBS = os.path.join(ROOT, "jobs")
CACHE = os.path.join(JOBS, "_cache")
SETTINGS = os.path.join(ROOT, "studio.json")   # which editing folder to read; stays on this computer
FONTS = os.path.join(ROOT, "fonts")   # font files you added; stays on this computer
FONT_NAME = re.compile(r"[\w][\w .,()&+\-]{0,90}\.(ttf|otf|woff2?)", re.I)
BRANDS = os.path.join(ROOT, "brands.json")   # logos and colours of your brands; stays on this computer
PORT = int(os.environ.get("ADSTUDIO_PORT", 4310))
PAGES = {"/": "index.html", "/index.html": "index.html", "/live.js": "live.js", "/crew.js": "crew.js", "/transitions.js": "transitions.js", "/sounds.js": "sounds.js", "/voice.js": "voice.js", "/design.js": "design.js", "/style.js": "style.js", "/ads.js": "ads.js", "/menu.js": "menu.js", "/fonts.js": "fonts.js",
          "/live.css": "live.css"}
TYPES = {".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8", ".css": "text/css",
         ".mp4": "video/mp4", ".jpg": "image/jpeg", ".wav": "audio/wav", ".flac": "audio/flac", ".mp3": "audio/mpeg", ".m4a": "audio/mp4", ".mov": "video/quicktime",
         ".webm": "video/webm", ".png": "image/png", ".jpeg": "image/jpeg", ".webp": "image/webp", ".svg": "image/svg+xml", ".json": "application/json"}
jobs = {}
tabs = []            # queues of open editors, newest last
answers = {}         # command id -> queue
sources = {}         # media key -> file; only files of edits that were opened can be read
files = {}           # edits opened from a .json file
lock = threading.Lock()


def studio():
    saved = None
    if os.path.isfile(SETTINGS):
        with open(SETTINGS, encoding="utf-8") as f:
            saved = json.load(f).get("root")
    return edits.find_studio(saved)


class Job:
    def __init__(self, id_, folder):
        self.id, self.dir = id_, folder
        self.events, self.done, self.proc = [], False, None
        self.cond = threading.Condition()

    def add(self, ev):
        with self.cond:
            self.events.append(ev)
            if ev["type"] in ("plan", "error", "cancelled"):
                self.done = True
            self.cond.notify_all()

    def run(self, src, opts):
        with open(os.path.join(self.dir, "worker.log"), "w", encoding="utf-8") as log:
            self.proc = subprocess.Popen(
                [PY, "-u", os.path.join(ROOT, "worker.py"), src, self.dir, "--opts", json.dumps(opts)],
                stdout=subprocess.PIPE, stderr=log, text=True, encoding="utf-8", cwd=self.dir)
            if self.done:  # cancelled while starting
                self.proc.kill()
            for line in self.proc.stdout:
                try:
                    self.add(json.loads(line))
                except ValueError:
                    log.write(line)
            self.proc.wait()
        if not self.done:
            self.add({"type": "error", "message": "The AI editor stopped early. See jobs/%s/worker.log" % self.id})

    def cancel(self):
        self.add({"type": "cancelled"})
        if self.proc and self.proc.poll() is None:
            self.proc.kill()


class Ear:
    """listen.py, started at the first spoken command and closed after ten quiet minutes to free the GPU."""
    def __init__(self):
        self.p, self.timer, self.lock = None, None, threading.Lock()

    def start(self):
        with self.lock:
            self._start()

    def _start(self):
        if self.p and self.p.poll() is None:
            return
        self.p = subprocess.Popen([PY, os.path.join(ROOT, "listen.py")], stdin=subprocess.PIPE,
                                  stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, encoding="utf-8")
        if "ready" not in (self.p.stdout.readline() or ""):
            raise ValueError("The speech model could not start. Run: pip install faster-whisper numpy")
        self.rest()

    def rest(self):
        if self.timer:
            self.timer.cancel()
        self.timer = threading.Timer(600, self.stop)
        self.timer.daemon = True
        self.timer.start()

    def stop(self):
        with self.lock:
            if self.p:
                self.p.stdin.close()   # listen.py ends when its input ends
                self.p = None

    def hear(self, path):
        with self.lock:
            self._start()
            self.p.stdin.write(path + "\n")
            self.p.stdin.flush()
            line = self.p.stdout.readline()
            self.rest()
        return json.loads(line) if line else {"error": "The speech model stopped. Try again."}


ear = Ear()


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    def allowed(self, write=False):
        """Block other websites (and DNS tricks) from driving this server."""
        hosts = {f"127.0.0.1:{PORT}", f"localhost:{PORT}"}
        origin = self.headers.get("Origin")
        ok = self.headers.get("Host") in hosts and (not origin or origin in {"http://" + h for h in hosts})
        if ok and write:
            ok = self.headers.get("X-AdStudio") == "1"
        if not ok:
            self.close_connection = True
            self.reply(403, {"error": "not allowed"})
        return ok

    def reply(self, code, data):
        body = json.dumps(data, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def file(self, path):
        if not os.path.isfile(path):
            return self.reply(404, {"error": "not found"})
        self.send_response(200)
        self.send_header("Content-Type", TYPES.get(os.path.splitext(path)[1], "application/octet-stream"))
        self.send_header("Content-Length", str(os.path.getsize(path)))
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        with open(path, "rb") as f:
            shutil.copyfileobj(f, self.wfile)

    def stream(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Connection", "close")
        self.end_headers()
        self.close_connection = True

    def event(self, ev):
        self.wfile.write(b"data: " + json.dumps(ev, ensure_ascii=False).encode() + b"\n\n" if ev else b": hi\n\n")
        self.wfile.flush()

    def body(self):
        n = int(self.headers.get("Content-Length") or 0)
        if n > 5_000_000:
            raise ValueError("too large")
        return json.loads(self.rfile.read(n) or b"{}")

    def do_GET(self):
        if not self.allowed():
            return
        path = urlparse(self.path).path
        if path in PAGES:
            return self.file(os.path.join(ROOT, PAGES[path]))
        if path == "/api/health":
            return self.reply(200, {"ok": True, "app": "adstudio", "ffmpeg": bool(shutil.which("ffmpeg"))})
        if path == "/api/fonts":
            return self.reply(200, sorted(f for f in os.listdir(FONTS) if FONT_NAME.fullmatch(f)) if os.path.isdir(FONTS) else [])
        if path.startswith("/fonts/") and FONT_NAME.fullmatch(unquote(path[7:])):
            return self.file(os.path.join(FONTS, unquote(path[7:])))
        if path == "/api/brands":
            try:
                with open(BRANDS, encoding="utf-8") as f:
                    return self.reply(200, json.load(f))
            except (OSError, ValueError):
                return self.reply(200, [])
        if path == "/api/brain":
            return self.reply(200, {"model": brain.model()})
        if path == "/api/live":
            return self.live()
        if path == "/api/edits":
            root = studio()
            return self.reply(200, {"studio": bool(root), "edits": edits.listing(root) if root else []})
        if path == "/api/music":
            got = edits.music(studio()) if studio() else {}
            out = []
            for f, x in sorted(got.items(), key=lambda i: (i[1]["tag"], i[1]["name"])):
                key = "s" + hashlib.sha1(f.encode()).hexdigest()[:14]
                sources[key] = f
                out.append({**x, "key": key})
            return self.reply(200, {"music": out})
        m = re.fullmatch(r"/api/src/(s[0-9a-f]{14})(\.flac)?", path)
        if m and m[2] and m[1] in sources:
            return self.file(edits.sound(CACHE, sources[m[1]]))
        if m:
            return self.file(sources.get(m[1], ""))
        m = re.fullmatch(r"/api/edits/((?:portfolio|product|file)/[\w-]+)(/thumb\.jpg)?", path)
        if m:
            return self.edit(m[1], bool(m[2]))
        m = re.fullmatch(r"/api/edits/((?:portfolio|product)/[\w-]+)/full", path)
        if m:
            return self.full(m[1])
        m = re.fullmatch(r"/api/export/([0-9a-f]{12})/out\.mp4", path)
        if m:
            return self.file(os.path.join(JOBS, "export_" + m[1], "out.mp4"))
        m = re.fullmatch(r"/api/jobs/([0-9a-f]{12})/(events|proxy\.mp4|thumbs\.jpg|sfx/[\w-]+\.wav)", path)
        job = m and jobs.get(m[1])
        if not job:
            return self.reply(404, {"error": "not found"})
        if m[2] != "events":
            return self.file(os.path.join(job.dir, *m[2].split("/")))
        self.stream()
        i = 0
        try:
            while True:
                with job.cond:
                    if i >= len(job.events) and not job.done:
                        job.cond.wait(10)
                    new = job.events[i:]
                i += len(new)
                for ev in new or [None]:
                    self.event(ev)
                if job.done and i >= len(job.events):
                    return
        except OSError:
            pass

    def edit(self, key, thumb):
        root = studio()
        try:
            if thumb:
                return self.file(edits.thumb(root, key, CACHE) or "")
            d = files.get(key) or edits.load(root, key, CACHE)
        except (KeyError, TypeError):
            return self.reply(404, {"error": "That edit was not found"})
        except (OSError, ValueError, subprocess.CalledProcessError) as e:
            return self.reply(400, {"error": f"Could not read that edit: {e}"})
        sources.update(d["media"])
        self.reply(200, {**d, "media": d["names"]})

    def full(self, key):
        """The finished render of an edit, if there is one."""
        try:
            root = studio()
            path = renders.Finder(root, CACHE).find(key, edits.load(root, key, CACHE))
            if not path:
                return self.reply(200, {"key": None})
            got = renders.smooth(path, CACHE)
        except (KeyError, TypeError, OSError, ValueError, ImportError, subprocess.CalledProcessError) as e:
            return self.reply(200, {"key": None, "error": str(e)})
        k = "s" + hashlib.sha1(got.encode()).hexdigest()[:14]
        sources[k] = got
        self.reply(200, {"key": k, "name": os.path.basename(path)})

    def live(self):
        """One long line to the open editor: commands go down, answers come back by POST."""
        q = queue.Queue()
        with lock:
            tabs.append(q)
        self.stream()
        try:
            while True:
                try:
                    self.event(q.get(timeout=10))
                except queue.Empty:
                    self.event(None)
        except OSError:
            pass
        finally:
            with lock:
                tabs.remove(q)

    def do_POST(self):
        if not self.allowed(write=True):
            return
        u = urlparse(self.path)
        try:
            if u.path == "/api/jobs":
                return self.new_job(parse_qs(u.query))
            if u.path == "/api/studio":
                root = os.path.normpath(str(self.body().get("root") or "").strip('" '))
                if not edits.is_studio(root):
                    raise ValueError("No automated edits found in that folder")
                with open(SETTINGS, "w", encoding="utf-8") as f:
                    json.dump({"root": root}, f)
                return self.reply(200, {"ok": True})
            if u.path == "/api/brands":
                d = self.body()
                if not isinstance(d, list) or len(d) > 200 or not all(isinstance(b, dict) and str(b.get("name") or "").strip() for b in d):
                    raise ValueError("Give each brand a name")
                with open(BRANDS + ".tmp", "w", encoding="utf-8") as f:
                    json.dump(d, f, ensure_ascii=False)
                os.replace(BRANDS + ".tmp", BRANDS)
                return self.reply(200, {"ok": True})
            if u.path == "/api/listen/warm":
                self.body()
                threading.Thread(target=ear.start, daemon=True).start()
                return self.reply(200, {"ok": True})
            if u.path == "/api/listen":
                if int(self.headers.get("Content-Length") or 0) > 20_000_000:
                    raise ValueError("too large")
                os.makedirs(CACHE, exist_ok=True)
                path = os.path.join(CACHE, f"voice_{uuid.uuid4().hex}.webm")
                try:
                    self.save_body(path)
                    d = ear.hear(path)
                finally:
                    if os.path.exists(path):
                        os.remove(path)
                return self.reply(200 if "text" in d else 500, d)
            if u.path in ("/api/brain", "/api/brain/write"):
                d = self.body()
                try:
                    if u.path.endswith("write"):
                        return self.reply(200, {"text": brain.write(str(d.get("prompt") or ""), d.get("images") or [], bool(d.get("json")))})
                    return self.reply(200, brain.ask(str(d.get("text") or ""), d.get("project") or {}))
                except ValueError as e:
                    return self.reply(400, {"error": str(e)})
            if u.path == "/api/style":
                if not int(self.headers.get("Content-Length") or 0):
                    raise ValueError("empty file")
                os.makedirs(CACHE, exist_ok=True)
                path = os.path.join(CACHE, f"sample_{uuid.uuid4().hex}.mp4")
                try:
                    self.save_body(path)
                    d = read_style(path)
                finally:
                    if os.path.exists(path):
                        os.remove(path)
                return self.reply(400 if "error" in d else 200, d)
            if u.path == "/api/fonts":
                name = parse_qs(u.query).get("name", [""])[0]
                if not FONT_NAME.fullmatch(name) or int(self.headers.get("Content-Length") or 0) > 40_000_000:
                    raise ValueError("Use a .ttf, .otf or .woff font file")
                os.makedirs(FONTS, exist_ok=True)
                self.save_body(os.path.join(FONTS, name))
                return self.reply(200, {"ok": True})
            if u.path == "/api/reverse":
                return self.reverse(parse_qs(u.query))
            if u.path == "/api/export":
                self.body()
                id_ = uuid.uuid4().hex[:12]
                os.makedirs(os.path.join(JOBS, "export_" + id_))
                return self.reply(200, {"id": id_})
            m = re.fullmatch(r"/api/export/([0-9a-f]{12})/(video\.h264|m\d{1,3}|items\.json)", u.path)
            if m and os.path.isdir(os.path.join(JOBS, "export_" + m[1])):
                return self.export_part(os.path.join(JOBS, "export_" + m[1]), m[2])
            m = re.fullmatch(r"/api/jobs/([0-9a-f]{12})/cancel", u.path)
            if m and m[1] in jobs:
                self.body()
                jobs[m[1]].cancel()
                return self.reply(200, {"ok": True})
            if u.path == "/api/command":
                return self.relay(self.body())
            if u.path == "/api/answer":
                d = self.body()
                q = answers.get(d.get("id"))
                if q:
                    q.put(d)
                return self.reply(200, {"ok": bool(q)})
        except ValueError as e:
            self.close_connection = True
            return self.reply(400, {"error": str(e)})
        self.reply(404, {"error": "not found"})

    def save_body(self, path):
        left = int(self.headers.get("Content-Length") or 0)
        with open(path, "wb") as f:
            while left:
                chunk = self.rfile.read(min(1 << 20, left))
                if not chunk:
                    raise ValueError("upload was cut off")
                f.write(chunk)
                left -= len(chunk)

    def reverse(self, qs):
        """Play a stretch of a video backwards. Two seconds at a time, because ffmpeg holds every frame in memory."""
        start, dur = max(0.0, float(qs["start"][0])), float(qs["dur"][0])
        if not int(self.headers.get("Content-Length") or 0) or not 0.03 < dur <= 61:
            raise ValueError("Choose a clip of up to 60 seconds")
        os.makedirs(CACHE, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=CACHE) as d:
            src, out = os.path.join(d, "src"), os.path.join(d, "out.mp4")
            self.save_body(src)

            def ff(*args):
                p = subprocess.run(["ffmpeg", "-v", "error", "-y", *args], capture_output=True, text=True, errors="replace", cwd=d)
                return p.returncode == 0

            n = max(1, math.ceil(dur / 2 - 0.01))
            size = "scale='if(gt(iw,ih),-2,min(1080,iw))':'if(gt(iw,ih),min(1080,ih),-2)'"
            for i in range(n):
                a = start + i * 2
                if not ff("-ss", f"{a:.4f}", "-t", f"{min(2, start + dur - a):.4f}", "-i", src, "-an", "-vf", f"fps=30,{size},reverse,setpts=N/30/TB",
                          "-c:v", "libx264", "-preset", "veryfast", "-crf", "16", "-pix_fmt", "yuv420p", f"p{i}.mp4"):
                    raise ValueError("This clip could not be reversed")
            with open(os.path.join(d, "list.txt"), "w") as f:
                f.writelines(f"file p{i}.mp4\n" for i in reversed(range(n)))
            sound = ff("-ss", f"{start:.4f}", "-t", f"{dur:.4f}", "-i", src, "-vn", "-af", "areverse", "a.wav") and os.path.exists(os.path.join(d, "a.wav"))
            if not ff("-f", "concat", "-i", "list.txt", *(["-i", "a.wav", "-c:a", "aac", "-b:a", "192k"] if sound else []), "-c:v", "copy", "-movflags", "+faststart", out):
                raise ValueError("This clip could not be reversed")
            with open(out, "rb") as f:
                body = f.read()
        self.send_response(200)
        self.send_header("Content-Type", "video/mp4")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def export_part(self, folder, name):
        """Parts arrive one by one; items.json is the last and starts the final mix."""
        self.save_body(os.path.join(folder, name))
        if name != "items.json":
            return self.reply(200, {"ok": True})
        p = subprocess.run([PY, os.path.join(ROOT, "render.py"), folder], capture_output=True,
                           text=True, encoding="utf-8", errors="replace")
        for f in os.listdir(folder):
            if f != "out.mp4":
                os.remove(os.path.join(folder, f))
        if p.returncode:
            return self.reply(500, {"error": (p.stderr.strip().splitlines() or ["The mix failed"])[-1]})
        self.reply(200, {"ok": True})

    def new_job(self, qs):
        if not int(self.headers.get("Content-Length") or 0):
            raise ValueError("empty file")
        opts = json.loads(qs.get("opts", ["{}"])[0])
        ext = os.path.splitext(unquote(qs.get("name", ["clip.mp4"])[0]))[1].lower()
        id_ = uuid.uuid4().hex[:12]
        folder = os.path.join(JOBS, id_)
        os.makedirs(folder)
        src = os.path.join(folder, "source" + (ext if re.fullmatch(r"\.\w{2,5}", ext) else ".mp4"))
        self.save_body(src)
        job = jobs[id_] = Job(id_, folder)
        threading.Thread(target=job.run, args=(src, opts), daemon=True).start()
        self.reply(200, {"id": id_})

    def relay(self, d):
        slow = d.get("tool") in ("open_edit", "copy_style", "check_ad", "apply_brand")
        if slow and (d.get("args") or {}).get("path"):
            e = edits.from_file(d["args"]["path"])
            key = "file/" + re.sub(r"\W+", "-", e.name).strip("-")[:60]
            files[key] = e.out()
            d["args"] = {"key": key}
        if slow and not tabs:  # nobody has the editor open: open it and wait for it
            webbrowser.open(f"http://127.0.0.1:{PORT}")
            for _ in range(60):
                time.sleep(.5)
                if tabs:
                    break
        with lock:
            tab = tabs[-1] if tabs else None
        if not tab:
            return self.reply(409, {"error": "AdStudio is not open in a browser"})
        id_, q = uuid.uuid4().hex, queue.Queue()
        answers[id_] = q
        try:
            tab.put({"id": id_, "tool": d.get("tool"), "args": d.get("args") or {}})
            ans = q.get(timeout=10800 if d.get("tool") == "export_versions" else 1200 if d.get("tool") == "export" else 180 if slow else 30)
            done = (ans.get("result") or {}).get("export") if d.get("tool") == "export" else None
            if done and re.fullmatch(r"[0-9a-f]{12}", str(done)):
                ans["result"]["file"] = os.path.join(JOBS, "export_" + ans["result"].pop("export"), "out.mp4")
            self.reply(200 if "result" in ans else 400, {k: ans[k] for k in ("result", "error") if k in ans})
        except queue.Empty:
            self.reply(504, {"error": "the editor did not answer"})
        finally:
            answers.pop(id_, None)


def read_style(path):
    p = subprocess.run([PY, os.path.join(ROOT, "style.py"), path], capture_output=True, text=True, encoding="utf-8", errors="replace")
    try:
        return json.loads(p.stdout.strip().splitlines()[-1])
    except (ValueError, IndexError):
        return {"error": "Reading a style needs: pip install rapidocr-onnxruntime opencv-python"}


def tool(name, args):
    req = urllib.request.Request(f"http://127.0.0.1:{PORT}/api/command",
                                 json.dumps({"tool": name, "args": json.loads(args)}).encode(),
                                 {"Content-Type": "application/json", "X-AdStudio": "1"})
    try:
        with urllib.request.urlopen(req, timeout=10900 if name == "export_versions" else 1300) as r:
            print(json.dumps(json.load(r)["result"], ensure_ascii=False, indent=1))
    except urllib.error.HTTPError as e:
        sys.exit("error: " + json.load(e).get("error", str(e)))
    except urllib.error.URLError:
        sys.exit("error: AdStudio is not running. Start it with: python adstudio.py")


def shortcut(what, arg):
    if what == "changes":
        return tool("changes", "{}")
    if what == "export":
        return tool("export", json.dumps({"quality": 720 if "720" in arg else 1080}))
    if what == "brain":
        have = brain.model()
        if have:
            return print("AI chat is ready with", have)
        exe = shutil.which("ollama")
        if not exe:
            sys.exit("AI chat needs Ollama: https://ollama.com/download . Install it, then run this again.")
        print(f"Downloading {brain.MODEL} (about 3.3 GB, once). It runs only on this computer.")
        sys.exit(subprocess.run([exe, "pull", brain.MODEL]).returncode)
    if what == "style":
        d = read_style(os.path.abspath(arg))
        return sys.exit("error: " + d["error"]) if "error" in d else tool("copy_style", json.dumps({"style": d}))
    if what == "open" and arg.endswith(".json"):
        return tool("open_edit", json.dumps({"path": os.path.abspath(arg)}))
    root = studio()
    if not root:
        sys.exit("error: no editing folder found. Open AdStudio, then My edits, and connect the folder.")
    found = edits.listing(root)
    if what == "edits":
        for x in [x for x in found if arg.lower() in f"{x['id']} {x['name']} {x['brand']}".lower()][:40]:
            print(f"{x['id']:16} {x['dur']:6.1f}s  {x['name']}  ({x['brand']})")
        return
    x = next((x for x in found if arg in (x["id"], x["key"])), None)
    if not x:
        sys.exit(f"error: no edit with ID {arg!r}. See: python adstudio.py edits")
    tool("open_edit", json.dumps({"key": x["key"]}))


def make_icon():
    """A desktop icon that starts AdStudio without a black window."""
    if os.name != "nt":
        sys.exit("The desktop icon is for Windows. Start AdStudio with: python adstudio.py")
    exe = os.path.join(os.path.dirname(sys.executable), "pythonw.exe")
    env = {**os.environ, "AS_EXE": exe if os.path.isfile(exe) else sys.executable, "AS_DIR": ROOT}
    ps = ("$d=[Environment]::GetFolderPath('Desktop');$s=(New-Object -ComObject WScript.Shell).CreateShortcut((Join-Path $d 'AdStudio.lnk'));"
          "$s.TargetPath=$env:AS_EXE;$s.Arguments='\"'+(Join-Path $env:AS_DIR 'adstudio.py')+'\"';$s.WorkingDirectory=$env:AS_DIR;"
          "$s.IconLocation=(Join-Path $env:AS_DIR 'adstudio.ico');$s.Description='AdStudio video editor';$s.Save();$s.FullName")
    p = subprocess.run(["powershell", "-NoProfile", "-Command", ps], env=env, capture_output=True, text=True)
    if p.returncode or not p.stdout.strip():
        sys.exit("error: the icon could not be made. " + p.stderr.strip()[:200])
    print("Done. Double-click AdStudio on your desktop:", p.stdout.strip())


def main():
    if sys.stdout is None:   # started from the desktop icon: there is no window to print to
        os.makedirs(JOBS, exist_ok=True)
        sys.stdout = sys.stderr = open(os.path.join(JOBS, "adstudio.log"), "w", encoding="utf-8", buffering=1)
    sys.stdout.reconfigure(encoding="utf-8")
    if sys.argv[1:2] == ["icon"]:
        return make_icon()
    if len(sys.argv) > 2 and sys.argv[1] == "tool":
        # "-" reads the JSON from stdin (easier quoting on Windows)
        raw = sys.argv[3] if len(sys.argv) > 3 else "{}"
        return tool(sys.argv[2], sys.stdin.read() if raw == "-" else raw)
    if len(sys.argv) > 1 and sys.argv[1] in ("edits", "open", "changes", "export", "style", "brain"):
        return shortcut(sys.argv[1], " ".join(sys.argv[2:]))
    if not shutil.which("ffmpeg"):
        sys.exit("FFmpeg is missing. Install it with: winget install Gyan.FFmpeg")
    os.makedirs(JOBS, exist_ok=True)
    ThreadingHTTPServer.daemon_threads = True
    ThreadingHTTPServer.allow_reuse_address = False
    url = f"http://127.0.0.1:{PORT}"
    try:
        srv = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
    except OSError:   # already running: a second click on the icon just opens the page
        try:
            with urllib.request.urlopen(url + "/api/health", timeout=5) as r:
                ours = json.load(r).get("app") == "adstudio"
        except (OSError, ValueError):
            ours = False
        if not ours:
            sys.exit(f"Port {PORT} is used by another program. Set ADSTUDIO_PORT to another number.")
        print("AdStudio is already running at", url)
        if "--no-open" not in sys.argv:
            webbrowser.open(url)
        return
    print("AdStudio is running at", url, flush=True)
    if "--no-open" not in sys.argv:
        threading.Timer(0.5, webbrowser.open, [url]).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        for j in jobs.values():
            if not j.done:
                j.cancel()


if __name__ == "__main__":
    main()
