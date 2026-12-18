# SPDX-License-Identifier: GPL-3.0-or-later
"""LE LOOPER S'ARRÊTE QUAND LE TEMPO CHANGE (décision du mainteneur, 2026-12-09 — docs/bars-format.md §6).

Une boucle est enregistrée à un tempo : sa longueur est fixe. Quand la chanson passe à une section d'un autre tempo
(la carte des mesures, `bars.tempo_segments`), elle ne retomberait plus sur les temps : on la COUPE (elle s'arrête,
elle n'est pas effacée — un tap la relance). Valable pour les deux moteurs : le looper est piloté par le bridge
(mêmes notes vers le JSFX de REAPER et le DSP Lua de Golem Engine), et la position vient de `.backing.json`, que les
deux publient.

La position arrive ~4 fois par seconde : à l'approche d'une frontière (moins de LEAD_S), on arme un minuteur calé sur
l'instant exact estimé ; une frontière franchie sans lui (un saut, une reprise) coupe à la lecture suivante.
"""
import threading
import time

from .golog import get

log = get("looper")

LEAD_S = 0.6            # un minuteur s'arme quand la frontière est à moins de ça


class TempoWatch:
    def __init__(self, cut, segments_of=None, clock=time.time):
        self._cut = cut                          # cut(raison) — coupe les boucles qui jouent
        self._segments_of = segments_of or _segments_of
        self._clock = clock
        self._slug = None
        self._segs = []
        self._idx = None                         # le segment où était la lecture au dernier passage
        self._timer = None
        self._armed = None                       # l'index de segment que le minuteur armé va ouvrir
        self._done = None                        # le dernier segment pour lequel on a déjà coupé
        self._lock = threading.Lock()

    def _seg_at(self, pos):
        k = 0
        for i, (t, _bpm) in enumerate(self._segs):
            if t <= pos + 1e-6:
                k = i
        return k

    def _cancel(self):
        if self._timer:
            self._timer.cancel()
        self._timer, self._armed = None, None

    def _fire(self, k, why):
        with self._lock:
            if self._done == k:
                return
            self._done = k
            bpm = self._segs[k][1] if k < len(self._segs) else None
        try:
            self._cut(f"{why} — tempo {bpm} BPM")
        except Exception as e:
            log.warning(f"coupure du looper : {e}")

    def bpm_now(self):
        """Le tempo de la section où était la lecture au dernier retour — None sans carte à plusieurs tempos."""
        with self._lock:
            if len(self._segs) < 2 or self._idx is None:
                return None
            return self._segs[self._idx][1]

    def feed(self, fb):
        """Un retour de transport de la backing ({present, playing, pos, at, slug})."""
        slug = fb.get("slug") if fb.get("present") else None
        with self._lock:
            if slug != self._slug:
                self._cancel()
                self._slug, self._idx, self._done = slug, None, None
                self._segs = self._segments_of(slug) if slug else []
            if len(self._segs) < 2 or not fb.get("playing"):
                self._cancel()
                if self._segs:
                    self._idx = self._seg_at(float(fb.get("pos") or 0.0))
                return
            pos = float(fb.get("pos") or 0.0)
            at = fb.get("at")
            if isinstance(at, (int, float)) and at > 0:
                pos += max(0.0, min(1.0, self._clock() - at))     # la position publiée a vieilli depuis
            k = self._seg_at(pos)
            crossed = self._idx is not None and k != self._idx
            self._idx = k
            if crossed:
                self._cancel()
            nxt = k + 1
            if nxt < len(self._segs):
                dt = self._segs[nxt][0] - pos
                if 0 < dt < LEAD_S and self._armed != nxt:
                    self._cancel()
                    self._armed = nxt
                    self._timer = threading.Timer(dt, self._fire, args=(nxt, "section with another tempo"))
                    self._timer.daemon = True
                    self._timer.start()
        if crossed:
            self._fire(k, "tempo changed")


def _segments_of(slug):
    from . import bars
    try:
        return bars.tempo_segments(bars.load(slug))
    except Exception:
        return []
