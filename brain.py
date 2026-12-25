"""Free-form requests ("gawin mong mas energetic yung simula") -> a short list of safe edits.

Uses a small AI model on this computer through Ollama. Nothing is sent online. The model can only choose from
the edits in DO; the editor checks and applies them, and Ctrl+Z undoes them all.
"""
import json
import os
import urllib.error
import urllib.request

HOST = os.environ.get("ADSTUDIO_OLLAMA", "http://127.0.0.1:11434")
MODEL = "gemma3:4b"          # good at Tagalog, about 3.3 GB, runs on a normal laptop
DO = {
    "caption_style": "change all captions: value=color name, size=bigger|smaller, position=higher|lower",
    "title_style": "change the titles: value=color name, size=bigger|smaller, position=higher|lower",
    "add_title": "add a title: text, at=second it appears, amount=how many seconds it stays",
    "edit_text": "fix words in captions or titles: find=words now, text=new words",
    "filter": "value=warm|cool|cine|vivid|bw|vintage|none, clips",
    "transition": "value=whip|glitch|zoomin|slideleft|lightleak|spin|fade|none, clips = the clips it leads into",
    "zoom": "slow camera move: value=in|out, clips",
    "speed": "amount=1.25 is faster, 0.8 is slower, clips",
    "remove_clips": "clips to delete",
    "cut_time": "remove a stretch of the video: at=from second, to=until second",
    "remove": "value=captions|titles|music|sounds|transitions",
    "volume": "value=music|voice|sounds, amount=1.5 louder, 0.6 softer, 0 silent",
    "add_music": "value=mood in one or two English words",
    "add_sound": "value=whoosh|ding|pop|boom|click|riser|cash, at=second",
    "aspect": "value=9:16|16:9|1:1|4:5",
    "export": "render and download the video; only when the user says it is finished",
}
SCHEMA = {"type": "object", "required": ["actions", "reply"], "properties": {
    "actions": {"type": "array", "maxItems": 8, "items": {"type": "object", "required": ["do"], "properties": {
        "do": {"type": "string", "enum": list(DO)}, "value": {"type": "string"}, "text": {"type": "string"},
        "find": {"type": "string"}, "size": {"type": "string", "enum": ["bigger", "smaller"]},
        "position": {"type": "string", "enum": ["higher", "lower"]}, "clips": {"type": "array", "items": {"type": "integer"}},
        "at": {"type": "number"}, "to": {"type": "number"}, "amount": {"type": "number"}}}},
    "reply": {"type": "string"}}}
RULES = """You are the video editor inside AdStudio. The user writes in Taglish (Tagalog and English mixed) or English.
Choose the edits that do what the user asks. Use only these, and only the fields each one lists:
%s
Rules:
- Do only what was asked. Never use remove_clips, remove or cut_time unless the user asks to delete, cut or shorten something.
- clips are clip numbers from the project. Leave clips out to mean every clip. "simula" = first clip, "dulo" = last clip.
- For a mood (energetic, premium, sad, professional) combine two or three of: filter, transition, caption_style, add_sound, zoom, volume.
- If it cannot be done with these edits, or it is only a question, return no actions and say so in reply.
- reply: one short Taglish sentence saying what you did.""" % "\n".join(f"- {k}: {v}" for k, v in DO.items())


def call(path, data=None, timeout=5):
    req = urllib.request.Request(HOST + path, json.dumps(data).encode() if data is not None else None, {"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.load(r)


def model():
    """The model to use, or None when there is none on this computer."""
    try:
        have = [m["name"] for m in call("/api/tags").get("models", [])]
    except (OSError, ValueError):
        return None
    want = os.environ.get("ADSTUDIO_BRAIN")
    for w in filter(None, (want, MODEL, "gemma3", "qwen3", "llama3")):
        for h in have:
            if h == w or h.startswith(w):
                return h
    return have[0] if have else None


def chat(m, messages, tokens, form=None, heat=0.1):
    body = {"model": m, "stream": False, "keep_alive": "10m", "messages": messages,
            "options": {"temperature": heat, "num_ctx": 6144, "num_predict": tokens}}
    if form:
        body["format"] = form
    try:
        return call("/api/chat", body, 170)["message"]["content"]
    except urllib.error.HTTPError as e:
        raise ValueError("The AI model could not answer: " + e.read().decode(errors="replace")[:200])
    except (OSError, ValueError, KeyError) as e:
        raise ValueError(f"The AI model could not answer ({e.__class__.__name__}). Try again.")


def write(prompt, images=(), as_json=False):
    """Plain writing: hooks, captions, tips. Images are JPEGs in base64."""
    m = model()
    if not m:
        raise ValueError("no model")
    msg = {"role": "user", "content": prompt[:12000]}
    if images:
        msg["images"] = list(images)[:4]
    return chat(m, [msg], 800, "json" if as_json else None, 0.7)


def ask(text, project):
    m = model()
    if not m:
        raise ValueError("no model")
    msg = "Project:\n" + json.dumps(project, ensure_ascii=False)[:9000] + "\n\nUser: " + text[:1000]
    raw = chat(m, [{"role": "system", "content": RULES}, {"role": "user", "content": msg}], 700, SCHEMA)
    try:
        got = json.loads(raw)
    except ValueError:
        raise ValueError("The AI model gave an unclear answer. Say it another way.")
    acts = [a for a in got.get("actions") or [] if isinstance(a, dict) and a.get("do") in DO]
    return {"actions": acts[:8], "reply": str(got.get("reply") or "")[:300], "model": m}
