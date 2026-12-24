"""Adbertiser SFX bridge: picks a few CC0 sounds from the free Adbertiser SFX
pack (https://github.com/Reodelbasalan/adbertiser-sfx) and installs them into
the Istayle engine as `adb_<name>.wav`, so a reel's cuts, punch-ins and end
card get real sound design.

Sound source, first match wins:
  1. $ADBERTISER_SFX            a local clone (folder that has sounds/<category>/)
  2. ~/.adbertiser-sfx          cache of earlier downloads
  3. GitHub raw download        only the files a reel needs (~1 MB), then cached
"""
import os
import shutil
import urllib.request

RAW = "https://raw.githubusercontent.com/Reodelbasalan/adbertiser-sfx/main/sounds/{}.wav"
CACHE = os.path.join(os.path.expanduser("~"), ".adbertiser-sfx")

# role → candidates ("category/name"), cycled so repeats don't sound copy-pasted
ROLES = {
    "cut":    ["whoosh/whoosh_fast_4", "whoosh/whoosh_fast_1", "whoosh/whoosh_air_1"],
    "punch":  ["swish/swish_whip_1", "swish/swish_whip_2", "transition/swipe_1"],
    "hook":   ["impact/punch_3"],
    "title":  ["pop/pop_soft_1"],
    "riser":  ["riser/riser_short_1"],
    "end":    ["stinger/success_jingle_1"],
}


def _sources():
    roots = []
    if os.environ.get("ADBERTISER_SFX"):
        roots.append(os.environ["ADBERTISER_SFX"])
    roots.append(CACHE)
    return roots


def fetch(key):
    """Local path of 'category/name', downloading it once if needed. None if offline."""
    for root in _sources():
        p = os.path.join(root, "sounds", *key.split("/")) + ".wav"
        if os.path.isfile(p):
            return p
    dest = os.path.join(CACHE, "sounds", *key.split("/")) + ".wav"
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    try:
        with urllib.request.urlopen(RAW.format(key), timeout=20) as r, open(dest + ".part", "wb") as f:
            shutil.copyfileobj(r, f)
        os.replace(dest + ".part", dest)
        return dest
    except Exception:
        if os.path.exists(dest + ".part"):
            os.remove(dest + ".part")
        return None


def install(engine_dir, roles=ROLES):
    """Copy the role sounds into <engine>/public/sfx as adb_<name>.wav.
    Returns {role: [event names]} for the sounds that are available."""
    sfx_dir = os.path.join(engine_dir, "public", "sfx")
    os.makedirs(sfx_dir, exist_ok=True)
    ready, missing = {}, []
    for role, keys in roles.items():
        for key in keys:
            name = "adb_" + key.split("/")[-1]
            dest = os.path.join(sfx_dir, name + ".wav")
            if not os.path.isfile(dest):
                src = fetch(key)
                if not src:
                    missing.append(key)
                    continue
                shutil.copyfile(src, dest)
            ready.setdefault(role, []).append(name)
    return ready, missing


class Picker:
    """Cycles through a role's sounds."""

    def __init__(self, ready):
        self.ready, self.i = ready, {}

    def __call__(self, role):
        names = self.ready.get(role)
        if not names:
            return None
        k = self.i.get(role, 0)
        self.i[role] = k + 1
        return names[k % len(names)]
