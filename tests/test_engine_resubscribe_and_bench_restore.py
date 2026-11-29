# SPDX-License-Identifier: GPL-3.0-or-later
"""Deux défauts vus au rack Windows (2026-11-29), quand on jouait de la guitare sous le Golem Engine :
1. le bridge n'était plus abonné à la surface OSC du moteur (plus aucun vumètre d'entrée) : golem croyait le rack inactif
   et le banc CPU a pris le moteur au bout de 10 min — il se réabonne seul après 20 s de silence OSC ;
2. le banc interrompu remettait la SANDBOX (« Blue Lantern Trio ») au lieu du preset qui jouait (Jazz Box) — et même pas :
   le rig restait sur le banc, lane coupée. Il rappelle maintenant le preset et la scène de l'état."""
from bridge import app, cpu_bench, monitors, recall


class GE:
    id = "ardour"

    def __init__(self, talking=True):
        self._talking, self.regs = talking, 0

    def talking(self):
        return self._talking

    def register_surface(self):
        self.regs += 1
        return True


def test_le_bridge_se_reabonne_apres_20_s_de_silence_osc(monkeypatch):
    from bridge import engine
    ge = GE()
    monkeypatch.setattr(engine, "get", lambda: ge)
    monkeypatch.setattr(monitors, "_RESUB", {"t": 0.0})
    monkeypatch.setattr(app, "OSC_RX", {"t": 1000.0})
    assert monitors._resubscribe_if_deaf(now=1010.0) is False and ge.regs == 0          # 10 s : rien
    assert monitors._resubscribe_if_deaf(now=1025.0) is True and ge.regs == 1           # 25 s de silence : réabonné
    assert monitors._resubscribe_if_deaf(now=1030.0) is False and ge.regs == 1          # pas en rafale
    app.OSC_RX["t"] = 1040.0                                                             # le retour revient
    assert monitors._resubscribe_if_deaf(now=1050.0) is False and ge.regs == 1


def test_ni_reaper_ni_un_moteur_arrete_ne_sont_touches(monkeypatch):
    from bridge import engine
    monkeypatch.setattr(monitors, "_RESUB", {"t": 0.0})
    monkeypatch.setattr(app, "OSC_RX", {"t": 0.0})
    quiet = GE(talking=False)
    monkeypatch.setattr(engine, "get", lambda: quiet)
    assert monitors._resubscribe_if_deaf(now=5000.0) is False and quiet.regs == 0

    class Reaper:
        id = "reaper"
    monkeypatch.setattr(engine, "get", lambda: Reaper())
    assert monitors._resubscribe_if_deaf(now=5000.0) is False


def test_le_banc_rend_le_preset_qui_jouait_pas_la_sandbox(monkeypatch):
    from bridge.state import state
    calls = []
    monkeypatch.setattr(recall, "_LAST_EMIT", {"pid": "cpu-bench", "shape": None, "gen": 0})
    monkeypatch.setattr(recall, "do_recall", lambda pid, scene, line=None: calls.append(("recall", pid, scene)) or True)
    monkeypatch.setattr(recall, "reapply_sandbox", lambda: calls.append(("sandbox",)))
    monkeypatch.setattr(state, "preset_id", "patch:factory-guitar-jazz-box")
    monkeypatch.setattr(state, "scene_id", "C")
    cpu_bench._restore_if_ours()
    assert calls == [("recall", "patch:factory-guitar-jazz-box", "C")]
    calls.clear()
    monkeypatch.setattr(state, "preset_id", None)
    cpu_bench._restore_if_ours()
    assert calls == [("sandbox",)]                                                       # rien de rappelé : la sandbox


def test_un_rappel_pendant_le_banc_n_est_jamais_ecrase(monkeypatch):
    calls = []
    monkeypatch.setattr(recall, "_LAST_EMIT", {"pid": "patch:factory-guitar-pop-chorus", "shape": None, "gen": 0})
    monkeypatch.setattr(recall, "do_recall", lambda *a, **k: calls.append(a))
    cpu_bench._restore_if_ours()
    assert calls == []


def test_un_jeu_de_guitare_ordinaire_compte_comme_une_activite(monkeypatch):
    # mesuré au rig : crêtes à −22 dBFS, médiane −27 ; bruit de fond −84 dBFS
    from bridge import activity
    monkeypatch.setattr(activity, "_last", {"t": 0.0, "src": "boot"})
    activity.note_level(10 ** (-84 / 20))
    assert activity._last["src"] == "boot"                                             # le souffle ne retient rien
    activity.note_level(10 ** (-27 / 20))
    assert activity._last["src"] == "signal"
