#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""UN RACK QUI JOUE, SANS CARTE SON NI MOTEUR — pour les tests grandeur nature de golem.fm (2026-12-23).

    python tools/qa-live-scenario.py SLUG --presets QA-a:QA A,QA-b:QA B --scenes A,B,C [--setlists id1,id2]
    python tools/qa-live-scenario.py SLUG ... --loops 0        # en boucle jusqu'à Ctrl-C
    python tools/qa-live-scenario.py SLUG ... --eager          # heartbeat à CHAQUE scène (ce que le rack ne fait pas)

Il parle EXACTEMENT ce que le rack émet, rien de plus :
  · Follow (ws …/api/ext/golem/link, bridge/follow_uplink.py) : des trames `pos` {slug, playing, posMs, seq} à ~4,5 Hz
    en lecture, une trame à chaque transition, rien à l'arrêt. Lecture, pause, sauts de position (une section).
  · Heartbeat (PUT /api/ext/rig/status, bridge/rigstatus.py) : le vrai `light()` de ce golem, où seuls `preset_id`,
    `preset_name`, `scene` et `setlist.active` sont remplacés. Comme le rack : un PRESET qui change part 3 s après
    (recall.py), une SCÈNE seule attend l'envoi suivant (cadence de 5 min), sauf avec --eager.
  · Le TEMPO et la LIGNE de setlist ne sont émis par le rack ni par Follow ni par le heartbeat : ce script ne les
    invente pas.

