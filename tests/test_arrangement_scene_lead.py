# SPDX-License-Identifier: GPL-3.0-or-later
"""La scène part SCENE_LEAD_S avant la frontière (2026-12-10, mesuré dans l'audio d'une prise par la boucle : envoyée à
la frontière, elle s'entendait 75 ms après la mesure) — et une seule fois : `_fire` ne la réapplique pas."""
import asyncio
import time

from bridge import arrangement as A


def _preset(n=3):
    return {"id": "p", "bpm": 240, "scenes": [{"id": "A"}, {"id": "B"}, {"id": "C"}],
            "config": {"arr": {"blocks": [{"type": "arrangement", "id": "a", "params": {
                "count_in": 0, "sections": [{"name": "s%d" % i, "bars": 1, "scene": "ABC"[i % 3]} for i in range(n)]}}]}}}


def test_la_scene_part_en_avance_et_une_seule_fois():
    fired = []

    async def run():
        ctl = A.ArrangementCtl(apply_cue=lambda s: fired.append((s["name"], time.monotonic(), bool(s.get("_lap")))))
        t0 = time.monotonic()
        ctl.start(_preset())                                       # 1 s par section, horloge du serveur
        await asyncio.sleep(3.2)
        ctl.stop()
        return t0

    t0 = asyncio.run(run())
    assert [f[0] for f in fired] == ["s0", "s1", "s2"]            # chacune UNE fois : pas de double bascule
    for name, t, _lap in fired[1:]:
        k = int(name[1:])
        lead = k * 1.0 - (t - t0)
        assert A.SCENE_LEAD_S - 0.03 <= lead <= A.SCENE_LEAD_S + 0.03, (name, lead)


def test_au_pied_rien_ne_part_en_avance():
    ctl = A.ArrangementCtl(apply_cue=lambda s: None)
    ctl._mode = "foot"
    assert ctl._prescene({"i": 1, "name": "s1"}, 0.01) is None and ctl._prescened is None
