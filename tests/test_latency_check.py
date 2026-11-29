# SPDX-License-Identifier: GPL-3.0-or-later
"""L'écran guidé « Measure latency » (bridge/latency_check.py) : la séance arrête le moteur, mesure, et le RELANCE
toujours — Done, Cancel, une erreur, une séance oubliée. Le rack ne reste jamais muet. Faux moteur, fausse carte."""
import sys
import time

import pytest

from bridge import latency_check as LC
from bridge import roundtrip as RT


class Eng:
    id = "ardour"

    def __init__(self):
        self.calls = []

    def stop(self):
        self.calls.append("stop")
        return True

    def restart(self, why="requested"):
        self.calls.append(("restart", why))
        return {"ok": True}


def wait(cond, t=5.0):
    end = time.time() + t
    while time.time() < end:
        if cond():
            return True
        time.sleep(0.02)
    return False


@pytest.fixture
def lab(monkeypatch, tmp_path):
    from bridge import cards, config as C, engine
    from bridge.state import state
    eng = Eng()
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setattr(engine, "get", lambda: eng)
    monkeypatch.setattr(C, "alsa_card", lambda: "V276")
    monkeypatch.setattr(cards, "known", lambda cid: {"name": "Volt 276", "inputs": 2, "outputs": 2})
    monkeypatch.setattr(state, "perf", {})
    saved = {}
    monkeypatch.setattr(RT, "save", lambda card, frames, rate=48000: saved.update(frames) or str(tmp_path / "x.json"))
    monkeypatch.setattr(RT, "levels", lambda dev, out: {"inputs": [-70.0, -16.5]})
    monkeypatch.setattr(RT, "measure", lambda dev, p, n, o, i: {"frames": p * n + 160, "spread": 0, "clicks": 10, "peak_db": -16})
    LC._S.clear()
    LC._S["phase"] = "idle"
    yield eng, saved
    if LC.active():
        LC.finish()
        wait(lambda: not LC.active())


def test_une_seance_complete_arrete_mesure_range_et_relance(lab):
    eng, saved = lab
    s = LC.start()
    assert s["phase"] == "stopping" and LC.active()
    assert wait(lambda: LC._S["phase"] == "ready") and eng.calls == ["stop"]
    s = LC.level(2)
    assert s["levels"] == [-70.0, -16.5] and s["phase"] == "ready"
    LC.measure(2, 2, "64x3,96x2")
    assert wait(lambda: LC._S["phase"] == "done")
    rows = LC._S["results"]
    assert [r["size"] for r in rows] == ["64x3", "96x2"] and rows[0]["ms"] == round((192 + 160) / 48, 2)
    assert saved == {"64x3": 352, "96x2": 352} and LC._S["saved"] is True
    LC.finish()
    assert wait(lambda: not LC.active()) and eng.calls[-1] == ("restart", "latency-check")
    assert LC.status()["last"]["saved"] is True


def test_cancel_pendant_la_mesure_relance_le_moteur(lab, monkeypatch):
    eng, saved = lab

    def slow(dev, p, n, o, i):
        time.sleep(0.05)
        return {"frames": 400, "spread": 0, "clicks": 10, "peak_db": -16}
    monkeypatch.setattr(RT, "measure", slow)
    LC.start()
    assert wait(lambda: LC._S["phase"] == "ready")
    LC.measure(2, 2)                                           # les 8 réglages par défaut
    LC.finish()
    assert wait(lambda: not LC.active()) and ("restart", "latency-check") in eng.calls
    assert saved == {}                                         # une mesure annulée ne range rien


def test_refusee_pendant_une_prise_et_hors_linux(lab, monkeypatch):
    from bridge.state import state
    monkeypatch.setattr(state, "perf", {"recording": True})
    with pytest.raises(ValueError, match="take"):
        LC.start()
    monkeypatch.setattr(state, "perf", {})
    # Windows mesure en ASIO (test_latency_asio.py), macOS en Core Audio (test_latency_coreaudio.py) : un autre système
    monkeypatch.setattr(sys, "platform", "freebsd")
    with pytest.raises(ValueError, match="not available yet"):
        LC.start()
    assert not LC.active()


def test_une_seule_seance_a_la_fois(lab):
    LC.start()
    with pytest.raises(ValueError, match="already"):
        LC.start()


def test_la_carte_tenue_ferme_la_seance_et_relance(lab, monkeypatch):
    eng, _ = lab

    def busy(dev, p, n, o, i):
        raise RT.Busy("Device or resource busy")
    monkeypatch.setattr(RT, "measure", busy)
    LC.start()
    assert wait(lambda: LC._S["phase"] == "ready")
    LC.measure(2, 2, "64x3")
    assert wait(lambda: not LC.active()) and eng.calls[-1] == ("restart", "latency-check")
    assert "in use" in (LC.status()["last"]["error"] or "")


def test_une_seance_oubliee_se_referme_seule(lab, monkeypatch):
    eng, _ = lab
    monkeypatch.setattr(LC, "IDLE_S", 0.0)
    real_sleep = time.sleep
    monkeypatch.setattr(LC.time, "sleep", lambda s: real_sleep(min(s, 0.02)))
    LC.start()
    assert wait(lambda: not LC.active()) and eng.calls[-1] == ("restart", "latency-check")


def test_pendant_la_seance_le_moniteur_ne_relance_rien(lab):
    from bridge import monitors
    LC.start()
    a = monitors._audio_recover(False, "audio thread stalled — sound card lost?")
    assert a["ok"] is False and "measuring the latency" in a["why"]


def test_les_routes_sont_reservees_a_l_admin():
    from bridge import auth
    assert any("/api/latency-check".startswith(p) for p in auth.ADMIN_PREFIX)


def test_row_lisible():
    r = RT.row(96, 2, {"frames": 412, "spread": 0, "clicks": 10})
    assert r == {"size": "96x2", "period": 96, "periods": 2, "frames": 412, "ms": 8.58, "buffer_ms": 4.0,
                 "card_ms": 4.58, "clicks": 10, "clean": True}
    assert RT.parse_sizes("64x2, 128x3") == [(64, 2), (128, 3)]


def test_le_surveillant_d_une_seance_close_ne_garde_pas_la_suivante(lab, monkeypatch):
    # 2026-11-28, au rack : Cancel puis une nouvelle séance — le surveillant de la première, encore en vie, a lu l'état
    # vidé par la relance et dit « séance oubliée » à tort. Chaque surveillant ne garde que SA séance.
    import threading
    real_sleep = time.sleep
    monkeypatch.setattr(LC.time, "sleep", lambda s: real_sleep(min(s, 0.3)))   # le surveillant dort 0,3 s
    before = set(threading.enumerate())                        # les surveillants des tests d'avant dorment encore
    LC.start()
    assert wait(lambda: LC._S["phase"] == "ready")
    LC.finish()
    assert wait(lambda: not LC.active())
    LC.start()                                                 # avant que le premier surveillant se réveille
    assert wait(lambda: LC._S["phase"] == "ready")
    real_sleep(0.9)
    alive = [t for t in threading.enumerate() if t.name == "latency-watchdog" and t.is_alive() and t not in before]
    assert len(alive) == 1 and LC.active()
