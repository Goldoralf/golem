#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Fabrique les DI de batterie AUDIO du golem (le mainteneur, 2026-12-11) : chaque groove MIDI de référence
(library/di-refs/drums/<groove>.mid) est joué UNE fois par un kit d'usine, sec, puis rangé comme une DI
(`drums/<groove>-di`, kind audio, mono 48 kHz 24 bits) — une DI batterie passe ensuite dans un patch d'EFFETS
(lane batterie audio, sans bloc drumkit), comme guitar/funk dans un patch guitare.

JAMAIS versionnées : les FLAC et library/di-refs/index.local.json sont dans .gitignore. Le golem les publie
(battement `di_refs`), golem.fm les envoie comme `ref` des patch-preview.

Un kit PAR STYLE (sources : manuel Mixbus, x42-plugins, forum Ardour, wiki Zynthian) :
  funk  -> Black Pearl  (petite grosse caisse, caisse claire serrée : ghost notes)
  rock  -> Red Zeppelin (grosse caisse plus grande, caisse claire brillante qui tient)
  jazz  -> Blonde Bop   (kit bop TAMA en érable, baguettes)
  metal -> Red Zeppelin, en attendant Aasimonster (kit death metal DrumGizmo, que le Golem Engine ne joue pas)

PREND LE MOTEUR (comme une démo) puis le rend : jamais pendant qu'on joue. Passe par le bridge en marche.
Usage : tools/make-drum-dis.py [funk rock jazz metal] [--base http://localhost:8770]
"""
import argparse
import json
import os
import shutil
import subprocess
import sys
import time
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DI_DIR = os.path.join(ROOT, "library", "di-refs")
PRESETS = os.path.join(ROOT, "presets")
PREVIEWS = os.path.join(ROOT, "library", "previews")
LOCAL_INDEX = os.path.join(DI_DIR, "index.local.json")

KITS = {
    "funk": ("drums-black-pearl", "Funk beat on Black Pearl", "ghost notes, open hi-hat, tight snare — audio"),
    "rock": ("drums-red-zeppelin", "Rock beat on Red Zeppelin", "big kick, bright sustaining snare, toms, crash — audio"),
    "jazz": ("drums-blonde-bop", "Jazz swing on Blonde Bop", "ride, feathered kick, cross-stick — audio"),
    # Aasimonster (DrumGizmo, kit death metal) serait le bon kit, mais le Golem Engine ne joue pas DrumGizmo : son repli
    # déclaré (kits-factory/drums-aasimonster.json `fallback`) — à refaire sur Aasimonster quand le moteur le jouera
    "metal": ("drums-red-zeppelin", "Metal double kick on Red Zeppelin", "kick definition at speed, crash and ride — audio"),
}
LEAD_TRIM_S = 1.75          # preview.MIDI_LEAD_IN - MIDI_KEEP_S : le silence avant le premier coup


def _http(base, method, path, body=None, timeout=15):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(base + path, data=data, method=method, headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"{}")


def _preset(pid, kit):
    lane = {"id": "drums-1", "role": "drums", "name": "Kit", "midi": True, "in_sel": "usb1",
            "chain": {"chain": [{"id": "kit", "type": "drumkit", "params": {"kit": kit}}]},
            "states": [{"id": "st-drums-1-A", "name": "Dry", "blocks": {}, "params": {}, "branches": {}}]}
    return {"id": pid, "name": pid, "lanes_v": 2, "lanes": [lane], "bpm": 120, "_keep_wav": True,
            "scenes": [{"id": "A", "name": "Dry", "blocks": {}, "branches": {}, "lanes": {"drums-1": {"state": "st-drums-1-A"}}}]}


def make(base, groove):
    kit, name, showcases = KITS[groove]
    pid = f"didrum-{groove}"
    ppath = os.path.join(PRESETS, pid + ".json")
    out_dir = os.path.join(PREVIEWS, pid + "-ink")      # preview : le dossier d'une démo par entrée MIDI (« k »)
    shutil.rmtree(out_dir, ignore_errors=True)          # un reste d'une fois d'avant ne passe jamais pour ce rendu
    dest = os.path.join(DI_DIR, "drums", f"{groove}-di.flac")
    with open(ppath, "w", encoding="utf-8") as f:
        json.dump(_preset(pid, kit), f, indent=1)
    try:
        st, r = _http(base, "POST", f"/api/preview/{pid}", {"input": "k", "ref": f"drums/{groove}"})
        if st != 200:
            raise RuntimeError(f"preview refused: {st} {r}")
        wav = os.path.join(out_dir, "A.dry.wav")
        t0, s = time.time(), {}
        while time.time() - t0 < 300:                   # le statut d'avant peut dire « done » : on attend le FICHIER
            time.sleep(2)
            _st, s = _http(base, "GET", "/api/preview/status")
            if s.get("preset") == pid and (s.get("phase") == "error" or (s.get("phase") == "done" and os.path.isfile(wav))):
                break
        if s.get("phase") != "done" or s.get("preset") != pid:
            raise RuntimeError(f"render: {s.get('error') or s}")
        if not os.path.isfile(wav):
            raise RuntimeError("no dry WAV kept (bridge reloaded with preview._keep_wav ?)")
        # un kit que le moteur ne sait pas jouer rend du SILENCE et la démo dit quand même « done » (Aasimonster =
        # DrumGizmo, absent du Golem Engine, 2026-12-11) : une DI muette ne se range jamais
        vd = subprocess.run(["ffmpeg", "-v", "info", "-i", wav, "-af", "volumedetect", "-f", "null", "-"],
                            capture_output=True, text=True).stderr
        peak = next((float(x.split("max_volume:")[1].split("dB")[0]) for x in vd.splitlines() if "max_volume:" in x), -999.0)
        if peak < -40.0:
            raise RuntimeError(f"silent render ({peak:.0f} dB): the engine did not play kit {kit} — nothing stored")
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        # mono (somme L+R), 48 kHz, 24 bits, sans le silence d'avant le premier coup, niveau intact (jamais normalisé)
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", str(LEAD_TRIM_S), "-i", wav, "-ac", "1", "-ar", "48000",
                        "-sample_fmt", "s32", "-bits_per_raw_sample", "24", "-c:a", "flac", dest], check=True)
        idx = {"_comment": "DI enregistrées par CE golem — jamais versionnées (.gitignore). tools/make-drum-dis.py", "refs": {}}
        if os.path.isfile(LOCAL_INDEX):
            idx = json.load(open(LOCAL_INDEX))
        idx.setdefault("refs", {})[f"drums/{groove}-di"] = {
            "file": f"drums/{groove}-di.flac", "name": name, "kit": kit, "from": f"drums/{groove}",
            "showcases": showcases, "recorded": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
        tmp = LOCAL_INDEX + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(idx, f, indent=1, ensure_ascii=False)
        os.replace(tmp, LOCAL_INDEX)
        return dest
    finally:
        # rien ne reste : ni le preset temporaire, ni ses clips
        for p in (ppath,):
            if os.path.exists(p):
                os.remove(p)
        shutil.rmtree(out_dir, ignore_errors=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("grooves", nargs="*", default=list(KITS))
    ap.add_argument("--base", default="http://localhost:8770")
    a = ap.parse_args()
    bad = [g for g in a.grooves if g not in KITS]
    if bad:
        sys.exit(f"unknown groove(s): {bad} — one of {list(KITS)}")
    for g in a.grooves:
        print(f"drums/{g}-di <- {KITS[g][0]} …", flush=True)
        print("  ", make(a.base, g), flush=True)


if __name__ == "__main__":
    main()