⚠ UN LIEN PAR GOLEM : golem.fm ferme en 4409 un deuxième lien du même jeton. Lancer ceci bridge ARRÊTÉ (ce script est
alors « le rack »), sur un golem de test — jamais sur le rack d'un musicien. Il lit le jeton de CE dépôt
(config/integrations.json) et son rack_id (/etc/machine-id) : à lancer là où tourne le golem de test.
À l'arrêt (fin ou Ctrl-C) : une trame `playing: false`, puis un heartbeat réel (rien ne joue).
"""
import argparse
import asyncio
import json
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from bridge import connect, golemfm, rigstatus     # noqa: E402
from bridge.follow_uplink import PUSH_EVERY_S, _ws_url   # noqa: E402

PRESET_DELAY_S = 3.0      # recall.py : rigstatus.push_soon(delay=3.0)
CADENCE_S = 300           # rigstatus._PUSH_EVERY
T0 = time.time()


def say(msg):
    print(f"[{time.strftime('%H:%M:%S')} +{time.time() - T0:7.1f}s] {msg}", flush=True)


def timeline(a, presets, scenes, setlists):
    """Une boucle de ~5 min : (t, événement, valeur). Positions en secondes de la chanson."""
    ev = [(0, "play", 0.0), (0, "preset", 0)]
    if setlists:
        ev.append((0, "setlist", 0))
    for i, t in enumerate(range(30, 300, 30)):
        ev.append((t, "scene", (i + 1) % len(scenes)))
    seeks = [tuple(float(x) for x in s.split(":")) for s in a.seeks.split(",") if s]
    ev += [(t, "seek", pos) for t, pos in seeks]
    ev += [(120, "pause", None), (132, "play", None), (150, "preset", 1 % len(presets)),
           (240, "pause", None), (246, "play", None)]
    if a.out_of_range_at is not None:
        ev.append((a.out_of_range_at, "oob", a.out_of_range_pos))
    if setlists and len(setlists) > 1:
        ev.append((210, "setlist", 1))
    ev.append((a.loop_secs, "end", None))
    return sorted(ev, key=lambda e: e[0])


class Rack:
    def __init__(self, a, presets, scenes, setlists):
        self.a, self.presets, self.scenes, self.setlists = a, presets, scenes, setlists
        self.playing, self.pos, self.t = False, 0.0, None
        self.preset, self.scene, self.setlist = None, None, None
        self.pending_hb, self.last_hb, self.seq = None, 0.0, 0

    def position(self):
        return self.pos + (time.time() - self.t if self.playing and self.t else 0.0)

    def heartbeat(self, why):
        st = rigstatus.light()
        if self.preset is not None:
            pid, name = self.presets[self.preset]
            st["preset_id"], st["preset_name"] = pid, name
        st["scene"] = self.scenes[self.scene] if self.scene is not None else st.get("scene")
        if self.setlist is not None:
            st["setlist"] = {**(st.get("setlist") or {}), "active": self.setlists[self.setlist]}
        code, err = rigstatus.push(st)
        self.last_hb = time.time()
        say(f"heartbeat ({why}) → HTTP {code}{' ' + err if err else ''} · preset={st.get('preset_id')} "
            f"scene={st.get('scene')} setlist={(st.get('setlist') or {}).get('active')}")

    async def frame(self, ws):
        self.seq += 1
        await ws.send(json.dumps({"type": "pos", "slug": self.a.slug, "playing": self.playing,
                                  "posMs": round(self.position() * 1000, 1), "seq": self.seq}))

    async def apply(self, ws, kind, val):
        if kind == "play":
            self.pos = self.position() if val is None else val
            self.playing, self.t = True, time.time()
            say(f"▶ play à {self.pos:.1f} s")
            await self.frame(ws)
        elif kind == "pause":
            self.pos, self.playing = self.position(), False
            say(f"⏸ pause à {self.pos:.1f} s")
            await self.frame(ws)
        elif kind == "seek":
            self.pos, self.t = val, time.time()
            say(f"⇥ saut de section → {val:.1f} s")
            await self.frame(ws)
        elif kind == "oob":
            # UNE trame volontairement hors de la chanson (demande golem.fm) ; la position reprend ensuite son cours
            self.seq += 1
            await ws.send(json.dumps({"type": "pos", "slug": self.a.slug, "playing": self.playing,
                                      "posMs": round(val * 1000, 1), "seq": self.seq}))
            say(f"⚠ trame hors durée : posMs {val * 1000:.0f}")
        elif kind == "preset":
            self.preset = val
            say(f"preset → {self.presets[val][0]} (heartbeat dans {PRESET_DELAY_S:.0f} s)")
            self.pending_hb = time.time() + PRESET_DELAY_S
        elif kind == "scene":
            self.scene = val
            say(f"scène → {self.scenes[val]}" + ("" if self.a.eager else " (visible au prochain heartbeat)"))
            if self.a.eager:
                self.pending_hb = time.time()
        elif kind == "setlist":
            self.setlist = val
            say(f"setlist active → {self.setlists[val]} (visible au prochain heartbeat)")

    async def run_loop(self, ws):
        start = time.time()
        events = timeline(self.a, self.presets, self.scenes, self.setlists)
        i, last_frame = 0, 0.0
        while True:
            el = time.time() - start
            while i < len(events) and events[i][0] <= el:
                _t, kind, val = events[i]
                i += 1
                if kind == "end":
                    return
                await self.apply(ws, kind, val)
            now = time.time()
            if self.a.song_secs and self.playing and self.position() >= self.a.song_secs:
                self.pos, self.t = 0.0, now          # fin de la chanson : reprise à 0 (demande golem.fm)
                say(f"↺ fin de la chanson ({self.a.song_secs:.1f} s) : reprise à 0")
                await self.frame(ws)
            if self.playing and now - last_frame >= PUSH_EVERY_S:
                await self.frame(ws)
                last_frame = now
            if self.pending_hb and now >= self.pending_hb:
                self.pending_hb = None
                self.heartbeat("preset" if not self.a.eager else "changement")
            elif now - self.last_hb >= CADENCE_S:
                self.heartbeat("cadence 5 min")
            await asyncio.sleep(0.05)


async def main(a):
    base, token = golemfm._cfg()
    if not base or not token:
        print("✗ pas appairé (config/integrations.json de ce dépôt)")
        return 1
    if not base.startswith(("http://127.0.0.1", "http://localhost")) and not a.allow_remote:
        print(f"✗ {base} n'est pas un golem.fm local — --allow-remote si c'est voulu")
        return 1
    presets = [tuple((p.split(":", 1) + [p])[:2]) for p in a.presets.split(",") if p]
    scenes = [s for s in a.scenes.split(",") if s]
    setlists = [s for s in (a.setlists or "").split(",") if s]
    say(f"golem.fm {base} · socket {_ws_url(base)} · rack_id {connect.rack_id()}")
    import websockets
    rack = Rack(a, presets, scenes, setlists)
    try:
        async with websockets.connect(_ws_url(base), additional_headers={"Authorization": "Bearer " + token},
                                      open_timeout=8, ping_interval=20, ping_timeout=10) as ws:
            say("lien Follow ouvert")
            rack.heartbeat("départ")
            n = 0
            try:
                while a.loops == 0 or n < a.loops:
                    n += 1
                    say(f"── boucle {n}")
                    await rack.run_loop(ws)
            finally:
                rack.playing = False
                await rack.frame(ws)
                say("■ arrêt : trame playing=false")
    except Exception as e:
        code = getattr(getattr(e, "rcvd", None), "code", None) or getattr(e, "code", None)
        say(f"✗ lien Follow : {code or ''} {type(e).__name__}: {e}"
            + (" — un autre lien de ce golem est ouvert (le bridge tourne ?)" if code == 4409 else ""))
        return 1
    finally:
        rack.preset = rack.scene = rack.setlist = None
        rack.heartbeat("arrêt, état réel")
    return 0


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("slug", help="slug golem.fm de la chanson suivie")
    ap.add_argument("--presets", required=True, help="id:nom,id:nom (au moins un)")
    ap.add_argument("--scenes", default="A,B,C", help="ids de scènes, séparés par des virgules")
    ap.add_argument("--setlists", default="", help="ids de setlists à rendre actives tour à tour")
    ap.add_argument("--loops", type=int, default=1, help="nombre de boucles (0 = jusqu'à Ctrl-C)")
    ap.add_argument("--loop-secs", type=float, default=300, help="durée d'une boucle")
    ap.add_argument("--seeks", default="45:90,80:30,200:150", help="sauts t:position (secondes), séparés par des virgules")
    ap.add_argument("--song-secs", type=float, default=0, help="durée de la chanson : au-delà, reprise à 0")
    ap.add_argument("--out-of-range-at", type=float, default=None, help="instant d'UNE trame hors durée")
    ap.add_argument("--out-of-range-pos", type=float, default=60.0, help="sa position (secondes)")
    ap.add_argument("--eager", action="store_true", help="heartbeat à chaque scène (le rack réel ne le fait pas)")
    ap.add_argument("--allow-remote", action="store_true", help="accepter un golem.fm qui n'est pas en 127.0.0.1")
    try:
        sys.exit(asyncio.run(main(ap.parse_args())))
    except KeyboardInterrupt:
        sys.exit(130)
