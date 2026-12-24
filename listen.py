"""Hears spoken commands for adstudio.py. Stays running so the speech model is loaded only once.

stdin: one audio file path per line. stdout: one JSON line per answer.
The recording never leaves this computer and is deleted right after.
"""
import json
import subprocess
import sys

import numpy as np

from worker import pick_model, vedit

# spelling hints: the words people use to command an editor, in Taglish
HINT = ("Lagyan mo ng transition, whip, glitch, zoom in. Tanggalin mo yung pangalawang clip. Laksan mo yung music. Hinaan mo. "
        "Gawing yellow yung captions. Lakihan mo yung captions. Pabilisin mo. Hatiin mo dito. Mag-add ka ng title. Tapos i-download mo na. "
        "Okay, G na yan. Undo mo yan. Lagyan mo ng whoosh dito. Export 1080p. Gawing 16:9.")


def main():
    sys.stdin.reconfigure(encoding="utf-8")
    sys.stdout.reconfigure(encoding="utf-8")
    vedit._cuda_dlls()
    from faster_whisper import WhisperModel
    name = pick_model()

    def load(**kw):
        m = WhisperModel(name, **kw)
        list(m.transcribe(np.zeros(16000, dtype=np.float32), language="tl")[0])  # fails here if the GPU cannot be used
        return m
    try:
        model = load(device="auto", compute_type="auto")
    except Exception:
        model = load(device="cpu", compute_type="int8")
    print(json.dumps({"ready": name}), flush=True)
    for line in sys.stdin:
        try:
            pcm = subprocess.run(["ffmpeg", "-v", "error", "-i", line.strip(), "-vn", "-ac", "1", "-ar", "16000",
                                  "-f", "f32le", "-"], capture_output=True).stdout
            audio = np.frombuffer(pcm, dtype=np.float32)
            segs = model.transcribe(audio, language="tl", initial_prompt=HINT, vad_filter=True, beam_size=5,
                                    condition_on_previous_text=False)[0] if len(audio) > 4000 else []
            text = " ".join(s.text.strip() for s in segs if s.no_speech_prob < .8)
            out = {"text": text}
        except Exception as e:
            out = {"error": str(e)}
        print(json.dumps(out, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
