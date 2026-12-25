# SPDX-License-Identifier: GPL-3.0-or-later
"""LES GESTES golem-fx AU PIED (2026-12-25) — le `hold` de l'Arp, du Seq Filter et de la Talkbox, le `freeze` du
Leveler, le `kill` du Killswitch, le `bend` du Pitch, le `force` du Ducker, le `fire` du Swell… : des booléens que le
descripteur de golem-fx marque `gesture` et qu'un preset ne stocke jamais allumés.

Un bloc les prend au pied avec `foot` (le switch) ET `foot_gesture` (l'id du geste) : le switch pilote alors ce
paramètre au lieu du bypass du bloc.
  - un switch qui RELÂCHE (pedalboard.edge_switches : compilé `gestures` dans l'intention du pédalier) : MOMENTANÉ,
    1 à l'appui, 0 au relâchement ;
  - un switch qui ne relâche pas (la UnO2 en stomp `effect`, foot.py le dit) : chaque appui BASCULE ;
  - depuis l'écran (/live, pas de fronts) : le tap bascule.
L'écriture passe par le chemin rapide de l'EXP (livemap + set_fx_param), le même sous REAPER et le Golem Engine. Un
rappel efface l'état : le geste suit le plugin, que le rappel remet à 0.
"""
import threading

# les gestes qui ne vont jamais au pied : l'apprentissage de l'anti-larsen a son panneau (Ring out) et `clear` est
# l'impulsion d'après-rappel (gfx_pulses)
NOT_FOOT = {"feedback-suppressor": {"learn", "clear"}}

_lock = threading.Lock()
_on = {}            # sw -> état posé (pour la bascule)


def gesture_ids(btype):
    """Les ids de geste du type (drapeau `gesture` du descripteur golem-fx), hors ceux qui ne vont pas au pied."""
    from . import golem_fx
    try:
        desc, _spec = golem_fx.descriptor_for(btype)
    except Exception:
        return set()
    out = {pid for pid, p in ((desc or {}).get("params") or {}).items() if isinstance(p, dict) and p.get("gesture")}
    return out - NOT_FOOT.get(btype, set())


def switches(preset):
    """{sw(int): {block, param}} des blocs dont le switch pilote un geste."""
    from . import store
    out = {}
    for b, _k in store._foot_blocks(preset or {}):
        g, sw = b.get("foot_gesture"), b.get("foot")
        if isinstance(sw, int) and isinstance(g, str) and g in gesture_ids(b.get("type")):
            out[sw] = {"block": b.get("id"), "param": g}
    return out


def reset():
    """Un rappel : le plugin repart à 0, la bascule aussi."""
    with _lock:
        _on.clear()


def _write(claim, on, lm):
    blk = ((lm or {}).get("blocks") or {}).get(claim.get("block"))
    pm = ((blk or {}).get("params") or {}).get(claim.get("param"))
    if not (blk and pm):
        return False
    from . import engine
    engine.active().set_fx_param(blk["track"], blk["fx"], pm["p"], 1.0 if on else 0.0)
    return True


def edge(sw, on, claim, lm, momentary):
    """Un front du switch `sw`. `momentary` = le switch relâche vraiment. Rend l'état posé, ou None (rien écrit)."""
    with _lock:
        if momentary:
            want = bool(on)
        elif on:
            want = not _on.get(sw, False)
        else:
            return None                                    # le relâchement fabriqué d'un switch sans relâchement
        if not _write(claim, want, lm):
            return None
        _on[sw] = want
        return want


def tap(sw, claim, lm):
    """Depuis l'écran : bascule."""
    return edge(sw, True, claim, lm, momentary=False)
